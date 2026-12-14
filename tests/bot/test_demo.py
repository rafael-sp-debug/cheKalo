import dataclasses

import pytest

from chekalo import contrato as c
from chekalo import eventos
from chekalo.bot import textos
from chekalo.db import conectar, transaccion
from chekalo.pedidos import demo
from tests.bot.conftest import AJENO, REPARTIDOR, TIENDA

pytestmark = pytest.mark.filterwarnings("ignore:Tasks created via:UserWarning")

JURADO, OTRO = 201, 202
TEL_JURADO, TEL_OTRO = "+52 1 55 9999 0001", "+52 1 55 9999 0002"


async def _entrar(e, uid=JURADO, telefono=TEL_JURADO):
    await e.escribir(uid, "/start demo")
    await e.contacto(uid, uid, telefono)


def _linea(e, uid, accion, articulo):
    """El botón `accion` más reciente, apuntado a la línea de ese artículo."""
    linea = e.sql("SELECT id FROM pedido_lineas WHERE articulo=? ORDER BY id DESC", articulo)[0][0]
    return e.boton(uid, f"{accion}:").rsplit(":", 1)[0] + f":{linea}"


async def _entregar_8_5_3(e, uid=JURADO):
    """Faltan 2 refrescos y 1 galleta: el pedido de $0.19 queda en $0.16."""
    await e.tocar(uid, e.boton(uid, "problema:"))
    for articulo in ("Refresco", "Refresco", "Galletas"):
        await e.tocar(uid, _linea(e, uid, "falta", articulo))
    await e.tocar(uid, e.boton(uid, "listo:"))
    await e.tocar(uid, e.boton(uid, "sinfoto:"))
    await e.tocar(uid, e.boton(uid, "confirmar:"))
    await e.avisos()


def _pedidos(e):
    return e.sql("SELECT id FROM pedidos ORDER BY id")


async def test_recorrido_completo_cobra_16_de_19_centavos(escena):
    e = escena
    await e.escribir(JURADO, "/start demo")
    assert e.ultimo(JURADO) == textos.DEMO_PEDIR_CONTACTO and _pedidos(e) == []
    await e.contacto(JURADO, JURADO, TEL_JURADO)
    inicio = len(e.mensajes(JURADO))

    assert "Como repartidor" in e.ultimo(JURADO) and "Total: $0.19" in e.ultimo(JURADO)
    assert e.sql("SELECT SUM(cantidad * precio_centavos) FROM pedido_lineas") == [(19,)]
    await _entregar_8_5_3(e)
    assert e.pedido()["total_centavos"] == 16
    assert "Como tienda" in e.ultimo(JURADO) and "Total: $0.16" in e.ultimo(JURADO)

    await e.tocar(JURADO, e.boton(JURADO, "aceptar:"))
    assert "Como tienda" in e.ultimo(JURADO) and "el cobro de $0.16" in e.ultimo(JURADO)
    cobro = e.cobros.ultimo_cobro(e.pedido()["id"])
    assert cobro.monto_centavos == 16 and e.cobros.envios == 1
    # Cada mensaje del recorrido dice en qué papel actúa la persona.
    for m in e.mensajes(JURADO)[inicio - 2:]:
        assert m["text"].startswith(("<b>Como repartidor</b>", "<b>Como tienda</b>")), m["text"]

    e.cobros.simular_pago(cobro.id)
    await e.avisos()
    assert e.pedido()["estado"] == "PAGADO"


async def test_el_pedido_demo_usa_el_telefono_compartido_y_un_solo_proveedor(escena):
    e = escena
    await _entrar(e)
    await _entrar(e, OTRO, TEL_OTRO)
    assert e.sql("SELECT es_demo, usa_cuenta_de_llave, pey_bank_account_id FROM proveedores") == [(1, 1, None)]
    assert e.sql("SELECT t.telefono, p.repartidor_id FROM pedidos p JOIN tiendas t ON t.id = p.tienda_id"
                 " ORDER BY p.id") == [("5599990001", JURADO), ("5599990002", OTRO)]


async def test_sin_contacto_propio_no_se_crea_pedido(escena):
    e = escena
    await e.escribir(JURADO, "/demo")
    await e.contacto(JURADO, AJENO, TEL_JURADO)
    assert e.ultimo(JURADO) == textos.CONTACTO_AJENO
    assert _pedidos(e) == [] and e.sql("SELECT telefono FROM usuarios WHERE telegram_user_id=?", JURADO) == [(None,)]
    con = conectar(e.ruta_bd)
    try:
        with pytest.raises(c.SinPermiso):
            demo.crear_pedido_demo(con, JURADO)
    finally:
        con.close()
    assert _pedidos(e) == []


async def test_nunca_se_pide_ni_se_acepta_un_telefono_escrito(escena):
    e = escena
    await e.escribir(JURADO, "/demo")
    await e.escribir(JURADO, "5599990001")
    assert e.ultimo(JURADO) == textos.AYUDA
    assert _pedidos(e) == [] and e.sql("SELECT telefono FROM usuarios WHERE telegram_user_id=?", JURADO) == [(None,)]
    for m in e.mensajes(JURADO):
        assert "escribe" not in m["text"].lower()


async def test_dos_personas_no_ven_ni_abren_el_pedido_de_la_otra(escena):
    e = escena
    await _entrar(e)
    await _entrar(e, OTRO, TEL_OTRO)
    ajeno = e.sql("SELECT id, version FROM pedidos WHERE repartidor_id=?", JURADO)[0]
    propio = e.sql("SELECT id FROM pedidos WHERE repartidor_id=?", OTRO)[0][0]
    await _entregar_8_5_3(e, JURADO)
    estado_ajeno = e.sql("SELECT estado, version FROM pedidos WHERE id=?", ajeno[0])

    await e.escribir(OTRO, "/entregas")
    assert e.boton(OTRO, "abrir:") == f"abrir:{propio}"
    await e.escribir(OTRO, "/pedidos")
    folio_ajeno = e.sql("SELECT folio FROM pedidos WHERE id=?", ajeno[0])[0][0]
    assert all(folio_ajeno not in m["text"] for m in e.mensajes(OTRO))
    # Cambiar el número del botón no sirve: ni como repartidor ni como tienda.
    for boton in (f"abrir:{ajeno[0]}", f"completa:{ajeno[0]}:{ajeno[1]}", f"aceptar:{ajeno[0]}:{ajeno[1] + 1}",
                  f"objetar:{ajeno[0]}:{ajeno[1] + 1}", f"cobrar:{ajeno[0]}", f"cancelar:{ajeno[0]}"):
        await e.tocar(OTRO, boton)
        # El cobro lo valida ServicioCobros, que puede rechazar por estado antes que por persona.
        rechazos = {textos.ERRORES["SIN_PERMISO"]} | ({textos.ERRORES["PEDIDO_NO_COBRABLE"]} if "cobrar" in boton else set())
        assert e.ultimo(OTRO) in rechazos, boton
    assert e.sql("SELECT estado, version FROM pedidos WHERE id=?", ajeno[0]) == estado_ajeno
    assert e.cobros.envios == 0


async def test_al_vencer_el_cobro_se_ofrece_reintentar(escena):
    e = escena
    await _entrar(e)
    await _entregar_8_5_3(e)
    await e.tocar(JURADO, e.boton(JURADO, "aceptar:"))
    e.cobros.simular_vencimiento(e.cobros.ultimo_cobro(e.pedido()["id"]).id)
    await e.avisos()
    assert "venció sin pagarse" in e.ultimo(JURADO)
    await e.tocar(JURADO, e.boton(JURADO, "cobrar:"))
    assert "el cobro de $0.16" in e.ultimo(JURADO)
    assert e.sql("SELECT intento, estado FROM cobros ORDER BY id") == [(1, "VENCIDO"), (2, "ENVIADO")]


async def test_cobro_con_limite_agotado_explica_cuando_volver(escena):
    e = escena
    await _entrar(e)
    await _entregar_8_5_3(e)
    e.cobros.error = c.LimiteExcedido("3 cobros en 24 h", 7200)
    await e.tocar(JURADO, e.boton(JURADO, "aceptar:"))
    assert e.ultimo(JURADO) == textos.rotulo("tienda", "Ya se pidieron muchos cobros. Intenta de nuevo en 2 h.")
    assert e.cobros.envios == 0


async def test_numero_no_mexicano_explica_y_enlaza_la_pagina_publica(escena):
    e = escena
    e.cfg = dataclasses.replace(e.cfg, url_publica="https://chekalo.example")
    await e.arrancar()
    await e.escribir(JURADO, "/demo")
    await e.contacto(JURADO, JURADO, "+1 415 555 0100")
    texto = e.ultimo(JURADO)
    assert "no es de México" in texto and "https://chekalo.example" in texto
    assert _pedidos(e) == []


async def test_maximo_10_pedidos_demo_por_persona_en_24_horas(escena):
    e = escena
    await _entrar(e)
    for _ in range(9):
        await e.escribir(JURADO, "/demo")
    assert len(_pedidos(e)) == 10
    await e.escribir(JURADO, "/demo")
    assert "Vuelve en 24 h" in e.ultimo(JURADO) and len(_pedidos(e)) == 10
    await _entrar(e, OTRO, TEL_OTRO)  # el límite es por persona
    assert len(_pedidos(e)) == 11


async def test_el_limite_de_pedidos_demo_se_libera_pasadas_24_horas(escena):
    e = escena
    await _entrar(e)
    con = conectar(e.ruta_bd)
    try:
        ahora = e.sql("SELECT creado_en FROM pedidos")[0][0]
        for _ in range(9):
            demo.crear_pedido_demo(con, JURADO, reloj=lambda: ahora)
        with pytest.raises(demo.LimiteDemo) as exc:
            demo.crear_pedido_demo(con, JURADO, reloj=lambda: ahora + 3600)
        assert exc.value.reintentar_en == 23 * 3600
        demo.crear_pedido_demo(con, JURADO, reloj=lambda: ahora + 24 * 3600 + 1)
    finally:
        con.close()


async def test_los_avisos_de_un_pedido_demo_dicen_el_papel_y_los_reales_no(mundo):
    e = mundo
    await _entrar(e)
    demo_id = e.sql("SELECT id FROM pedidos WHERE repartidor_id=?", JURADO)[0][0]
    await _entregar_8_5_3(e)
    await e.tocar(JURADO, e.boton(JURADO, "aceptar:"))
    cobro = e.cobros.ultimo_cobro(demo_id)

    e.cobros.simular_vencimiento(cobro.id)
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\n") and "venció" in e.ultimo(JURADO)
    e.cobros.simular_pago(cobro.id)
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\n") and "quedó pagado" in e.ultimo(JURADO)
    con = conectar(e.ruta_bd)
    try:
        with transaccion(con):
            eventos.emitir(con, c.TipoEvento.PAGO_DUPLICADO, pedido_id=demo_id,
                           tienda_id=e.sql("SELECT tienda_id FROM pedidos WHERE id=?", demo_id)[0][0],
                           datos={"monto_centavos": 16})
    finally:
        con.close()
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\n") and "segundo pago" in e.ultimo(JURADO)

    # Un pedido real no lleva rótulo.
    await e.escribir(REPARTIDOR, "/entregas")
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "abrir:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "completa:"))
    await e.tocar(REPARTIDOR, e.boton(REPARTIDOR, "confirmar:"))
    await e.avisos()
    assert "Como" not in e.ultimo(TIENDA)


async def test_aviso_de_objecion_demo_dice_que_es_del_repartidor(escena):
    e = escena
    await _entrar(e)
    await e.tocar(JURADO, e.boton(JURADO, "completa:"))
    await e.tocar(JURADO, e.boton(JURADO, "confirmar:"))
    await e.avisos()
    await e.tocar(JURADO, e.boton(JURADO, "objetar:"))
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\n")
    await e.escribir(JURADO, "Faltó algo")
    assert e.ultimo(JURADO).startswith("<b>Como tienda</b>\n")
    await e.avisos()
    assert e.ultimo(JURADO).startswith("<b>Como repartidor</b>\nLa tienda objetó")
