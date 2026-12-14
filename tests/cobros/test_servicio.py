import asyncio
from dataclasses import replace

import pytest

from chekalo import contrato as c
from chekalo.cobros import servicio as modulo_servicio
from chekalo.cobros.pey import PeyBusquedaAgotada, PeyIncierto, PeyRechazo, PushEnviado, Transaccion
from chekalo.cobros.servicio import ServicioCobros, monto_pagado, registrar_pago
from chekalo.config import Config
from chekalo.db import conectar, preparar, transaccion
from chekalo.eventos import pendientes
from tests.compartido.semillas import AHORA, sembrar_pedido


@pytest.fixture
def ruta_bd(tmp_path):  # el conftest de tests/compartido no alcanza esta carpeta
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    return ruta


@pytest.fixture
def con(ruta_bd):
    conexion = conectar(ruta_bd)
    yield conexion
    conexion.close()


class PeyFalso:
    """Guarda cada push; cede el control en cada llamada para que haya concurrencia real."""

    def __init__(self):
        self.posts = []
        self.consultas = []
        self.transacciones = {}
        self.fallo_envio = None
        self.fallo_consulta = None
        self.al_enviar = None  # callback síncrono que corre mientras el POST sigue en curso

    async def enviar_push(self, **datos):
        self.posts.append(datos)
        await asyncio.sleep(0.01)
        if self.al_enviar:
            self.al_enviar(datos)
        if self.fallo_envio:
            raise self.fallo_envio
        n = len(self.posts)
        tx = Transaccion(id=f"TX-{n}", estado="PENDING", monto_centavos=datos["monto_centavos"],
                         creado_en=AHORA, pagado_en=None, cobro_clave=datos["cobro_clave"])
        self.transacciones[tx.id] = tx
        return PushEnviado(tx.id, f"CODI-{n}")

    async def consultar(self, transaction_id):
        self.consultas.append(transaction_id)
        await asyncio.sleep(0.01)
        if self.fallo_consulta:
            raise self.fallo_consulta
        return self.transacciones[transaction_id]

    async def buscar_por_clave(self, clave, creado_en):
        await asyncio.sleep(0.01)
        if self.fallo_consulta:
            raise self.fallo_consulta
        return next((t for t in self.transacciones.values() if t.cobro_clave == clave), None)

    def pagar(self, transaction_id, **cambios):
        self.transacciones[transaction_id] = replace(
            self.transacciones[transaction_id], estado="PAID", pagado_en=AHORA + 5, **cambios)


def servicio(ruta_bd, pey=None, **config):
    cfg = Config(ruta_bd=ruta_bd, cobros_activos=True, **config)
    return ServicioCobros(cfg, pey or PeyFalso(), reloj=lambda: AHORA)


def fila(con, cobro_id):
    return con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()


def vencer(con, cobro_id):
    con.execute("UPDATE cobros SET estado='VENCIDO' WHERE id=?", (cobro_id,))


def tipos(con):
    return [e.tipo for e in pendientes(con)]


async def test_veinte_llamadas_simultaneas_hacen_un_solo_post(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()
    cobros = await asyncio.gather(*(servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
                                    for _ in range(20)))
    assert len(pey.posts) == 1
    assert len({x.id for x in cobros}) == 1


async def test_carrera_en_la_transaccion_con_intento_previo_vencido(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    primero = await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, primero.id)
    # Ahora cada llamada cede el control revisando el intento vencido y todas llegan juntas a insertar.
    cobros = await asyncio.gather(*(servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
                                    for _ in range(20)))
    assert len(pey.posts) == 2
    assert len({x.id for x in cobros}) == 1 and cobros[0].intento == 2


async def test_cobro_nuevo_guarda_ids_y_num_ref(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()
    cobro = await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    f = fila(con, cobro.id)
    assert (cobro.estado, f["pey_transaction_id"], f["pey_codi_id"]) == (c.EstadoCobro.ENVIADO, "TX-1", "CODI-1")
    assert cobro.vence_en == AHORA + 360 and f["num_ref"] == str(1_000_000 + cobro.id)
    post = pey.posts[0]
    assert (post["cobro_id"], post["cobro_clave"], post["monto_centavos"]) == (cobro.id, f["clave"], 19)
    assert post["bank_account_id"] is None  # la semilla usa la cuenta de la llave


async def test_cuenta_del_proveedor_viaja_como_bank_account_id(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("UPDATE proveedores SET usa_cuenta_de_llave=0, pey_bank_account_id='CUENTA-1'")
    pey = PeyFalso()
    await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert pey.posts[0]["bank_account_id"] == "CUENTA-1"


async def test_cobro_creado_dura_treinta_mas_trescientos_sesenta_antes_del_200(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    vistos = []
    pey.al_enviar = lambda d: vistos.append(tuple(fila(con, d["cobro_id"])[k] for k in ("estado", "vence_en")))
    await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert vistos == [("CREADO", AHORA + 390)]


async def test_timeout_deja_incierto_y_la_segunda_llamada_no_envia(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.fallo_envio = PeyIncierto("sin respuesta")
    svc = servicio(ruta_bd, pey)
    a = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    b = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (a.estado, a.error_codigo) == (c.EstadoCobro.INCIERTO, "PEY_INCIERTO")
    assert b.id == a.id and len(pey.posts) == 1


async def test_rechazo_deja_fallido_con_codigo_y_permite_otro_intento(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    svc = servicio(ruta_bd, pey)
    a = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (a.estado, a.error_codigo) == (c.EstadoCobro.FALLIDO, "INVALID_REQUEST")
    pey.fallo_envio = None
    b = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (b.intento, b.estado, len(pey.posts)) == (2, c.EstadoCobro.ENVIADO, 2)


async def test_excepcion_inesperada_en_el_post_deja_incierto_y_el_candado(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.fallo_envio = RuntimeError("x")
    svc = servicio(ruta_bd, pey)
    a = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    b = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (a.estado, a.error_codigo) == (c.EstadoCobro.INCIERTO, "ERROR_INESPERADO")
    assert b.id == a.id and len(pey.posts) == 1


async def test_value_error_en_el_post_es_inesperado_y_deja_incierto(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.fallo_envio = ValueError("concepto invalido")
    a = await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (a.estado, a.error_codigo, len(pey.posts)) == (c.EstadoCobro.INCIERTO, "ERROR_INESPERADO", 1)


async def test_monto_sobre_el_maximo_de_pey_se_rechaza_antes_de_insertar(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=100_000_001)
    pey = PeyFalso()
    with pytest.raises(c.MontoNoPermitido):
        await servicio(ruta_bd, pey, monto_maximo_centavos=10**10).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert not pey.posts and con.execute("SELECT COUNT(*) FROM cobros").fetchone()[0] == 0


async def test_id_de_cobro_fuera_del_rango_de_num_ref_no_se_inserta(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    otro = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute("INSERT INTO cobros (id, clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
                " monto_centavos, num_ref, estado, vence_en, creado_en, actualizado_en)"
                " VALUES (8999999,'k','PEDIDO',?,?,?,1,1,'9999999','FALLIDO',?,?,?)",
                (otro.tienda_id, otro.pedido_id, otro.usuario_id, AHORA, AHORA, AHORA))
    pey = PeyFalso()
    with pytest.raises(c.PedidoNoCobrable):
        await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert not pey.posts and con.execute("SELECT COUNT(*) FROM cobros").fetchone()[0] == 1


async def test_cobro_vivo_se_devuelve_aunque_se_retire_el_consentimiento(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    a = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    con.execute("UPDATE tiendas SET acepto_cobros_en=NULL WHERE id=?", (s.tienda_id,))
    b = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (a.estado, b.id, len(pey.posts)) == (c.EstadoCobro.ENVIADO, a.id, 1)


async def test_cobro_vivo_no_se_revela_a_quien_no_tiene_permiso(ruta_bd, con):
    s, otro = sembrar_pedido(ruta_bd, "ACEPTADO"), sembrar_pedido(ruta_bd, "ACEPTADO")
    svc = servicio(ruta_bd)
    await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    with pytest.raises(c.SinPermiso):
        await svc.cobrar_pedido(s.pedido_id, otro.usuario_id)


def _sin_verificar(con, s):
    con.execute("UPDATE tiendas SET verificada_en=NULL WHERE id=?", (s.tienda_id,))


async def test_dos_verificaciones_seguidas_hacen_un_solo_post(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    _sin_verificar(con, s)
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    a = await svc.verificar_tienda(s.tienda_id, s.usuario_id)
    b = await svc.verificar_tienda(s.tienda_id, s.usuario_id)
    assert b.id == a.id and len(pey.posts) == 1


async def test_cuarta_verificacion_en_24_horas_excede_el_limite_sin_post(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    _sin_verificar(con, s)
    pey = PeyFalso()
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    svc = servicio(ruta_bd, pey)
    for _ in range(3):
        await svc.verificar_tienda(s.tienda_id, s.usuario_id)
    with pytest.raises(c.LimiteExcedido) as e:
        await svc.verificar_tienda(s.tienda_id, s.usuario_id)
    assert len(pey.posts) == 3 and e.value.reintentar_en == 24 * 3600


async def test_pago_durante_el_post_seguido_de_timeout_o_rechazo_sigue_pagado(ruta_bd, con):
    for n, error in enumerate((PeyIncierto("sin respuesta"), PeyRechazo("no", tipo="INVALID_REQUEST"))):
        s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
        pey = PeyFalso()

        def pago(datos):
            with transaccion(con):
                registrar_pago(con, datos["cobro_id"], f"TX-{n}", 19, AHORA + 3)

        pey.al_enviar, pey.fallo_envio = pago, error
        cobro = await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
        assert cobro.estado == c.EstadoCobro.PAGADO and fila(con, cobro.id)["estado"] == "PAGADO"
        assert fila(con, cobro.id)["error_codigo"] is None


@pytest.mark.parametrize("error", [PeyIncierto("sin respuesta"), PeyRechazo("no", tipo="INVALID_REQUEST")])
async def test_cobro_pasado_a_enviado_durante_el_post_no_retrocede(ruta_bd, con, error):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.al_enviar = lambda d: con.execute(
        "UPDATE cobros SET estado='ENVIADO', pey_transaction_id='TX-9' WHERE id=?", (d["cobro_id"],))
    pey.fallo_envio = error
    cobro = await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert cobro.estado == c.EstadoCobro.ENVIADO and fila(con, cobro.id)["error_codigo"] is None


async def test_pago_tardio_con_otro_intento_vivo_emite_no_aprobar_otro(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    primero = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, primero.id)
    segundo = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    with transaccion(con):
        assert registrar_pago(con, primero.id, "TX-1", 19, AHORA) == "APLICADO"
    assert fila(con, segundo.id)["estado"] == "ENVIADO"
    assert pendientes(con)[0].datos == {"tardio": True, "no_aprobar_otro": True}


async def test_pago_durante_el_post_sobrevive_al_200(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()

    def pago_antes_del_200(datos):
        with transaccion(con):
            assert registrar_pago(con, datos["cobro_id"], "TX-1", 19, AHORA + 3) == "APLICADO"

    pey.al_enviar = pago_antes_del_200
    cobro = await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    f = fila(con, cobro.id)
    assert (cobro.estado, f["estado"], f["pey_transaction_id"], f["pey_codi_id"]) == (
        c.EstadoCobro.PAGADO, "PAGADO", "TX-1", "CODI-1")
    assert con.execute("SELECT estado FROM pedidos").fetchone()[0] == "PAGADO"


async def test_intento_vencido_pagado_en_pey_se_registra_sin_post(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    primero = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, primero.id)
    pey.pagar("TX-1")
    with pytest.raises(c.PedidoYaPagado):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 1 and fila(con, primero.id)["estado"] == "PAGADO"
    assert con.execute("SELECT estado FROM pedidos").fetchone()[0] == "PAGADO"
    assert tipos(con) == [c.TipoEvento.COBRO_PAGADO]
    assert pendientes(con)[0].datos == {"tardio": True, "no_aprobar_otro": False}


async def test_intento_vencido_sin_id_se_busca_por_clave(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()
    pey.fallo_envio = PeyIncierto("sin respuesta")
    svc = servicio(ruta_bd, pey)
    primero = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, primero.id)
    clave = fila(con, primero.id)["clave"]
    pey.transacciones["TX-X"] = Transaccion("TX-X", "PAID", 19, AHORA, AHORA + 1, clave)
    with pytest.raises(c.PedidoYaPagado):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 1 and fila(con, primero.id)["pey_transaction_id"] == "TX-X"


@pytest.mark.parametrize("error", [PeyIncierto("caido"), PeyBusquedaAgotada("agotada"),
                                   PeyRechazo("no", tipo="NOT_FOUND")])
async def test_si_falla_la_revision_previa_no_se_crea_fila(ruta_bd, con, error):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    primero = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, primero.id)
    pey.fallo_consulta = error
    with pytest.raises(c.PeyNoDisponible):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert con.execute("SELECT COUNT(*) FROM cobros").fetchone()[0] == 1 and len(pey.posts) == 1


async def test_pago_del_intento_vencido_con_otro_monto_no_se_aplica(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    primero = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, primero.id)
    pey.pagar("TX-1", monto_centavos=25, base_centavos=25)
    with pytest.raises(c.PedidoNoCobrable):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 1 and tipos(con) == [c.TipoEvento.REVISION_MANUAL]


async def test_otro_telefono_es_sin_permiso_y_sin_post(ruta_bd):
    s, otro = sembrar_pedido(ruta_bd, "ACEPTADO"), sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    with pytest.raises(c.SinPermiso):
        await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, otro.usuario_id)
    assert not pey.posts and servicio(ruta_bd, pey).ultimo_cobro(s.pedido_id) is None


async def test_cuarto_cobro_demo_en_24_horas_excede_el_limite(ruta_bd):
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    primero, *otros = [sembrar_pedido(ruta_bd, "ACEPTADO", es_demo=True) for _ in range(4)]
    for s in otros:
        _mismo_usuario(ruta_bd, s, primero)
    for s in (primero, *otros[:2]):
        await svc.cobrar_pedido(s.pedido_id, primero.usuario_id)
    with pytest.raises(c.LimiteExcedido) as e:
        await svc.cobrar_pedido(otros[2].pedido_id, primero.usuario_id)
    assert len(pey.posts) == 3 and e.value.reintentar_en == 24 * 3600


def _demo_mismo_usuario(ruta_bd, n):
    primero, *otros = [sembrar_pedido(ruta_bd, "ACEPTADO", es_demo=True) for _ in range(n)]
    for s in otros:
        _mismo_usuario(ruta_bd, s, primero)
    return primero, otros


async def test_tres_cobros_demo_fallidos_no_bloquean_el_cuarto(ruta_bd, con):
    pey = PeyFalso()
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    svc = servicio(ruta_bd, pey)
    primero, otros = _demo_mismo_usuario(ruta_bd, 4)
    for s in (primero, *otros[:2]):
        assert (await svc.cobrar_pedido(s.pedido_id, primero.usuario_id)).estado == "FALLIDO"
    pey.fallo_envio = None
    cuarto = await svc.cobrar_pedido(otros[2].pedido_id, primero.usuario_id)
    assert cuarto.estado == "ENVIADO"


async def test_tres_cobros_demo_no_fallidos_mezclados_exceden_el_limite(ruta_bd, con):
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    primero, otros = _demo_mismo_usuario(ruta_bd, 4)
    cobros = [await svc.cobrar_pedido(s.pedido_id, primero.usuario_id) for s in (primero, *otros[:2])]
    for cobro, estado in zip(cobros, ("VENCIDO", "PAGADO", "INCIERTO")):
        con.execute("UPDATE cobros SET estado=?, pagado_en=? WHERE id=?",
                    (estado, AHORA if estado == "PAGADO" else None, cobro.id))
    with pytest.raises(c.LimiteExcedido):
        await svc.cobrar_pedido(otros[2].pedido_id, primero.usuario_id)
    assert len(pey.posts) == 3


async def test_tope_total_de_la_demo_no_cuenta_fallidos(ruta_bd, monkeypatch):
    monkeypatch.setattr(modulo_servicio, "DEMO_COBROS_TOTALES", 2)
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    a, b, d, e = [sembrar_pedido(ruta_bd, "ACEPTADO", es_demo=True) for _ in range(4)]
    await svc.cobrar_pedido(a.pedido_id, a.usuario_id)
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    assert (await svc.cobrar_pedido(b.pedido_id, b.usuario_id)).estado == "FALLIDO"
    pey.fallo_envio = None
    await svc.cobrar_pedido(d.pedido_id, d.usuario_id)
    with pytest.raises(c.LimiteExcedido):
        await svc.cobrar_pedido(e.pedido_id, e.usuario_id)


async def test_decimo_primer_intento_demo_excede_el_limite_aunque_sean_fallidos(ruta_bd, con):
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    s = sembrar_pedido(ruta_bd, "ACEPTADO", es_demo=True)
    for i in range(10):
        # Dos enviados y ocho rechazados: ninguna mezcla llega a 3 que cuenten por persona.
        pey.fallo_envio = None if i in (3, 6) else PeyRechazo("no", tipo="INVALID_REQUEST")
        cobro = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
        if cobro.estado == "ENVIADO":
            vencer(con, cobro.id)
    with pytest.raises(c.LimiteExcedido):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 10


async def test_espera_del_limite_demo_se_calcula_sin_los_fallidos(ruta_bd, con):
    pey = PeyFalso()
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    svc = servicio(ruta_bd, pey)
    primero, otros = _demo_mismo_usuario(ruta_bd, 4)
    viejo = await svc.cobrar_pedido(primero.pedido_id, primero.usuario_id)
    con.execute("UPDATE cobros SET creado_en=? WHERE id=?", (AHORA - 3600, viejo.id))
    pey.fallo_envio = None
    for s in otros[:3]:
        await svc.cobrar_pedido(s.pedido_id, primero.usuario_id)
    with pytest.raises(c.LimiteExcedido) as e:
        await svc.cobrar_pedido(primero.pedido_id, primero.usuario_id)
    assert e.value.reintentar_en == 24 * 3600


def _mismo_usuario(ruta_bd, s, dueno):
    con = conectar(ruta_bd)
    try:
        tel = con.execute("SELECT telefono FROM usuarios WHERE telegram_user_id=?",
                          (dueno.usuario_id,)).fetchone()[0]
        con.execute("UPDATE usuarios SET telefono=NULL WHERE telegram_user_id=?", (s.usuario_id,))
        con.execute("UPDATE tiendas SET telefono=? WHERE id=?", (tel, s.tienda_id))
    finally:
        con.close()


async def test_cobros_desactivados_no_envia(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    svc = ServicioCobros(Config(ruta_bd=ruta_bd, cobros_activos=False), pey, reloj=lambda: AHORA)
    with pytest.raises(c.CobrosDesactivados):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert not pey.posts and svc.ultimo_cobro(s.pedido_id) is None


async def test_monto_de_101_centavos_en_demo_no_permitido(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=101, es_demo=True)
    pey = PeyFalso()
    with pytest.raises(c.MontoNoPermitido):
        await servicio(ruta_bd, pey, monto_maximo_centavos=500).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert not pey.posts


async def test_monto_sobre_el_maximo_global_no_permitido(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=101)
    pey = PeyFalso()
    with pytest.raises(c.MontoNoPermitido):
        await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert not pey.posts


async def test_rechazos_de_pey_no_cuentan_para_el_limite_por_pedido(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    svc = servicio(ruta_bd, pey)
    for _ in range(5):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    sexto = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert (sexto.intento, sexto.estado, len(pey.posts)) == (6, c.EstadoCobro.FALLIDO, 6)


async def test_decimo_primer_rechazo_de_un_pedido_real_excede_el_tope_total(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    svc = servicio(ruta_bd, pey)
    for _ in range(10):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    with pytest.raises(c.LimiteExcedido, match="totales"):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 10


async def test_sexto_intento_incierto_de_un_pedido_real_excede_el_limite(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = PeyFalso()
    pey.fallo_envio = PeyIncierto("sin respuesta")
    svc = servicio(ruta_bd, pey)
    for _ in range(5):
        cobro = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
        assert cobro.estado == c.EstadoCobro.INCIERTO
        with transaccion(con):
            vencer(con, cobro.id)
    with pytest.raises(c.LimiteExcedido, match="intentos por pedido"):
        await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 5


async def test_total_que_no_cuadra_con_las_lineas(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    con.execute("UPDATE pedidos SET total_centavos=20 WHERE id=?", (s.pedido_id,))
    pey = PeyFalso()
    with pytest.raises(c.PedidoNoCobrable):
        await servicio(ruta_bd, pey).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert not pey.posts


async def _cobro_enviado(ruta_bd, total=19):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=total)
    cobro = await servicio(ruta_bd).cobrar_pedido(s.pedido_id, s.usuario_id)
    return s, cobro


async def test_registrar_pago_con_monto_distinto_pide_revision(ruta_bd, con):
    s, cobro = await _cobro_enviado(ruta_bd)
    with transaccion(con):
        assert registrar_pago(con, cobro.id, "TX-1", 20, AHORA) == "REVISION"
    with transaccion(con):  # repetirlo no duplica el aviso
        assert registrar_pago(con, cobro.id, "TX-1", 20, AHORA) == "REVISION"
    assert fila(con, cobro.id)["estado"] == "ENVIADO"
    assert tipos(con) == [c.TipoEvento.REVISION_MANUAL]


async def test_segundo_intento_pagado_emite_pago_duplicado(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = PeyFalso()
    svc = servicio(ruta_bd, pey)
    primero = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, primero.id)
    segundo = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    with transaccion(con):
        assert registrar_pago(con, segundo.id, "TX-2", 19, AHORA) == "APLICADO"
    with transaccion(con):
        assert registrar_pago(con, primero.id, "TX-1", 19, AHORA) == "APLICADO"
    assert tipos(con) == [c.TipoEvento.COBRO_PAGADO, c.TipoEvento.PAGO_DUPLICADO]
    assert pendientes(con)[1].datos == {"monto_centavos": 19}


async def test_registrar_pago_repetido_no_emite_nada_nuevo(ruta_bd, con):
    s, cobro = await _cobro_enviado(ruta_bd)
    with transaccion(con):
        assert registrar_pago(con, cobro.id, "TX-1", 19, AHORA) == "APLICADO"
    antes = tuple(fila(con, cobro.id))
    with transaccion(con):
        assert registrar_pago(con, cobro.id, "TX-1", 19, AHORA + 99) == "REPETIDO"
    assert tuple(fila(con, cobro.id)) == antes and tipos(con) == [c.TipoEvento.COBRO_PAGADO]


async def test_registrar_pago_exige_transaccion(ruta_bd, con):
    s, cobro = await _cobro_enviado(ruta_bd)
    with pytest.raises(RuntimeError):
        registrar_pago(con, cobro.id, "TX-1", 19, AHORA)


async def test_pago_con_otra_transaccion_pide_revision(ruta_bd, con):
    s, cobro = await _cobro_enviado(ruta_bd)
    with transaccion(con):
        assert registrar_pago(con, cobro.id, "TX-OTRA", 19, AHORA) == "REVISION"
    assert fila(con, cobro.id)["estado"] == "ENVIADO"


def test_monto_pagado_prefiere_la_base_sobre_el_total():
    tx = Transaccion("T", "PAID", 119, 0, 1, "k", base_centavos=100, comision_centavos=19)
    assert monto_pagado(tx) == 100
    assert monto_pagado(replace(tx, base_centavos=None)) == 119


async def test_pago_con_comision_se_acepta_por_la_base(ruta_bd, con):
    s, cobro = await _cobro_enviado(ruta_bd, total=100)
    tx = Transaccion("TX-1", "PAID", 119, AHORA, AHORA, "k", base_centavos=100, comision_centavos=19)
    with transaccion(con):
        assert registrar_pago(con, cobro.id, tx.id, monto_pagado(tx), AHORA) == "APLICADO"
