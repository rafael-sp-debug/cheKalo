"""Conciliador: llega al mismo resultado que el webhook aunque este nunca llegue.

Solo consulta a Pey (GET); nunca manda un POST de cobro. Cada hora reconsulta los vencidos de
las últimas 24 h. Un QR se puede pagar más de una vez, así que los ya pagados también se revisan.
Un `FALLIDO` por `RECHAZO_DUDOSO` pudo salir: se busca por clave en los mismos plazos.
Un error de Pey deja el cobro como está:
es preferible hacer esperar que abrir un segundo cobro.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from typing import Awaitable, Callable, Optional

from chekalo import contrato as c
from chekalo import eventos
from chekalo.cobros.pey import EXPIRACION_SEGUNDOS, PeyCliente, PeyError, PeyLimite, Transaccion
from chekalo.cobros.servicio import (GRACIA_VENCIMIENTO_SEGUNDOS, RECHAZO_DUDOSO, monto_pagado,
                                     registrar_pago, registrar_pagos_de_qr)
from chekalo.db import conectar, transaccion

log = logging.getLogger(__name__)

CREADO_SIN_RESULTADO_SEGUNDOS = 120
INTERVALO_SEGUNDOS = 60
ESPERA_MAXIMA_SEGUNDOS = 600
REVISION_VENCIDOS_CADA_SEGUNDOS = 3600
VENTANA_VENCIDOS_SEGUNDOS = 24 * 3600


def _ahora() -> int:
    return int(time.time())


def recuperar_al_arrancar(ruta_bd: str, reloj: Callable[[], int] = _ahora) -> int:
    """Un CREADO al arrancar es de un proceso que murió a medias: pasa a INCIERTO."""
    con = conectar(ruta_bd)
    try:
        with transaccion(con):
            n = con.execute("UPDATE cobros SET estado='INCIERTO', actualizado_en=?"
                            " WHERE estado='CREADO'", (reloj(),)).rowcount
    finally:
        con.close()
    if n:
        log.warning("%s cobros CREADO huerfanos pasaron a INCIERTO", n)
    return n


async def una_pasada(ruta_bd: str, pey: PeyCliente, reloj: Callable[[], int] = _ahora) -> bool:
    """Revisa los cobros vivos, los QR pagados que aún sirven y los rechazos dudosos que aún podrían pagarse.

    Devuelve True si Pey respondió 429 y la pasada se cortó.
    """
    con = conectar(ruta_bd)
    try:
        # Los cerrados al final: un 429 ahí no deja sin revisar a los vivos.
        cobros = con.execute(
            "SELECT * FROM cobros WHERE estado IN ('CREADO','ENVIADO','INCIERTO')"
            " OR (vence_en>=? AND ((estado='PAGADO' AND id IN (SELECT cobro_id FROM cobros_qr))"
            " OR (estado='FALLIDO' AND error_codigo=?)))"
            " ORDER BY estado IN ('PAGADO','FALLIDO'), id",
            (reloj() - GRACIA_VENCIMIENTO_SEGUNDOS, RECHAZO_DUDOSO)).fetchall()
        for f in cobros:
            try:
                await _revisar(con, pey, f, reloj)
            except PeyLimite:
                log.warning("Pey limito las consultas; la pasada termina")
                return True
            except PeyError as e:
                log.warning("cobro %s: Pey no pudo confirmar (%s); sigue como estaba", f["id"], e)
            except Exception:
                log.exception("cobro %s: fallo al conciliar", f["id"])
        return False
    finally:
        con.close()


async def revisar_vencidos(ruta_bd: str, pey: PeyCliente,
                           reloj: Callable[[], int] = _ahora) -> bool:
    """Reconsulta los VENCIDO de las últimas 24 h: un pago tardío cuyo webhook se perdió se registra.
    También los QR PAGADO de ese plazo, por si alguien los pagó dos veces, y los rechazos dudosos.

    Devuelve True si Pey respondió 429 y la revisión se cortó.
    """
    con = conectar(ruta_bd)
    try:
        desde = reloj() - VENTANA_VENCIDOS_SEGUNDOS
        cobros = con.execute(
            "SELECT k.*, q.qr_id FROM cobros k LEFT JOIN cobros_qr q ON q.cobro_id = k.id"
            " WHERE k.actualizado_en>? AND (k.estado='VENCIDO'"
            " OR (k.estado='PAGADO' AND q.qr_id IS NOT NULL)"
            " OR (k.estado='FALLIDO' AND k.error_codigo=?))"
            " ORDER BY k.estado='PAGADO', k.id", (desde, RECHAZO_DUDOSO)).fetchall()
        for f in cobros:
            try:
                if f["qr_id"]:
                    await registrar_pagos_de_qr(con, pey, f, f["qr_id"], reloj)
                    continue
                tx = await _transaccion_de(pey, f)
                if tx is not None and tx.estado == "PAID":
                    with transaccion(con):
                        registrar_pago(con, f["id"], tx.id, monto_pagado(tx),
                                       tx.pagado_en or reloj(), clave_rastreo=tx.clave_rastreo)
            except PeyLimite:
                log.warning("Pey limito las consultas; la revision de vencidos termina")
                return True
            except PeyError as e:
                log.warning("cobro cerrado %s: Pey no pudo confirmar (%s)", f["id"], e)
            except Exception:
                log.exception("cobro cerrado %s: fallo al reconsultar", f["id"])
        return False
    finally:
        con.close()


async def correr(ruta_bd: str, pey: PeyCliente, *, reloj: Callable[[], int] = _ahora,
                 intervalo: int = INTERVALO_SEGUNDOS,
                 dormir: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
    """Bucle infinito; se detiene cancelando la tarea."""
    espera = intervalo
    ultima_revision = None
    while True:
        try:
            limitado = await una_pasada(ruta_bd, pey, reloj)
            ahora = reloj()
            if ultima_revision is None or ahora - ultima_revision >= REVISION_VENCIDOS_CADA_SEGUNDOS:
                ultima_revision = ahora
                limitado = await revisar_vencidos(ruta_bd, pey, reloj) or limitado
        except Exception:
            # Un fallo de la pasada (p. ej. base bloqueada) no debe matar el conciliador.
            log.exception("la pasada del conciliador fallo")
            limitado = False
        espera = min(espera * 2, ESPERA_MAXIMA_SEGUNDOS) if limitado else intervalo
        await dormir(espera)


async def _revisar(con: sqlite3.Connection, pey: PeyCliente, f: sqlite3.Row,
                   reloj: Callable[[], int]) -> None:
    ahora = reloj()
    estado = f["estado"]
    if estado == "CREADO":
        if ahora - f["creado_en"] <= CREADO_SIN_RESULTADO_SEGUNDOS:
            return  # el servicio sigue esperando la respuesta de Pey
        with transaccion(con):
            con.execute("UPDATE cobros SET estado='INCIERTO', actualizado_en=?"
                        " WHERE id=? AND estado='CREADO'", (ahora, f["id"]))
        estado = "INCIERTO"

    # Se lee aquí y no al listar: la fila del QR pudo guardarse mientras se revisaban otros cobros.
    qr = con.execute("SELECT qr_id FROM cobros_qr WHERE cobro_id=?", (f["id"],)).fetchone()
    if qr is not None:
        pagos = await registrar_pagos_de_qr(con, pey, f, qr["qr_id"], reloj)
        if not pagos and ahora > f["vence_en"] + GRACIA_VENCIMIENTO_SEGUNDOS:
            _vencer(con, f, ahora)
        return

    tx = await _transaccion_de(pey, f)
    if tx is not None and tx.estado == "PAID":
        with transaccion(con):
            registrar_pago(con, f["id"], tx.id, monto_pagado(tx), tx.pagado_en or ahora,
                           clave_rastreo=tx.clave_rastreo)
        return
    if tx is not None and estado == "INCIERTO":
        with transaccion(con):  # hallado sin pagar: el cobro sí salió
            con.execute("UPDATE cobros SET estado='ENVIADO', pey_transaction_id=?, vence_en=?,"
                        " actualizado_en=? WHERE id=? AND estado='INCIERTO'",
                        (tx.id, tx.creado_en + EXPIRACION_SEGUNDOS, ahora, f["id"]))
        return  # el vencimiento se evalúa en la pasada siguiente, con el nuevo vence_en
    if ahora > f["vence_en"] + GRACIA_VENCIMIENTO_SEGUNDOS:
        _vencer(con, f, ahora)


async def _transaccion_de(pey: PeyCliente, f: sqlite3.Row) -> Optional[Transaccion]:
    if f["pey_transaction_id"]:
        return await pey.consultar(f["pey_transaction_id"])
    return await pey.buscar_por_clave(f["clave"], f["creado_en"])


def _vencer(con: sqlite3.Connection, f: sqlite3.Row, ahora: int) -> None:
    with transaccion(con):
        # vence_en en la condición: si el servicio lo renovó mientras consultábamos, no vence.
        n = con.execute("UPDATE cobros SET estado='VENCIDO', actualizado_en=? WHERE id=?"
                        " AND estado IN ('ENVIADO','INCIERTO') AND vence_en=?",
                        (ahora, f["id"], f["vence_en"])).rowcount
        if n != 1:
            return
        if f["pedido_id"] is not None:
            pedido = con.execute("SELECT estado FROM pedidos WHERE id=?", (f["pedido_id"],)).fetchone()
            if pedido["estado"] == "PAGADO":
                return  # otro intento ya cerró el pedido; avisar "venció" confundiría
            tipo = c.TipoEvento.COBRO_VENCIDO
        else:
            tipo = c.TipoEvento.VERIFICACION_VENCIDA
        eventos.emitir(con, tipo, pedido_id=f["pedido_id"], tienda_id=f["tienda_id"],
                       cobro_id=f["id"], reloj=lambda: ahora)
