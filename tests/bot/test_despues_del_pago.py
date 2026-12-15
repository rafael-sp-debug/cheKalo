"""Después del pago, desde el chat: pedir lo que faltó y calificarse en privado."""
import dataclasses
import logging
import re

import pytest
from telegram.error import NetworkError

from chekalo.bot import textos
from chekalo.db import conectar
from chekalo.pedidos import servicio  # noqa: F401  (registra sus subclases de ErrorCheKalo)
from tests.bot.conftest import AJENO, PROVEEDOR, REPARTIDOR, TIENDA, listo_para_cobrar

pytestmark = pytest.mark.filterwarnings("ignore:Tasks created via:UserWarning")

JURADO = 201
TEL_JURADO = "+52 1 55 9999 0001"
SIN_PERMISO = textos.ERRORES["SIN_PERMISO"]


async def _aceptado(e, faltan=2):
    """El pedido A-1 con `faltan` aguas que no llegaron (de 2), ya aceptado por la tienda."""
    listo_para_cobrar(e)
    await e.escribir(REPARTIDOR, "/entregas")
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "abrir:"))
    if faltan:
        await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "problema:"))
        for _ in range(faltan):
            await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "falta:"))
        await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "listo:"))
        await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "sinfoto:"))
    else:
        await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "completa:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "confirmar:"))
    await e.avisos()
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    return e.pedido()["id"]


async def _pagar(e, pid):
    e.cobros.simular_pago(e.cobros.ultimo_cobro(pid).id)
    await e.avisos()


async def _pagado(e, faltan=2):
    pid = await _aceptado(e, faltan)
    await _pagar(e, pid)
    assert e.pedido()["estado"] == "PAGADO"
    return pid


def _sin_boton(e, uid, prefijo):
    with pytest.raises(AssertionError):
        e.boton(uid, prefijo)


def _rechazado(e, uid, error="TRANSICION_INVALIDA"):
    """El error va primero y, si el pedido cambió, después va su vista vigente."""
    return any(m["text"].startswith(textos.ERRORES[error]) for m in e.mensajes(uid)[-2:])


def _llamadas(e, metodo):
    return [p for m, p in e.tg.llamadas if m == metodo]


# --- A. Pedir lo que faltó ---

async def test_el_aviso_de_pago_trae_los_botones_de_cada_papel(mundo):
    e = mundo
    pid = await _pagado(e)
    for uid in (TIENDA, PROVEEDOR, REPARTIDOR):
        assert "quedó pagado ($60.00)" in e.ultimo(uid)
    assert e.boton(TIENDA, "pedirfalta:") == f"pedirfalta:{pid}"
    assert e.boton(TIENDA, "calentrega:") == f"calentrega:{pid}"
    _sin_boton(e, TIENDA, "caltienda:")
    for uid in (PROVEEDOR, REPARTIDOR):
        assert e.boton(uid, "caltienda:") == f"caltienda:{pid}"
        _sin_boton(e, uid, "pedirfalta:")
        _sin_boton(e, uid, "calentrega:")
    assert e.mensajes(AJENO) == []


async def test_con_todo_completo_la_tienda_solo_puede_calificar(mundo):
    e = mundo
    await _pagado(e, faltan=0)
    _sin_boton(e, TIENDA, "pedirfalta:")
    assert e.boton(TIENDA, "calentrega:")


async def test_pedir_lo_que_faltó_crea_un_pedido_y_avisa_a_quien_reparte(mundo):
    e = mundo
    pid = await _pagado(e)
    ediciones = len(_llamadas(e, "editMessageText"))
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    nuevo = e.pedido()
    assert nuevo["id"] != pid and (nuevo["estado"], nuevo["folio"]) == ("PENDIENTE", "A-1-F")
    assert e.ultimo(TIENDA) == ("Listo. Le pedí a tu proveedor lo que faltó o llegó dañado:\n"
                                "• &lt;b&gt;Agua &amp; más: 2\n"
                                "Es el pedido A-1-F. Se cobra aparte y solo pagas lo que llegue.")
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    assert e.ultimo(TIENDA) == "Ya habías pedido lo que faltó. Es el pedido A-1-F y está por entregar."
    assert e.sql("SELECT COUNT(*) FROM pedidos") == [(2,)] and e.sql("SELECT COUNT(*) FROM pedidos_faltantes") == [(1,)]
    assert len(_llamadas(e, "editMessageText")) == ediciones  # el comprobante no se edita

    await e.avisos()
    for uid in (REPARTIDOR, PROVEEDOR):
        assert e.ultimo(uid).startswith("<b>La tienda pide lo que faltó</b>\nAbarrotes Lupita necesita estas piezas"
                                        " del pedido A-1:\n• &lt;b&gt;Agua &amp; más: 2\nEs el pedido A-1-F.")
        assert e.boton(uid, "abrir:") == f"abrir:{nuevo['id']}"
    assert "pide lo que faltó" not in e.ultimo(TIENDA)
    assert e.mensajes(AJENO) == []
    await e.avisos()
    assert len([m for m in e.mensajes(REPARTIDOR) if "pide lo que faltó" in m["text"]]) == 1


async def test_si_el_proveedor_cancela_el_pedido_nuevo_antes_del_aviso_no_se_avisa(mundo):
    e = mundo
    pid = await _pagado(e)
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    await e.tocar(PROVEEDOR, f"cancelar:{e.pedido()['id']}")
    await e.avisos()
    assert all("pide lo que faltó" not in m["text"] for m in e.mensajes(REPARTIDOR) + e.mensajes(PROVEEDOR))
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE entregado_en IS NULL") == [(0,)]


async def test_el_pedido_nuevo_sigue_el_flujo_normal_y_si_falta_algo_vuelve_a_ofrecer_el_botón(mundo):
    e = mundo
    pid = await _pagado(e)
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    await e.avisos()
    nuevo = e.pedido()["id"]
    await e.tocar(REPARTIDOR, f"abrir:{nuevo}")
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "problema:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "falta:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "listo:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "sinfoto:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "confirmar:"))
    await e.avisos()
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    await _pagar(e, nuevo)
    assert e.sql("SELECT estado, total_centavos FROM pedidos WHERE id=?", nuevo) == [("PAGADO", 1550)]
    assert e.boton(TIENDA, "pedirfalta:") == f"pedirfalta:{nuevo}"
    await e.tocar(TIENDA, f"pedirfalta:{nuevo}")
    assert "Es el pedido A-1-F-F." in e.ultimo(TIENDA)


async def test_pedir_lo_que_faltó_sin_permiso_o_sin_pagar_no_hace_nada(mundo):
    e = mundo
    pid = await _aceptado(e)
    antes = e.sql("SELECT COUNT(*) FROM pedidos")
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    assert _rechazado(e, TIENDA)
    await _pagar(e, pid)
    for uid in (AJENO, REPARTIDOR, PROVEEDOR):
        await e.tocar(uid, f"pedirfalta:{pid}")
        assert e.ultimo(uid) == SIN_PERMISO
    assert e.sql("SELECT COUNT(*) FROM pedidos") == antes
    assert e.sql("SELECT COUNT(*) FROM pedidos_faltantes") == [(0,)] and e.sql("SELECT COUNT(*) FROM eventos WHERE tipo='PEDIDO_OBJETADO'") == [(0,)]


# --- B. Calificarse ---

async def test_la_tienda_y_el_proveedor_se_califican_y_se_avisan(mundo):
    e = mundo
    pid = await _pagado(e)
    ediciones = len(_llamadas(e, "editMessageText"))
    await e.tocar(TIENDA, f"calentrega:{pid}")
    assert e.ultimo(TIENDA) == "¿Cómo estuvo la entrega del pedido A-1?\n1 es mal y 5 es excelente."
    assert [b for b in range(1, 6) if e.boton(TIENDA, f"estentrega:{pid}:{b}")]
    assert len(_llamadas(e, "editMessageText")) == ediciones  # el mensaje del pago no se toca
    await e.tocar(TIENDA, f"estentrega:{pid}:4")
    assert e.ultimo(TIENDA) == "Gracias. Calificaste con ★★★★☆ (4 de 5)."
    assert e.boton(TIENDA, "comentrega:") == f"comentrega:{pid}"
    await e.tocar(TIENDA, f"estentrega:{pid}:1")
    assert e.ultimo(TIENDA) == "Este pedido ya tiene tu calificación."
    assert e.sql("SELECT lado, estrellas, usuario_id FROM calificaciones") == [("TIENDA", 4, TIENDA)]

    await e.avisos()
    for uid in (REPARTIDOR, PROVEEDOR):
        assert e.ultimo(uid) == "Abarrotes Lupita calificó la entrega del pedido A-1: ★★★★☆ (4 de 5)."
        assert e.boton(uid, "caltienda:") == f"caltienda:{pid}"
    await e.tocar(REPARTIDOR, f"caltienda:{pid}")
    assert e.ultimo(REPARTIDOR) == "¿Cómo te fue con la tienda en el pedido A-1?\n1 es mal y 5 es excelente."
    await e.tocar(REPARTIDOR, f"esttienda:{pid}:5")
    assert e.ultimo(REPARTIDOR) == "Gracias. Calificaste con ★★★★★ (5 de 5)."
    await e.tocar(PROVEEDOR, f"esttienda:{pid}:2")
    assert e.ultimo(PROVEEDOR) == "Este pedido ya tiene calificación de tu equipo."
    assert e.sql("SELECT lado, estrellas FROM calificaciones ORDER BY lado") == [("PROVEEDOR", 5), ("TIENDA", 4)]

    await e.avisos()
    assert e.ultimo(TIENDA) == "El proveedor te calificó por el pedido A-1: ★★★★★ (5 de 5)."
    assert e.mensajes(TIENDA)[-1].get("reply_markup") is None  # ya calificó: nada que devolver
    assert e.mensajes(AJENO) == []
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE entregado_en IS NULL") == [(0,)]


async def test_solo_cada_lado_toca_sus_botones_de_calificar(mundo):
    e = mundo
    pid = await _pagado(e)
    permitidos = {TIENDA: ("calentrega", "estentrega", "comentrega", "pedirfalta"),
                  REPARTIDOR: ("caltienda", "esttienda", "comtienda"),
                  PROVEEDOR: ("caltienda", "esttienda", "comtienda"), AJENO: ()}
    todos = ("calentrega", "caltienda", "estentrega", "esttienda", "comentrega", "comtienda", "pedirfalta")
    for uid, suyos in permitidos.items():
        for accion in set(todos) - set(suyos):
            await e.tocar(uid, f"{accion}:{pid}:5" if accion.startswith("est") else f"{accion}:{pid}")
            assert e.ultimo(uid) == SIN_PERMISO, (uid, accion)
    assert e.sql("SELECT COUNT(*) FROM calificaciones") == [(0,)] and e.sql("SELECT COUNT(*) FROM pedidos") == [(1,)]


@pytest.mark.parametrize("estrellas", [0, 6, 99])
async def test_estrellas_fuera_de_rango_no_guardan_nada(mundo, estrellas):
    e = mundo
    pid = await _pagado(e)
    await e.tocar(TIENDA, f"estentrega:{pid}:{estrellas}")
    assert e.ultimo(TIENDA).startswith("Revisa los datos")
    assert e.sql("SELECT COUNT(*) FROM calificaciones") == [(0,)]


async def test_no_se_califica_ni_se_comenta_un_pedido_sin_pagar(mundo):
    e = mundo
    pid = await _aceptado(e)
    for uid, botones in ((TIENDA, ("calentrega", "comentrega")), (REPARTIDOR, ("caltienda", "comtienda"))):
        for accion in botones:
            await e.tocar(uid, f"{accion}:{pid}")
            assert _rechazado(e, uid), accion
    await e.tocar(TIENDA, f"estentrega:{pid}:5")
    assert _rechazado(e, TIENDA)
    assert e.sql("SELECT COUNT(*) FROM calificaciones") == [(0,)]


async def _con_calificacion(e, lado="TIENDA"):
    pid = await _pagado(e)
    uid, est = (TIENDA, "estentrega") if lado == "TIENDA" else (REPARTIDOR, "esttienda")
    await e.tocar(uid, f"{est}:{pid}:3")
    await e.avisos()
    return pid, uid


async def test_el_comentario_llega_escapado_y_no_queda_en_eventos_ni_en_el_registro(mundo, caplog):
    e = mundo
    caplog.set_level(logging.INFO)  # a DEBUG la biblioteca de Telegram anota cada mensaje enviado
    pid, uid = await _con_calificacion(e)
    await e.tocar(uid, f"comentrega:{pid}")
    assert e.ultimo(uid) == ("Escribe tu comentario en un solo mensaje. Puede ser una felicitación o una sugerencia."
                             " Lo verá el proveedor.")
    await e.escribir(uid, "<b>x</b> & y")
    assert e.ultimo(uid) == "Listo. Envié tu comentario."
    await e.avisos()
    for quien in (REPARTIDOR, PROVEEDOR):
        assert e.ultimo(quien) == "Comentario de Abarrotes Lupita sobre el pedido A-1:\n«&lt;b&gt;x&lt;/b&gt; &amp; y»"
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE datos LIKE '%x%'") == [(0,)]
    assert "&lt;b&gt;x" not in caplog.text and "<b>x</b>" not in caplog.text
    await e.tocar(uid, f"comentrega:{pid}")
    assert _rechazado(e, uid)


async def test_un_comentario_vacío_o_de_301_se_puede_reescribir_y_uno_de_300_entra(mundo):
    e = mundo
    pid, uid = await _con_calificacion(e)
    await e.tocar(uid, f"comentrega:{pid}")
    for malo in ("   ", "x" * 301):
        await e.escribir(uid, malo)
        assert e.ultimo(uid).startswith("Revisa los datos")
        assert e.sql("SELECT comentario FROM calificaciones") == [(None,)]
    await e.escribir(uid, "x" * 300)
    assert e.ultimo(uid) == textos.COMENTARIO_GUARDADO
    assert e.sql("SELECT length(comentario) FROM calificaciones") == [(300,)]


async def test_el_comentario_del_proveedor_llega_a_la_tienda(mundo):
    e = mundo
    pid, uid = await _con_calificacion(e, "PROVEEDOR")
    await e.tocar(uid, f"comtienda:{pid}")
    assert e.ultimo(uid).endswith("Lo verá la tienda.")
    await e.escribir(uid, "Pagan a tiempo")
    await e.avisos()
    assert e.ultimo(TIENDA) == "Comentario del proveedor sobre el pedido A-1:\n«Pagan a tiempo»"


async def test_sin_tocar_agregar_un_comentario_el_texto_no_se_guarda(mundo):
    e = mundo
    pid, uid = await _con_calificacion(e)
    await e.escribir(uid, "faltaron 2 refrescos")
    assert e.ultimo(uid) == textos.AYUDA
    assert e.sql("SELECT comentario FROM calificaciones") == [(None,)]


async def test_al_guardar_el_comentario_no_queda_un_paso_colgado(mundo):
    e = mundo
    pid, uid = await _con_calificacion(e)
    await e.tocar(uid, f"comentrega:{pid}")
    await e.escribir(uid, "gracias")
    await e.escribir(REPARTIDOR, "/entregas")
    assert e.ultimo(REPARTIDOR) == textos.SIN_ENTREGAS  # el comentario no dejó nada colgado
    assert e.sql("SELECT contexto_paso FROM usuarios WHERE telegram_user_id=?", uid) == [(None,)]


@pytest.mark.parametrize("como_sale", ["vencido", "otro botón", "excel:si", "excel:no", "/pedidos", "/ayuda", "/invitar", "/cancelar"])
async def test_el_paso_del_comentario_se_pierde_y_el_texto_no_se_guarda(mundo, como_sale):
    e = mundo
    pid, uid = await _con_calificacion(e)
    await e.tocar(uid, f"comentrega:{pid}")
    assert e.sql("SELECT contexto_paso FROM usuarios WHERE telegram_user_id=?", uid)[0][0].startswith("COMENTARIO:TIENDA:")
    if como_sale == "vencido":
        con = conectar(e.ruta_bd)
        con.execute("UPDATE usuarios SET contexto_paso='COMENTARIO:TIENDA:1' WHERE telegram_user_id=?", (uid,))
        con.close()
    elif como_sale == "otro botón":
        await e.tocar(uid, f"calentrega:{pid}")
    elif como_sale.startswith("excel:"):
        await e.tocar(uid, como_sale)
    else:
        await e.escribir(uid, como_sale)
    await e.escribir(uid, "esto no es un comentario")
    assert e.sql("SELECT comentario FROM calificaciones") == [(None,)]
    assert e.sql("SELECT contexto_paso FROM usuarios WHERE telegram_user_id=?", uid) == [(None,)]


async def test_otra_persona_del_proveedor_no_comenta_la_calificacion_que_no_puso(mundo):
    e = mundo
    pid, _ = await _con_calificacion(e, "PROVEEDOR")
    await e.tocar(PROVEEDOR, f"comtienda:{pid}")
    assert _rechazado(e, PROVEEDOR)
    await e.escribir(PROVEEDOR, "yo no califiqué")
    assert e.sql("SELECT comentario FROM calificaciones") == [(None,)]


async def test_el_resumen_muestra_el_promedio_solo_si_hay_calificaciones(mundo):
    e = mundo
    pid = await _pagado(e)
    await e.escribir(PROVEEDOR, "/resumen")
    assert "Tus entregas" not in e.ultimo(PROVEEDOR)
    await e.tocar(TIENDA, f"estentrega:{pid}:4")
    await e.escribir(PROVEEDOR, "/resumen")
    assert "Tus entregas: 4.0 de 5 (1 calificación)" in e.ultimo(PROVEEDOR)


# --- Avisos, reinicio y privacidad ---

async def test_los_avisos_llegan_con_un_bot_nuevo_y_se_reintentan_tras_un_error_de_red(mundo, monkeypatch):
    e = mundo
    pid = await _pagado(e)
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    await e.tocar(TIENDA, f"estentrega:{pid}:5")
    await e.tocar(TIENDA, f"comentrega:{pid}")
    await e.escribir(TIENDA, "Todo bien")
    await e.arrancar()  # reinicio: el bot nuevo nace después de los eventos
    original = type(e.bot.app.bot).send_message
    fallos = []

    async def falla_una_vez(self, *a, **k):
        if not fallos:
            fallos.append(1)
            raise NetworkError("sin red")
        return await original(self, *a, **k)
    monkeypatch.setattr(type(e.bot.app.bot), "send_message", falla_una_vez)
    await e.avisos()
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE entregado_en IS NULL AND intentos=1") == [(1,)]
    con = conectar(e.ruta_bd)
    con.execute("UPDATE eventos SET proximo_intento_en=0")
    con.close()
    await e.avisos()
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE entregado_en IS NULL") == [(0,)]
    textos_repartidor = [m["text"] for m in e.mensajes(REPARTIDOR)]
    assert any("pide lo que faltó" in t for t in textos_repartidor)
    assert any("calificó la entrega" in t for t in textos_repartidor)
    assert any("Comentario de Abarrotes Lupita" in t for t in textos_repartidor)
    assert e.sql("SELECT COUNT(*) FROM pedidos") == [(2,)] and e.sql("SELECT COUNT(*) FROM calificaciones") == [(1,)]


async def test_sin_las_tablas_nuevas_el_aviso_de_pago_con_comprobante_llega_una_vez(mundo):
    e = mundo
    e.cfg = dataclasses.replace(e.cfg, url_publica="https://chekalo.example")
    pid = await _aceptado(e)
    con = conectar(e.ruta_bd)
    con.execute("DROP TABLE calificaciones")
    con.execute("DROP TABLE pedidos_faltantes")
    con.close()
    await _pagar(e, pid)
    await e.avisos()
    for uid in (TIENDA, PROVEEDOR, REPARTIDOR):
        pagos = [m["text"] for m in e.mensajes(uid) if "quedó pagado" in m["text"]]
        assert len(pagos) == 1 and "\nComprobante: https://chekalo.example/comprobante/" in pagos[0]
    assert e.boton(TIENDA, "pedirfalta:") and e.boton(TIENDA, "calentrega:")
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE entregado_en IS NULL") == [(0,)]


async def test_los_botones_nuevos_no_editan_el_mensaje_del_comprobante(mundo):
    e = mundo
    pid = await _pagado(e)
    ediciones = len(_llamadas(e, "editMessageText"))
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    await e.tocar(TIENDA, f"calentrega:{pid}")
    await e.tocar(REPARTIDOR, f"caltienda:{pid}")
    await e.tocar(REPARTIDOR, f"comtienda:{pid}")  # error: aún no calificó
    assert len(_llamadas(e, "editMessageText")) == ediciones


async def test_ningún_mensaje_nuevo_lleva_un_teléfono(mundo):
    e = mundo
    pid = await _pagado(e)
    await e.tocar(TIENDA, f"pedirfalta:{pid}")
    await e.tocar(TIENDA, f"estentrega:{pid}:5")
    await e.tocar(REPARTIDOR, f"esttienda:{pid}:5")
    await e.avisos()
    for uid in (TIENDA, REPARTIDOR, PROVEEDOR):
        for m in e.mensajes(uid):
            assert not re.search(r"\d{8,}", m["text"]), m["text"]
    assert e.mensajes(AJENO) == []


# --- La demo ---

async def _demo_pagada(e):
    """El recorrido de la demo con una sola persona: paga $0.16 de $0.19 (faltan 2 refrescos y 1 galleta)."""
    await e.escribir(JURADO, "/start demo")
    await e.contacto(JURADO, JURADO, TEL_JURADO)
    await e.tocar(JURADO, e.boton(JURADO, "problema:"))
    for articulo in ("Refresco", "Refresco", "Galletas"):
        linea = e.sql("SELECT id FROM pedido_lineas WHERE articulo=? ORDER BY id DESC", articulo)[0][0]
        await e.tocar(JURADO, e.boton(JURADO, "falta:").rsplit(":", 1)[0] + f":{linea}")
    await e.tocar(JURADO, e.boton(JURADO, "listo:"))
    await e.tocar(JURADO, e.boton(JURADO, "sinfoto:"))
    await e.tocar(JURADO, e.boton(JURADO, "confirmar:"))
    await e.avisos()
    await e.tocar(JURADO, e.boton(JURADO, "aceptar:"))
    pid = e.pedido()["id"]
    await _pagar(e, pid)
    return pid


def _un_solo_rotulo(e, uid, desde=0):
    for m in e.mensajes(uid)[desde:]:
        assert m["text"].startswith(("<b>Como repartidor</b>", "<b>Como tienda</b>")), m["text"]
        assert m["text"].count("<b>Como ") == 1, m["text"]


async def test_demo_completa_pide_lo_faltante_lo_paga_y_califica_por_los_dos_lados(escena):
    e = escena
    pid = await _demo_pagada(e)
    assert "quedó pagado ($0.16)" in e.ultimo(JURADO)
    assert e.boton(JURADO, "pedirfalta:") and e.boton(JURADO, "calentrega:")
    _sin_boton(e, JURADO, "caltienda:")

    await e.tocar(JURADO, f"pedirfalta:{pid}")
    assert "Es el pedido DEMO-201-1-F." in e.ultimo(JURADO) and e.ultimo(JURADO).startswith("<b>Como tienda</b>")
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como repartidor</b>\n<b>La tienda pide lo que faltó</b>")
    nuevo = e.pedido()["id"]
    await e.tocar(JURADO, e.boton(JURADO, "abrir:"))
    await e.tocar(JURADO, e.boton(JURADO, "completa:"))
    await e.tocar(JURADO, e.boton(JURADO, "confirmar:"))
    await e.avisos()
    await e.tocar(JURADO, e.boton(JURADO, "aceptar:"))
    assert "el cobro de $0.03" in e.ultimo(JURADO)
    await _pagar(e, nuevo)
    assert e.sql("SELECT estado, total_centavos FROM pedidos WHERE id=?", nuevo) == [("PAGADO", 3)]
    assert "quedó pagado ($0.03)" in e.ultimo(JURADO)
    _sin_boton(e, JURADO, "caltienda:")

    await e.tocar(JURADO, f"calentrega:{nuevo}")
    await e.tocar(JURADO, f"estentrega:{nuevo}:5")
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como repartidor</b>\nTienda demo calificó la entrega")
    await e.tocar(JURADO, e.boton(JURADO, "caltienda:"))
    await e.tocar(JURADO, f"esttienda:{nuevo}:4")
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\nEl proveedor te calificó")
    assert e.sql("SELECT lado, estrellas FROM calificaciones ORDER BY lado") == [("PROVEEDOR", 4), ("TIENDA", 5)]
    _un_solo_rotulo(e, JURADO)
    assert e.mensajes(AJENO) == [] and e.mensajes(TIENDA) == []


async def test_en_la_demo_sin_cupo_pedir_lo_faltante_responde_el_límite_y_no_crea_nada(escena):
    e = escena
    pid = await _demo_pagada(e)
    con = conectar(e.ruta_bd)
    prov, tienda = con.execute("SELECT proveedor_id, tienda_id FROM pedidos WHERE id=?", (pid,)).fetchone()
    for i in range(9):  # con el original ya son 10 en 24 h
        con.execute("INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en, actualizado_en)"
                    " VALUES (?,?,?,?,strftime('%s','now'),0)", (prov, tienda, f"X-{i}", JURADO))
    con.execute("UPDATE pedidos SET creado_en=strftime('%s','now') WHERE id=?", (pid,))
    con.close()
    antes = e.sql("SELECT COUNT(*) FROM pedidos")
    await e.tocar(JURADO, f"pedirfalta:{pid}")
    assert e.ultimo(JURADO) == "<b>Como repartidor</b>\nYa creaste muchos pedidos de ejemplo hoy. Vuelve en 24 h."
    assert e.sql("SELECT COUNT(*) FROM pedidos") == antes and e.sql("SELECT COUNT(*) FROM pedidos_faltantes") == [(0,)]


async def test_demo_no_abre_el_pedido_de_faltantes_como_si_fuera_la_demo_nueva(escena):
    e = escena
    pid = await _demo_pagada(e)
    await e.tocar(JURADO, f"pedirfalta:{pid}")
    nuevo = e.pedido()["id"]
    await e.escribir(JURADO, "/demo")
    creado = e.pedido()
    assert creado["id"] != nuevo and creado["estado"] == "EN_AJUSTE"
    assert "Total: $0.19" in e.ultimo(JURADO)
    assert e.sql("SELECT estado FROM pedidos WHERE id=?", nuevo) == [("PENDIENTE",)]
