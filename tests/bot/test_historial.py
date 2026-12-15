"""Historial y lo que más pide cada tienda, desde el chat y con botones reales."""
import logging
import re
import time
from html.parser import HTMLParser

import pytest
from telegram.error import NetworkError

from chekalo.bot import textos
from chekalo.db import conectar
from chekalo.pedidos import servicio  # noqa: F401  (registra sus subclases de ErrorCheKalo)
from tests.bot.conftest import AJENO, PROVEEDOR, REPARTIDOR, TIENDA, listo_para_cobrar
from tests.bot.test_demo import JURADO, OTRO, TEL_JURADO, TEL_OTRO, _entrar, _entregar_8_5_3

pytestmark = pytest.mark.filterwarnings("ignore:Tasks created via:UserWarning")

SIN_PERMISO = textos.ERRORES["SIN_PERMISO"]
DIA = 24 * 3600


def sembrar(e, lineas, *, estado="PAGADO", hace=DIA, proveedor=1, tienda=None, repartidor=None):
    """Un pedido de la tienda de la escena. Las líneas se guardan con el pedido PENDIENTE por los disparadores."""
    con = conectar(e.ruta_bd)
    try:
        tienda = tienda or con.execute("SELECT id FROM tiendas WHERE proveedor_id=? ORDER BY id",
                                       (proveedor,)).fetchone()[0]
        n = con.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0]
        ahora = int(time.time()) - hace
        pid = con.execute("INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en, actualizado_en)"
                          " VALUES (?,?,?,?,?,?)", (proveedor, tienda, f"H-{n}", repartidor, ahora, ahora)).lastrowid
        con.executemany("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos, faltante, danada)"
                        " VALUES (?,?,?,?,?,?)", [(pid, *l) for l in lineas])
        con.execute("UPDATE pedidos SET estado='ACEPTADO', total_centavos=100 WHERE id=?", (pid,))
        if estado == "PAGADO":
            con.execute("INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento, monto_centavos,"
                        " num_ref, estado, vence_en, pagado_en, creado_en, actualizado_en)"
                        " VALUES (?,?,?,?,?,1,100,'1000001','PAGADO',0,0,0,0)", (f"k-{pid}", "PEDIDO", tienda, pid, TIENDA))
            con.execute("UPDATE pedidos SET estado='PAGADO' WHERE id=?", (pid,))
        return pid
    finally:
        con.close()


def _botones(e, uid):
    return [b["callback_data"] for p in e.mensajes(uid) for f in (p.get("reply_markup") or {}).get("inline_keyboard", [])
            for b in f]


class _Visible(HTMLParser):
    """Texto que ve la persona; falla si el HTML no cierra lo que abre."""

    def __init__(self, texto):
        super().__init__()
        self.texto, self.abiertas, self.aperturas = "", [], 0
        self.feed(texto)
        self.close()
        assert self.abiertas == [], texto

    def handle_starttag(self, tag, attrs):
        assert tag == "b", tag
        self.abiertas.append(tag)
        self.aperturas += 1

    def handle_endtag(self, tag):
        assert self.abiertas.pop() == tag

    def handle_data(self, dato):
        self.texto += dato


# --- Lo que recibí ---

async def test_pedidos_ofrece_el_historial_primero_y_lo_demas_queda_igual(mundo):
    e = mundo
    previos = len(e.mensajes(TIENDA))
    await e.escribir(TIENDA, "/pedidos")
    antes = [m["text"] for m in e.mensajes(TIENDA)[previos:]]
    assert antes and "recibido" not in _botones(e, TIENDA)

    sembrar(e, [("Refresco", 10, 100, 0, 0)])
    await e.escribir(TIENDA, "/pedidos")
    nuevos = e.mensajes(TIENDA)[previos + len(antes):]
    assert nuevos[0]["text"] == "¿Quieres ver qué has recibido en los últimos 30 días?"
    assert [b["text"] for f in nuevos[0]["reply_markup"]["inline_keyboard"] for b in f] == ["Ver lo que he recibido"]
    assert e.boton(TIENDA, "recibido") == "recibido"
    assert [m["text"] for m in nuevos[1:]] == antes


async def test_la_tienda_ve_lo_que_llego_lo_que_falto_y_lo_que_se_dano(mundo):
    e = mundo
    sembrar(e, [("Refresco", 20, 100, 2, 0), ("Agua & <b>más", 5, 100, 0, 1)])
    sembrar(e, [("Refresco", 20, 100, 0, 0)], estado="ACEPTADO", hace=29 * DIA)
    sembrar(e, [("Refresco", 99, 100, 9, 9)], hace=31 * DIA)
    await e.tocar(TIENDA, "recibido")
    assert e.ultimo(TIENDA) == (
        "<b>Lo que has recibido de Distribuidora Sol</b>\n"
        "Pedidos que aceptaste, de los últimos 30 días: 2.\n"
        "• Refresco: llegaron 38 · faltaron 2\n"
        "• Agua &amp; &lt;b&gt;más: llegaron 4 · 1 dañada\n"
        "Es lo que llegó, no lo que te queda en la tienda.")


async def test_el_historial_cuida_el_singular(mundo):
    e = mundo
    sembrar(e, [("Refresco", 3, 100, 1, 1)])
    await e.tocar(TIENDA, "recibido")
    assert "Pedido que aceptaste, de los últimos 30 días: 1." in e.ultimo(TIENDA)
    assert "• Refresco: llegó 1 · faltó 1 · 1 dañada" in e.ultimo(TIENDA)


async def test_sin_historial_la_tienda_lo_dice_y_un_ajeno_tambien(mundo):
    e = mundo
    await e.tocar(TIENDA, "recibido")
    await e.tocar(AJENO, "recibido")
    assert e.ultimo(TIENDA) == e.ultimo(AJENO) == "Todavía no tienes pedidos recibidos en los últimos 30 días."


async def test_una_tienda_con_dos_proveedores_ve_dos_mensajes_y_cada_proveedor_solo_lo_suyo(mundo):
    e = mundo
    con = conectar(e.ruta_bd)
    try:
        con.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (2, 'Luna', 1, 0)")
        otra = con.execute("INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (2, 'Tiendita Luna', '5512345678')").lastrowid
    finally:
        con.close()
    sembrar(e, [("Refresco", 1, 100, 0, 0)])
    sembrar(e, [("Galletas", 2, 100, 0, 0)], proveedor=2, tienda=otra)
    inicio = len(e.mensajes(TIENDA))
    await e.tocar(TIENDA, "recibido")
    sol, luna = [m["text"] for m in e.mensajes(TIENDA)[inicio:]]
    assert "Distribuidora Sol" in sol and "Refresco" in sol and "Galletas" not in sol
    assert "Luna" in luna and "Galletas" in luna and "Refresco" not in luna
    await e.tocar(PROVEEDOR, "tiendas")
    assert "Galletas" not in e.ultimo(PROVEEDOR) and "Luna" not in e.ultimo(PROVEEDOR)


# --- Lo que piden mis tiendas ---

async def test_resumen_ofrece_la_lista_solo_si_hay_tiendas_con_pedidos(mundo):
    e = mundo
    await e.escribir(PROVEEDOR, "/resumen")
    assert "reply_markup" not in e.mensajes(PROVEEDOR)[-1]
    sembrar(e, [("Refresco", 1, 100, 0, 0)])
    await e.escribir(PROVEEDOR, "/resumen")
    ultimo = e.mensajes(PROVEEDOR)[-1]
    assert ultimo["text"].startswith("<b>Tu resumen de hoy</b>")
    assert [b["text"] for f in ultimo["reply_markup"]["inline_keyboard"] for b in f] == ["Lo que piden mis tiendas"]


async def test_el_proveedor_ve_la_lista_y_el_detalle_con_la_ultima_vez(mundo):
    e = mundo
    e.sql("UPDATE pedidos SET estado='CANCELADO'")  # el A-1 recién subido no es de este caso
    sembrar(e, [("Refresco", 10, 1550, 0, 0), ("Agua", 3, 800, 0, 0)], hace=8 * DIA)
    sembrar(e, [("Refresco", 4, 1600, 0, 0)], estado="ACEPTADO", hace=2 * DIA)
    sembrar(e, [("Refresco", 99, 1600, 0, 0)], estado="ACEPTADO", hace=31 * DIA)
    await e.tocar(PROVEEDOR, "tiendas")
    assert e.ultimo(PROVEEDOR) == (
        "<b>Lo que piden tus tiendas</b>\nÚltimos 30 días. Primero, las que llevan más tiempo sin pedir:\n"
        "• Abarrotes Lupita: último pedido hace 2 días\nToca una para ver qué pide más.")
    tienda = e.sql("SELECT id FROM tiendas")[0][0]
    assert e.boton(PROVEEDOR, "pide:") == f"pide:{tienda}"
    await e.tocar(PROVEEDOR, f"pide:{tienda}")
    assert e.ultimo(PROVEEDOR) == (
        "<b>Lo que más pide Abarrotes Lupita</b>\nÚltimos 30 días. Último pedido: hace 2 días.\n"
        "• Refresco: 14 en 2 pedidos. La última vez, 4 a $16.00\n"
        "• Agua: 3 en 1 pedido. La última vez, 3 a $8.00\n"
        "Si le preguntas, le propongo las piezas y precios de la última vez: $88.00 en total."
        " Van hasta 10 artículos que quepan en un cobro.\nSi un precio ya cambió, mejor sube tu Excel.")
    assert e.boton(PROVEEDOR, "preguntar:") == f"preguntar:{tienda}"


async def test_sin_tiendas_con_pedidos_la_lista_lo_dice(mundo):
    e = mundo
    await e.tocar(PROVEEDOR, "tiendas")
    assert e.ultimo(PROVEEDOR) == "Ninguna tienda ha aceptado pedidos en los últimos 30 días."


@pytest.mark.parametrize("quien", [AJENO, REPARTIDOR, TIENDA])
async def test_solo_el_proveedor_ve_lo_que_piden_sus_tiendas(mundo, quien):
    e = mundo
    sembrar(e, [("Refresco", 1, 100, 0, 0)])
    tienda = e.sql("SELECT id FROM tiendas")[0][0]
    for dato in (f"pide:{tienda}", "pide:9999", "tiendas"):
        await e.tocar(quien, dato)
        assert e.ultimo(quien) == SIN_PERMISO


async def test_otro_proveedor_no_ve_la_tienda_ni_se_distingue_de_una_que_no_existe(mundo):
    e = mundo
    sembrar(e, [("Refresco", 1, 100, 0, 0)])
    tienda = e.sql("SELECT id FROM tiendas")[0][0]
    con = conectar(e.ruta_bd)
    try:
        con.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (2, 'Luna', 1, 0)")
        con.execute("INSERT INTO usuarios (telegram_user_id, chat_id, nombre, actualizado_en) VALUES (301, 301, 'L', 0)")
        con.execute("INSERT INTO miembros VALUES (2, 301, 'PROVEEDOR')")
    finally:
        con.close()
    await e.tocar(301, f"pide:{tienda}")
    ajena = e.ultimo(301)
    await e.tocar(301, "pide:9999")
    assert ajena == e.ultimo(301) == SIN_PERMISO
    await e.tocar(301, "tiendas")
    assert e.ultimo(301) == textos.SIN_TIENDAS


async def test_un_articulo_que_pasaria_el_maximo_no_se_muestra_y_sin_ninguno_lo_dice(mundo):
    e = mundo
    # El máximo de la escena es $10,000.00 (1000000 centavos).
    sembrar(e, [("Carisimo", 100, 20000, 0, 0), ("Barato", 1, 100, 0, 0)])
    tienda = e.sql("SELECT id FROM tiendas")[0][0]
    await e.tocar(PROVEEDOR, f"pide:{tienda}")
    assert "Barato" in e.ultimo(PROVEEDOR) and "Carisimo" not in e.ultimo(PROVEEDOR)


async def test_si_ningun_articulo_cabe_en_un_cobro_el_detalle_lo_dice(mundo):
    e = mundo
    sembrar(e, [("Carisimo", 100, 20000, 0, 0)])
    await e.tocar(PROVEEDOR, f"pide:{e.sql('SELECT id FROM tiendas')[0][0]}")
    assert e.ultimo(PROVEEDOR) == "No hay artículos que le pueda proponer a Abarrotes Lupita."


# --- Tamaño y HTML ---

async def test_con_40_articulos_y_40_tiendas_de_nombres_largos_cada_mensaje_cabe_y_dice_cuantos_faltan(mundo):
    e = mundo
    feo = '<b>&"' * 60  # 300 caracteres
    sembrar(e, [(f"{n:02d}{feo}", n + 1, 100, 0, 0) for n in range(40)])
    con = conectar(e.ruta_bd)
    try:
        for n in range(40):
            tienda = con.execute("INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (1,?,?)",
                                 (f"{n:02d}{feo}", f"55100000{n:02d}")).lastrowid
            sembrar(e, [("Refresco", 1, 100, 0, 0)], tienda=tienda, hace=(n + 1) * 3600)
    finally:
        con.close()
    await e.tocar(TIENDA, "recibido")
    recibido = e.ultimo(TIENDA)
    await e.tocar(PROVEEDOR, "tiendas")
    lista = e.ultimo(PROVEEDOR)
    botones = [b["text"] for f in e.mensajes(PROVEEDOR)[-1]["reply_markup"]["inline_keyboard"] for b in f]
    await e.tocar(PROVEEDOR, f"pide:{e.sql('SELECT id FROM tiendas ORDER BY id')[0][0]}")
    for t in (recibido, lista, e.ultimo(PROVEEDOR)):
        visible = _Visible(t)
        assert len(visible.texto) < 4096 and visible.aperturas == 1
        assert max(len(l) for l in visible.texto.split("\n") if l.startswith("•")) < 120  # los nombres de 300 caracteres salen cortados
    assert "…y 30 artículos más." in recibido and "…y 31 tiendas más." in lista
    assert len(botones) == 10 and max(len(b) for b in botones) <= 40


# --- Botones mal formados y palabras ---

@pytest.mark.parametrize("dato", ["recibido:1", "tiendas:1", "pide", "pide:1:2"])
async def test_un_boton_con_numeros_de_mas_o_de_menos_no_hace_nada_ni_deja_un_error(mundo, caplog, dato):
    e = mundo
    sembrar(e, [("Refresco", 1, 100, 0, 0)])
    antes = len(e.tg.llamadas)
    with caplog.at_level(logging.WARNING):
        await e.tocar(PROVEEDOR, dato)
    assert [m for m, _ in e.tg.llamadas[antes:] if m.startswith(("send", "edit"))] == []
    assert caplog.records == []


async def test_ningun_texto_habla_de_inventario_o_existencias(mundo):
    e = mundo
    sembrar(e, [("Refresco", 3, 100, 1, 0)])
    await e.tocar(TIENDA, "recibido")
    await e.escribir(TIENDA, "/pedidos")
    await e.escribir(PROVEEDOR, "/resumen")
    await e.tocar(PROVEEDOR, "tiendas")
    await e.tocar(PROVEEDOR, f"pide:{e.sql('SELECT id FROM tiendas')[0][0]}")
    for uid in (TIENDA, PROVEEDOR):
        for m in e.mensajes(uid):
            assert not re.search(r"inventario|existencias", m["text"], re.I)


# --- Demo ---

async def test_en_la_demo_cada_mensaje_del_historial_lleva_un_solo_rotulo_y_nadie_ve_lo_de_otra_persona(escena):
    e = escena
    await _entrar(e)
    await _entregar_8_5_3(e)
    await e.tocar(JURADO, e.boton(JURADO, "aceptar:"))
    e.cobros.simular_pago(e.cobros.ultimo_cobro(e.pedido()["id"]).id)
    await e.avisos()

    await e.escribir(JURADO, "/pedidos")
    assert e.mensajes(JURADO)[-2]["text"] == f"<b>Como tienda</b>\n{textos.RECIBIDO_ENTRADA}"
    await e.tocar(JURADO, "recibido")
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\n<b>Lo que has recibido de cheKalo demo</b>")
    assert "• Refresco: llegaron 8 · faltaron 2" in e.ultimo(JURADO)
    await e.escribir(JURADO, "/resumen")
    assert e.boton(JURADO, "tiendas") == "tiendas"
    await e.tocar(JURADO, "tiendas")
    assert e.ultimo(JURADO).startswith("<b>Como proveedor</b>\n<b>Lo que piden tus tiendas</b>")
    await e.tocar(JURADO, e.boton(JURADO, "pide:"))
    assert e.ultimo(JURADO).startswith("<b>Como proveedor</b>\n<b>Lo que más pide Tienda demo</b>")
    for m in e.mensajes(JURADO)[-4:]:
        assert m["text"].count("<b>Como ") == 1

    await _entrar(e, OTRO, TEL_OTRO)
    for uid_dato in ("recibido", "tiendas"):
        await e.tocar(OTRO, uid_dato)
    assert "Refresco: llegaron 8" not in "".join(m["text"] for m in e.mensajes(OTRO))
    tienda_de_jurado = e.sql("SELECT id FROM tiendas WHERE telefono='5599990001'")[0][0]
    await e.tocar(OTRO, f"pide:{tienda_de_jurado}")
    assert e.ultimo(OTRO) == SIN_PERMISO


# --- El recordatorio ---

async def _preguntado(e):
    """La tienda ya aceptó pedidos, el proveedor le preguntó y el aviso llegó."""
    sembrar(e, [("Refresco", 10, 1550, 0, 0), ("Agua", 3, 800, 0, 0)])
    tienda = e.sql("SELECT id FROM tiendas")[0][0]
    await e.tocar(PROVEEDOR, f"preguntar:{tienda}")
    await e.avisos()
    return tienda


def _folios(e):
    return e.sql("SELECT folio FROM pedidos WHERE folio LIKE 'R-%'")


def _llamadas(e, metodo):
    return [p for m, p in e.tg.llamadas if m == metodo]


async def test_el_proveedor_pregunta_y_la_tienda_recibe_la_pregunta_con_dos_botones(mundo):
    e = mundo
    await _preguntado(e)
    assert e.ultimo(PROVEEDOR) == "Listo. Le pregunté a Abarrotes Lupita. Si dice que sí, te llega el pedido."
    assert e.ultimo(TIENDA) == (
        "<b>¿Quieres lo mismo?</b>\nDistribuidora Sol te pregunta si te manda lo que más pides:\n"
        "• Refresco: 10 a $15.50\n• Agua: 3 a $8.00\nSi llega todo, serían $179.00. Solo pagas lo que llegue.")
    botones = [(b["text"], b["callback_data"]) for f in e.mensajes(TIENDA)[-1]["reply_markup"]["inline_keyboard"] for b in f]
    assert botones == [("Sí, mándame lo mismo", "otrosi:1"), ("Ahora no", "otrono:1")]
    assert e.mensajes(AJENO) == [] and "Lo que" not in e.ultimo(REPARTIDOR)


async def test_el_si_crea_el_pedido_que_llega_a_quien_reparte_y_sigue_el_flujo_normal_hasta_el_pago(mundo):
    e = mundo
    await _preguntado(e)
    await e.tocar(TIENDA, "otrosi:1")
    ediciones = _llamadas(e, "editMessageText")
    assert ediciones[-1]["text"] == ("Listo. Le avisé a tu proveedor. Pediste:\n• Refresco: 10\n• Agua: 3\n"
                                     "Es el pedido R-1. Solo pagas lo que llegue.")
    assert "reply_markup" not in ediciones[-1]  # la pregunta ya no tiene botones
    nuevo = e.pedido()
    assert (nuevo["folio"], nuevo["estado"], nuevo["repartidor_id"]) == ("R-1", "PENDIENTE", None)
    assert e.sql("SELECT articulo, cantidad, precio_centavos FROM pedido_lineas WHERE pedido_id=? ORDER BY id",
                 nuevo["id"]) == [("Refresco", 10, 1550), ("Agua", 3, 800)]

    await e.avisos()
    for uid in (REPARTIDOR, PROVEEDOR):
        assert e.ultimo(uid) == (
            "<b>Abarrotes Lupita quiere lo mismo</b>\n• Refresco: 10\n• Agua: 3\nEs el pedido R-1. Ábrelo cuando lo"
            " entregues; también está en /entregas. Si ya lo tenías en tu Excel, cancela uno de los dos con /cancelar.")
        assert e.boton(uid, "abrir:") == f"abrir:{nuevo['id']}"
    assert "quiere lo mismo" not in e.ultimo(TIENDA)

    listo_para_cobrar(e)
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "abrir:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "completa:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "confirmar:"))
    await e.avisos()
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    e.cobros.simular_pago(e.cobros.ultimo_cobro(nuevo["id"]).id)
    await e.avisos()
    assert e.pedido()["estado"] == "PAGADO" and "quedó pagado ($179.00)" in e.ultimo(TIENDA)


async def test_un_doble_toque_deja_una_pregunta_y_un_pedido_y_conserva_la_confirmacion(mundo):
    e = mundo
    tienda = await _preguntado(e)
    await e.tocar(PROVEEDOR, f"preguntar:{tienda}")
    assert e.ultimo(PROVEEDOR).startswith("Ya le preguntaste a Abarrotes Lupita hace poco.")
    assert e.ultimo(PROVEEDOR).endswith("espera 7 días entre una pregunta y otra.")
    await e.avisos()
    assert len([m for m in e.mensajes(TIENDA) if "¿Quieres lo mismo?" in m["text"]]) == 1

    await e.tocar(TIENDA, "otrosi:1")
    ediciones = len(_llamadas(e, "editMessageText"))
    await e.tocar(TIENDA, "otrosi:1")
    assert e.ultimo(TIENDA) == "Ya lo habías pedido. Es el pedido R-1 y está por entregar."
    assert len(_llamadas(e, "editMessageText")) == ediciones  # la repetida no borra la confirmación
    await e.avisos()
    assert len(_folios(e)) == 1
    assert len([m for m in e.mensajes(REPARTIDOR) if "quiere lo mismo" in m["text"]]) == 1


async def test_despues_de_ahora_no_o_con_la_pregunta_vencida_el_si_no_crea_nada(mundo):
    e = mundo
    await _preguntado(e)
    await e.tocar(TIENDA, "otrono:1")
    assert _llamadas(e, "editMessageText")[-1]["text"] == "Listo. No pedí nada."
    await e.tocar(TIENDA, "otrosi:1")
    assert e.ultimo(TIENDA) == "Ya habías contestado que ahora no. Si lo necesitas, díselo a tu proveedor."
    assert _folios(e) == []

    e.sql("UPDATE recordatorios SET respuesta=NULL, creado_en=creado_en-?", 8 * DIA)
    await e.tocar(TIENDA, "otrosi:1")
    assert e.ultimo(TIENDA) == "Esta pregunta ya venció. Si lo necesitas, díselo a tu proveedor."
    assert _folios(e) == []


@pytest.mark.parametrize("quien", [AJENO, REPARTIDOR, PROVEEDOR])
async def test_solo_la_tienda_contesta_y_nada_cambia(mundo, quien):
    e = mundo
    await _preguntado(e)
    antes = (e.sql("SELECT * FROM recordatorios"), e.sql("SELECT COUNT(*) FROM pedidos"), len(e.mensajes(TIENDA)))
    for dato in ("otrosi:1", "otrono:1", "otrosi:999"):
        await e.tocar(quien, dato)
        assert e.ultimo(quien) == SIN_PERMISO
    assert (e.sql("SELECT * FROM recordatorios"), e.sql("SELECT COUNT(*) FROM pedidos"), len(e.mensajes(TIENDA))) == antes


async def test_otra_tienda_no_contesta_la_pregunta_de_la_primera(mundo):
    e = mundo
    await _preguntado(e)
    otra = 305
    con = conectar(e.ruta_bd)
    try:
        con.execute("INSERT INTO usuarios (telegram_user_id, chat_id, nombre, telefono, actualizado_en)"
                    " VALUES (?,?,'Otra','5599998888',0)", (otra, otra))
        con.execute("INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (1, 'Otra tienda', '5599998888')")
    finally:
        con.close()
    for dato in ("otrosi:1", "otrono:1"):
        await e.tocar(otra, dato)
        assert e.ultimo(otra) == SIN_PERMISO
    assert e.sql("SELECT respuesta FROM recordatorios") == [(None,)] and _folios(e) == []


@pytest.mark.parametrize("quien", [REPARTIDOR, TIENDA, AJENO])
async def test_solo_el_proveedor_pregunta(mundo, quien):
    e = mundo
    sembrar(e, [("Refresco", 1, 100, 0, 0)])
    await e.tocar(quien, f"preguntar:{e.sql('SELECT id FROM tiendas')[0][0]}")
    assert e.ultimo(quien) == SIN_PERMISO and e.sql("SELECT COUNT(*) FROM recordatorios") == [(0,)]


async def test_sin_bot_sin_piezas_y_en_espera_se_le_dice_al_proveedor_y_no_queda_nada(mundo):
    e = mundo
    sembrar(e, [("Carisimo", 100, 20000, 0, 0)])
    tienda = e.sql("SELECT id FROM tiendas")[0][0]
    await e.tocar(PROVEEDOR, f"preguntar:{tienda}")
    assert e.ultimo(PROVEEDOR) == "No hay artículos que le pueda proponer a Abarrotes Lupita."
    con = conectar(e.ruta_bd)
    try:
        con.execute("UPDATE usuarios SET telefono=NULL WHERE telegram_user_id=?", (TIENDA,))
    finally:
        con.close()
    await e.tocar(PROVEEDOR, f"preguntar:{tienda}")
    assert e.ultimo(PROVEEDOR) == ("Abarrotes Lupita todavía no entra a este chat, así que no le puedo preguntar."
                                   " Mándale este enlace: https://t.me/chekalo_bot?start=tienda")
    assert e.sql("SELECT COUNT(*) FROM recordatorios") == [(0,)] and e.sql("SELECT COUNT(*) FROM eventos WHERE tipo='PEDIDO_OBJETADO'") == [(0,)]


async def test_el_aviso_se_descarta_si_la_pregunta_ya_se_contesto_o_el_pedido_ya_no_esta_pendiente(mundo):
    e = mundo
    sembrar(e, [("Refresco", 10, 1550, 0, 0)])
    tienda = e.sql("SELECT id FROM tiendas")[0][0]
    await e.tocar(PROVEEDOR, f"preguntar:{tienda}")
    await e.tocar(TIENDA, "otrosi:1")  # contesta antes de que salga el aviso de la pregunta
    con = conectar(e.ruta_bd)
    try:
        con.execute("UPDATE pedidos SET estado='CANCELADO' WHERE folio='R-1'")
    finally:
        con.close()
    antes = len(e.mensajes(TIENDA)), len(e.mensajes(REPARTIDOR))
    await e.avisos()
    assert (len(e.mensajes(TIENDA)), len(e.mensajes(REPARTIDOR))) == antes
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE entregado_en IS NULL") == [(0,)]


async def test_los_avisos_llegan_con_un_bot_nuevo_y_se_reintentan_tras_un_error_de_red(mundo, monkeypatch):
    e = mundo
    sembrar(e, [("Refresco", 10, 1550, 0, 0)])
    await e.tocar(PROVEEDOR, f"preguntar:{e.sql('SELECT id FROM tiendas')[0][0]}")
    await e.arrancar()  # reinicio: el bot nuevo nace después del evento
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
    e.sql("UPDATE eventos SET proximo_intento_en=0")
    await e.avisos()
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE entregado_en IS NULL") == [(0,)]
    assert "¿Quieres lo mismo?" in e.ultimo(TIENDA)
    await e.tocar(TIENDA, "otrosi:1")
    await e.arrancar()
    await e.avisos()
    assert "quiere lo mismo" in e.ultimo(REPARTIDOR) and e.sql("SELECT COUNT(*) FROM recordatorios") == [(1,)]
    assert len(_folios(e)) == 1


async def test_sin_la_tabla_de_recordatorios_el_aviso_de_pago_llega_igual(mundo):
    e = mundo
    listo_para_cobrar(e)
    await e.escribir(REPARTIDOR, "/entregas")
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "abrir:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "completa:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "confirmar:"))
    await e.avisos()
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    con = conectar(e.ruta_bd)
    try:
        con.execute("DROP TABLE recordatorios")
    finally:
        con.close()
    pid = e.pedido()["id"]
    e.cobros.simular_pago(e.cobros.ultimo_cobro(pid).id)
    await e.avisos()
    for uid in (TIENDA, PROVEEDOR, REPARTIDOR):
        assert len([m for m in e.mensajes(uid) if "quedó pagado" in m["text"]]) == 1


async def test_ningun_mensaje_ni_registro_del_recordatorio_lleva_un_telefono(mundo, caplog):
    e = mundo
    with caplog.at_level(logging.DEBUG):
        await _preguntado(e)
        await e.tocar(TIENDA, "otrosi:1")
        await e.avisos()
        await e.tocar(PROVEEDOR, f"preguntar:{e.sql('SELECT id FROM tiendas')[0][0]}")
    for uid in (TIENDA, REPARTIDOR, PROVEEDOR):
        for m in e.mensajes(uid):
            assert not re.search(r"\d{8,}", m["text"]), m["text"]
    assert e.sql("SELECT COUNT(*) FROM eventos WHERE datos LIKE '%5512345678%'") == [(0,)]
    assert "5512345678" not in caplog.text
    assert e.mensajes(AJENO) == []


# --- Recordatorio en la demo ---

async def _demo_pagada(e, uid=JURADO, telefono=TEL_JURADO):
    await _entrar(e, uid, telefono)
    await _entregar_8_5_3(e, uid)
    await e.tocar(uid, e.boton(uid, "aceptar:"))
    e.cobros.simular_pago(e.cobros.ultimo_cobro(e.pedido()["id"]).id)
    await e.avisos()


def _un_solo_rotulo(e, uid, desde=0):
    for m in e.mensajes(uid)[desde:]:
        assert m["text"].startswith(("<b>Como repartidor</b>", "<b>Como tienda</b>", "<b>Como proveedor</b>")), m["text"]
        assert m["text"].count("<b>Como ") == 1, m["text"]


async def test_demo_completa_con_una_persona_paga_pregunta_contesta_y_abre_el_pedido(escena):
    e = escena
    await _demo_pagada(e)
    desde = len(e.mensajes(JURADO))
    await e.escribir(JURADO, "/pedidos")
    await e.tocar(JURADO, "recibido")
    await e.escribir(JURADO, "/resumen")
    await e.tocar(JURADO, "tiendas")
    await e.tocar(JURADO, e.boton(JURADO, "pide:"))
    assert e.ultimo(JURADO).count("$0.19 en total") == 1
    await e.tocar(JURADO, e.boton(JURADO, "preguntar:"))
    assert e.ultimo(JURADO) == ("<b>Como proveedor</b>\nListo. Le pregunté a Tienda demo. Si dice que sí, te llega el pedido."
                                " Ahora te llega la pregunta como tienda.")
    await e.tocar(JURADO, e.boton(JURADO, "preguntar:"))
    assert e.ultimo(JURADO) == ("<b>Como proveedor</b>\nYa le preguntaste. Contesta primero la pregunta que te llegó"
                                " como tienda.")
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\n<b>¿Quieres lo mismo?</b>")
    assert "• Refresco: 10 a $0.01" in e.ultimo(JURADO) and "serían $0.19" in e.ultimo(JURADO)
    await e.tocar(JURADO, e.boton(JURADO, "otrosi:"))
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\nListo. Le avisé a tu proveedor. Pediste:")
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como repartidor</b>\n<b>Tienda demo quiere lo mismo</b>")
    nuevo = e.pedido()
    assert (nuevo["folio"], nuevo["estado"], nuevo["repartidor_id"]) == ("R-1", "PENDIENTE", JURADO)
    await e.tocar(JURADO, e.boton(JURADO, "abrir:"))
    assert e.ultimo(JURADO).startswith("<b>Como repartidor</b>\n<b>Pedido R-1</b>")
    _un_solo_rotulo(e, JURADO, desde)


async def test_en_la_demo_nadie_ve_ni_contesta_la_pregunta_de_otra_persona(escena):
    e = escena
    await _demo_pagada(e)
    await e.escribir(JURADO, "/resumen")
    await e.tocar(JURADO, "tiendas")
    await e.tocar(JURADO, e.boton(JURADO, "pide:"))
    await e.tocar(JURADO, e.boton(JURADO, "preguntar:"))
    await e.avisos()
    tienda = e.sql("SELECT id FROM tiendas WHERE telefono='5599990001'")[0][0]

    await _entrar(e, OTRO, TEL_OTRO)
    await e.avisos()
    for dato in ("otrosi:1", "otrono:1", f"preguntar:{tienda}"):
        await e.tocar(OTRO, dato)
        assert e.ultimo(OTRO) == SIN_PERMISO
    assert all("quieres lo mismo" not in m["text"].lower() for m in e.mensajes(OTRO))
    assert e.sql("SELECT respuesta FROM recordatorios") == [(None,)]

    # el número pasa a otra cuenta: esa cuenta no ve el historial ni contesta lo anterior
    await e.contacto(OTRO, OTRO, TEL_JURADO)
    for dato in ("otrosi:1", "recibido"):
        await e.tocar(OTRO, dato)
    assert e.ultimo(OTRO) == f"<b>Como tienda</b>\n{textos.SIN_RECIBIDO}"
    assert e.sql("SELECT respuesta FROM recordatorios") == [(None,)]


async def test_el_demo_reutiliza_su_pendiente_huerfano_y_no_abre_el_pedido_de_un_recordatorio(escena):
    e = escena
    await _demo_pagada(e)
    await e.escribir(JURADO, "/resumen")
    await e.tocar(JURADO, "tiendas")
    await e.tocar(JURADO, e.boton(JURADO, "pide:"))
    await e.tocar(JURADO, e.boton(JURADO, "preguntar:"))  # una pregunta sin responder
    await e.avisos()
    await e.escribir(JURADO, "/demo")
    huerfano = e.pedido()["id"]
    e.sql("UPDATE pedidos SET estado='PENDIENTE' WHERE id=?", huerfano)  # quedó sin abrirse
    total = e.sql("SELECT COUNT(*) FROM pedidos")
    await e.escribir(JURADO, "/demo")
    assert e.sql("SELECT COUNT(*) FROM pedidos") == total and e.pedido()["id"] == huerfano

    await e.tocar(JURADO, "otrono:1")  # una con «Ahora no»: sigue igual
    e.sql("UPDATE pedidos SET estado='PENDIENTE' WHERE id=?", huerfano)
    await e.escribir(JURADO, "/demo")
    assert e.sql("SELECT COUNT(*) FROM pedidos") == total and e.pedido()["id"] == huerfano

    e.sql("UPDATE pedidos SET estado='CANCELADO' WHERE id=?", huerfano)
    await e.tocar(JURADO, e.boton(JURADO, "preguntar:"))
    await e.avisos()
    await e.tocar(JURADO, e.boton(JURADO, "otrosi:"))  # un R-n PENDIENTE
    (r_n,) = e.sql("SELECT id FROM pedidos WHERE folio LIKE 'R-%'")
    await e.escribir(JURADO, "/demo")
    nuevo = e.pedido()
    assert nuevo["id"] != r_n[0] and nuevo["folio"].startswith("DEMO-") and "Total: $0.19" in e.ultimo(JURADO)
    assert e.sql("SELECT estado FROM pedidos WHERE id=?", r_n[0]) == [("PENDIENTE",)]


async def test_en_la_demo_con_10_pedidos_en_24_horas_el_si_responde_el_limite_y_no_crea_nada(escena):
    e = escena
    await _demo_pagada(e)
    await e.escribir(JURADO, "/resumen")
    await e.tocar(JURADO, "tiendas")
    await e.tocar(JURADO, e.boton(JURADO, "pide:"))
    await e.tocar(JURADO, e.boton(JURADO, "preguntar:"))
    await e.avisos()
    modelo = e.pedido()["id"]
    for n in range(10):
        e.sql("INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en, actualizado_en)"
              " SELECT proveedor_id, tienda_id, 'X-' || ?, repartidor_id, creado_en, creado_en FROM pedidos WHERE id=?",
              n, modelo)
    antes = e.sql("SELECT COUNT(*) FROM pedidos")
    await e.tocar(JURADO, e.boton(JURADO, "otrosi:"))
    assert e.ultimo(JURADO).startswith("<b>Como repartidor</b>\nYa creaste muchos pedidos de ejemplo hoy.")
    assert e.ultimo(JURADO).count("<b>Como ") == 1
    assert e.sql("SELECT COUNT(*) FROM pedidos") == antes and e.sql("SELECT respuesta FROM recordatorios") == [(None,)]


async def _preguntar_en_demo(e, uid):
    await e.escribir(uid, "/resumen")
    for boton in ("tiendas", "pide:", "preguntar:"):
        await e.tocar(uid, e.boton(uid, boton))


async def test_demo_si_el_telefono_cambia_de_cuenta_la_pregunta_no_le_llega_a_la_otra(escena):
    e = escena
    await _demo_pagada(e)
    await _preguntar_en_demo(e, JURADO)
    await _entrar(e, OTRO, TEL_JURADO)  # antes de que salga el aviso
    await e.avisos()
    assert not [m for m in e.mensajes(OTRO) if "Quieres lo mismo" in m["text"]]


async def test_demo_la_pregunta_sin_contestar_de_otra_cuenta_no_bloquea(escena):
    e = escena
    await _demo_pagada(e)
    await _preguntar_en_demo(e, JURADO)
    await e.avisos()
    await _demo_pagada(e, OTRO, TEL_JURADO)
    await _preguntar_en_demo(e, OTRO)
    assert "Listo. Le pregunté" in e.ultimo(OTRO)
    await e.avisos()
    await e.tocar(OTRO, e.boton(OTRO, "otrosi:"))
    assert e.pedido()["repartidor_id"] == OTRO
