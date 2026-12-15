"""Cliente HTTP de Pey. Único lugar donde se convierte dinero y se clasifica un fallo.

Nunca repite un POST: la API no tiene clave de idempotencia. Un error `PeyRechazo` garantiza
que el cobro no salió; `PeyIncierto` no garantiza nada y obliga a buscar por clave.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from dataclasses import dataclass, field
import decimal
from decimal import Decimal
from typing import Any, Optional

import httpx

from chekalo.contrato import ErrorCheKalo

log = logging.getLogger(__name__)

URL_BASE = "https://api.pey.mx"
TIMEOUT_SEGUNDOS = 30.0
EXPIRACION_SEGUNDOS = 360
PAGINAS_MAXIMAS = 5
# La lista se recorre hasta transacciones creadas 5 minutos antes del cobro buscado.
MARGEN_BUSQUEDA_SEGUNDOS = 300
MONTO_MAXIMO_PESOS = 1_000_000
IMAGEN_MAXIMA_BYTES = 1024 * 1024

_CONCEPTO = re.compile(r"[A-Za-z0-9 ]{1,40}")
_TELEFONO = re.compile(r"[0-9]{10}")
_DIGITOS_LARGOS = re.compile(r"\d{10,}")
_CLAVE_RASTREO = re.compile(r"[A-Za-z0-9]{1,40}")
_FIRMA_PNG = b"\x89PNG\r\n\x1a\n"
_ESTADOS = ("PENDING", "PAID")

# Tipos de error 4xx documentados por endpoint en el OpenAPI; un 4xx fuera de ellos puede venir
# de un intermediario que ya reenvió la petición.
_RECHAZOS_PUSH = frozenset({
    "INVALID_REQUEST", "INCOMPLETE_PARAMETERS", "INVALID_PARAMETER", "INVALID_AMOUNT",
    "INVALID_STATE", "PEY_CONSISTENCY_ERROR", "BAD_REQUEST",
    # Observado en producción con 400 y sin cobro; no está documentado. `servicio` lo busca por
    # clave antes de abrir otro.
    "CREATE_CODI_PN_ERROR"})
_RECHAZOS_QR = frozenset({
    "INVALID_REQUEST", "PEY_CONSISTENCY_ERROR", "INVALID_STATE", "INVALID_AMOUNT",
    "INVALID_PARAMETER"})
_RECHAZOS_CONSULTA = frozenset({"INCOMPLETE_PARAMETERS", "INVALID_REQUEST", "NOT_FOUND"})
_RECHAZOS_LISTA = frozenset({"INVALID_PARAMETERS", "INVALID_REQUEST"})
_RECHAZOS_LISTA_QR = frozenset({
    "INVALID_REQUEST", "INCOMPLETE_PARAMETERS", "INVALID_PARAMETERS", "NOT_FOUND"})
_LIMITE = "CALL_LIMIT_REACHED"


class PeyError(ErrorCheKalo):
    codigo = "PEY_ERROR"

    def __init__(self, mensaje: str, *, tipo: Optional[str] = None,
                 estado_http: Optional[int] = None, request_id: Optional[str] = None) -> None:
        super().__init__(mensaje)
        self.tipo = tipo
        self.estado_http = estado_http
        self.request_id = request_id

    @property
    def causa(self) -> Optional[BaseException]:
        return self.__cause__


class PeyRechazo(PeyError):
    """Con seguridad el cobro no salió: 4xx con un error.type documentado, o la conexión nunca se abrió."""
    codigo = "PEY_RECHAZO"


class PeyLimite(PeyRechazo):
    """429: Pey rechazó la llamada por límite de uso."""
    codigo = "PEY_LIMITE"


class PeyIncierto(PeyError):
    """No se sabe si la operación llegó: timeout, conexión cortada, 5xx o respuesta ilegible."""
    codigo = "PEY_INCIERTO"


class PeyBusquedaAgotada(PeyIncierto):
    """Se leyeron todas las páginas permitidas sin llegar a la fecha del cobro buscado."""
    codigo = "PEY_BUSQUEDA_AGOTADA"


@dataclass(frozen=True)
class PushEnviado:
    transaction_id: str
    codi_id: Optional[str]


@dataclass(frozen=True)
class QrCreado:
    qr_id: str
    imagen: bytes = field(repr=False)  # PNG; quien la tenga puede pagar


@dataclass(frozen=True)
class Transaccion:
    id: str
    estado: str  # "PENDING" o "PAID"
    monto_centavos: int
    creado_en: int
    pagado_en: Optional[int]
    cobro_clave: Optional[str]
    base_centavos: Optional[int] = None
    comision_centavos: Optional[int] = None
    clave_rastreo: Optional[str] = None


def pesos(centavos: int) -> float:
    if isinstance(centavos, bool) or not isinstance(centavos, int):
        raise ValueError("los centavos deben ser un entero")
    return float(Decimal(centavos) / 100)


def centavos_de(valor: Any) -> int:
    """Convierte un monto JSON (int o Decimal) a centavos; falla si no es exacto."""
    if isinstance(valor, bool) or not isinstance(valor, (int, Decimal)):
        raise ValueError("el monto no es un número")
    if isinstance(valor, Decimal) and not valor.is_finite():
        raise ValueError("el monto no es un número exacto de centavos")
    # Sin trap Inexact, la precisión por omisión (28) redondearía montos con más dígitos.
    with decimal.localcontext() as ctx:
        ctx.prec = 100
        ctx.traps[decimal.Inexact] = True
        try:
            centavos = Decimal(valor) * 100
            exacto = centavos == centavos.to_integral_value()
        except ArithmeticError as e:
            raise ValueError("el monto no es un número exacto de centavos") from e
    if not exacto:
        raise ValueError("el monto no es un número exacto de centavos")
    return int(centavos)


def _ocultar(texto: str) -> str:
    """Pey podría repetir un teléfono o una CLABE en su mensaje de error."""
    return _DIGITOS_LARGOS.sub(lambda m: "••••" + m.group()[-4:], texto)


def _json(contenido: bytes) -> Any:
    def constante(nombre: str) -> None:
        raise ValueError(f"constante JSON no válida: {nombre}")
    return json.loads(contenido, parse_float=Decimal, parse_constant=constante)


def _ilegible(detalle: str, estado: int, causa: Optional[BaseException] = None) -> PeyIncierto:
    error = PeyIncierto(f"Respuesta ilegible de Pey: {detalle}", estado_http=estado)
    error.__cause__ = causa
    return error


def _transaccion(item: Any, estado_http: int) -> Transaccion:
    try:
        if not isinstance(item, dict):
            raise ValueError("la transacción no es un objeto")
        id_ = item["id"]
        if not isinstance(id_, str) or not id_:
            raise ValueError("id inválido")
        if item["status"] not in _ESTADOS:
            raise ValueError("status desconocido")
        creado = item["dateCreated"]
        pagado = item.get("datePaid")
        for f in (creado, pagado):
            if isinstance(f, bool) or not (f is None or isinstance(f, int)):
                raise ValueError("fecha inválida")
        if creado is None:
            raise ValueError("falta dateCreated")
        desglose = item.get("amountBreakdown")
        if desglose is not None and not isinstance(desglose, dict):
            raise ValueError("amountBreakdown inválido")
        desglose = desglose or {}
        return Transaccion(
            id=id_, estado=item["status"], monto_centavos=centavos_de(item["amount"]),
            creado_en=creado, pagado_en=pagado, cobro_clave=_clave_de(item),
            base_centavos=centavos_de(desglose["base"]) if "base" in desglose else None,
            comision_centavos=centavos_de(desglose["fee"]) if "fee" in desglose else None,
            clave_rastreo=_rastreo_de(item))
    except (KeyError, ValueError) as e:
        raise _ilegible(str(e) or type(e).__name__, estado_http, e) from e


def _clave_de(item: dict) -> Optional[str]:
    metadata = item.get("metadata")
    externa = metadata.get("externalMetadata") if isinstance(metadata, dict) else None
    clave = externa.get("cobroClave") if isinstance(externa, dict) else None
    return clave if isinstance(clave, str) else None


def _rastreo_de(item: dict) -> Optional[str]:
    """Solo adorna el comprobante: un valor raro se omite y no impide registrar el pago."""
    metadata = item.get("metadata")
    clave = metadata.get("trackingKey") if isinstance(metadata, dict) else None
    return clave if isinstance(clave, str) and _CLAVE_RASTREO.fullmatch(clave) else None


def _qr_id_valido(qr_id: Any) -> bool:
    return isinstance(qr_id, str) and qr_id != "" and "/" not in qr_id


def _imagen_png(valor: Any, estado_http: int) -> bytes:
    if not isinstance(valor, str):
        raise _ilegible("falta qrImage", estado_http)
    try:
        imagen = base64.b64decode(valor, validate=True)
    except ValueError as e:
        raise _ilegible("qrImage no es base64", estado_http, e) from e
    if not imagen.startswith(_FIRMA_PNG) or len(imagen) > IMAGEN_MAXIMA_BYTES:
        raise _ilegible("qrImage no es un PNG de hasta 1 MB", estado_http)
    return imagen


class PeyCliente:
    def __init__(self, api_key: str, entorno: str, *, cliente: Optional[httpx.AsyncClient] = None,
                 transporte: Optional[httpx.AsyncBaseTransport] = None,
                 tope_segundos: float = TIMEOUT_SEGUNDOS) -> None:
        if not api_key:
            raise ValueError("falta la llave de Pey")
        if not entorno:
            raise ValueError("falta el entorno")
        if cliente is not None and transporte is not None:
            raise ValueError("indica un cliente o un transporte, no los dos")
        self._api_key = api_key
        self._entorno = entorno
        self._tope = tope_segundos
        self._propio = cliente is None
        # Sin transporte propio no hay reintentos: httpx solo reintenta con `retries` explícito.
        self._cliente = cliente or httpx.AsyncClient(transport=transporte,
                                                     timeout=httpx.Timeout(TIMEOUT_SEGUNDOS))

    async def cerrar(self) -> None:
        if self._propio:
            await self._cliente.aclose()

    async def __aenter__(self) -> "PeyCliente":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.cerrar()

    async def enviar_push(self, *, cobro_id: int, cobro_clave: str, telefono: str,
                          monto_centavos: int, concepto: str,
                          bank_account_id: Optional[str] = None) -> PushEnviado:
        """Una sola petición POST, sin reintentos. ValueError si los datos propios son inválidos."""
        if not _TELEFONO.fullmatch(telefono):
            raise ValueError("el teléfono debe tener 10 dígitos")
        cuerpo = self._cuerpo_de_cobro(cobro_id, cobro_clave, monto_centavos, concepto, bank_account_id)
        cuerpo["phoneNumber"] = telefono
        log.debug("Pey: enviando push cobro=%s teléfono=••••%s centavos=%s",
                  cobro_id, telefono[-4:], monto_centavos)
        resp = await self._pedir("POST", "/codi/pn", _RECHAZOS_PUSH, json=cuerpo)
        datos = self._cuerpo(resp)
        id_ = datos.get("transactionId") if isinstance(datos, dict) else None
        codi = datos.get("codiId") if isinstance(datos, dict) else None
        if not isinstance(id_, str) or not id_:
            raise _ilegible("falta transactionId", resp.status_code)
        if codi is not None and not isinstance(codi, str):
            raise _ilegible("codiId inválido", resp.status_code)
        return PushEnviado(transaction_id=id_, codi_id=codi)

    async def crear_qr(self, *, cobro_id: int, cobro_clave: str, monto_centavos: int, concepto: str,
                       bank_account_id: Optional[str] = None) -> QrCreado:
        """Una sola petición POST, sin reintentos. ValueError si los datos propios son inválidos."""
        cuerpo = self._cuerpo_de_cobro(cobro_id, cobro_clave, monto_centavos, concepto, bank_account_id)
        cuerpo["generateImage"] = True
        log.debug("Pey: creando QR cobro=%s centavos=%s", cobro_id, monto_centavos)
        resp = await self._pedir("POST", "/codi/qr", _RECHAZOS_QR, json=cuerpo, exito=201)
        datos = self._cuerpo(resp)
        # Un id que luego no se pueda consultar dejaría el cobro vivo para siempre.
        if not isinstance(datos, dict) or not _qr_id_valido(datos.get("id")):
            raise _ilegible("id del QR ausente o inválido", resp.status_code)
        return QrCreado(qr_id=datos["id"], imagen=_imagen_png(datos.get("qrImage"), resp.status_code))

    def _cuerpo_de_cobro(self, cobro_id: int, cobro_clave: str, monto_centavos: int, concepto: str,
                         bank_account_id: Optional[str]) -> dict[str, Any]:
        if isinstance(cobro_id, bool) or not isinstance(cobro_id, int) or not 1 <= cobro_id <= 8_999_999:
            raise ValueError("cobro_id debe estar entre 1 y 8999999 para que numRef tenga 7 dígitos")
        if not cobro_clave:
            raise ValueError("falta cobro_clave")
        if not _CONCEPTO.fullmatch(concepto):
            raise ValueError("el concepto admite solo letras sin acento, números y espacios (1 a 40)")
        monto = pesos(monto_centavos)
        if not 0 < monto <= MONTO_MAXIMO_PESOS:
            raise ValueError("el monto está fuera del rango que acepta Pey")
        cuerpo: dict[str, Any] = {
            "amount": monto, "concept": concepto,
            "expiration": EXPIRACION_SEGUNDOS, "numRef": str(1_000_000 + cobro_id),
            "metadata": {"cobroClave": cobro_clave, "entorno": self._entorno},
        }
        if bank_account_id:
            cuerpo["bankAccountId"] = bank_account_id
        return cuerpo

    async def consultar(self, transaction_id: str) -> Transaccion:
        if not transaction_id or "/" in transaction_id:
            raise ValueError("transaction_id inválido")
        resp = await self._pedir("GET", f"/transaction/{transaction_id}", _RECHAZOS_CONSULTA)
        return _transaccion(self._cuerpo(resp), resp.status_code)

    async def transacciones_de_qr(self, qr_id: str) -> list[Transaccion]:
        """Las 20 más nuevas. `PeyRechazo` con tipo NOT_FOUND si Pey no conoce ese QR."""
        if not _qr_id_valido(qr_id):
            raise ValueError("qr_id inválido")
        resp = await self._pedir("GET", f"/transaction/codi/qr/{qr_id}", _RECHAZOS_LISTA_QR)
        datos = self._cuerpo(resp)
        items = datos.get("items") if isinstance(datos, dict) else None
        if not isinstance(items, list):
            raise _ilegible("falta items", resp.status_code)
        # shortcut: solo la primera página; paginar si un QR llega a pagarse más de 20 veces.
        return [_transaccion(item, resp.status_code) for item in items]

    async def buscar_por_clave(self, clave: str, creado_en: int) -> Optional[Transaccion]:
        """None solo si la búsqueda demostró que no está; si no pudo demostrarlo, lanza error."""
        halladas = await self._buscar(clave, creado_en, solo_una=True)
        return halladas[0] if halladas else None

    async def transacciones_de_clave(self, clave: str, creado_en: int) -> list[Transaccion]:
        """Todas las de la clave: un QR se puede pagar más de una vez. Si las páginas se agotan,
        devuelve lo hallado solo cuando ya incluye un pago; si no, lanza error."""
        return await self._buscar(clave, creado_en, solo_una=False)

    async def _buscar(self, clave: str, creado_en: int, *, solo_una: bool) -> list[Transaccion]:
        if not clave:
            raise ValueError("falta la clave")
        halladas: list[Transaccion] = []
        limite = creado_en - MARGEN_BUSQUEDA_SEGUNDOS
        token: Optional[str] = None
        for _ in range(PAGINAS_MAXIMAS):
            resp = await self._pedir("GET", "/transaction/api-key", _RECHAZOS_LISTA,
                                     params={"nextToken": token} if token else None)
            datos = self._cuerpo(resp)
            items = datos.get("items") if isinstance(datos, dict) else None
            if not isinstance(items, list):
                raise _ilegible("falta items", resp.status_code)
            for item in items:
                if not isinstance(item, dict):
                    raise _ilegible("elemento de la lista inválido", resp.status_code)
                if _clave_de(item) == clave:
                    halladas.append(_transaccion(item, resp.status_code))
                    if solo_una:
                        return halladas
                fecha = item.get("dateCreated")
                if isinstance(fecha, bool) or not isinstance(fecha, int):
                    raise _ilegible("elemento sin dateCreated", resp.status_code)
                if fecha < limite:
                    return halladas
            token = datos.get("nextToken")
            if token is None:
                return halladas
            if not isinstance(token, str):
                raise _ilegible("nextToken inválido", resp.status_code)
        error = PeyBusquedaAgotada(
            f"Se agotaron {PAGINAS_MAXIMAS} páginas sin llegar a la fecha del cobro")
        log.error("Pey: %s", error)
        if any(t.estado == "PAID" for t in halladas):
            return halladas
        raise error

    @staticmethod
    def _cuerpo(resp: httpx.Response) -> Any:
        try:
            return _json(resp.content)
        except ValueError as e:
            raise _ilegible("no es JSON", resp.status_code, e) from e

    async def _pedir(self, metodo: str, ruta: str, rechazos: frozenset, *, json: Any = None,
                     params: Optional[dict] = None, exito: int = 200) -> httpx.Response:
        try:
            # httpx mide el timeout por fase; wait_for pone el tope total de 30 s.
            resp = await asyncio.wait_for(
                self._cliente.request(
                    metodo, URL_BASE + ruta, json=json, params=params,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    timeout=httpx.Timeout(TIMEOUT_SEGUNDOS)),
                self._tope)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            log.warning("Pey: %s %s no pudo abrir la conexión (%s)", metodo, ruta, type(e).__name__)
            raise PeyRechazo("No se pudo abrir la conexión con Pey") from e
        except asyncio.TimeoutError as e:
            log.warning("Pey: %s %s superó %s s", metodo, ruta, self._tope)
            raise PeyIncierto("Pey no respondió a tiempo") from e
        except httpx.RequestError as e:
            log.warning("Pey: %s %s falló en tránsito (%s)", metodo, ruta, type(e).__name__)
            raise PeyIncierto(f"Falla de red sin respuesta clara ({type(e).__name__})") from e
        estado = resp.status_code
        log.debug("Pey: %s %s -> %s", metodo, ruta, estado)
        if estado == exito:
            return resp
        tipo, mensaje, request_id = self._detalle_error(resp)
        texto = f"Pey respondió {estado}" + (f" {tipo}" if tipo else "") + (f": {mensaje}" if mensaje else "")
        if estado >= 500 or not 400 <= estado < 500:
            log.warning("Pey: %s %s -> %s %s", metodo, ruta, estado, tipo)
            raise PeyIncierto(texto, tipo=tipo, estado_http=estado, request_id=request_id)
        log.warning("Pey: %s %s -> %s %s", metodo, ruta, estado, tipo)
        if estado == 429 and tipo == _LIMITE:
            clase = PeyLimite
        elif estado != 429 and tipo in rechazos:
            clase = PeyRechazo
        else:
            # 4xx sin el sobre de Pey (408, 499, 429 sin tipo...): puede ser un intermediario tras reenviar.
            clase = PeyIncierto
        raise clase(texto, tipo=tipo, estado_http=estado, request_id=request_id)

    @staticmethod
    def _detalle_error(resp: httpx.Response) -> tuple[Optional[str], Optional[str], Optional[str]]:
        try:
            error = _json(resp.content).get("error")
        except (ValueError, AttributeError):
            return None, None, None  # cuerpo sin la forma documentada; el estado HTTP basta
        if not isinstance(error, dict):
            return None, None, None
        def campo(nombre: str) -> Optional[str]:
            valor = error.get(nombre)
            return _ocultar(valor) if isinstance(valor, str) else None
        return campo("type"), campo("message"), campo("requestId")
