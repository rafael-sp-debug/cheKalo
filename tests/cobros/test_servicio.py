import asyncio
import base64
import json
import logging
import sqlite3
from dataclasses import replace

import httpx
import pytest

from chekalo import contrato as c
from chekalo.cobros import servicio as modulo_servicio
from chekalo.cobros.conciliador import recuperar_al_arrancar, revisar_vencidos, una_pasada
from chekalo.cobros.pey import (PeyBusquedaAgotada, PeyCliente, PeyIncierto, PeyRechazo, PushEnviado,
                                Transaccion)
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
    svc = servicio(ruta_bd, pey)
    for _ in range(3):
        vencer(con, (await svc.verificar_tienda(s.tienda_id, s.usuario_id)).id)
    with pytest.raises(c.LimiteExcedido) as e:
        await svc.verificar_tienda(s.tienda_id, s.usuario_id)
    assert len(pey.posts) == 3 and e.value.reintentar_en == 24 * 3600


async def test_verificaciones_rechazadas_no_cuentan_para_el_limite_pero_si_para_el_tope_total(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    _sin_verificar(con, s)
    pey = PeyFalso()
    pey.fallo_envio = PeyRechazo("no", tipo="INVALID_REQUEST")
    svc = servicio(ruta_bd, pey)
    for _ in range(10):
        assert (await svc.verificar_tienda(s.tienda_id, s.usuario_id)).estado == c.EstadoCobro.FALLIDO
    with pytest.raises(c.LimiteExcedido, match="totales"):
        await svc.verificar_tienda(s.tienda_id, s.usuario_id)
    assert len(pey.posts) == 10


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


PNG = b"\x89PNG\r\n\x1a\n" + b"datos-del-png"
IMAGEN = base64.b64encode(PNG).decode()
CLABE = "012345678901234567"


class ServidorPey:
    """Pey por HTTP detrás del `PeyCliente` real. Cada petición exige que la base esté libre."""

    def __init__(self, ruta_bd):
        self.ruta_bd = ruta_bd
        self.posts, self.gets, self.txs = [], [], []
        self.falla_push = self.falla_qr = None
        self.lista_qr_404 = None  # tipo del error, si la lista del QR responde 404
        self.cliente = PeyCliente("llave", "produccion", transporte=httpx.MockTransport(self._atender))

    async def _atender(self, peticion):
        await asyncio.sleep(0.005)
        con = sqlite3.connect(self.ruta_bd, timeout=0, isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")  # falla si alguien espera a Pey con una transacción abierta
            con.execute("ROLLBACK")
        finally:
            con.close()
        ruta = peticion.url.path
        if peticion.method == "POST":
            cuerpo = json.loads(peticion.content)
            self.posts.append((ruta, cuerpo))
            falla = self.falla_qr if ruta == "/codi/qr" else self.falla_push
            if isinstance(falla, Exception):
                raise falla
            if falla is not None:
                return falla
            n = len(self.posts)
            if ruta == "/codi/qr":
                return httpx.Response(201, json={"id": f"QR{n}", "qrString": "cadena-secreta", "qrImage": IMAGEN})
            self.agregar(f"PN{n}", cuerpo["metadata"]["cobroClave"], estado="PENDING")
            return httpx.Response(200, json={"transactionId": f"PN{n}", "codiId": "1"})
        self.gets.append(ruta)
        if ruta.startswith("/transaction/codi/qr/"):
            if self.lista_qr_404:
                return error_http(404, self.lista_qr_404)
            txs = [t for t in self.txs if t["qr"] == ruta.rsplit("/", 1)[1]]
            return httpx.Response(200, json={"items": txs, "nextToken": None})
        if ruta == "/transaction/api-key":
            return httpx.Response(200, json={"items": self.txs, "nextToken": None})
        return httpx.Response(200, json=next(t for t in self.txs if t["id"] == ruta.rsplit("/", 1)[1]))

    def agregar(self, id_, clave=None, *, qr=None, estado="PAID", pagado_en=AHORA + 5, rastreo="0192191042"):
        tx = {"id": id_, "status": estado, "amount": 0.19, "dateCreated": AHORA, "qr": qr,
              "metadata": {"clabe": CLABE, "trackingKey": rastreo,
                           "externalMetadata": {"cobroClave": clave} if clave else {}}}
        if estado == "PAID":
            tx["datePaid"] = pagado_en
        self.txs.insert(0, tx)  # la más nueva primero, como Pey


def error_http(estado, tipo):
    return httpx.Response(estado, json={"error": {"message": "x", "type": tipo, "requestId": "r"}})


def tabla(con, nombre):
    return [tuple(f) for f in con.execute(f"SELECT * FROM {nombre}")]


def avisos(con):
    return [(e.tipo.value, e.datos) for e in pendientes(con, reloj=lambda: AHORA + 10**6)]


async def test_qr_creado_queda_incierto_con_su_imagen_y_el_concepto_lleva_el_codigo(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    cobro = await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    f = fila(con, cobro.id)
    assert (cobro.estado, cobro.vence_en, f["pey_transaction_id"], cobro.error_codigo) == (
        c.EstadoCobro.INCIERTO, AHORA + 360, None, None)
    assert tabla(con, "cobros_qr") == [(cobro.id, "QR1", PNG)]
    assert pey.posts == [("/codi/qr", {
        "amount": 0.19, "concept": f"Pedido {s.pedido_id} codigo {f['clave'][:4].upper()}",
        "expiration": 360, "numRef": str(1_000_000 + cobro.id), "generateImage": True,
        "metadata": {"cobroClave": f["clave"], "entorno": "produccion"}})]


@pytest.mark.parametrize("falla,codigo", [
    (error_http(400, "INVALID_AMOUNT"), "INVALID_AMOUNT"),
    (error_http(500, "INTERNAL_SERVER_ERROR"), "INTERNAL_SERVER_ERROR"),
    (httpx.ReadTimeout("lento"), "PEY_INCIERTO"),
    (httpx.Response(201, json={"id": "QR1", "qrImage": None}), "PEY_INCIERTO"),
    (httpx.Response(201, json={"id": "QR1", "qrImage": "%%%"}), "PEY_INCIERTO"),
    (RuntimeError("raro"), "ERROR_INESPERADO"),
])
async def test_cualquier_fallo_al_crear_el_qr_es_fallido_y_se_puede_pedir_otro(ruta_bd, con, falla, codigo):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    pey.falla_qr = falla
    svc = servicio(ruta_bd, pey.cliente)
    a = await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert (a.estado, a.error_codigo, len(pey.posts)) == (c.EstadoCobro.FALLIDO, codigo, 1)
    assert tabla(con, "cobros_qr") == []
    pey.falla_qr = None
    b = await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert (b.intento, b.estado, len(pey.posts)) == (2, c.EstadoCobro.INCIERTO, 2)


async def test_un_qr_id_repetido_deja_fallido_el_cobro_nuevo(ruta_bd, con):
    a, b = sembrar_pedido(ruta_bd, "ACEPTADO"), sembrar_pedido(ruta_bd, "ACEPTADO")
    pey = ServidorPey(ruta_bd)
    pey.falla_qr = httpx.Response(201, json={"id": "IGUAL", "qrImage": IMAGEN})
    svc = servicio(ruta_bd, pey.cliente)
    primero = await svc.cobrar_con_qr(a.pedido_id, a.usuario_id)
    segundo = await svc.cobrar_con_qr(b.pedido_id, b.usuario_id)
    assert (primero.estado, segundo.estado) == (c.EstadoCobro.INCIERTO, c.EstadoCobro.FALLIDO)
    assert [f[0] for f in tabla(con, "cobros_qr")] == [primero.id]


async def test_si_el_cobro_se_pago_durante_el_post_no_se_guarda_el_qr(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    svc = servicio(ruta_bd, pey.cliente)
    real = pey.cliente.crear_qr

    async def con_pago(**datos):
        creado = await real(**datos)
        with transaccion(con):
            registrar_pago(con, datos["cobro_id"], "TX-1", 19, AHORA)
        return creado

    pey.cliente.crear_qr = con_pago
    cobro = await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert cobro.estado == c.EstadoCobro.PAGADO and tabla(con, "cobros_qr") == []


async def test_veinte_llamadas_mitad_push_y_mitad_qr_hacen_un_solo_post(ruta_bd):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    svc = servicio(ruta_bd, pey.cliente)
    cobros = await asyncio.gather(*(
        (svc.cobrar_con_qr if i % 2 else svc.cobrar_pedido)(s.pedido_id, s.usuario_id) for i in range(20)))
    assert len(pey.posts) == 1 and len({x.id for x in cobros}) == 1
    otro = await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert otro.id == cobros[0].id and len(pey.posts) == 1


async def _qr_vencido(ruta_bd, con, pey):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    cobro = await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    vencer(con, cobro.id)
    return s, cobro


async def test_qr_vencido_y_pagado_dos_veces_se_registra_antes_de_abrir_otro(ruta_bd, con):
    pey = ServidorPey(ruta_bd)
    s, cobro = await _qr_vencido(ruta_bd, con, pey)
    pey.agregar("TX-1", qr="QR1", pagado_en=AHORA + 5)
    pey.agregar("TX-2", qr="QR1", pagado_en=AHORA + 9)
    with pytest.raises(c.PedidoYaPagado):
        await servicio(ruta_bd, pey.cliente).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert fila(con, cobro.id)["pey_transaction_id"] == "TX-1" and len(pey.posts) == 1
    assert avisos(con) == [("COBRO_PAGADO", {"tardio": True, "no_aprobar_otro": False}),
                           ("PAGO_DUPLICADO", {"monto_centavos": 19, "transaccion": "TX-2"})]


async def test_pago_tardio_de_un_qr_con_otro_cobro_vivo_y_con_el_pedido_ya_pagado(ruta_bd, con):
    pey = ServidorPey(ruta_bd)
    s, viejo = await _qr_vencido(ruta_bd, con, pey)
    vivo = await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    pey.agregar("TX-V", qr="QR1")
    await revisar_vencidos(ruta_bd, pey.cliente, lambda: AHORA + 20)
    assert avisos(con) == [("COBRO_PAGADO", {"tardio": True, "no_aprobar_otro": True})]
    pey.agregar("TX-N", qr="QR2")
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 30)
    assert [fila(con, i)["estado"] for i in (viejo.id, vivo.id)] == ["PAGADO", "PAGADO"]
    assert avisos(con)[1:] == [("PAGO_DUPLICADO", {"monto_centavos": 19})]


async def test_si_no_se_puede_revisar_el_qr_vencido_no_se_abre_otro(ruta_bd, con):
    pey = ServidorPey(ruta_bd)
    s, _ = await _qr_vencido(ruta_bd, con, pey)

    async def caido(qr_id):
        raise PeyIncierto("caido")

    pey.cliente.transacciones_de_qr = caido
    with pytest.raises(c.PeyNoDisponible):
        await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 1


async def test_proceso_muerto_al_crear_el_qr_vence_y_permite_otro(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    svc = servicio(ruta_bd, pey.cliente)

    async def muere(**datos):
        raise asyncio.CancelledError

    real, pey.cliente.crear_qr = pey.cliente.crear_qr, muere
    with pytest.raises(asyncio.CancelledError):
        await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    cobro = svc.ultimo_cobro(s.pedido_id)
    assert cobro.estado == c.EstadoCobro.CREADO
    pey.cliente.crear_qr = real
    recuperar_al_arrancar(ruta_bd, lambda: AHORA + 1)
    assert fila(con, cobro.id)["estado"] == "INCIERTO"
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 390 + 121)
    assert fila(con, cobro.id)["estado"] == "VENCIDO"
    otro = await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert (otro.intento, otro.estado, len(pey.posts)) == (2, c.EstadoCobro.INCIERTO, 1)


async def test_dos_push_y_un_qr_agotan_la_demo_y_el_cuarto_no_llama_a_pey(ruta_bd):
    pey = ServidorPey(ruta_bd)
    svc = servicio(ruta_bd, pey.cliente)
    primero, otros = _demo_mismo_usuario(ruta_bd, 4)
    uid = primero.usuario_id
    await svc.cobrar_pedido(primero.pedido_id, uid)
    await svc.cobrar_pedido(otros[0].pedido_id, uid)
    await svc.cobrar_con_qr(otros[1].pedido_id, uid)
    antes = (len(pey.posts), len(pey.gets))
    for cobrar in (svc.cobrar_con_qr, svc.cobrar_pedido):
        with pytest.raises(c.LimiteExcedido):
            await cobrar(otros[2].pedido_id, uid)
    assert (len(pey.posts), len(pey.gets)) == antes == (3, 0)


async def _push_con_rechazo_dudoso(ruta_bd, estado_http=400):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    pey.falla_push = error_http(estado_http, "CREATE_CODI_PN_ERROR")
    cobro = await servicio(ruta_bd, pey.cliente).cobrar_pedido(s.pedido_id, s.usuario_id)
    pey.falla_push = None
    return s, pey, cobro


async def test_create_codi_pn_error_es_fallido_con_400_e_incierto_con_500(ruta_bd):
    _, _, con_400 = await _push_con_rechazo_dudoso(ruta_bd, 400)
    _, _, con_500 = await _push_con_rechazo_dudoso(ruta_bd, 500)
    assert (con_400.estado, con_400.error_codigo) == (c.EstadoCobro.FALLIDO, "CREATE_CODI_PN_ERROR")
    assert con_500.estado == c.EstadoCobro.INCIERTO


async def test_tras_create_codi_pn_error_se_busca_el_intento_antes_de_abrir_un_qr(ruta_bd, con):
    s, pey, cobro = await _push_con_rechazo_dudoso(ruta_bd)
    otro = await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert pey.gets == ["/transaction/api-key"]
    assert (otro.estado, len(pey.posts)) == (c.EstadoCobro.INCIERTO, 2)


async def test_create_codi_pn_error_que_aparece_pagado_se_registra_y_no_abre_otro(ruta_bd, con):
    s, pey, cobro = await _push_con_rechazo_dudoso(ruta_bd)
    pey.agregar("TX-1", fila(con, cobro.id)["clave"])
    with pytest.raises(c.PedidoYaPagado):
        await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert fila(con, cobro.id)["estado"] == "PAGADO" and len(pey.posts) == 1


async def test_create_codi_pn_error_que_aparece_pendiente_bloquea_solo_mientras_se_puede_pagar(ruta_bd, con):
    s, pey, cobro = await _push_con_rechazo_dudoso(ruta_bd)
    pey.agregar("TX-1", fila(con, cobro.id)["clave"], estado="PENDING")
    svc = servicio(ruta_bd, pey.cliente)
    svc.reloj = lambda: cobro.vence_en + 120
    with pytest.raises(c.PeyNoDisponible):
        await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert fila(con, cobro.id)["estado"] == "FALLIDO" and len(pey.posts) == 1
    svc.reloj = lambda: cobro.vence_en + 121
    assert (await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)).estado == c.EstadoCobro.INCIERTO


async def test_un_rechazo_dudoso_que_aparece_durante_la_revision_impide_abrir_otro(ruta_bd, con):
    s, pey, primero = await _push_con_rechazo_dudoso(ruta_bd)
    real = pey.cliente.buscar_por_clave

    async def otra_llamada_gana(clave, creado_en):
        con.execute("INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
                    " monto_centavos, num_ref, estado, error_codigo, vence_en, creado_en, actualizado_en)"
                    " VALUES ('k2','PEDIDO',?,?,?,2,19,'1000002','FALLIDO','CREATE_CODI_PN_ERROR',?,?,?)",
                    (s.tienda_id, s.pedido_id, s.usuario_id, AHORA + 390, AHORA, AHORA))
        return await real(clave, creado_en)

    pey.cliente.buscar_por_clave = otra_llamada_gana
    with pytest.raises(c.PeyNoDisponible):
        await servicio(ruta_bd, pey.cliente).cobrar_pedido(s.pedido_id, s.usuario_id)
    assert len(pey.posts) == 1


@pytest.mark.parametrize("rastreo", [192191042, "", "AB-12"])
async def test_una_clave_de_rastreo_rara_no_impide_registrar_el_pago(ruta_bd, con, rastreo):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    cobro = await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    pey.agregar("TX-1", qr="QR1", rastreo=rastreo)
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 10)
    assert fila(con, cobro.id)["estado"] == "PAGADO" and tabla(con, "cobros_rastreo") == []


async def test_pago_tardio_por_push_tambien_guarda_la_clave_de_rastreo(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    svc = servicio(ruta_bd, pey.cliente)
    cobro = await svc.cobrar_pedido(s.pedido_id, s.usuario_id)
    vencer(con, cobro.id)
    pey.txs.clear()
    pey.agregar("PN1", fila(con, cobro.id)["clave"])
    with pytest.raises(c.PedidoYaPagado):
        await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    assert tabla(con, "cobros_rastreo") == [(cobro.id, "0192191042")]


async def test_el_registro_no_lleva_la_imagen_ni_la_cadena_del_qr_ni_la_clabe(ruta_bd, con, caplog):
    caplog.set_level(logging.DEBUG)
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    svc = servicio(ruta_bd, pey.cliente)
    pey.falla_qr = httpx.Response(201, json={"id": "a/b", "qrString": "cadena-secreta", "qrImage": IMAGEN})
    await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    pey.falla_qr = None
    cobro = await svc.cobrar_con_qr(s.pedido_id, s.usuario_id)
    pey.agregar("TX-1", qr="QR2")
    pey.agregar("TX-2", qr="QR2")
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 10)
    assert fila(con, cobro.id)["estado"] == "PAGADO" and caplog.records
    for secreto in (IMAGEN, "datos-del-png", "cadena-secreta", CLABE):
        assert secreto not in caplog.text


@pytest.mark.parametrize("revisar,ahora", [(una_pasada, AHORA + 390 + 120), (revisar_vencidos, AHORA + 86_399)])
async def test_create_codi_pn_error_pagado_sin_webhook_lo_registra_el_conciliador(ruta_bd, con, revisar, ahora):
    s, pey, cobro = await _push_con_rechazo_dudoso(ruta_bd)
    pey.agregar("TX-1", fila(con, cobro.id)["clave"])
    for _ in range(2):
        await revisar(ruta_bd, pey.cliente, lambda: ahora)
    assert (fila(con, cobro.id)["estado"], fila(con, cobro.id)["pey_transaction_id"]) == ("PAGADO", "TX-1")
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
    assert avisos(con) == [("COBRO_PAGADO", {"tardio": False, "no_aprobar_otro": False})]


async def test_otro_rechazo_no_se_consulta_y_el_dudoso_sin_pagar_sigue_fallido(ruta_bd, con):
    s, pey, dudoso = await _push_con_rechazo_dudoso(ruta_bd)
    pey.agregar("TX-1", fila(con, dudoso.id)["clave"], estado="PENDING")
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 10)
    assert pey.gets == ["/transaction/api-key"]
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 390 + 121)
    assert len(pey.gets) == 1 and fila(con, dudoso.id)["estado"] == "FALLIDO" and avisos(con) == []
    con.execute("UPDATE cobros SET error_codigo='INVALID_STATE'")
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 10)
    await revisar_vencidos(ruta_bd, pey.cliente, lambda: AHORA + 3600)
    assert len(pey.gets) == 1


async def test_push_dudoso_y_qr_pagados_los_dos_emiten_un_solo_pago_duplicado(ruta_bd, con):
    s, pey, push = await _push_con_rechazo_dudoso(ruta_bd)
    # Pey todavía no muestra el push cuando la tienda pide el QR.
    qr = await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    pey.agregar("TX-P", fila(con, push.id)["clave"])
    pey.agregar("TX-Q", fila(con, qr.id)["clave"], qr="QR2")
    for segundos in (60, 120):
        await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + segundos)
    await revisar_vencidos(ruta_bd, pey.cliente, lambda: AHORA + 3600)
    assert [fila(con, i)["estado"] for i in (push.id, qr.id)] == ["PAGADO", "PAGADO"]
    assert [tipo for tipo, _ in avisos(con)] == ["COBRO_PAGADO", "PAGO_DUPLICADO"]


async def _qr_con_lista_404(ruta_bd, con, tipo="NOT_FOUND"):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=19)
    pey = ServidorPey(ruta_bd)
    pey.lista_qr_404 = tipo
    cobro = await servicio(ruta_bd, pey.cliente).cobrar_con_qr(s.pedido_id, s.usuario_id)
    return pey, cobro, fila(con, cobro.id)["clave"]


async def test_con_404_en_la_lista_del_qr_se_ven_los_dos_pagos(ruta_bd, con):
    pey, cobro, clave = await _qr_con_lista_404(ruta_bd, con)
    pey.agregar("TX-1", clave, pagado_en=AHORA + 5)
    pey.agregar("TX-2", clave, pagado_en=AHORA + 9)
    for segundos in (60, 120):
        await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + segundos)
    assert fila(con, cobro.id)["pey_transaction_id"] == "TX-1"
    assert avisos(con) == [("COBRO_PAGADO", {"tardio": False, "no_aprobar_otro": False}),
                           ("PAGO_DUPLICADO", {"monto_centavos": 19, "transaccion": "TX-2"})]


async def test_con_404_en_la_lista_del_qr_una_pendiente_mas_nueva_no_tapa_el_pago(ruta_bd, con):
    pey, cobro, clave = await _qr_con_lista_404(ruta_bd, con)
    pey.agregar("TX-1", clave)
    pey.agregar("TX-2", clave, estado="PENDING")
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 60)
    assert (fila(con, cobro.id)["estado"], fila(con, cobro.id)["pey_transaction_id"]) == ("PAGADO", "TX-1")


async def test_un_404_con_otro_tipo_no_deja_el_qr_vivo_para_siempre(ruta_bd, con):
    pey, cobro, _ = await _qr_con_lista_404(ruta_bd, con, "QR_NOT_FOUND")
    await una_pasada(ruta_bd, pey.cliente, lambda: AHORA + 360 + 121)
    assert fila(con, cobro.id)["estado"] == "VENCIDO"
