"""Contrato entre pedidos/bot (B) y cobros/web (A). Cambia solo con acuerdo de ambos."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Protocol, Union


class EstadoPedido(str, Enum):
    PENDIENTE = "PENDIENTE"
    EN_AJUSTE = "EN_AJUSTE"
    POR_ACEPTAR = "POR_ACEPTAR"
    OBJETADO = "OBJETADO"
    ACEPTADO = "ACEPTADO"
    PAGADO = "PAGADO"
    CANCELADO = "CANCELADO"


class EstadoCobro(str, Enum):
    CREADO = "CREADO"
    ENVIADO = "ENVIADO"
    INCIERTO = "INCIERTO"
    FALLIDO = "FALLIDO"
    VENCIDO = "VENCIDO"
    PAGADO = "PAGADO"


class TipoCobro(str, Enum):
    PEDIDO = "PEDIDO"
    VERIFICACION = "VERIFICACION"


class TipoEvento(str, Enum):
    # Los emite A
    COBRO_PAGADO = "COBRO_PAGADO"                # datos: tardio, no_aprobar_otro (bool)
    COBRO_VENCIDO = "COBRO_VENCIDO"              # datos: {}
    VERIFICACION_PAGADA = "VERIFICACION_PAGADA"  # datos: {}
    VERIFICACION_VENCIDA = "VERIFICACION_VENCIDA"  # datos: {}
    PAGO_DUPLICADO = "PAGO_DUPLICADO"            # datos: monto_centavos (int)
    REVISION_MANUAL = "REVISION_MANUAL"          # datos: motivo (str)
    # Los emite B
    PEDIDO_POR_ACEPTAR = "PEDIDO_POR_ACEPTAR"    # datos: version (int)
    PEDIDO_OBJETADO = "PEDIDO_OBJETADO"          # datos: version (int)


@dataclass(frozen=True)
class Cobro:
    id: int
    tipo: TipoCobro
    tienda_id: int
    pedido_id: Optional[int]      # None solo en VERIFICACION
    intento: int
    monto_centavos: int
    estado: EstadoCobro
    vence_en: int                 # segundos Unix, UTC
    pagado_en: Optional[int]      # None salvo en PAGADO
    error_codigo: Optional[str]   # para el registro, no para mostrar


ValorDato = Union[str, int, bool, None]


@dataclass(frozen=True)
class Evento:
    id: int
    tipo: TipoEvento
    pedido_id: Optional[int]
    tienda_id: Optional[int]
    cobro_id: Optional[int]
    creado_en: int
    datos: dict[str, ValorDato] = field(default_factory=dict)


class ErrorCheKalo(Exception):
    """Base. `codigo` es estable; `str(error)` es para el registro."""
    codigo = "ERROR"


class SinPermiso(ErrorCheKalo):
    codigo = "SIN_PERMISO"


class PedidoNoCobrable(ErrorCheKalo):
    """No existe, no está ACEPTADO o su total no cuadra con sus líneas."""
    codigo = "PEDIDO_NO_COBRABLE"


class PedidoYaPagado(ErrorCheKalo):
    codigo = "PEDIDO_YA_PAGADO"


class TiendaSinConsentimiento(ErrorCheKalo):
    codigo = "TIENDA_SIN_CONSENTIMIENTO"


class TiendaSinVerificar(ErrorCheKalo):
    codigo = "TIENDA_SIN_VERIFICAR"


class TiendaYaVerificada(ErrorCheKalo):
    codigo = "TIENDA_YA_VERIFICADA"


class CuentaNoLista(ErrorCheKalo):
    """El proveedor no tiene una cuenta receptora configurada."""
    codigo = "CUENTA_NO_LISTA"


class MontoNoPermitido(ErrorCheKalo):
    codigo = "MONTO_NO_PERMITIDO"


class CobrosDesactivados(ErrorCheKalo):
    codigo = "COBROS_DESACTIVADOS"


class PeyNoDisponible(ErrorCheKalo):
    """No se pudo revisar el intento anterior, así que no se creó otro."""
    codigo = "PEY_NO_DISPONIBLE"


class LimiteExcedido(ErrorCheKalo):
    codigo = "LIMITE_EXCEDIDO"

    def __init__(self, mensaje: str, reintentar_en: int) -> None:
        super().__init__(mensaje)
        self.reintentar_en = reintentar_en  # segundos


class ServicioCobros(Protocol):
    """Lo implementa A. Lo consume B.

    Regla: una excepción significa que NO se creó ningún cobro. Si se creó,
    siempre se devuelve un Cobro, aunque haya terminado FALLIDO o INCIERTO.
    Si ya había uno vivo, se devuelve ese y no se envía nada.
    """

    async def cobrar_pedido(self, pedido_id: int, solicitado_por: int) -> Cobro:
        """`solicitado_por` es el telegram_user_id de la tienda. El push va solo
        al teléfono verificado de esa persona, que debe ser el de la tienda."""
        ...

    async def verificar_tienda(self, tienda_id: int, solicitado_por: int) -> Cobro:
        """Cobro de 1 centavo. Exige consentimiento previo."""
        ...

    def ultimo_cobro(self, pedido_id: int) -> Optional[Cobro]:
        """El intento más reciente, o None."""
        ...


class Bot(Protocol):
    """Lo implementa B. Lo arranca y detiene app.py."""

    async def iniciar(self) -> None: ...
    async def detener(self) -> None: ...
