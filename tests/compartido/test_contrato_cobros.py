"""Las mismas pruebas contra el doble (CobrosFalsos) y contra el servicio real con Pey falso."""
import pytest

from chekalo import contrato as c
from chekalo.cobros.servicio import ServicioCobros, registrar_pago
from chekalo.config import Config
from chekalo.db import transaccion
from chekalo.dobles import CobrosFalsos
from chekalo.eventos import emitir, pendientes
from tests.cobros.test_servicio import PeyFalso
from tests.compartido.semillas import AHORA, sembrar_pedido


class Real:
    """Servicio real; el pago y el vencimiento los hace el código que en producción hace el webhook y el conciliador."""

    def __init__(self, ruta_bd):
        self.ruta_bd, self.pey = ruta_bd, PeyFalso()
        self.servicio = ServicioCobros(Config(ruta_bd=ruta_bd, cobros_activos=True), self.pey,
                                       reloj=lambda: AHORA)
        self.cobrar_pedido = self.servicio.cobrar_pedido
        self.verificar_tienda = self.servicio.verificar_tienda
        self.ultimo_cobro = self.servicio.ultimo_cobro

    @property
    def envios(self):
        return len(self.pey.posts)

    def simular_pago(self, cobro_id, con):
        f = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
        with transaccion(con):
            registrar_pago(con, cobro_id, f["pey_transaction_id"] or f"TX-{cobro_id}",
                           f["monto_centavos"], AHORA)

    def simular_vencimiento(self, cobro_id, con):
        with transaccion(con):
            f = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
            con.execute("UPDATE cobros SET estado='VENCIDO' WHERE id=?", (cobro_id,))
            emitir(con, c.TipoEvento.COBRO_VENCIDO, pedido_id=f["pedido_id"],
                   tienda_id=f["tienda_id"], cobro_id=cobro_id)


class Falso:
    def __init__(self, ruta_bd):
        self.falsos = CobrosFalsos(ruta_bd)
        self.cobrar_pedido = self.falsos.cobrar_pedido
        self.verificar_tienda = self.falsos.verificar_tienda
        self.ultimo_cobro = self.falsos.ultimo_cobro

    @property
    def envios(self):
        return self.falsos.envios

    def simular_pago(self, cobro_id, con):
        self.falsos.simular_pago(cobro_id)

    def simular_vencimiento(self, cobro_id, con):
        self.falsos.simular_vencimiento(cobro_id)


@pytest.fixture(params=["falso", "real"])
def cobros(request, ruta_bd):
    return (Falso if request.param == "falso" else Real)(ruta_bd)


async def test_dos_toques_devuelven_el_mismo_cobro_vivo(ruta_bd, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    a = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    b = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert a == b and a.estado is c.EstadoCobro.ENVIADO and a.monto_centavos == 19
    assert cobros.envios == 1
    assert cobros.ultimo_cobro(s.pedido_id) == a


async def test_pedido_no_aceptado_no_es_cobrable(ruta_bd, cobros):
    s = sembrar_pedido(ruta_bd, "POR_ACEPTAR")
    with pytest.raises(c.PedidoNoCobrable):
        await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)


async def test_pago_cierra_el_pedido_y_emite_aviso(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    cobro = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    cobros.simular_pago(cobro.id, con)
    assert cobros.ultimo_cobro(s.pedido_id).estado is c.EstadoCobro.PAGADO
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
    assert [e.tipo for e in pendientes(con)] == [c.TipoEvento.COBRO_PAGADO]
    with pytest.raises(c.PedidoYaPagado):
        await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)


async def test_vencido_permite_un_segundo_intento(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    primero = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    cobros.simular_vencimiento(primero.id, con)
    segundo = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (segundo.intento, segundo.id != primero.id) == (2, True)
    assert [e.tipo for e in pendientes(con)] == [c.TipoEvento.COBRO_VENCIDO]


async def test_otro_usuario_no_puede_cobrar(ruta_bd, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    otro = sembrar_pedido(ruta_bd, "ACEPTADO")
    with pytest.raises(c.SinPermiso):
        await cobros.cobrar_pedido(s.pedido_id, otro.usuario_id)
    with pytest.raises(c.SinPermiso):
        await cobros.verificar_tienda(s.tienda_id, otro.usuario_id)
    assert cobros.ultimo_cobro(s.pedido_id) is None
    assert cobros.envios == 0


async def test_tienda_sin_verificar_no_puede_cobrar_un_pedido_pero_si_verificarse(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("UPDATE tiendas SET verificada_en=NULL WHERE id=?", (s.tienda_id,))
    with pytest.raises(c.TiendaSinVerificar):
        await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    verificacion = await cobros.verificar_tienda(s.tienda_id, s.usuario_id)
    assert (verificacion.monto_centavos, verificacion.tipo, verificacion.pedido_id) == (
        1, c.TipoCobro.VERIFICACION, None)


async def test_tienda_sin_verificar_de_proveedor_demo_si_cobra(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", es_demo=True)
    con.execute("UPDATE tiendas SET verificada_en=NULL WHERE id=?", (s.tienda_id,))
    assert (await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)).pedido_id == s.pedido_id


async def test_tienda_ya_verificada_no_se_verifica_otra_vez(ruta_bd, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    with pytest.raises(c.TiendaYaVerificada):
        await cobros.verificar_tienda(s.tienda_id, s.usuario_id)


async def test_cuenta_del_proveedor_no_lista(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("UPDATE proveedores SET usa_cuenta_de_llave=0, pey_bank_account_id=NULL")
    with pytest.raises(c.CuentaNoLista):
        await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert cobros.ultimo_cobro(s.pedido_id) is None


async def test_tienda_sin_consentimiento(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("UPDATE tiendas SET acepto_cobros_en=NULL WHERE id=?", (s.tienda_id,))
    with pytest.raises(c.TiendaSinConsentimiento):
        await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)


async def test_aviso_de_pago_repetido_no_tiene_efectos(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    cobro = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    cobros.simular_pago(cobro.id, con)
    antes = tuple(con.execute("SELECT pagado_en, actualizado_en FROM cobros WHERE id=?",
                              (cobro.id,)).fetchone())
    cobros.simular_pago(cobro.id, con)
    despues = tuple(con.execute("SELECT pagado_en, actualizado_en FROM cobros WHERE id=?",
                                (cobro.id,)).fetchone())
    assert despues == antes
    assert [e.tipo for e in pendientes(con)] == [c.TipoEvento.COBRO_PAGADO]


async def test_segundo_pago_del_mismo_pedido_emite_pago_duplicado(ruta_bd, con, cobros):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=7)
    primero = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    cobros.simular_vencimiento(primero.id, con)
    segundo = await cobros.cobrar_pedido(s.pedido_id, s.usuario_id)
    cobros.simular_pago(segundo.id, con)
    cobros.simular_pago(primero.id, con)  # el primer cobro vencido se paga tarde
    eventos = pendientes(con)
    assert [e.tipo for e in eventos] == [c.TipoEvento.COBRO_VENCIDO, c.TipoEvento.COBRO_PAGADO,
                                         c.TipoEvento.PAGO_DUPLICADO]
    assert (eventos[-1].pedido_id, eventos[-1].cobro_id, eventos[-1].datos) == (
        s.pedido_id, primero.id, {"monto_centavos": 7})
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
