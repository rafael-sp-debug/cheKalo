"""Historial y lo que más pide cada tienda, desde el chat y con botones reales."""
import logging
import re
import time
from html.parser import HTMLParser

import pytest

from chekalo.bot import textos
from chekalo.db import conectar
from chekalo.pedidos import servicio  # noqa: F401  (registra sus subclases de ErrorCheKalo)
from tests.bot.conftest import AJENO, PROVEEDOR, REPARTIDOR, TIENDA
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
        "• Agua: 3 en 1 pedido. La última vez, 3 a $8.00")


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
        assert max(map(len, visible.texto.split("\n"))) < 120  # los nombres de 300 caracteres salen cortados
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
