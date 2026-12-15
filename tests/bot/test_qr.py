"""Pagar con QR, código del cobro, enlace al comprobante y /resumen desde el chat."""
import asyncio
import dataclasses
import re

import pytest
from telegram.ext import Updater

from chekalo import contrato as c
from chekalo.bot import avisos, textos
from chekalo.db import conectar
from tests.bot.conftest import AJENO, PROVEEDOR, REPARTIDOR, TIENDA, listo_para_cobrar

pytestmark = pytest.mark.filterwarnings("ignore:Tasks created via:UserWarning")
JURADO, OTRO = 201, 202


@pytest.fixture
async def entregado(mundo):
    """El pedido A-1 ($91.00) espera a que la tienda lo acepte."""
    e = mundo
    listo_para_cobrar(e)
    await e.escribir(REPARTIDOR, "/entregas")
    for boton in ("abrir:", "completa:", "confirmar:"):
        await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, boton))
    await e.avisos()
    return e


def _cobros(e):
    return e.sql("SELECT estado FROM cobros WHERE tipo='PEDIDO' ORDER BY id")


def _vencer_codigo(e):
    """Pasa `vence_en`, pero el conciliador todavía no lo marca VENCIDO."""
    con = conectar(e.ruta_bd)
    try:
        con.execute("UPDATE cobros SET vence_en=1 WHERE estado='INCIERTO'")
    finally:
        con.close()


async def test_aceptar_con_qr_manda_la_foto_y_otro_toque_la_reenvia(entregado):
    e = entregado
    boton = e.boton(TIENDA, "aceptarqr:")
    await e.tocar(TIENDA, boton)
    (imagen, texto), = e.imagenes(TIENDA)
    assert imagen == e.sql("SELECT imagen FROM cobros_qr")[0][0]
    assert "$91.00" in texto and "A-1" in texto and f"código {e.codigo()}." in texto
    assert re.search(r"Te quedan [56] minutos", texto) and "una sola vez" in texto
    assert e.cobros.envios == 0 and e.pedido()["estado"] == "ACEPTADO"

    await e.tocar(TIENDA, boton)
    await e.tocar(TIENDA, f"qr:{e.pedido()['id']}")
    await e.escribir(TIENDA, "/pedidos")
    assert [i for i, _ in e.imagenes(TIENDA)] == [imagen] * 4
    assert e.cobros.codigos_qr == 1 and e.cobros.envios == 0 and _cobros(e) == [("INCIERTO",)]


async def test_doble_toque_a_la_vez_crea_un_solo_codigo(entregado):
    e = entregado
    boton = e.boton(TIENDA, "aceptarqr:")
    await e.tocar(TIENDA, boton, esperar=False)
    await e.tocar(TIENDA, boton, esperar=False)
    await e.esperar()
    assert len(_cobros(e)) == 1 and len({i for i, _ in e.imagenes(TIENDA)}) == 1


async def test_pedir_qr_mientras_otro_toque_lo_crea_pide_esperar(entregado):
    e = entregado
    e.cobros.resultado = c.EstadoCobro.CREADO
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    await e.tocar(TIENDA, f"qr:{e.pedido()['id']}")
    assert e.ultimo(TIENDA) == textos.QR_PREPARANDO and e.imagenes(TIENDA) == []


async def test_con_un_push_vivo_pedir_qr_explica_la_espera(entregado):
    e = entregado
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    await e.tocar(TIENDA, f"qr:{e.pedido()['id']}")
    assert "el cobro de $91.00" in e.ultimo(TIENDA) and textos.QR_ESPERA in e.ultimo(TIENDA)
    assert e.imagenes(TIENDA) == [] and e.cobros.envios == 1 and _cobros(e) == [("ENVIADO",)]


async def test_con_un_qr_vivo_pedir_push_explica_por_que_llega_la_foto(entregado):
    e = entregado
    aceptar = e.boton(TIENDA, "aceptar:")
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptarqr:"))
    for boton in (aceptar, f"cobrar:{e.pedido()['id']}"):
        await e.tocar(TIENDA, boton)
        assert textos.QR_VIGENTE in e.imagenes(TIENDA)[-1][1]
    await e.escribir(TIENDA, "/pedidos")  # nadie pidió un push: sobra la explicación
    assert [textos.QR_VIGENTE in t for _, t in e.imagenes(TIENDA)] == [False, True, True, False]
    assert e.cobros.envios == 0 and _cobros(e) == [("INCIERTO",)]


@pytest.mark.parametrize("error,dudoso", [("CREATE_CODI_PN_ERROR", True), ("INVALID_STATE", False)])
async def test_un_rechazo_dudoso_no_asegura_que_el_cobro_no_salio(entregado, monkeypatch, error, dudoso):
    e = entregado
    e.cobros.resultado = c.EstadoCobro.FALLIDO
    real = e.cobros.cobrar_pedido

    async def con_error(pedido_id, solicitado_por):
        return dataclasses.replace(await real(pedido_id, solicitado_por), error_codigo=error)

    monkeypatch.setattr(e.cobros, "cobrar_pedido", con_error)
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    texto = e.ultimo(TIENDA)
    assert ("No se pudo enviar el cobro." in texto) is not dudoso
    assert ("Si te llegó a la app de tu banco, apruébalo" in texto and e.codigo() in texto) is dudoso
    assert e.boton(TIENDA, "cobrar:") and e.boton(TIENDA, "qr:")


def test_una_pieza_danada_va_en_singular():
    linea = {"articulo": "Agua", "cantidad": 5, "precio_centavos": 100, "faltante": 0}
    for n, esperado in ((1, "(1 dañada)"), (2, "(2 dañadas)")):
        p = {"folio": "A-1", "tienda": "Lupita", "lineas": [{**linea, "danada": n}], "total": 1, "objecion": None}
        assert esperado in textos.pedido(p)


async def test_un_qr_pasado_de_hora_no_se_manda(entregado):
    e = entregado
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptarqr:"))
    _vencer_codigo(e)
    for accion in (f"qr:{e.pedido()['id']}", "/pedidos"):
        await (e.escribir if accion.startswith("/") else e.tocar)(TIENDA, accion)
        assert e.ultimo(TIENDA) == textos.QR_VENCIDO
    assert len(e.imagenes(TIENDA)) == 1 and len(_cobros(e)) == 1


async def test_tras_vencer_un_push_se_puede_pedir_qr(entregado):
    e = entregado
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    e.cobros.simular_vencimiento(e.cobros.ultimo_cobro(e.pedido()["id"]).id)
    await e.avisos()
    await e.tocar(TIENDA, e.boton(TIENDA, "qr:"))
    assert len(e.imagenes(TIENDA)) == 1 and _cobros(e) == [("VENCIDO",), ("INCIERTO",)]


async def test_si_el_qr_no_se_crea_ofrece_los_dos_caminos(entregado):
    e = entregado
    e.cobros.falla_qr = True
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptarqr:"))
    assert e.ultimo(TIENDA) == textos.QR_FALLIDO and e.imagenes(TIENDA) == []
    assert e.boton(TIENDA, "qr:") and e.boton(TIENDA, "cobrar:")


async def test_un_boton_qr_viejo_muestra_el_desglose_de_la_tienda(entregado):
    e = entregado
    p = e.pedido()
    await e.tocar(TIENDA, f"aceptarqr:{p['id']}:{p['version'] - 1}")
    assert e.mensajes(TIENDA)[-2]["text"] == textos.YA_CAMBIO
    assert "Revisa y acepta" in e.ultimo(TIENDA) and e.imagenes(TIENDA) == []


async def test_un_ajeno_no_recibe_el_qr_ni_datos(entregado):
    e = entregado
    p = e.pedido()
    botones = f"aceptarqr:{p['id']}:{p['version']}", f"qr:{p['id']}"

    async def insistir():
        for boton in botones:
            await e.tocar(AJENO, boton)
            assert e.ultimo(AJENO) == textos.ERRORES["SIN_PERMISO"]

    await insistir()
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptarqr:"))  # con un código vivo
    await insistir()
    e.cobros.simular_pago(e.cobros.ultimo_cobro(p["id"]).id)  # y ya pagado
    await insistir()
    assert e.imagenes(AJENO) == [] and len(_cobros(e)) == 1


@pytest.mark.parametrize("boton", ["aceptar:", "aceptarqr:"])
async def test_el_codigo_del_chat_es_el_del_concepto(entregado, boton):
    e = entregado
    await e.tocar(TIENDA, e.boton(TIENDA, boton))
    texto = e.imagenes(TIENDA)[-1][1] if boton == "aceptarqr:" else e.ultimo(TIENDA)
    assert re.findall(r"busca el código (\w{4})\.", texto) == [e.codigo()]


def test_el_texto_de_la_foto_cabe_y_escapa_el_folio():
    for folio in ("DEMO-9999999999-10", "<b>&" * 200):
        texto = textos.rotulo("tienda", f"{textos.QR_VIGENTE}\n\n" + textos.foto_qr(folio, 100_000_000, 360, "7F3A"))
        assert len(texto) <= 1024
    assert "&lt;b&gt;&amp;" in texto and "<b>&" not in texto
    assert "menos de 1 minuto" in textos.foto_qr("A-1", 1, 59, "7F3A")
    assert "Te queda 1 minuto " in textos.foto_qr("A-1", 1, 119, "7F3A")


@pytest.mark.parametrize("boton", ["aceptar:", "aceptarqr:"])
@pytest.mark.parametrize("url", ["https://chekalo.example/", ""])
async def test_el_aviso_de_pago_lleva_el_comprobante(entregado, boton, url):
    e = entregado
    e.cfg = dataclasses.replace(e.cfg, url_publica=url)
    await e.tocar(TIENDA, e.boton(TIENDA, boton))
    cobro_id, clave = e.sql("SELECT id, clave FROM cobros")[0]
    e.cobros.simular_pago(cobro_id)
    await e.avisos()
    for uid in (TIENDA, PROVEEDOR, REPARTIDOR):
        texto = e.ultimo(uid)
        assert "quedó pagado ($91.00)" in texto
        assert ("No vuelvas a pagar ese código." in texto) == (boton == "aceptarqr:")
        if url:
            assert texto.endswith(f"\nComprobante: https://chekalo.example/comprobante/{clave}")
        else:
            assert "omprobante" not in texto and clave not in texto


async def test_el_bot_pasa_la_url_publica_a_los_avisos(escena, monkeypatch):
    e, recibido = escena, []

    async def correr(bot, ruta_bd, url_publica=""):
        recibido.append((ruta_bd, url_publica))

    async def sin_sondeo(*_, **__):
        pass

    monkeypatch.setattr(avisos, "correr", correr)
    monkeypatch.setattr(Updater, "start_polling", sin_sondeo)
    e.cfg = dataclasses.replace(e.cfg, url_publica="https://chekalo.example")
    await e.arrancar()
    await e.bot.iniciar()
    await asyncio.sleep(0)
    await e.bot.detener()
    assert recibido == [(e.ruta_bd, "https://chekalo.example")]


async def test_resumen_del_proveedor_en_el_chat(entregado):
    e = entregado
    await e.tocar(TIENDA, e.boton(TIENDA, "aceptar:"))
    await e.escribir(PROVEEDOR, "/resumen")
    assert "Por cobrar, de hoy y de antes: $91.00 (1 pedido)" in e.ultimo(PROVEEDOR)
    assert "Cobrado hoy: $0.00 (0 pedidos)" in e.ultimo(PROVEEDOR) and "Como" not in e.ultimo(PROVEEDOR)
    e.cobros.simular_pago(e.cobros.ultimo_cobro(e.pedido()["id"]).id)
    await e.escribir(PROVEEDOR, "/resumen")
    assert "Cobrado hoy: $91.00 (1 pedido)" in e.ultimo(PROVEEDOR)
    for uid in (TIENDA, REPARTIDOR, AJENO):
        await e.escribir(uid, "/resumen")
        assert e.ultimo(uid) == textos.SIN_RESUMEN


async def test_resumen_de_la_demo_en_el_chat(escena):
    e = escena
    for uid, telefono in ((JURADO, "5599990001"), (OTRO, "5599990002")):
        await e.escribir(uid, "/demo")
        await e.contacto(uid, uid, telefono)
    await e.escribir(JURADO, "faltaron 2 refrescos y 1 galleta rota")
    for boton in ("listo:", "sinfoto:", "confirmar:"):
        await e.tocar(JURADO, e.boton(JURADO, boton))
    await e.avisos()
    await e.tocar(JURADO, e.boton(JURADO, "aceptarqr:"))
    assert e.imagenes(JURADO)[0][1].startswith("<b>Como tienda</b>\n")
    await e.escribir(JURADO, "/resumen")
    texto = e.ultimo(JURADO)
    assert texto.startswith("<b>Como proveedor</b>\n") and "solo tus pedidos de ejemplo" in texto
    assert "$0.16 (1 pedido)" in texto
    assert "• Refresco: faltaron 2\n• Galletas: 1 dañada\n" in texto
    await e.escribir(OTRO, "/resumen")
    assert "$0.16" not in e.ultimo(OTRO) and "Refresco" not in e.ultimo(OTRO)


def test_el_resumen_escapa_el_articulo():
    texto = textos.resumen({"cobrado_centavos": 0, "pedidos_cobrados": 0, "por_cobrar_centavos": 0,
                            "pedidos_por_cobrar": 0, "es_demo": False,
                            "incidencias": [{"articulo": "<b>Agua & más", "faltante": 1, "danada": 0}]})
    assert "&lt;b&gt;Agua &amp; más: faltaron 1" in texto
