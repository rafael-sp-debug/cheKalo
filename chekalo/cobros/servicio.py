"""Servicio de cobros: un pedido aceptado produce un solo cobro vivo.

Orden de un cobro, por push o por QR: devolver el cobro vivo; revisar en Pey los intentos anteriores;
transacción que valida e inserta CREADO; POST sin transacción abierta; transacción con el
resultado. Nunca se mantiene una transacción de SQLite abierta durante un `await`.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
import uuid
from typing import Callable, Optional

from chekalo import contrato as c
from chekalo import eventos
from chekalo.cobros.pey import (MONTO_MAXIMO_PESOS, PeyCliente, PeyError, PeyIncierto, PeyRechazo,
                                Transaccion)
from chekalo.codigo import concepto_de_cobro
from chekalo.config import Config
from chekalo.db import conectar, transaccion

log = logging.getLogger(__name__)

VIVOS = ("CREADO", "ENVIADO", "INCIERTO")
VENTANA_SEGUNDOS = 24 * 3600
EXPIRACION_SEGUNDOS = 360
TIMEOUT_HTTP_SEGUNDOS = 30
# Límites de la sección 7 de la arquitectura.
DEMO_MONTO_MAXIMO_CENTAVOS = 100
DEMO_COBROS_POR_PERSONA = 3
DEMO_COBROS_TOTALES = 100
DEMO_INTENTOS_POR_PERSONA = 10
INTENTOS_POR_PEDIDO = 5
# Tope aparte que sí cuenta los FALLIDO, para no martillar a Pey con rechazos.
INTENTOS_TOTALES_POR_PEDIDO = 10
VERIFICACIONES_POR_TIENDA = 3
VERIFICACIONES_TOTALES_POR_TIENDA = 10
# Rechazo sin documentar: el cobro pudo salir. Se busca en Pey antes de abrir otro y en el conciliador.
RECHAZO_DUDOSO = "CREATE_CODI_PN_ERROR"
# El banco puede confirmar un poco después del vencimiento.
GRACIA_VENCIMIENTO_SEGUNDOS = 120
# Misma regla que valida `PeyCliente`; aquí se comprueba antes de insertar el cobro.
_TELEFONO = re.compile(r"[0-9]{10}")
_CONCEPTO = re.compile(r"[A-Za-z0-9 ]{1,40}")
_COBRO_ID_MAXIMO = 8_999_999


def monto_pagado(tx: Transaccion) -> int:
    """Monto que se compara con el del cobro al registrar un pago reportado por Pey."""
    # shortcut: se asume que `amount` incluye la comisión y `amountBreakdown.base` es el monto
    # cobrado; sin confirmar. Revisar con el primer cobro real y ajustar solo esta función.
    return tx.base_centavos if tx.base_centavos is not None else tx.monto_centavos


def a_cobro(f: sqlite3.Row) -> c.Cobro:
    return c.Cobro(id=f["id"], tipo=c.TipoCobro(f["tipo"]), tienda_id=f["tienda_id"],
                   pedido_id=f["pedido_id"], intento=f["intento"],
                   monto_centavos=f["monto_centavos"], estado=c.EstadoCobro(f["estado"]),
                   vence_en=f["vence_en"], pagado_en=f["pagado_en"],
                   error_codigo=f["error_codigo"])


def registrar_pago(con: sqlite3.Connection, cobro_id: int, transaction_id: str,
                   monto_centavos: int, pagado_en: int, *,
                   clave_rastreo: Optional[str] = None) -> str:
    """Única función que marca PAGADO. Corre en la transacción de quien llama.

    Devuelve "APLICADO" (también si es un segundo pago del mismo cobro, que solo se avisa),
    "REPETIDO" (ya estaba registrado) o "REVISION" (no se marcó pagado).
    """
    if not con.in_transaction:
        raise RuntimeError("registrar_pago exige una transacción abierta")
    f = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
    if f is None:
        raise LookupError(f"cobro {cobro_id} no existe")
    if f["estado"] == "PAGADO":
        if f["tipo"] != "PEDIDO" or transaction_id == f["pey_transaction_id"]:
            return "REPETIDO"
        nuevo = _emitir_una_vez(con, c.TipoEvento.PAGO_DUPLICADO, f,
                                {"monto_centavos": monto_centavos, "transaccion": transaction_id})
        return "APLICADO" if nuevo else "REPETIDO"
    motivo = None
    if monto_centavos != f["monto_centavos"]:
        motivo = f"monto distinto: esperado {f['monto_centavos']}, recibido {monto_centavos}"
    elif f["pey_transaction_id"] not in (None, transaction_id):
        motivo = "la transaccion no es la que se guardo para este cobro"
    if motivo is not None:
        _revision(con, f, motivo)
        return "REVISION"

    con.execute("UPDATE cobros SET estado='PAGADO', pagado_en=?, actualizado_en=?,"
                " pey_transaction_id=COALESCE(pey_transaction_id, ?) WHERE id=?",
                (pagado_en, pagado_en, transaction_id, cobro_id))
    if clave_rastreo:
        con.execute("INSERT OR IGNORE INTO cobros_rastreo (cobro_id, clave_rastreo) VALUES (?,?)",
                    (cobro_id, clave_rastreo))
    if f["tipo"] == "VERIFICACION":
        con.execute("UPDATE tiendas SET verificada_en=COALESCE(verificada_en, ?) WHERE id=?",
                    (pagado_en, f["tienda_id"]))
        eventos.emitir(con, c.TipoEvento.VERIFICACION_PAGADA, tienda_id=f["tienda_id"],
                       cobro_id=cobro_id)
        return "APLICADO"
    pedido = con.execute("SELECT estado FROM pedidos WHERE id=?", (f["pedido_id"],)).fetchone()
    if pedido["estado"] == "PAGADO":
        eventos.emitir(con, c.TipoEvento.PAGO_DUPLICADO, pedido_id=f["pedido_id"],
                       tienda_id=f["tienda_id"], cobro_id=cobro_id,
                       datos={"monto_centavos": f["monto_centavos"]})
        return "APLICADO"
    cerrado = con.execute("UPDATE pedidos SET estado='PAGADO', actualizado_en=?"
                          " WHERE id=? AND estado='ACEPTADO'", (pagado_en, f["pedido_id"]))
    if cerrado.rowcount != 1:
        raise RuntimeError(f"el pedido {f['pedido_id']} no estaba ACEPTADO al registrar su pago")
    otro_vivo = con.execute(
        "SELECT 1 FROM cobros WHERE pedido_id=? AND id<>? AND estado IN ('CREADO','ENVIADO','INCIERTO')",
        (f["pedido_id"], cobro_id)).fetchone() is not None
    eventos.emitir(con, c.TipoEvento.COBRO_PAGADO, pedido_id=f["pedido_id"],
                   tienda_id=f["tienda_id"], cobro_id=cobro_id,
                   datos={"tardio": f["estado"] == "VENCIDO", "no_aprobar_otro": otro_vivo})
    return "APLICADO"


def _revision(con: sqlite3.Connection, f: sqlite3.Row, motivo: str) -> None:
    _emitir_una_vez(con, c.TipoEvento.REVISION_MANUAL, f, {"motivo": motivo})
    log.warning("cobro %s requiere revision manual: %s", f["id"], motivo)


def _emitir_una_vez(con: sqlite3.Connection, tipo: c.TipoEvento, f: sqlite3.Row,
                    datos: dict[str, c.ValorDato]) -> bool:
    """False si ya existía: el mismo aviso repetido por webhook o conciliador no se duplica."""
    if con.execute("SELECT 1 FROM eventos WHERE tipo=? AND cobro_id=? AND datos=?",
                   (tipo.value, f["id"], json.dumps(datos, sort_keys=True))).fetchone():
        return False
    eventos.emitir(con, tipo, pedido_id=f["pedido_id"], tienda_id=f["tienda_id"],
                   cobro_id=f["id"], datos=datos)
    return True


async def pagos_de_qr(pey: PeyCliente, f: sqlite3.Row, qr_id: str) -> list[Transaccion]:
    """Pagos `PAID` del QR de ese cobro, del más viejo al más nuevo."""
    try:
        txs = await pey.transacciones_de_qr(qr_id)
    except PeyError as e:
        # Por estado y no por tipo: un 404 con otro tipo dejaría el cobro vivo para siempre.
        if e.estado_http != 404:
            raise
        txs = await pey.transacciones_de_clave(f["clave"], f["creado_en"])
    return sorted((t for t in txs if t.estado == "PAID"), key=lambda t: (t.pagado_en or t.creado_en, t.id))


async def registrar_pagos_de_qr(con: sqlite3.Connection, pey: PeyCliente, f: sqlite3.Row, qr_id: str,
                                reloj: Callable[[], int]) -> list[str]:
    """Busca y registra todos los pagos del QR; el segundo sale como duplicado. [] si no hay pagos."""
    pagos = await pagos_de_qr(pey, f, qr_id)
    if not pagos:
        return []
    with transaccion(con):
        return [registrar_pago(con, f["id"], t.id, monto_pagado(t), t.pagado_en or reloj(),
                               clave_rastreo=t.clave_rastreo) for t in pagos]


class ServicioCobros:
    def __init__(self, config: Config, pey: PeyCliente, *,
                 reloj: Callable[[], int] = lambda: int(time.time())) -> None:
        self.config, self.pey, self.reloj = config, pey, reloj

    async def cobrar_pedido(self, pedido_id: int, solicitado_por: int) -> c.Cobro:
        return await self._cobrar("PEDIDO", None, pedido_id, solicitado_por, "PUSH")

    async def cobrar_con_qr(self, pedido_id: int, solicitado_por: int) -> c.Cobro:
        """Mismas reglas que `cobrar_pedido`. La imagen queda en `cobros_qr`."""
        return await self._cobrar("PEDIDO", None, pedido_id, solicitado_por, "QR")

    async def verificar_tienda(self, tienda_id: int, solicitado_por: int) -> c.Cobro:
        return await self._cobrar("VERIFICACION", tienda_id, None, solicitado_por, "PUSH")

    def ultimo_cobro(self, pedido_id: int) -> Optional[c.Cobro]:
        con = conectar(self.config.ruta_bd)
        try:
            f = con.execute("SELECT * FROM cobros WHERE pedido_id=? ORDER BY intento DESC LIMIT 1",
                            (pedido_id,)).fetchone()
            return a_cobro(f) if f else None
        finally:
            con.close()

    async def _cobrar(self, tipo: str, tienda_id: Optional[int], pedido_id: Optional[int],
                      solicitado_por: int, canal: str) -> c.Cobro:
        con = conectar(self.config.ruta_bd)
        try:
            ctx, vivo = self._validar(con, tipo, tienda_id, pedido_id, solicitado_por)
            if vivo is not None:
                return a_cobro(vivo)
            if not self.config.cobros_activos:
                raise c.CobrosDesactivados("COBROS_ACTIVOS=0")
            revisados = await self._revisar_previos(con, tipo, ctx["tienda_id"], pedido_id)
            fila, creado = self._crear(con, tipo, ctx["tienda_id"], pedido_id, solicitado_por, revisados)
            if not creado:
                return a_cobro(fila)
            if canal == "QR":
                return await self._enviar_qr(con, fila, ctx)
            return await self._enviar(con, fila, ctx)
        finally:
            con.close()

    def _validar(self, con: sqlite3.Connection, tipo: str, tienda_id: Optional[int],
                 pedido_id: Optional[int],
                 solicitado_por: int) -> tuple[Optional[dict], Optional[sqlite3.Row]]:
        """Lecturas y reglas de negocio; no escribe. Devuelve (datos para enviar, None) o,
        si quien pide puede cobrar y ya hay un cobro vivo, (None, ese cobro) sin más reglas."""
        monto = 1
        if tipo == "PEDIDO":
            p = con.execute("SELECT * FROM pedidos WHERE id=?", (pedido_id,)).fetchone()
            if p is not None and p["estado"] == "PAGADO":
                raise c.PedidoYaPagado(str(pedido_id))
            if p is None or p["estado"] != "ACEPTADO":
                raise c.PedidoNoCobrable(str(pedido_id))
            tienda_id = p["tienda_id"]
        t = con.execute(
            "SELECT t.*, p.es_demo, p.usa_cuenta_de_llave, p.pey_bank_account_id"
            " FROM tiendas t JOIN proveedores p ON p.id = t.proveedor_id"
            " JOIN usuarios u ON u.telefono = t.telefono"
            " WHERE t.id=? AND u.telegram_user_id=?", (tienda_id, solicitado_por)).fetchone()
        if t is None:
            raise c.SinPermiso(str(tienda_id))
        vivo = self._vivo(con, tipo, tienda_id, pedido_id)
        if vivo is not None:  # un push ya enviado se devuelve aunque la tienda cambie después
            return None, vivo
        if t["acepto_cobros_en"] is None:
            raise c.TiendaSinConsentimiento(str(tienda_id))
        if not t["usa_cuenta_de_llave"] and t["pey_bank_account_id"] is None:
            raise c.CuentaNoLista(str(tienda_id))
        if tipo == "VERIFICACION":
            if t["verificada_en"] is not None:
                raise c.TiendaYaVerificada(str(tienda_id))
        else:
            if t["verificada_en"] is None and not t["es_demo"]:
                raise c.TiendaSinVerificar(str(tienda_id))
            suma = con.execute("SELECT SUM((cantidad - faltante - danada) * precio_centavos)"
                               " FROM pedido_lineas WHERE pedido_id=?", (pedido_id,)).fetchone()[0]
            if suma is None or suma != p["total_centavos"]:
                raise c.PedidoNoCobrable(f"{pedido_id}: el total no cuadra con las lineas")
            monto = suma
        return {"tienda_id": tienda_id, "telefono": t["telefono"], "monto": monto,
                "es_demo": bool(t["es_demo"]),
                # Con cuenta de llave no se manda bankAccountId.
                "cuenta": None if t["usa_cuenta_de_llave"] else t["pey_bank_account_id"]}, None

    @staticmethod
    def _vivo(con: sqlite3.Connection, tipo: str, tienda_id: int,
              pedido_id: Optional[int]) -> Optional[sqlite3.Row]:
        return con.execute(
            "SELECT * FROM cobros WHERE tipo=? AND tienda_id=? AND pedido_id IS ?"
            " AND estado IN ('CREADO','ENVIADO','INCIERTO')", (tipo, tienda_id, pedido_id)).fetchone()

    @staticmethod
    def _previos(con: sqlite3.Connection, tipo: str, tienda_id: int,
                 pedido_id: Optional[int]) -> list[sqlite3.Row]:
        """Intentos cerrados que todavía podrían aparecer pagados en Pey."""
        return con.execute(
            "SELECT k.*, q.qr_id FROM cobros k LEFT JOIN cobros_qr q ON q.cobro_id = k.id"
            " WHERE k.tipo=? AND k.tienda_id=? AND k.pedido_id IS ?"
            " AND (k.estado='VENCIDO' OR (k.estado='FALLIDO' AND k.error_codigo=?)) ORDER BY k.id",
            (tipo, tienda_id, pedido_id, RECHAZO_DUDOSO)).fetchall()

    async def _revisar_previos(self, con: sqlite3.Connection, tipo: str, tienda_id: int,
                               pedido_id: Optional[int]) -> set[int]:
        """Devuelve los ids revisados; lanza si alguno está pagado o aún podría pagarse."""
        previos = self._previos(con, tipo, tienda_id, pedido_id)
        for f in previos:
            try:
                if f["qr_id"]:
                    resultados = await registrar_pagos_de_qr(con, self.pey, f, f["qr_id"], self.reloj)
                else:
                    resultados = await self._revisar_push(con, f)
            except PeyError as e:
                # Sin poder revisar no se abre otro cobro: podría pagarse dos veces.
                raise c.PeyNoDisponible(f"no se pudo revisar el cobro {f['id']}: {e}") from e
            if not resultados:
                continue
            if all(r == "REVISION" for r in resultados):
                # shortcut: sin destrabe; cada nuevo toque vuelve a lanzar esto. Hace falta revision
                # humana desde el panel (tarea 009), que resuelva el pago y cierre el pedido.
                raise c.PedidoNoCobrable(f"el pago del cobro {f['id']} requiere revision manual")
            if tipo == "VERIFICACION":
                raise c.TiendaYaVerificada(str(tienda_id))
            raise c.PedidoYaPagado(str(pedido_id))
        return {f["id"] for f in previos}

    async def _revisar_push(self, con: sqlite3.Connection, f: sqlite3.Row) -> list[str]:
        if f["pey_transaction_id"]:
            tx = await self.pey.consultar(f["pey_transaction_id"])
        else:
            tx = await self.pey.buscar_por_clave(f["clave"], f["creado_en"])
        ahora = self.reloj()
        if tx is None:
            return []
        if tx.estado != "PAID":
            if f["estado"] == "FALLIDO" and ahora <= f["vence_en"] + GRACIA_VENCIMIENTO_SEGUNDOS:
                raise c.PeyNoDisponible(f"el cobro {f['id']} fue rechazado pero aun podria pagarse")
            return []
        with transaccion(con):
            return [registrar_pago(con, f["id"], tx.id, monto_pagado(tx), tx.pagado_en or ahora,
                                   clave_rastreo=tx.clave_rastreo)]

    def _crear(self, con: sqlite3.Connection, tipo: str, tienda_id: int, pedido_id: Optional[int],
               solicitado_por: int, revisados: set[int]) -> tuple[sqlite3.Row, bool]:
        """Valida de nuevo, aplica límites e inserta CREADO. False: ya había uno vivo."""
        with transaccion(con):
            ctx, vivo = self._validar(con, tipo, tienda_id, pedido_id, solicitado_por)
            if vivo is not None:
                return vivo, False
            # Otra llamada pudo crear y perder un intento mientras esta revisaba los anteriores.
            if any(f["id"] not in revisados for f in self._previos(con, tipo, tienda_id, pedido_id)):
                raise c.PeyNoDisponible("hay un intento nuevo sin revisar")
            self._aplicar_limites(con, tipo, pedido_id, solicitado_por, ctx)
            proximo_id = con.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM cobros").fetchone()[0]
            clave = str(uuid.uuid4())
            _datos_de_envio(ctx, concepto_de_cobro(pedido_id, clave), proximo_id)
            ahora = self.reloj()
            intento = con.execute(
                "SELECT COUNT(*) FROM cobros WHERE tipo=? AND tienda_id=? AND pedido_id IS ?",
                (tipo, ctx["tienda_id"], pedido_id)).fetchone()[0] + 1
            cobro_id = con.execute(
                "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
                " monto_centavos, num_ref, estado, vence_en, creado_en, actualizado_en)"
                " VALUES (?,?,?,?,?,?,?,?,'CREADO',?,?,?)",
                (clave, tipo, ctx["tienda_id"], pedido_id, solicitado_por, intento,
                 ctx["monto"], "1000000", ahora + TIMEOUT_HTTP_SEGUNDOS + EXPIRACION_SEGUNDOS,
                 ahora, ahora)).lastrowid
            # El id solo se conoce tras insertar; num_ref = 1000000 + id.
            con.execute("UPDATE cobros SET num_ref=? WHERE id=?", (str(1_000_000 + cobro_id), cobro_id))
            fila = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
        return fila, True

    def _aplicar_limites(self, con: sqlite3.Connection, tipo: str, pedido_id: Optional[int],
                         solicitado_por: int, ctx: dict) -> None:
        monto = ctx["monto"]
        if not 0 < monto <= MONTO_MAXIMO_PESOS * 100:
            raise c.MontoNoPermitido(f"{monto} centavos fuera del rango que acepta Pey")
        if monto > self.config.monto_maximo_centavos:
            raise c.MontoNoPermitido(f"{monto} centavos pasa el maximo")
        ahora = self.reloj()
        desde = ahora - VENTANA_SEGUNDOS
        if ctx["es_demo"]:
            if monto > DEMO_MONTO_MAXIMO_CENTAVOS:
                raise c.MontoNoPermitido(f"{monto} centavos pasa el maximo de la demo")
            base = ("SELECT COUNT(*), MIN(k.creado_en) FROM cobros k JOIN tiendas t ON t.id=k.tienda_id"
                    " JOIN proveedores p ON p.id=t.proveedor_id WHERE p.es_demo=1 AND k.creado_en>?")
            # FALLIDO es rechazo de Pey: nunca llegó al teléfono, no cuenta para los avisos.
            sin_fallidos = base + " AND k.estado<>'FALLIDO'"
            n, primero = con.execute(sin_fallidos + " AND k.solicitado_por=?", (desde, solicitado_por)).fetchone()
            if n >= DEMO_COBROS_POR_PERSONA:
                raise _limite("cobros demo por persona", primero, ahora)
            # Tope aparte que sí cuenta los FALLIDO, para no martillar la API de Pey.
            n, primero = con.execute(base + " AND k.solicitado_por=?", (desde, solicitado_por)).fetchone()
            if n >= DEMO_INTENTOS_POR_PERSONA:
                raise _limite("intentos demo por persona", primero, ahora)
            n, primero = con.execute(sin_fallidos, (desde,)).fetchone()
            if n >= DEMO_COBROS_TOTALES:
                raise _limite("cobros demo en total", primero, ahora)
        elif tipo == "PEDIDO":
            base = "SELECT COUNT(*), MIN(creado_en) FROM cobros WHERE pedido_id=? AND creado_en>?"
            # Un rechazo seguro de Pey no cuenta: no debe bloquear el pedido; INCIERTO sí cuenta.
            n, primero = con.execute(base + " AND estado<>'FALLIDO'", (pedido_id, desde)).fetchone()
            if n >= INTENTOS_POR_PEDIDO:
                raise _limite("intentos por pedido", primero, ahora)
            n, primero = con.execute(base, (pedido_id, desde)).fetchone()
            if n >= INTENTOS_TOTALES_POR_PEDIDO:
                raise _limite("intentos totales por pedido", primero, ahora)
        else:
            base = ("SELECT COUNT(*), MIN(creado_en) FROM cobros"
                    " WHERE tipo='VERIFICACION' AND tienda_id=? AND creado_en>?")
            n, primero = con.execute(base + " AND estado<>'FALLIDO'", (ctx["tienda_id"], desde)).fetchone()
            if n >= VERIFICACIONES_POR_TIENDA:
                raise _limite("verificaciones por tienda", primero, ahora)
            n, primero = con.execute(base, (ctx["tienda_id"], desde)).fetchone()
            if n >= VERIFICACIONES_TOTALES_POR_TIENDA:
                raise _limite("verificaciones totales por tienda", primero, ahora)

    async def _enviar(self, con: sqlite3.Connection, fila: sqlite3.Row, ctx: dict) -> c.Cobro:
        concepto = concepto_de_cobro(fila["pedido_id"], fila["clave"])
        estado, ids, error = "ENVIADO", None, None
        try:
            r = await self.pey.enviar_push(
                cobro_id=fila["id"], cobro_clave=fila["clave"], telefono=ctx["telefono"],
                monto_centavos=fila["monto_centavos"], concepto=concepto,
                bank_account_id=ctx["cuenta"])
            ids = (r.transaction_id, r.codi_id)
        except PeyRechazo as e:  # el cobro con seguridad no salió
            estado, error = "FALLIDO", e.tipo or e.codigo
            log.warning("cobro %s rechazado por Pey: %s", fila["id"], error)
        except PeyIncierto as e:
            estado, error = "INCIERTO", e.codigo
        except Exception:
            # Incluye ValueError: los datos ya se validaron antes de insertar, así que un ValueError
            # aquí es un fallo no previsto y no se sabe si salió. INCIERTO deja el candado puesto hasta que el conciliador lo resuelva.
            estado, error = "INCIERTO", "ERROR_INESPERADO"
            log.exception("cobro %s: fallo inesperado al enviar", fila["id"])
        ahora = self.reloj()
        with transaccion(con):
            if estado == "ENVIADO":
                n = con.execute(
                    "UPDATE cobros SET estado='ENVIADO', pey_transaction_id=?, pey_codi_id=?,"
                    " vence_en=?, actualizado_en=? WHERE id=? AND estado IN ('CREADO','INCIERTO')",
                    (ids[0], ids[1], ahora + EXPIRACION_SEGUNDOS, ahora, fila["id"])).rowcount
                if n == 0:  # el pago llegó antes que el 200: solo se completan los ids
                    con.execute("UPDATE cobros SET pey_transaction_id=COALESCE(pey_transaction_id, ?),"
                                " pey_codi_id=COALESCE(pey_codi_id, ?), actualizado_en=? WHERE id=?",
                                (ids[0], ids[1], ahora, fila["id"]))
            else:
                con.execute("UPDATE cobros SET estado=?, error_codigo=?, actualizado_en=?"
                            " WHERE id=? AND estado IN ('CREADO','INCIERTO')",
                            (estado, error, ahora, fila["id"]))
            return a_cobro(con.execute("SELECT * FROM cobros WHERE id=?", (fila["id"],)).fetchone())

    async def _enviar_qr(self, con: sqlite3.Connection, fila: sqlite3.Row, ctx: dict) -> c.Cobro:
        """INCIERTO con fila en `cobros_qr` si hay imagen; con cualquier fallo, FALLIDO: un código
        que nadie vio no se puede pagar."""
        try:
            qr = await self.pey.crear_qr(
                cobro_id=fila["id"], cobro_clave=fila["clave"], monto_centavos=fila["monto_centavos"],
                concepto=concepto_de_cobro(fila["pedido_id"], fila["clave"]),
                bank_account_id=ctx["cuenta"])
            ahora = self.reloj()
            with transaccion(con):
                n = con.execute("UPDATE cobros SET estado='INCIERTO', vence_en=?, actualizado_en=?"
                                " WHERE id=? AND estado IN ('CREADO','INCIERTO')",
                                (ahora + EXPIRACION_SEGUNDOS, ahora, fila["id"])).rowcount
                if n == 1:
                    con.execute("INSERT INTO cobros_qr (cobro_id, qr_id, imagen) VALUES (?,?,?)",
                                (fila["id"], qr.qr_id, qr.imagen))
        except Exception as e:
            if isinstance(e, PeyError):
                error = e.tipo or e.codigo
                log.warning("cobro %s: no se pudo crear el QR: %s", fila["id"], error)
            else:
                error = "ERROR_INESPERADO"
                log.exception("cobro %s: fallo inesperado al crear el QR", fila["id"])
            with transaccion(con):
                con.execute("UPDATE cobros SET estado='FALLIDO', error_codigo=?, actualizado_en=?"
                            " WHERE id=? AND estado IN ('CREADO','INCIERTO')",
                            (error, self.reloj(), fila["id"]))
        return a_cobro(con.execute("SELECT * FROM cobros WHERE id=?", (fila["id"],)).fetchone())


def _limite(que: str, primero: Optional[int], ahora: int) -> c.LimiteExcedido:
    espera = max(1, (primero or ahora) + VENTANA_SEGUNDOS - ahora)
    return c.LimiteExcedido(f"limite de {que} en 24 h", espera)


def _datos_de_envio(ctx: dict, concepto: str, cobro_id: int) -> None:
    """Rechaza antes de insertar lo que `PeyCliente` rechazaría con ValueError."""
    if not _TELEFONO.fullmatch(ctx["telefono"]):
        raise c.PedidoNoCobrable("el telefono de la tienda no tiene 10 digitos")
    if not _CONCEPTO.fullmatch(concepto):
        raise c.PedidoNoCobrable("el concepto del cobro no es valido para Pey")
    if not 1 <= cobro_id <= _COBRO_ID_MAXIMO:
        raise c.PedidoNoCobrable("el id del cobro no cabe en los 7 digitos de numRef")
