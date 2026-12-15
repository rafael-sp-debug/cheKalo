"""Entrega por Telegram los avisos de `eventos`. Al menos una vez: un mensaje puede repetirse."""
from __future__ import annotations

import asyncio
import logging
import time
from html import escape

from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden

from chekalo import contrato as c
from chekalo import eventos
from chekalo.bot import teclados, textos
from chekalo.bot.manejadores import fotos, leer_pedido
from chekalo.db import conectar
from chekalo.pedidos import accesos, servicio
from chekalo.pedidos.calculo import pesos

log = logging.getLogger(__name__)
CADA_SEGUNDOS = 2
T = c.TipoEvento


async def correr(bot, ruta_bd: str, url_publica: str = "") -> None:
    """Bucle infinito; se detiene cancelando la tarea."""
    while True:
        try:
            await una_pasada(bot, ruta_bd, url_publica)
        except Exception:
            log.exception("la pasada de avisos falló")
        await asyncio.sleep(CADA_SEGUNDOS)


async def una_pasada(bot, ruta_bd: str, url_publica: str = "") -> None:
    con = conectar(ruta_bd)
    try:
        for ev in eventos.pendientes(con):
            try:
                mensajes = _mensajes(con, ev, url_publica)
                if not mensajes:
                    log.info("aviso %s (%s) sin destinatario en el bot", ev.id, ev.tipo.value)
                for chat_id, texto, teclado, archivos in mensajes:
                    await _mandar(bot, chat_id, texto, teclado, archivos)
                eventos.marcar_entregado(con, ev.id)
            except Exception as e:
                log.warning("aviso %s no se entregó (%s); se reintenta", ev.id, type(e).__name__)
                eventos.marcar_fallo(con, ev.id, type(e).__name__)
    finally:
        con.close()


async def _mandar(bot, chat_id: int, texto: str, teclado, archivos: list[str]) -> None:
    try:
        for file_id in archivos:
            await bot.send_photo(chat_id, file_id)
        await bot.send_message(chat_id, texto, parse_mode=ParseMode.HTML, reply_markup=teclado)
    except (Forbidden, BadRequest) as e:
        # Bloqueó el bot o el chat ya no existe: reintentar no lo arregla, y los demás sí reciben.
        log.warning("el chat %s no recibió un aviso (%s)", chat_id, type(e).__name__)


def _mensajes(con, ev: c.Evento, url_publica: str) -> list[tuple]:
    """(chat_id, texto, teclado, fotos) por destinatario. Vacío si el aviso ya no aplica."""
    if ev.tipo is T.REVISION_MANUAL:
        return []  # la atiende una persona desde el panel
    tienda = _chats(con, "SELECT u.chat_id FROM usuarios u JOIN tiendas t ON t.telefono = u.telefono"
                         " WHERE t.id=?", ev.tienda_id)
    if ev.tipo is T.VERIFICACION_PAGADA:
        return [(ch, textos.VERIFICADA, None, []) for ch in tienda]
    if ev.tipo is T.VERIFICACION_VENCIDA:
        return [(ch, "La verificación de $0.01 venció sin pagarse.",
                 teclados.verificar(ev.tienda_id, "Intentar de nuevo"), []) for ch in tienda]

    p = leer_pedido(con, ev.pedido_id)
    folio = escape(p["folio"])
    if ev.tipo is T.PEDIDO_POR_ACEPTAR:
        if p["estado"] != "POR_ACEPTAR" or p["version"] != ev.datos.get("version"):
            return []  # ya cambió; la tienda ve lo vigente en /pedidos
        return [(ch, textos.para_tienda(p), teclados.tienda(p), fotos(con, p["id"])) for ch in tienda]
    if ev.tipo is T.PEDIDO_OBJETADO:
        if "aviso" in ev.datos:
            return _aviso_posterior(con, ev, p, tienda)
        if p["estado"] != "OBJETADO":
            return []
        texto = _rotular(p, "repartidor", f"La tienda objetó la entrega.\n\n{textos.pedido(p, rotular=False)}")
        return [(ch, texto, teclados.reabrir(p), []) for ch in _repartidores(con, p)]
    if ev.tipo is T.COBRO_VENCIDO:
        if p["estado"] != "ACEPTADO":
            return []
        texto = _rotular(p, "tienda", f"El cobro del pedido {folio} venció sin pagarse.")
        return [(ch, texto, teclados.cobrar(p["id"], "Enviar otro cobro"), []) for ch in tienda]
    todos = list(dict.fromkeys(tienda + _chats(
        con, "SELECT u.chat_id FROM miembros m JOIN usuarios u USING (telegram_user_id)"
             " WHERE m.proveedor_id=?", p["proveedor_id"])))
    if ev.tipo is T.COBRO_PAGADO:
        repartidores = _repartidores(con, p)
        texto = f"Listo: el pedido {folio} quedó pagado ({pesos(p['total'])})."
        if ev.datos.get("no_aprobar_otro"):
            texto += "\nSi te llega otro cobro o tienes otro código QR de este pedido, no lo pagues."
        cobro = con.execute("SELECT k.clave, q.cobro_id IS NOT NULL AS por_qr FROM cobros k"
                            " LEFT JOIN cobros_qr q ON q.cobro_id = k.id WHERE k.id=?", (ev.cobro_id,)).fetchone()
        if cobro["por_qr"]:
            texto += "\nNo vuelvas a pagar ese código."
        if url_publica:
            texto += f"\nComprobante: {escape(url_publica.rstrip('/'))}/comprobante/{cobro['clave']}"
        # Los botones salen de datos ya leídos: lo nuevo no puede frenar este aviso.
        con_botones = p["estado"] == "PAGADO"
        mensajes = []
        for ch in todos:
            if ch in tienda:
                teclado = teclados.pagado_tienda(p) if con_botones else None
            elif ch in repartidores and con_botones:
                teclado = teclados.calificar_tienda(p["id"])
            else:
                teclado = None
            mensajes.append((ch, _rotular(p, "tienda", texto), teclado, []))
        return mensajes
    if ev.tipo is T.PAGO_DUPLICADO:
        monto = ev.datos.get("monto_centavos")
        monto = pesos(monto) if isinstance(monto, int) and monto >= 0 else "otro pago"
        texto = f"Llegó un segundo pago de {monto} por el pedido {folio}. El proveedor lo revisará contigo."
        return [(ch, _rotular(p, "tienda", texto), None, []) for ch in todos]
    return []


def _aviso_posterior(con, ev: c.Evento, p: dict, tienda: list[int]) -> list[tuple]:
    """Avisos que viajan como PEDIDO_OBJETADO: FALTANTES, CALIFICACION, COMENTARIO, RECORDATORIO y OTRO_PEDIDO."""
    aviso, lado = ev.datos["aviso"], ev.datos.get("lado")
    if aviso == "RECORDATORIO":
        r = servicio.leer_recordatorio(con, ev.datos.get("recordatorio"))
        if r is None or r["respuesta"] is not None or time.time() - r["creado_en"] > servicio.ESPERA_S:
            return []  # ya contestó o venció; el botón no serviría
        if r["es_demo"] and not accesos.es_tienda(con, r["tienda_id"], r["enviado_por"]):
            return []  # el teléfono pasó a otra cuenta
        return [(ch, textos.pregunta_para_tienda(r), teclados.recordatorio(r["id"]), []) for ch in tienda]
    if aviso == "OTRO_PEDIDO":
        if p["estado"] != "PENDIENTE":
            return []  # ya se abrió o se canceló
        texto = _rotular(p, "repartidor", textos.otro_pedido_para_proveedor(p))
        return [(ch, texto, teclados.abrir(p), []) for ch in _repartidores(con, p)]
    if aviso == "FALTANTES":
        if p["estado"] != "PENDIENTE":
            return []  # ya se abrió o se canceló
        original = con.execute("SELECT o.folio FROM pedidos_faltantes f JOIN pedidos o ON o.id = f.pedido_id"
                               " WHERE f.pedido_nuevo_id=?", (p["id"],)).fetchone()
        if original is None:
            return []
        texto = _rotular(p, "repartidor", textos.faltantes_para_proveedor(p, original[0]))
        return [(ch, texto, teclados.abrir(p), []) for ch in _repartidores(con, p)]
    if aviso not in ("CALIFICACION", "COMENTARIO") or lado not in ("TIENDA", "PROVEEDOR"):
        return []
    fila = con.execute("SELECT estrellas, comentario FROM calificaciones WHERE pedido_id=? AND lado=?",
                       (p["id"], lado)).fetchone()
    if fila is None or (aviso == "COMENTARIO" and fila["comentario"] is None):
        return []
    # Lo califica la tienda: avisa al proveedor; lo califica el proveedor: avisa a la tienda.
    destino, rol = (_repartidores(con, p), "repartidor") if lado == "TIENDA" else (tienda, "tienda")
    teclado = None
    if aviso == "COMENTARIO":
        texto = textos.aviso_comentario(lado, p["tienda"], p["folio"], fila["comentario"])
    else:
        texto = textos.aviso_calificacion(lado, p["tienda"], p["folio"], fila["estrellas"])
        otro = "PROVEEDOR" if lado == "TIENDA" else "TIENDA"
        if con.execute("SELECT 1 FROM calificaciones WHERE pedido_id=? AND lado=?", (p["id"], otro)).fetchone() is None:
            teclado = teclados.calificar_tienda(p["id"]) if lado == "TIENDA" else teclados.calificar_entrega(p["id"])
    return [(ch, _rotular(p, rol, texto), teclado, []) for ch in destino]


def _rotular(p: dict, rol: str, texto: str) -> str:
    """En un pedido demo la misma persona es repartidor y tienda; el aviso dice en cuál papel le llega."""
    return textos.rotulo(rol, texto) if p["es_demo"] else texto


def _chats(con, sql: str, valor) -> list[int]:
    return [ch for (ch,) in con.execute(sql, (valor,))]


def _repartidores(con, p: dict) -> list[int]:
    if p["repartidor_id"] is not None:
        return _chats(con, "SELECT chat_id FROM usuarios WHERE telegram_user_id=?", p["repartidor_id"])
    return _chats(con, "SELECT DISTINCT u.chat_id FROM miembros m JOIN usuarios u USING (telegram_user_id)"
                       " WHERE m.proveedor_id=?", p["proveedor_id"])
