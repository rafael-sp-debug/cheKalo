"""Webhook de pagos de Pey: firma, idempotencia por `webhook-id` y registro del pago.

La firma se verifica sobre el cuerpo crudo antes de leer nada; una firma mala no toca la base.
El webhook solo avisa: el monto y el estado salen de `GET /transaction/{id}`, consultado fuera de
toda transacción de base. El `webhook_id` y los efectos del pago se guardan en la misma
transacción. Nunca se guarda ni se registra el cuerpo: trae la CLABE de quien pagó.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from standardwebhooks import Webhook, WebhookVerificationError
from standardwebhooks.webhooks import EmptyWebhookSecretError
from starlette.concurrency import run_in_threadpool

from chekalo import contrato as c
from chekalo import eventos
from chekalo.cobros.pey import PeyCliente, PeyError, Transaccion, _json
from chekalo.cobros.servicio import monto_pagado, registrar_pago
from chekalo.config import Config
from chekalo.db import conectar, transaccion

log = logging.getLogger(__name__)

TIPOS_PAGO = ("codi.pn.payment_received", "codi.qr.payment_received")
MAX_CUERPO_BYTES = 64 * 1024
_CABECERAS = ("webhook-id", "webhook-timestamp", "webhook-signature")


@dataclass(frozen=True)
class _Plan:
    """Lo decidido antes de consultar a Pey; `resultado` no nulo = no hay nada que consultar."""
    tipo: str
    tx_id: Optional[str]
    resultado: Optional[str] = None
    cobro_id: Optional[int] = None


def crear_router(config: Config, ruta_bd: str, pey: PeyCliente,
                 reloj: Callable[[], int] = lambda: int(time.time())) -> APIRouter:
    router = APIRouter()

    @router.post("/webhooks/pey")
    async def recibir(request: Request) -> Response:
        try:
            verificador = Webhook(config.pey_webhook_secret)
        except (ValueError, EmptyWebhookSecretError) as e:
            log.error("webhook de Pey sin PEY_WEBHOOK_SECRET valido (%s)", type(e).__name__)
            return JSONResponse({"error": "webhook no configurado"}, status_code=503)
        cuerpo = await _leer_cuerpo(request)
        if cuerpo is None:
            return JSONResponse({"error": "cuerpo demasiado grande"}, status_code=413)
        cabeceras = {n: request.headers[n] for n in _CABECERAS if n in request.headers}
        try:
            verificador.verify(cuerpo, cabeceras, json_parse=False)
        except WebhookVerificationError as e:
            log.warning("webhook de Pey rechazado: %s", e)
            return JSONResponse({"error": "firma invalida"}, status_code=400)
        webhook_id = cabeceras["webhook-id"]
        try:
            plan = await run_in_threadpool(_clasificar, ruta_bd, webhook_id, cuerpo)
            if plan is None:
                return JSONResponse({"resultado": "DUPLICADO"})
            tx = None
            if plan.resultado is None:
                # Fuera de toda transacción: la base no espera a Pey.
                tx = await pey.consultar(plan.tx_id)
            resultado = await run_in_threadpool(procesar, ruta_bd, webhook_id, plan, tx, reloj())
        except PeyError as e:
            # Sin guardar nada: Pey reintenta el webhook y el conciliador también lo resolverá.
            log.error("webhook %s: no se pudo consultar la transaccion (%s)", webhook_id, e)
            return JSONResponse({"error": "no se pudo confirmar el pago"}, status_code=500)
        except Exception:
            log.exception("webhook %s: fallo interno al procesar", webhook_id)
            return JSONResponse({"error": "fallo interno"}, status_code=500)
        return JSONResponse({"resultado": resultado})

    return router


async def _leer_cuerpo(request: Request) -> Optional[bytes]:
    """None si pasa del tope; se corta la lectura sin esperar el resto."""
    declarado = request.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > MAX_CUERPO_BYTES:
        return None
    partes, total = [], 0
    async for trozo in request.stream():
        total += len(trozo)
        if total > MAX_CUERPO_BYTES:
            return None
        partes.append(trozo)
    return b"".join(partes)


def _clasificar(ruta_bd: str, webhook_id: str, cuerpo: bytes) -> Optional[_Plan]:
    """Solo lee. None si el webhook-id ya se procesó; si no, lo que hay que hacer con él."""
    con = conectar(ruta_bd)
    try:
        if con.execute("SELECT 1 FROM webhooks_recibidos WHERE webhook_id=?",
                       (webhook_id,)).fetchone():
            return None
        try:
            evento = _json(cuerpo)
        except (ValueError, RecursionError):
            evento = None
        if not isinstance(evento, dict):
            log.warning("webhook %s: cuerpo firmado pero ilegible", webhook_id)
            return _Plan("ILEGIBLE", None, "IGNORADO")
        tipo = evento.get("type")
        if not isinstance(tipo, str) or not tipo:
            log.warning("webhook %s: sin tipo", webhook_id)
            return _Plan("SIN_TIPO", None, "IGNORADO")
        if tipo not in TIPOS_PAGO:
            log.info("webhook %s: tipo %s ignorado", webhook_id, tipo[:60])
            return _Plan(tipo[:60], None, "IGNORADO")
        # Los campos van en la raíz (docs.pey.mx); no hay sobre `data`.
        tx_id = _texto(evento.get("transactionId"))
        if tx_id is None or "/" in tx_id:
            log.warning("webhook %s: transactionId ausente o invalido", webhook_id)
            return _Plan(tipo, None, "REVISION")
        cobro = _buscar_cobro(con, tx_id, _clave(evento), _texto(evento.get("codiQrId")))
        if cobro is None:
            log.warning("webhook %s: cobro desconocido (transaccion %s)", webhook_id, tx_id)
            return _Plan(tipo, tx_id, "DESCONOCIDO")
        return _Plan(tipo, tx_id, None, cobro["id"])
    finally:
        con.close()


def procesar(ruta_bd: str, webhook_id: str, plan: _Plan, tx: Optional[Transaccion],
             ahora: int) -> str:
    """Aplica un webhook ya firmado. Devuelve el resultado guardado o "DUPLICADO"."""
    con = conectar(ruta_bd)
    try:
        with transaccion(con):  # BEGIN IMMEDIATE: dos copias del mismo id no se cruzan
            if con.execute("SELECT 1 FROM webhooks_recibidos WHERE webhook_id=?",
                           (webhook_id,)).fetchone():
                return "DUPLICADO"
            resultado = plan.resultado or _aplicar(con, webhook_id, plan, tx, ahora)
            con.execute("INSERT INTO webhooks_recibidos (webhook_id, tipo, pey_transaction_id,"
                        " resultado, recibido_en) VALUES (?,?,?,?,?)",
                        (webhook_id, plan.tipo, plan.tx_id, resultado, ahora))
            return resultado
    finally:
        con.close()


def _aplicar(con: sqlite3.Connection, webhook_id: str, plan: _Plan, tx: Optional[Transaccion],
             ahora: int) -> str:
    cobro = con.execute("SELECT * FROM cobros WHERE id=?", (plan.cobro_id,)).fetchone()
    if tx is None or cobro is None:
        raise RuntimeError("falta la transaccion consultada o el cobro")
    if tx.estado != "PAID":
        # El conciliador lo pagará cuando Pey lo confirme.
        _revision_manual(con, cobro, f"el webhook dice pagado pero Pey reporta {tx.estado}")
        return "REVISION"
    if tx.id != plan.tx_id or tx.cobro_clave not in (None, cobro["clave"]):
        _revision_manual(con, cobro, "la transaccion consultada no corresponde al cobro")
        return "REVISION"
    # shortcut: el formato del cuerpo ya está confirmado; la comisión no (si `amount` la incluye,
    # monto_pagado usa `amountBreakdown.base` de la consulta). Verificar con el primer cobro real.
    # SAVEPOINT: registrar_pago lanza tras haber escrito si el pedido ya no está ACEPTADO.
    con.execute("SAVEPOINT pago")
    try:
        resultado = registrar_pago(con, cobro["id"], tx.id, monto_pagado(tx), tx.pagado_en or ahora,
                                   clave_rastreo=tx.clave_rastreo)
    except (RuntimeError, LookupError) as e:
        con.execute("ROLLBACK TO pago")
        con.execute("RELEASE pago")
        _revision_manual(con, cobro, f"no se pudo registrar el pago: {e}")
        return "REVISION"
    con.execute("RELEASE pago")
    return resultado


def _buscar_cobro(con: sqlite3.Connection, tx_id: Optional[str],
                  clave: Optional[str], qr_id: Optional[str]) -> Optional[sqlite3.Row]:
    if tx_id:
        f = con.execute("SELECT * FROM cobros WHERE pey_transaction_id=?", (tx_id,)).fetchone()
        if f is not None:
            return f
    if clave:  # el pago pudo llegar antes que el 200 del POST; registrar_pago revisa el id
        f = con.execute("SELECT * FROM cobros WHERE clave=?", (clave,)).fetchone()
        if f is not None:
            return f
    if qr_id:
        return con.execute("SELECT k.* FROM cobros k JOIN cobros_qr q ON q.cobro_id = k.id"
                           " WHERE q.qr_id=?", (qr_id,)).fetchone()
    return None


def _clave(datos: dict) -> Optional[str]:
    metadata = datos.get("metadata")
    externa = metadata.get("externalMetadata") if isinstance(metadata, dict) else None
    return _texto(externa.get("cobroClave")) if isinstance(externa, dict) else None


def _texto(valor: Any) -> Optional[str]:
    return valor if isinstance(valor, str) and valor else None


def _revision_manual(con: sqlite3.Connection, cobro: sqlite3.Row, motivo: str) -> None:
    eventos.emitir(con, c.TipoEvento.REVISION_MANUAL, pedido_id=cobro["pedido_id"],
                   tienda_id=cobro["tienda_id"], cobro_id=cobro["id"], datos={"motivo": motivo})
    log.warning("cobro %s requiere revision manual: %s", cobro["id"], motivo)
