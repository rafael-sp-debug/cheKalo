"""Manejadores delgados: leen, llaman a pedidos/ o a ServicioCobros y responden.

Permisos y reglas viven en pedidos/. El paso de la conversación vive en `usuarios`, no en memoria.
"""
from __future__ import annotations

import functools
import logging
import time
from html import escape

from telegram import ReplyKeyboardRemove, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters

from chekalo import contrato as c
from chekalo.bot import teclados, textos
from chekalo.codigo import codigo_de_cobro
from chekalo.pedidos import accesos, demo as pedido_demo, historial, servicio
from chekalo.db import conectar
from chekalo.interprete.reglas import interpretar
from chekalo.pedidos.calculo import pesos, total_centavos
from chekalo.pedidos.excel import ExcelInvalido, leer_pedidos
from chekalo.pedidos.resumen import resumen_del_dia

log = logging.getLogger(__name__)
VIVOS = ("CREADO", "ENVIADO", "INCIERTO")
ACCIONES_DE_PEDIDO = ("abrir", "completa", "problema", "falta", "dano", "reiniciar", "listo", "sinfoto",
                      "confirmar", "aceptar", "aceptarqr", "cobrar", "qr", "objetar", "reabrir", "cancelar",
                      "pedirfalta", "calentrega", "caltienda", "estentrega", "esttienda", "comentrega", "comtienda")
ACCIONES_DE_TIENDA = ("aceptar", "aceptarqr", "cobrar", "qr", "objetar", "pedirfalta", "calentrega",
                      "estentrega", "comentrega")
# Cuántos números lleva cada botón que no es de un pedido: con otra cantidad no hace nada.
NUMEROS_DE_HISTORIAL = {"recibido": 0, "tiendas": 0, "pide": 1, "preguntar": 1, "otrosi": 1, "otrono": 1}
VIGENCIA_COMENTARIO_S = 900
MAX_ERRORES_EXCEL = 30  # un mensaje de Telegram no pasa de 4096 caracteres


# --- Lectura -----------------------------------------------------------------------------

def leer_pedido(con, pedido_id: int) -> dict:
    """El pedido con sus líneas y su total, listo para textos y teclados. No revisa permisos."""
    p = con.execute("SELECT p.*, t.nombre AS tienda, pr.es_demo, (SELECT COUNT(*) FROM evidencias e"
                    " WHERE e.pedido_id = p.id) AS fotos FROM pedidos p JOIN tiendas t"
                    " ON t.id = p.tienda_id JOIN proveedores pr ON pr.id = p.proveedor_id"
                    " WHERE p.id=?", (pedido_id,)).fetchone()
    if p is None:
        raise c.SinPermiso(f"pedido {pedido_id}")
    lineas = [dict(l) for l in con.execute(
        "SELECT id, articulo, cantidad, precio_centavos, faltante, danada FROM pedido_lineas"
        " WHERE pedido_id=? ORDER BY id", (pedido_id,))]
    total = total_centavos((l["cantidad"], l["precio_centavos"], l["faltante"], l["danada"]) for l in lineas)
    return {**dict(p), "lineas": lineas, "total": total}


def fotos(con, pedido_id: int) -> list[str]:
    return [f for (f,) in con.execute("SELECT telegram_file_id FROM evidencias WHERE pedido_id=?"
                                      " ORDER BY id LIMIT 5", (pedido_id,))]


def vista(p: dict, como_tienda: bool = False):
    """Texto y botones del estado actual, para quien reparte o para la tienda."""
    if como_tienda and p["estado"] == "POR_ACEPTAR":
        return textos.para_tienda(p), teclados.tienda(p)
    if not como_tienda and p["estado"] == "EN_AJUSTE":
        ajustado = p["objecion"] or any(l["faltante"] or l["danada"] for l in p["lineas"])
        return textos.pedido(p), teclados.ajuste(p) if ajustado else teclados.inicio_entrega(p)
    if not como_tienda and p["estado"] == "OBJETADO":
        return textos.pedido(p), teclados.reabrir(p)
    return f"{textos.pedido(p)}\nEstado: {textos.ESTADOS[p['estado']]}.", None


def _contexto(con, uid: int, pedido_id: int | None, paso: str | None) -> None:
    con.execute("UPDATE usuarios SET contexto_pedido_id=?, contexto_paso=? WHERE telegram_user_id=?",
                (pedido_id, paso, uid))


def _contexto_actual(con, uid: int) -> tuple[int | None, str | None]:
    f = con.execute("SELECT contexto_pedido_id, contexto_paso FROM usuarios WHERE telegram_user_id=?",
                    (uid,)).fetchone()
    return f[0], f[1]


def _rotular(con, pedido_id: int, rol: str, texto: str) -> str:
    """En un pedido demo, dice si el mensaje es del repartidor o de la tienda. Quien llama ya validó el acceso."""
    f = con.execute("SELECT pr.es_demo FROM pedidos p JOIN proveedores pr ON pr.id = p.proveedor_id"
                    " WHERE p.id=?", (pedido_id,)).fetchone()
    return textos.rotulo(rol, texto) if f and f[0] else texto


def _proveedor(con, uid: int) -> int | None:
    # shortcut: quien es proveedor de dos empresas usa la primera; pedir cuál si llega a pasar.
    f = con.execute("SELECT proveedor_id FROM miembros WHERE telegram_user_id=? AND rol='PROVEEDOR'"
                    " ORDER BY proveedor_id LIMIT 1", (uid,)).fetchone()
    return f[0] if f else None


# --- Respuestas ----------------------------------------------------------------------------

async def enviar(update: Update, texto: str, teclado=None) -> None:
    await update.effective_chat.send_message(texto, parse_mode=ParseMode.HTML, reply_markup=teclado)


async def _editar(update: Update, texto: str, teclado=None) -> None:
    """Cambia el mensaje del botón: los botones viejos desaparecen."""
    try:
        await update.callback_query.edit_message_text(texto, parse_mode=ParseMode.HTML,
                                                      reply_markup=teclado)
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise


async def _vista(update: Update, con, pedido_id: int, como_tienda: bool = False) -> None:
    await enviar(update, *vista(leer_pedido(con, pedido_id), como_tienda))


async def _mostrar_cobro(update: Update, con, cobro: c.Cobro, pidio_qr: bool = False,
                         pidio_push: bool = False) -> None:
    """Único lugar que decide qué ve la tienda de un cobro: la foto del QR o un texto."""
    verificacion, estado = cobro.tipo is c.TipoCobro.VERIFICACION, cobro.estado.value
    f = con.execute("SELECT k.clave, q.imagen FROM cobros k LEFT JOIN cobros_qr q ON q.cobro_id = k.id"
                    " WHERE k.id=?", (cobro.id,)).fetchone()
    codigo = codigo_de_cobro(f["clave"])
    if estado in VIVOS and f["imagen"] is not None:
        quedan = cobro.vence_en - int(time.time())
        if quedan <= 0:
            return await enviar(update, _rotular(con, cobro.pedido_id, "tienda", textos.QR_VENCIDO))
        folio = con.execute("SELECT folio FROM pedidos WHERE id=?", (cobro.pedido_id,)).fetchone()[0]
        texto = textos.foto_qr(folio, cobro.monto_centavos, quedan, codigo)
        if pidio_push:
            texto = f"{textos.QR_VIGENTE}\n\n{texto}"
        await update.effective_chat.send_photo(
            f["imagen"], caption=_rotular(con, cobro.pedido_id, "tienda", texto), parse_mode=ParseMode.HTML)
        return
    teclado = None
    if estado in ("FALLIDO", "VENCIDO"):
        teclado = (teclados.verificar(cobro.tienda_id, "Intentar de nuevo") if verificacion
                   else teclados.cobrar(cobro.pedido_id, "Enviar cobro a mi banco" if pidio_qr else "Intentar de nuevo"))
    texto = textos.cobro(estado, cobro.monto_centavos, codigo, verificacion, cobro.error_codigo)
    if pidio_qr and estado == "FALLIDO":
        texto = textos.QR_FALLIDO
    elif pidio_qr and estado == "CREADO":  # otro toque lo está creando en este momento
        texto = textos.QR_PREPARANDO
    elif pidio_qr and estado in VIVOS:
        texto += f"\n{textos.QR_ESPERA}"
    if not verificacion:
        texto = _rotular(con, cobro.pedido_id, "tienda", texto)
    await enviar(update, texto, teclado)


async def _error(update: Update, con, uid: int, e: c.ErrorCheKalo) -> None:
    datos = update.callback_query.data.split(":") if update.callback_query else []
    pedido_id = int(datos[1]) if len(datos) > 1 and datos[1].isdigit() and datos[0] in ACCIONES_DE_PEDIDO else None
    acceso = False
    if pedido_id is not None:
        try:
            servicio.exigir_acceso(con, pedido_id, uid)
            acceso = True
        except c.ErrorCheKalo:
            pass
    texto = textos.error(e)
    if acceso and not isinstance(e, pedido_demo.LimiteDemo):  # ese texto ya trae su rótulo
        texto = _rotular(con, pedido_id, "tienda" if datos[0] in ACCIONES_DE_TIENDA else "repartidor", texto)
    await enviar(update, texto)
    if acceso and isinstance(e, (servicio.VersionObsoleta, servicio.TransicionInvalida)):
        await _vista(update, con, pedido_id, datos[0] in ACCIONES_DE_TIENDA)


def manejador(fn):
    """Registra a quien escribe, abre la base y convierte los errores en texto."""
    @functools.wraps(fn)
    async def envoltura(update: Update, context) -> None:
        u, chat = update.effective_user, update.effective_chat
        if u is None or chat is None or chat.type != "private":
            return
        con = conectar(context.bot_data["cfg"].ruta_bd)
        try:
            accesos.registrar_usuario(con, u.id, chat.id, u.full_name)
            if update.callback_query:
                await update.callback_query.answer()
            await fn(update, context, con, u.id)
        except c.ErrorCheKalo as e:
            await _error(update, con, u.id, e)
        except Exception:
            log.exception("fallo en %s", fn.__name__)
            await enviar(update, textos.ALGO_FALLO)
        finally:
            con.close()
    return envoltura


# --- Comandos y mensajes ---------------------------------------------------------------------

@manejador
async def inicio(update, context, con, uid):
    arg = context.args[0] if context.args else ""
    if arg == "demo":
        return await _iniciar_demo(update, con, uid)
    _limpiar_paso(con, uid)
    if arg[:2] in ("p_", "r_"):
        try:
            proveedor_id, rol = accesos.usar_invitacion(con, arg[2:], uid)
        except c.SinPermiso:
            return await enviar(update, textos.INVITACION_INVALIDA)
        nombre = con.execute("SELECT nombre FROM proveedores WHERE id=?", (proveedor_id,)).fetchone()[0]
        papel = "proveedor" if rol == "PROVEEDOR" else "repartidor"
        return await enviar(update, f"Listo. Ya eres {papel} de {escape(nombre)}.\n\n{textos.AYUDA}")
    if arg == "tienda":
        return await enviar(update, textos.PEDIR_CONTACTO, teclados.contacto())
    await enviar(update, textos.AYUDA)


@manejador
async def demo(update, context, con, uid):
    await _iniciar_demo(update, con, uid)


def _limpiar_paso(con, uid: int) -> None:
    """Un contacto compartido después de otra acción no debe crear un pedido demo, ni un texto cualquiera
    guardarse como comentario."""
    paso = _contexto_actual(con, uid)[1] or ""
    if paso == "DEMO" or paso.startswith("COMENTARIO:"):
        _contexto(con, uid, None, None)


def _en_demo(con, uid: int) -> bool:
    return con.execute("SELECT 1 FROM pedidos p JOIN proveedores pr ON pr.id = p.proveedor_id"
                       " WHERE pr.es_demo=1 AND p.repartidor_id=? LIMIT 1", (uid,)).fetchone() is not None


async def _iniciar_demo(update, con, uid) -> None:
    """Sin contacto propio no hay pedido: se pide el botón de Telegram y, al llegar, sigue la demo."""
    if con.execute("SELECT telefono FROM usuarios WHERE telegram_user_id=?", (uid,)).fetchone()[0] is None:
        _contexto(con, uid, None, "DEMO")
        return await enviar(update, textos.rotulo("repartidor", textos.DEMO_PEDIR_CONTACTO), teclados.contacto())
    _contexto(con, uid, None, None)  # si algo falla abajo, el paso DEMO no queda colgado
    # Un PENDIENTE de un intento que falló al abrirse se reutiliza: no gasta otro cupo de los 10.
    huerfano = con.execute(
        "SELECT p.id FROM pedidos p JOIN proveedores pr ON pr.id = p.proveedor_id WHERE pr.es_demo=1"
        " AND p.repartidor_id=? AND p.estado='PENDIENTE' AND p.id NOT IN"
        " (SELECT pedido_nuevo_id FROM pedidos_faltantes) AND p.id NOT IN"
        " (SELECT pedido_nuevo_id FROM recordatorios WHERE pedido_nuevo_id IS NOT NULL)"
        " ORDER BY p.id LIMIT 1", (uid,)).fetchone()
    pedido_id = huerfano[0] if huerfano else pedido_demo.crear_pedido_demo(con, uid)
    servicio.abrir_entrega(con, pedido_id, uid)
    _contexto(con, uid, pedido_id, "AJUSTE")
    await enviar(update, textos.rotulo("repartidor", textos.DEMO_INTRO))
    await _vista(update, con, pedido_id)


@manejador
async def ayuda(update, context, con, uid):
    _limpiar_paso(con, uid)
    await enviar(update, textos.AYUDA)


@manejador
async def contacto(update, context, con, uid):
    ct = update.message.contact
    en_demo = _contexto_actual(con, uid)[1] == "DEMO"
    try:
        accesos.vincular_telefono(con, uid, ct.user_id, ct.phone_number)
    except c.SinPermiso:
        ajeno = textos.CONTACTO_AJENO
        return await enviar(update, textos.rotulo("repartidor", ajeno) if en_demo else ajeno, teclados.contacto())
    except ValueError:
        if en_demo:
            _contexto(con, uid, None, None)
            return await enviar(update, textos.rotulo(
                "repartidor", textos.demo_no_mexicano(context.bot_data["cfg"].url_publica)), ReplyKeyboardRemove())
        return await enviar(update, textos.NUMERO_NO_MEXICANO)
    guardado = textos.NUMERO_GUARDADO
    await enviar(update, textos.rotulo("repartidor", guardado) if en_demo else guardado, ReplyKeyboardRemove())
    if en_demo:
        return await _iniciar_demo(update, con, uid)
    await _mostrar_pedidos(update, context, con, uid)


@manejador
async def pedidos(update, context, con, uid):
    _limpiar_paso(con, uid)
    await _mostrar_pedidos(update, context, con, uid)


async def _mostrar_pedidos(update, context, con, uid) -> None:
    tiendas = con.execute(
        "SELECT t.*, p.nombre AS proveedor, p.es_demo FROM tiendas t JOIN proveedores p"
        " ON p.id = t.proveedor_id JOIN usuarios u ON u.telefono = t.telefono"
        " WHERE u.telegram_user_id=? ORDER BY t.id", (uid,)).fetchall()
    if not tiendas:
        telefono = con.execute("SELECT telefono FROM usuarios WHERE telegram_user_id=?", (uid,)).fetchone()[0]
        if telefono is None:
            return await enviar(update, textos.PEDIR_CONTACTO, teclados.contacto())
        return await enviar(update, textos.SIN_PEDIDOS_TIENDA)
    cobros, mostrados = context.bot_data["cobros"], 0
    recibidos = historial.recibido(con, uid, int(time.time()))
    if recibidos:
        entrada = textos.RECIBIDO_ENTRADA
        await enviar(update, textos.rotulo("tienda", entrada) if any(r["es_demo"] for r in recibidos) else entrada,
                     teclados.recibido())
    for t in tiendas:
        if t["es_demo"]:
            pass  # aceptar el pedido ya guarda el consentimiento; no hace falta otro paso
        elif t["acepto_cobros_en"] is None:
            mostrados += 1
            await enviar(update, f"{escape(t['proveedor'])} quiere cobrarte por aquí lo que te entregue.",
                         teclados.consentir(t["id"], t["proveedor"]))
        elif t["verificada_en"] is None and not t["es_demo"]:
            mostrados += 1
            await enviar(update, textos.VERIFICAR, teclados.verificar(t["id"]))
        # shortcut: muestra hasta 20 pedidos por tienda; paginar si una tienda junta más.
        for (pid,) in con.execute("SELECT id FROM pedidos WHERE tienda_id=? AND estado IN"
                                  " ('POR_ACEPTAR', 'ACEPTADO') ORDER BY id LIMIT 20", (t["id"],)).fetchall():
            mostrados += 1
            p = leer_pedido(con, pid)
            if p["estado"] == "POR_ACEPTAR":
                for file_id in fotos(con, pid):
                    await update.effective_chat.send_photo(file_id)
                await enviar(update, textos.para_tienda(p), teclados.tienda(p))
                continue
            ultimo = cobros.ultimo_cobro(pid)
            if ultimo is not None and ultimo.estado.value in VIVOS:
                await enviar(update, textos.pedido(p))
                await _mostrar_cobro(update, con, ultimo)
            else:
                await enviar(update, textos.pedido(p), teclados.cobrar(pid))
    if not mostrados:
        sin = textos.SIN_PEDIDOS_TIENDA
        await enviar(update, textos.rotulo("tienda", sin) if any(t["es_demo"] for t in tiendas) else sin)


@manejador
async def entregas(update, context, con, uid):
    _limpiar_paso(con, uid)
    # Misma regla que servicio._exigir_repartidor, para listar solo lo que esta persona puede abrir.
    filas = con.execute(
        "SELECT p.id, p.folio, p.estado, t.nombre AS tienda FROM pedidos p JOIN tiendas t"
        " ON t.id = p.tienda_id WHERE p.estado IN ('PENDIENTE', 'EN_AJUSTE', 'OBJETADO')"
        " AND (p.repartidor_id=? OR (p.repartidor_id IS NULL AND EXISTS (SELECT 1 FROM miembros m"
        " WHERE m.proveedor_id = p.proveedor_id AND m.telegram_user_id=?))) ORDER BY p.id LIMIT 30",
        (uid, uid)).fetchall()
    demo_activa = _en_demo(con, uid)
    if not filas:
        return await enviar(update, textos.rotulo("repartidor", textos.SIN_ENTREGAS) if demo_activa
                            else textos.SIN_ENTREGAS)
    await enviar(update, textos.rotulo("repartidor", "Tus entregas:") if demo_activa else "Tus entregas:",
                 teclados.entregas([dict(f) for f in filas]))


@manejador
async def invitar(update, context, con, uid):
    _limpiar_paso(con, uid)
    proveedor_id = _proveedor(con, uid)
    if proveedor_id is None:
        return await enviar(update, textos.SOLO_PROVEEDORES)
    token = accesos.crear_invitacion(con, proveedor_id, "REPARTIDOR")
    await enviar(update, "Manda este enlace a tu repartidor. Sirve una vez y dura 48 horas:\n"
                         f"{_enlace(context, 'r_' + token)}")


@manejador
async def cancelar(update, context, con, uid):
    _limpiar_paso(con, uid)
    proveedor_id = _proveedor(con, uid)
    if proveedor_id is None:
        return await enviar(update, textos.SOLO_PROVEEDORES)
    filas = [dict(f) for f in con.execute(
        "SELECT id, folio FROM pedidos WHERE proveedor_id=? AND estado IN"
        " ('PENDIENTE', 'EN_AJUSTE', 'POR_ACEPTAR', 'OBJETADO') ORDER BY id LIMIT 30", (proveedor_id,))]
    if not filas:
        return await enviar(update, "No tienes pedidos que se puedan cancelar.")
    await enviar(update, "¿Cuál pedido cancelo?", teclados.cancelar(filas))


@manejador
async def resumen(update, context, con, uid):
    _limpiar_paso(con, uid)
    ahora = int(time.time())
    datos = resumen_del_dia(con, uid, ahora)
    if datos is None:
        return await enviar(update, textos.SIN_RESUMEN)
    mias = historial.tiendas(con, uid, ahora)
    await enviar(update, textos.resumen(datos), teclados.piden_tiendas() if mias["tiendas"] else None)


@manejador
async def documento(update, context, con, uid):
    if _proveedor(con, uid) is None:
        return await enviar(update, textos.SOLO_PROVEEDORES)
    doc = update.message.document
    if not (doc.file_name or "").lower().endswith(".xlsx"):
        return await enviar(update, textos.SOLO_XLSX)
    try:
        leidos = leer_pedidos(await _descargar(context, doc.file_id))
    except ExcelInvalido as e:
        errores = [escape(x) for x in e.errores[:MAX_ERRORES_EXCEL]]
        if len(e.errores) > MAX_ERRORES_EXCEL:
            errores.append(f"…y {len(e.errores) - MAX_ERRORES_EXCEL} más.")
        return await enviar(update, "No guardé nada. Corrige esto y vuelve a mandarlo:\n" + "\n".join(errores))
    _contexto(con, uid, None, f"EXCEL:{doc.file_id}")
    total = sum(total_centavos((l.cantidad, l.precio_centavos) for l in p.lineas) for p in leidos)
    await enviar(update, f"Leí {len(leidos)} pedidos por {pesos(total)} en total. ¿Los guardo?",
                 teclados.excel())


@manejador
async def boton_excel(update, context, con, uid):
    _limpiar_paso(con, uid)
    _, paso = _contexto_actual(con, uid)
    if update.callback_query.data == "excel:no":
        _contexto(con, uid, None, None)
        return await _editar(update, textos.EXCEL_DESCARTADO)
    proveedor_id = _proveedor(con, uid)
    if proveedor_id is None or not (paso or "").startswith("EXCEL:"):
        raise servicio.TransicionInvalida("no hay un Excel pendiente")
    # El paso guarda el file_id y no el archivo: sobrevive a un reinicio sin guardar bytes en la base.
    ids = servicio.importar(con, proveedor_id, leer_pedidos(await _descargar(context, paso[6:])))
    _contexto(con, uid, None, None)
    sin_bot = [escape(n) for (n,) in con.execute(
        f"SELECT DISTINCT t.nombre FROM pedidos p JOIN tiendas t ON t.id = p.tienda_id"
        f" WHERE p.id IN ({','.join('?' * len(ids))}) AND NOT EXISTS (SELECT 1 FROM usuarios u"
        f" WHERE u.telefono = t.telefono) ORDER BY t.nombre", ids)]
    texto = (f"Guardé {len(ids)} pedidos.\n\nManda este enlace a tus tiendas para que vean y paguen"
             f" sus pedidos:\n{_enlace(context, 'tienda')}")
    if sin_bot:
        texto += "\n\nTodavía no entran: " + ", ".join(sin_bot)
    await _editar(update, texto)


@manejador
async def foto(update, context, con, uid):
    pedido_id, paso = _contexto_actual(con, uid)
    if pedido_id is None or paso not in ("AJUSTE", "FOTO"):
        return await enviar(update, textos.FOTO_SIN_PEDIDO)
    servicio.agregar_evidencia(con, pedido_id, uid, update.message.photo[-1].file_id)
    p = leer_pedido(con, pedido_id)
    await enviar(update, textos.pedido(p), teclados.confirmar(p))


@manejador
async def texto_libre(update, context, con, uid):
    pedido_id, paso = _contexto_actual(con, uid)
    mensaje = update.message.text
    if pedido_id is not None and (paso or "").startswith("MOTIVO:"):
        try:
            servicio.objetar(con, pedido_id, uid, int(paso[7:]), mensaje)
        except c.ErrorCheKalo as e:
            # Con un motivo inválido la persona puede reescribirlo; con cualquier otro error el paso ya no sirve.
            if not isinstance(e, servicio.CapturaInvalida):
                _contexto(con, uid, None, None)
            return await enviar(update, _rotular(con, pedido_id, "tienda", textos.error(e)))
        _contexto(con, uid, None, None)
        return await enviar(update, _rotular(con, pedido_id, "tienda", textos.OBJECION_ENVIADA))
    if pedido_id is not None and (paso or "").startswith("COMENTARIO:"):
        _, lado, vence = paso.split(":")
        if int(vence) < int(time.time()):
            _contexto(con, uid, None, None)
            paso = None  # vencido: el texto se trata como cualquier otro
        else:
            rol = "tienda" if lado == "TIENDA" else "repartidor"
            try:
                servicio.comentar(con, pedido_id, uid, lado, mensaje)
            except c.ErrorCheKalo as e:
                # Con un comentario inválido se puede reescribir; con cualquier otro error el paso ya no sirve.
                if not isinstance(e, servicio.CapturaInvalida):
                    _contexto(con, uid, None, None)
                return await enviar(update, _rotular(con, pedido_id, rol, textos.error(e)))
            _contexto(con, uid, None, None)
            return await enviar(update, _rotular(con, pedido_id, rol, textos.COMENTARIO_GUARDADO))
    if pedido_id is not None and paso in ("AJUSTE", "FOTO"):
        p = leer_pedido(con, pedido_id)
        if p["estado"] == "EN_AJUSTE":
            ajustes = interpretar(mensaje, p["lineas"])
            if not ajustes:
                await enviar(update, _rotular(con, pedido_id, "repartidor", textos.USA_LOS_BOTONES))
                return await enviar(update, textos.pedido(p), teclados.ajuste(p))
            try:
                servicio.ajustar(con, pedido_id, uid, p["version"], ajustes)
            except servicio.CapturaInvalida:
                await enviar(update, _rotular(con, pedido_id, "repartidor", textos.NO_CABEN))
                return await enviar(update, textos.pedido(p), teclados.ajuste(p))
            # Solo cambia el borrador: el cobro espera a que la persona revise y toque «Confirmar».
            p = leer_pedido(con, pedido_id)
            if any(l["faltante"] or l["danada"] for l in p["lineas"]):
                return await enviar(update, f"{textos.pedido(p)}\n\n{textos.ENTENDI}", teclados.ajuste(p))
            return await enviar(update, textos.pedido(p), teclados.confirmar(p))
    await enviar(update, textos.AYUDA)


# --- Botones -------------------------------------------------------------------------------

async def _abrir(update, context, con, uid, pid):
    if servicio.exigir_acceso(con, pid, uid)["estado"] == "PENDIENTE":
        servicio.abrir_entrega(con, pid, uid)
    await _vista(update, con, pid)


async def _completa(update, context, con, uid, pid, v):
    servicio.exigir_acceso(con, pid, uid, {"EN_AJUSTE"}, v)
    p = leer_pedido(con, pid)
    if any(l["faltante"] or l["danada"] for l in p["lineas"]):
        servicio.ajustar(con, pid, uid, v, [servicio.Ajuste(l["id"], 0, 0) for l in p["lineas"]])
        p = leer_pedido(con, pid)
    await _editar(update, textos.pedido(p), teclados.confirmar(p))


async def _problema(update, context, con, uid, pid, v):
    servicio.exigir_acceso(con, pid, uid, {"EN_AJUSTE"}, v)
    _contexto(con, uid, pid, "AJUSTE")
    p = leer_pedido(con, pid)
    await _editar(update, textos.pedido(p), teclados.ajuste(p))


async def _marcar(update, con, uid, pid, v, linea_id, campo):
    servicio.exigir_acceso(con, pid, uid, {"EN_AJUSTE"}, v)
    linea = next((l for l in leer_pedido(con, pid)["lineas"] if l["id"] == linea_id), None)
    if linea is None:
        raise servicio.CapturaInvalida("ese artículo no es de este pedido")
    if linea["faltante"] + linea["danada"] >= linea["cantidad"]:
        return await enviar(update, _rotular(con, pid, "repartidor", textos.NO_QUEDAN))
    linea[campo] += 1
    servicio.ajustar(con, pid, uid, v, [servicio.Ajuste(linea_id, linea["faltante"], linea["danada"])])
    p = leer_pedido(con, pid)
    await _editar(update, textos.pedido(p), teclados.ajuste(p))


async def _falta(update, context, con, uid, pid, v, linea_id):
    await _marcar(update, con, uid, pid, v, linea_id, "faltante")


async def _dano(update, context, con, uid, pid, v, linea_id):
    await _marcar(update, con, uid, pid, v, linea_id, "danada")


async def _reiniciar(update, context, con, uid, pid, v):
    servicio.exigir_acceso(con, pid, uid, {"EN_AJUSTE"}, v)
    servicio.ajustar(con, pid, uid, v, [servicio.Ajuste(l["id"], 0, 0) for l in leer_pedido(con, pid)["lineas"]])
    p = leer_pedido(con, pid)
    await _editar(update, textos.pedido(p), teclados.ajuste(p))


async def _listo(update, context, con, uid, pid, v):
    servicio.exigir_acceso(con, pid, uid, {"EN_AJUSTE"}, v)
    _contexto(con, uid, pid, "FOTO")
    await enviar(update, _rotular(con, pid, "repartidor", textos.PEDIR_FOTO), teclados.sin_foto(leer_pedido(con, pid)))


async def _sin_foto(update, context, con, uid, pid, v):
    servicio.exigir_acceso(con, pid, uid, {"EN_AJUSTE"}, v)
    p = leer_pedido(con, pid)
    await enviar(update, textos.pedido(p), teclados.confirmar(p))


async def _confirmar(update, context, con, uid, pid, v):
    estado = servicio.confirmar(con, pid, uid, v, context.bot_data["cfg"].monto_maximo_centavos)
    _contexto(con, uid, None, None)
    await _editar(update, _rotular(con, pid, "repartidor", textos.NADA_ENTREGADO
                                   if estado is c.EstadoPedido.CANCELADO else textos.DESGLOSE_ENVIADO))


async def _aceptar(update, context, con, uid, pid, v, qr=False):
    try:
        servicio.aceptar(con, pid, uid, v)
    except servicio.TransicionInvalida:
        # Segundo toque: el cobro ya se pidió y el servicio devuelve el vivo sin crear otro.
        if con.execute("SELECT estado FROM pedidos WHERE id=?", (pid,)).fetchone()[0] not in ("ACEPTADO", "PAGADO"):
            raise
    await _cobrar(update, context, con, uid, pid, qr)


async def _cobrar(update, context, con, uid, pid, qr=False):
    servicio.exigir_acceso(con, pid, uid)  # a un ajeno no se le dice ni si el pedido ya se pagó
    cobros = context.bot_data["cobros"]
    try:
        cobro = await (cobros.cobrar_con_qr if qr else cobros.cobrar_pedido)(pid, uid)
    except c.TiendaSinVerificar as e:
        tienda_id = con.execute("SELECT tienda_id FROM pedidos WHERE id=?", (pid,)).fetchone()[0]
        return await enviar(update, textos.error(e), teclados.verificar(tienda_id))
    await _mostrar_cobro(update, con, cobro, pidio_qr=qr, pidio_push=not qr)


async def _objetar(update, context, con, uid, pid, v):
    servicio.exigir_acceso(con, pid, uid, {"POR_ACEPTAR"}, v)
    _contexto(con, uid, pid, f"MOTIVO:{v}")
    await enviar(update, _rotular(con, pid, "tienda", textos.PEDIR_MOTIVO))


async def _reabrir(update, context, con, uid, pid):
    servicio.reabrir(con, pid, uid)
    _contexto(con, uid, pid, "AJUSTE")
    await _vista(update, con, pid)


async def _pedir_faltantes(update, context, con, uid, pid):
    nuevo, creado = servicio.pedir_faltantes(con, pid, uid)
    p = leer_pedido(con, nuevo)
    # Mensaje nuevo: el aviso de pago lleva el comprobante y no se edita.
    await enviar(update, _rotular(con, nuevo, "tienda", textos.faltantes_hecho(p) if creado
                                  else textos.faltantes_repetido(p)))


def _rol(lado: str) -> str:
    return "tienda" if lado == "TIENDA" else "repartidor"


async def _calificar(update, context, con, uid, pid, lado):
    servicio.exigir_lado(con, pid, uid, lado, {"PAGADO"})
    folio = con.execute("SELECT folio FROM pedidos WHERE id=?", (pid,)).fetchone()[0]
    await enviar(update, _rotular(con, pid, _rol(lado), textos.pregunta_calificar(lado, folio)),
                 teclados.estrellas(pid, lado))


async def _estrellas(update, context, con, uid, pid, n, lado):
    if not servicio.calificar(con, pid, uid, lado, n):
        propia = con.execute("SELECT usuario_id FROM calificaciones WHERE pedido_id=? AND lado=?",
                             (pid, lado)).fetchone()[0] == uid
        return await _editar(update, _rotular(con, pid, _rol(lado), textos.YA_CALIFICASTE if propia
                                              else textos.YA_CALIFICO_TU_EQUIPO))
    await _editar(update, _rotular(con, pid, _rol(lado), textos.gracias_calificacion(n)),
                  teclados.comentar(pid, lado))


async def _pedir_comentario(update, context, con, uid, pid, lado):
    servicio.exigir_lado(con, pid, uid, lado, {"PAGADO"})
    if con.execute("SELECT 1 FROM calificaciones WHERE pedido_id=? AND lado=? AND usuario_id=?"
                   " AND comentario IS NULL", (pid, lado, uid)).fetchone() is None:
        raise servicio.TransicionInvalida(f"pedido {pid}: no hay calificación tuya sin comentario")
    _contexto(con, uid, pid, f"COMENTARIO:{lado}:{int(time.time()) + VIGENCIA_COMENTARIO_S}")
    await enviar(update, _rotular(con, pid, _rol(lado), textos.pedir_comentario(lado)))


async def _consentir(update, context, con, uid, tienda_id):
    accesos.aceptar_cobros(con, tienda_id, uid)
    t = con.execute("SELECT t.verificada_en, p.es_demo FROM tiendas t JOIN proveedores p"
                    " ON p.id = t.proveedor_id WHERE t.id=?", (tienda_id,)).fetchone()
    pendiente = t["verificada_en"] is None and not t["es_demo"]
    await _editar(update, textos.CONSENTIMIENTO_GUARDADO + (f"\n\n{textos.VERIFICAR}" if pendiente else ""),
                  teclados.verificar(tienda_id) if pendiente else None)


async def _verificar(update, context, con, uid, tienda_id):
    await _mostrar_cobro(update, con, await context.bot_data["cobros"].verificar_tienda(tienda_id, uid))


async def _recibido(update, context, con, uid):
    recibidos = historial.recibido(con, uid, int(time.time()))
    for r in recibidos:
        await enviar(update, textos.recibido(r))
    if not recibidos:
        await enviar(update, textos.rotulo("tienda", textos.SIN_RECIBIDO) if _en_demo(con, uid) else textos.SIN_RECIBIDO)


async def _tiendas(update, context, con, uid):
    mias = historial.tiendas(con, uid, int(time.time()))
    if mias is None:
        raise c.SinPermiso(f"usuario {uid} no es proveedor")
    if not mias["tiendas"]:
        return await enviar(update, textos.rotulo("proveedor", textos.SIN_TIENDAS) if mias["es_demo"]
                            else textos.SIN_TIENDAS)
    await enviar(update, textos.tiendas_lista(mias, int(time.time())), teclados.tiendas(mias["tiendas"]))


async def _pide(update, context, con, uid, tienda_id):
    tienda, ahora = historial.exigir_tienda_de(con, tienda_id, uid), int(time.time())
    piezas = historial.lo_mas_pedido(con, tienda_id, uid, ahora, context.bot_data["cfg"].monto_maximo_centavos)
    if not piezas:
        sin = textos.sin_piezas(tienda["nombre"])
        return await enviar(update, textos.rotulo("proveedor", sin) if tienda["es_demo"] else sin)
    await enviar(update, textos.detalle_tienda(tienda, historial.ultimo_pedido(con, tienda_id, uid), ahora, piezas),
                 teclados.preguntar(tienda_id))


async def _preguntar(update, context, con, uid, tienda_id):
    resultado = servicio.preguntar(con, tienda_id, uid, context.bot_data["cfg"].monto_maximo_centavos)
    tienda = historial.exigir_tienda_de(con, tienda_id, uid)
    await enviar(update, {
        "ENVIADO": textos.pregunta_enviada, "ESPERA": textos.pregunta_en_espera,
        "SIN_PIEZAS": textos.pregunta_sin_piezas,
        "SIN_BOT": lambda t: textos.pregunta_sin_bot(t, _enlace(context, "tienda"))}[resultado](tienda))


async def _contestar(update, context, con, uid, recordatorio_id, quiere):
    resultado, nuevo = servicio.contestar(con, recordatorio_id, uid, quiere)
    r = servicio.leer_recordatorio(con, recordatorio_id)
    if nuevo is not None:
        p = leer_pedido(con, nuevo)
        texto = _rotular(con, nuevo, "tienda", textos.recordatorio_si(p) if resultado == "SI"
                         else textos.recordatorio_ya_si(p))
    else:
        texto = {"NO": textos.RECORDATORIO_NO, "YA_NO": textos.RECORDATORIO_YA_NO,
                 "VENCIDO": textos.RECORDATORIO_VENCIDO}[resultado]
        texto = textos.rotulo("tienda", texto) if r["es_demo"] else texto
    # La primera respuesta quita los botones de la pregunta; una repetida va aparte para no borrar la confirmación.
    await (_editar if resultado in ("SI", "NO", "VENCIDO") else enviar)(update, texto)


async def _cancelar(update, context, con, uid, pid):
    servicio.cancelar(con, pid, uid)
    await _editar(update, textos.CANCELADO)


ACCIONES = {
    "abrir": _abrir, "completa": _completa, "problema": _problema, "falta": _falta, "dano": _dano,
    "reiniciar": _reiniciar, "listo": _listo, "sinfoto": _sin_foto, "confirmar": _confirmar,
    "aceptar": _aceptar, "aceptarqr": functools.partial(_aceptar, qr=True),
    "cobrar": _cobrar, "qr": functools.partial(_cobrar, qr=True), "objetar": _objetar, "reabrir": _reabrir,
    "pedirfalta": _pedir_faltantes,
    "calentrega": functools.partial(_calificar, lado="TIENDA"),
    "caltienda": functools.partial(_calificar, lado="PROVEEDOR"),
    "estentrega": functools.partial(_estrellas, lado="TIENDA"),
    "esttienda": functools.partial(_estrellas, lado="PROVEEDOR"),
    "comentrega": functools.partial(_pedir_comentario, lado="TIENDA"),
    "comtienda": functools.partial(_pedir_comentario, lado="PROVEEDOR"),
    "recibido": _recibido, "tiendas": _tiendas, "pide": _pide, "preguntar": _preguntar,
    "otrosi": functools.partial(_contestar, quiere=True), "otrono": functools.partial(_contestar, quiere=False),
    "consentir": _consentir, "verificar": _verificar, "cancelar": _cancelar,
}


@manejador
async def boton(update, context, con, uid):
    accion, *numeros = update.callback_query.data.split(":")
    if accion not in ACCIONES or not all(n.isdigit() for n in numeros):
        return
    if accion in NUMEROS_DE_HISTORIAL and len(numeros) != NUMEROS_DE_HISTORIAL[accion]:
        return
    if accion not in ("comentrega", "comtienda") and (_contexto_actual(con, uid)[1] or "").startswith("COMENTARIO:"):
        _contexto(con, uid, None, None)
    await ACCIONES[accion](update, context, con, uid, *map(int, numeros))


async def _descargar(context, file_id: str) -> bytes:
    return bytes(await (await context.bot.get_file(file_id)).download_as_bytearray())


def _enlace(context, inicio: str) -> str:
    return f"https://t.me/{context.bot_data['cfg'].telegram_bot_usuario}?start={inicio}"


def registrar(app: Application) -> None:
    for nombre, fn in (("start", inicio), ("ayuda", ayuda), ("pedidos", pedidos),
                       ("entregas", entregas), ("invitar", invitar), ("cancelar", cancelar),
                       ("demo", demo), ("resumen", resumen)):
        app.add_handler(CommandHandler(nombre, fn))
    app.add_handler(MessageHandler(filters.CONTACT, contacto))
    app.add_handler(MessageHandler(filters.PHOTO, foto))
    app.add_handler(MessageHandler(filters.Document.ALL, documento))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, texto_libre))
    # Los que cobran no bloquean: un cobro puede tardar 30 s y el bot sigue atendiendo a los demás.
    app.add_handler(CallbackQueryHandler(boton, pattern=r"^(aceptar|aceptarqr|cobrar|qr|verificar):", block=False))
    app.add_handler(CallbackQueryHandler(boton_excel, pattern=r"^excel:"))
    app.add_handler(CallbackQueryHandler(boton))
