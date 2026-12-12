import pytest

from chekalo import contrato as c
from chekalo.dobles import CobrosFalsos
from chekalo.eventos import pendientes
from tests.compartido.semillas import sembrar_pedido


async def test_dos_toques_devuelven_el_mismo_cobro_vivo(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    falsos = CobrosFalsos(ruta_bd)
    a = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    b = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert a == b and a.estado is c.EstadoCobro.ENVIADO and a.monto_centavos == 19
    assert falsos.envios == 1
    assert falsos.ultimo_cobro(s.pedido_id) == a


async def test_pedido_no_aceptado_no_es_cobrable(ruta_bd):
    s = sembrar_pedido(ruta_bd, "POR_ACEPTAR")
    with pytest.raises(c.PedidoNoCobrable):
        await CobrosFalsos(ruta_bd).cobrar_pedido(s.pedido_id, s.usuario_id)


async def test_pago_cierra_el_pedido_y_emite_aviso(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    falsos = CobrosFalsos(ruta_bd)
    cobro = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    falsos.simular_pago(cobro.id)
    assert falsos.ultimo_cobro(s.pedido_id).estado is c.EstadoCobro.PAGADO
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
    assert [e.tipo for e in pendientes(con)] == [c.TipoEvento.COBRO_PAGADO]
    with pytest.raises(c.PedidoYaPagado):
        await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)


async def test_vencido_permite_un_segundo_intento(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    falsos = CobrosFalsos(ruta_bd)
    primero = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    falsos.simular_vencimiento(primero.id)
    segundo = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (segundo.intento, segundo.id != primero.id) == (2, True)
    assert [e.tipo for e in pendientes(con)] == [c.TipoEvento.COBRO_VENCIDO]


async def test_error_configurado_no_crea_cobro(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    falsos = CobrosFalsos(ruta_bd, error=c.CobrosDesactivados("apagado"))
    with pytest.raises(c.CobrosDesactivados):
        await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert falsos.ultimo_cobro(s.pedido_id) is None


async def test_otro_usuario_no_puede_cobrar(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    otro = sembrar_pedido(ruta_bd, "ACEPTADO")
    falsos = CobrosFalsos(ruta_bd)
    with pytest.raises(c.SinPermiso):
        await falsos.cobrar_pedido(s.pedido_id, otro.usuario_id)
    with pytest.raises(c.SinPermiso):
        await falsos.verificar_tienda(s.tienda_id, otro.usuario_id)
    assert falsos.ultimo_cobro(s.pedido_id) is None


async def test_tienda_sin_verificar_no_puede_cobrar_un_pedido(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("UPDATE tiendas SET verificada_en=NULL WHERE id=?", (s.tienda_id,))
    with pytest.raises(c.TiendaSinVerificar):
        await CobrosFalsos(ruta_bd).cobrar_pedido(s.pedido_id, s.usuario_id)
    # La verificación sí procede: es el cobro que la habilita.
    assert (await CobrosFalsos(ruta_bd).verificar_tienda(s.tienda_id, s.usuario_id)).monto_centavos == 1


async def test_tienda_sin_verificar_de_proveedor_demo_si_cobra(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", es_demo=True)
    con.execute("UPDATE tiendas SET verificada_en=NULL WHERE id=?", (s.tienda_id,))
    assert (await CobrosFalsos(ruta_bd).cobrar_pedido(s.pedido_id, s.usuario_id)).pedido_id == s.pedido_id


async def test_cuenta_del_proveedor_no_lista(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("UPDATE proveedores SET usa_cuenta_de_llave=0, pey_bank_account_id=NULL")
    with pytest.raises(c.CuentaNoLista):
        await CobrosFalsos(ruta_bd).cobrar_pedido(s.pedido_id, s.usuario_id)


async def test_tienda_sin_consentimiento(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("UPDATE tiendas SET acepto_cobros_en=NULL WHERE id=?", (s.tienda_id,))
    with pytest.raises(c.TiendaSinConsentimiento):
        await CobrosFalsos(ruta_bd).cobrar_pedido(s.pedido_id, s.usuario_id)


async def test_aviso_de_pago_repetido_no_tiene_efectos(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    falsos = CobrosFalsos(ruta_bd)
    cobro = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    falsos.simular_pago(cobro.id)
    antes = tuple(con.execute("SELECT pagado_en, actualizado_en FROM cobros WHERE id=?",
                              (cobro.id,)).fetchone())
    falsos.reloj = lambda: 2_000_000_000
    falsos.simular_pago(cobro.id)
    despues = tuple(con.execute("SELECT pagado_en, actualizado_en FROM cobros WHERE id=?",
                                (cobro.id,)).fetchone())
    assert despues == antes
    assert [e.tipo for e in pendientes(con)] == [c.TipoEvento.COBRO_PAGADO]


async def test_segundo_pago_del_mismo_pedido_emite_pago_duplicado(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=7)
    falsos = CobrosFalsos(ruta_bd)
    primero = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    falsos.simular_vencimiento(primero.id)
    segundo = await falsos.cobrar_pedido(s.pedido_id, s.usuario_id)
    falsos.simular_pago(segundo.id)
    falsos.simular_pago(primero.id)  # el primer cobro vencido se paga tarde
    tipos = [e.tipo for e in pendientes(con)]
    assert tipos == [c.TipoEvento.COBRO_VENCIDO, c.TipoEvento.COBRO_PAGADO,
                     c.TipoEvento.PAGO_DUPLICADO]
    duplicado = pendientes(con)[-1]
    assert (duplicado.pedido_id, duplicado.cobro_id, duplicado.datos) == (
        s.pedido_id, primero.id, {"monto_centavos": 7})
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
