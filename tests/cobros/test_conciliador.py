import logging

import pytest

from chekalo.cobros.conciliador import (correr, recuperar_al_arrancar, revisar_vencidos,
                                         una_pasada)
from chekalo.cobros.pey import PeyIncierto, PeyLimite, PeyRechazo, Transaccion
from chekalo.cobros.servicio import registrar_pago
from chekalo.db import conectar, preparar, transaccion
from chekalo.eventos import pendientes
from tests.compartido.semillas import AHORA, sembrar_pedido


@pytest.fixture
def ruta_bd(tmp_path):
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    return ruta


@pytest.fixture
def con(ruta_bd):
    conexion = conectar(ruta_bd)
    yield conexion
    conexion.close()


class PushProhibido(BaseException):
    """BaseException a propósito: el `except Exception` del conciliador no puede taparla."""


PEYS = []


@pytest.fixture(autouse=True)
def nadie_manda_un_push():
    PEYS.clear()
    yield
    assert [l for p in PEYS for l in p.llamadas if l[0] in ("enviar_push", "crear_qr")] == []


class PeyFalso:
    """Solo lee: si el conciliador llama a `enviar_push`, la llamada queda anotada y la prueba falla."""

    def __init__(self, *, tx=None, falla=None, durante=None, qr=(), falla_qr=None):
        self.qr, self.falla_qr = list(qr), falla_qr
        self.tx, self.falla, self.durante, self.llamadas = tx, falla, durante, []
        PEYS.append(self)

    async def enviar_push(self, **kw):
        self.llamadas.append(("enviar_push", kw))
        raise PushProhibido("el conciliador no manda cobros")

    async def crear_qr(self, **kw):
        self.llamadas.append(("crear_qr", kw))
        raise PushProhibido("el conciliador no manda cobros")

    async def transacciones_de_qr(self, qr_id):
        self.llamadas.append(("qr", qr_id))
        if self.durante:
            self.durante()
        if self.falla_qr:
            raise self.falla_qr
        return self.qr

    async def _responder(self):
        if self.durante:
            self.durante()
        if self.falla:
            raise self.falla
        return self.tx

    async def consultar(self, transaction_id):
        self.llamadas.append(("consultar", transaction_id))
        return await self._responder()

    async def buscar_por_clave(self, clave, creado_en):
        self.llamadas.append(("buscar", clave))
        return await self._responder()

    async def transacciones_de_clave(self, clave, creado_en):
        self.llamadas.append(("todas", clave))
        hallada = await self._responder()
        return [] if hallada is None else [hallada]


def tx(estado, id_="TX-1", monto=19, **kw):
    return Transaccion(id=id_, estado=estado, monto_centavos=monto, creado_en=AHORA,
                       pagado_en=AHORA + 5 if estado == "PAID" else None, cobro_clave=None, **kw)


def cobro(ruta_bd, con, estado, *, tx_id="TX-1", vence_en=AHORA + 360, creado_en=AHORA, monto=19,
          pedido=None):
    s = pedido or sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=monto)
    intento = con.execute("SELECT COUNT(*)+1 FROM cobros WHERE pedido_id=?", (s.pedido_id,)).fetchone()[0]
    return s, con.execute(
        "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
        " monto_centavos, num_ref, estado, pey_transaction_id, vence_en, creado_en, actualizado_en)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (f"clave-{s.pedido_id}-{intento}", "PEDIDO", s.tienda_id, s.pedido_id, s.usuario_id, intento,
         monto, f"100000{intento}", estado, tx_id, vence_en, creado_en, creado_en)).lastrowid


def leer(con, cobro_id):
    return con.execute("SELECT estado, pey_transaction_id, vence_en FROM cobros WHERE id=?",
                       (cobro_id,)).fetchone()


def avisos(con):
    return [e.tipo.value for e in pendientes(con, reloj=lambda: AHORA + 10**6)]


async def test_pey_paid_sin_webhook_deja_el_mismo_estado_y_un_aviso(ruta_bd, con):
    s, cid = cobro(ruta_bd, con, "ENVIADO")
    pey = PeyFalso(tx=tx("PAID"))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    await una_pasada(ruta_bd, pey, lambda: AHORA + 20)
    assert leer(con, cid)["estado"] == "PAGADO"
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
    assert avisos(con) == ["COBRO_PAGADO"]
    assert pey.llamadas == [("consultar", "TX-1")]  # el segundo vuelo ya no ve cobros vivos


async def test_paid_con_monto_distinto_no_marca_pagado(ruta_bd, con):
    s, cid = cobro(ruta_bd, con, "ENVIADO")
    await una_pasada(ruta_bd, PeyFalso(tx=tx("PAID", monto=20)), lambda: AHORA + 10)
    assert leer(con, cid)["estado"] == "ENVIADO"
    assert avisos(con) == ["REVISION_MANUAL"]


async def test_vence_solo_pasado_vence_en_mas_120_con_pey_pending(ruta_bd, con):
    s, cid = cobro(ruta_bd, con, "ENVIADO")
    pey = PeyFalso(tx=tx("PENDING"))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 360 + 120)  # justo en el límite: aún vivo
    assert leer(con, cid)["estado"] == "ENVIADO" and avisos(con) == []
    await una_pasada(ruta_bd, pey, lambda: AHORA + 360 + 121)
    assert leer(con, cid)["estado"] == "VENCIDO"
    assert avisos(con) == ["COBRO_VENCIDO"]


@pytest.mark.parametrize("error", [PeyIncierto("caido"), RuntimeError("raro")])
async def test_si_la_consulta_falla_el_cobro_sigue_vivo(ruta_bd, con, error):
    s, cid = cobro(ruta_bd, con, "ENVIADO")
    await una_pasada(ruta_bd, PeyFalso(falla=error), lambda: AHORA + 10_000)
    assert leer(con, cid)["estado"] == "ENVIADO" and avisos(con) == []


async def test_un_error_en_un_cobro_no_detiene_la_pasada(ruta_bd, con):
    _, malo = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-MALO")
    _, bueno = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-1")

    class Mixto(PeyFalso):
        async def consultar(self, transaction_id):
            if transaction_id == "TX-MALO":
                raise PeyIncierto("caido")
            return tx("PAID")

    await una_pasada(ruta_bd, Mixto(), lambda: AHORA + 10)
    assert (leer(con, malo)["estado"], leer(con, bueno)["estado"]) == ("ENVIADO", "PAGADO")


async def test_429_corta_la_pasada_y_la_devuelve(ruta_bd, con):
    _, a = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-A")
    _, b = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-B")
    pey = PeyFalso(falla=PeyLimite("limite"))
    assert await una_pasada(ruta_bd, pey, lambda: AHORA + 10) is True
    assert pey.llamadas == [("consultar", "TX-A")]


async def test_incierto_hallado_pendiente_pasa_a_enviado(ruta_bd, con):
    _, cid = cobro(ruta_bd, con, "INCIERTO", tx_id=None, vence_en=AHORA + 390)
    pey = PeyFalso(tx=tx("PENDING", id_="TX-7"))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 30)
    f = leer(con, cid)
    assert (f["estado"], f["pey_transaction_id"], f["vence_en"]) == ("ENVIADO", "TX-7", AHORA + 360)
    assert pey.llamadas[0][0] == "buscar"


async def test_incierto_hallado_pagado_pasa_a_pagado_y_completa_el_id(ruta_bd, con):
    _, cid = cobro(ruta_bd, con, "INCIERTO", tx_id=None)
    await una_pasada(ruta_bd, PeyFalso(tx=tx("PAID", id_="TX-7")), lambda: AHORA + 30)
    assert tuple(leer(con, cid))[:2] == ("PAGADO", "TX-7")


async def test_incierto_no_hallado_solo_vence_pasado_el_plazo(ruta_bd, con):
    _, cid = cobro(ruta_bd, con, "INCIERTO", tx_id=None, vence_en=AHORA + 390)
    pey = PeyFalso(tx=None)
    await una_pasada(ruta_bd, pey, lambda: AHORA + 390 + 120)
    assert leer(con, cid)["estado"] == "INCIERTO"
    await una_pasada(ruta_bd, pey, lambda: AHORA + 390 + 121)
    assert leer(con, cid)["estado"] == "VENCIDO"


async def test_creado_pasa_a_incierto_tras_120_s_y_se_busca_por_clave(ruta_bd, con):
    _, cid = cobro(ruta_bd, con, "CREADO", tx_id=None, vence_en=AHORA + 390)
    pey = PeyFalso(tx=None)
    await una_pasada(ruta_bd, pey, lambda: AHORA + 120)
    assert leer(con, cid)["estado"] == "CREADO" and pey.llamadas == []
    await una_pasada(ruta_bd, pey, lambda: AHORA + 121)
    assert leer(con, cid)["estado"] == "INCIERTO" and pey.llamadas[0][0] == "buscar"


async def test_vencer_no_avisa_si_el_pedido_ya_esta_pagado_por_otro_intento(ruta_bd, con):
    s, viejo = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-A")
    con.execute("UPDATE cobros SET estado='VENCIDO' WHERE id=?", (viejo,))
    _, nuevo = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-B", pedido=s)
    con.execute("UPDATE cobros SET estado='VENCIDO' WHERE id=?", (nuevo,))
    _, tercero = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-C", pedido=s)
    with transaccion(con):
        registrar_pago(con, nuevo, "TX-B", 19, AHORA + 1)  # el intento vencido se pagó tarde
    antes = avisos(con)
    await una_pasada(ruta_bd, PeyFalso(tx=tx("PENDING", id_="TX-C")), lambda: AHORA + 10_000)
    assert leer(con, tercero)["estado"] == "VENCIDO"
    assert avisos(con) == antes and "COBRO_VENCIDO" not in antes


async def test_vencer_un_cobro_con_el_pedido_aceptado_emite_cobro_vencido(ruta_bd, con):
    s, viejo = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-A")
    await una_pasada(ruta_bd, PeyFalso(tx=tx("PENDING", id_="TX-A")), lambda: AHORA + 10_000)
    assert avisos(con) == ["COBRO_VENCIDO"]


def test_al_arrancar_un_creado_huerfano_pasa_a_incierto(ruta_bd, con):
    _, creado = cobro(ruta_bd, con, "CREADO", tx_id=None)
    _, enviado = cobro(ruta_bd, con, "ENVIADO")
    assert recuperar_al_arrancar(ruta_bd, lambda: AHORA + 5) == 1
    assert (leer(con, creado)["estado"], leer(con, enviado)["estado"]) == ("INCIERTO", "ENVIADO")


async def test_correr_duplica_la_espera_con_429_hasta_diez_minutos_y_la_restablece(ruta_bd, con):
    cobro(ruta_bd, con, "ENVIADO")
    pey = PeyFalso(falla=PeyLimite("limite"))
    esperas = []

    class Fin(Exception):
        pass

    async def dormir(s):
        esperas.append(s)
        if len(esperas) == 8:
            raise Fin
        if len(esperas) == 7:
            pey.falla = None
            pey.tx = tx("PENDING")

    with pytest.raises(Fin):
        await correr(ruta_bd, pey, reloj=lambda: AHORA + 10, intervalo=60, dormir=dormir)
    assert esperas == [120, 240, 480, 600, 600, 600, 600, 60]


def sin_errores(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []


def otra_conexion(ruta_bd, accion):
    con = conectar(ruta_bd)
    try:
        with transaccion(con):
            accion(con)
    finally:
        con.close()


async def test_paid_con_otro_id_que_el_guardado_va_a_revision(ruta_bd, con):
    s, cid = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-1")
    await una_pasada(ruta_bd, PeyFalso(tx=tx("PAID", id_="TX-AJENA")), lambda: AHORA + 10)
    assert tuple(leer(con, cid))[:2] == ("ENVIADO", "TX-1")
    assert avisos(con) == ["REVISION_MANUAL"]


async def test_si_el_webhook_paga_durante_la_consulta_no_se_vence(ruta_bd, con, caplog):
    s, cid = cobro(ruta_bd, con, "ENVIADO")
    pey = PeyFalso(tx=tx("PENDING"), durante=lambda: otra_conexion(
        ruta_bd, lambda c: registrar_pago(c, cid, "TX-1", 19, AHORA + 1)))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10_000)
    assert leer(con, cid)["estado"] == "PAGADO"
    assert avisos(con) == ["COBRO_PAGADO"] and sin_errores(caplog)


async def test_si_se_renueva_vence_en_durante_la_consulta_no_se_vence(ruta_bd, con, caplog):
    s, cid = cobro(ruta_bd, con, "ENVIADO")
    renovar = lambda: otra_conexion(ruta_bd, lambda c: c.execute(  # noqa: E731
        "UPDATE cobros SET vence_en=? WHERE id=?", (AHORA + 20_000, cid)))
    await una_pasada(ruta_bd, PeyFalso(tx=tx("PENDING"), durante=renovar), lambda: AHORA + 10_000)
    assert tuple(leer(con, cid)) == ("ENVIADO", "TX-1", AHORA + 20_000)
    assert avisos(con) == [] and sin_errores(caplog)


async def test_si_el_pago_llega_durante_la_busqueda_el_incierto_no_pasa_a_enviado(ruta_bd, con, caplog):
    _, cid = cobro(ruta_bd, con, "INCIERTO", tx_id=None)
    pey = PeyFalso(tx=tx("PENDING", id_="TX-7"), durante=lambda: otra_conexion(
        ruta_bd, lambda c: registrar_pago(c, cid, "TX-7", 19, AHORA + 1)))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 30)
    assert tuple(leer(con, cid))[:2] == ("PAGADO", "TX-7")
    assert sin_errores(caplog)


async def test_verificacion_vencida_emite_verificacion_vencida_sin_pedido(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    con.execute(
        "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
        " monto_centavos, num_ref, estado, pey_transaction_id, vence_en, creado_en, actualizado_en)"
        " VALUES ('verif','VERIFICACION',?,NULL,?,1,1,'1000001','ENVIADO','TX-V',?,?,?)",
        (s.tienda_id, s.usuario_id, AHORA + 360, AHORA, AHORA))
    await una_pasada(ruta_bd, PeyFalso(tx=tx("PENDING", id_="TX-V")), lambda: AHORA + 10_000)
    fila = con.execute("SELECT tipo, pedido_id FROM eventos").fetchall()
    assert [tuple(f) for f in fila] == [("VERIFICACION_VENCIDA", None)]


def vencido(ruta_bd, con, *, actualizado_en=AHORA + 400, tx_id="TX-1", **kw):
    s, cid = cobro(ruta_bd, con, "ENVIADO", tx_id=tx_id, **kw)
    con.execute("UPDATE cobros SET estado='VENCIDO', actualizado_en=? WHERE id=?",
                (actualizado_en, cid))
    return s, cid


async def test_vencido_que_pey_reporta_pagado_se_registra_como_tardio(ruta_bd, con):
    s, cid = vencido(ruta_bd, con)
    pey = PeyFalso(tx=tx("PAID"))
    assert await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 3600) is False
    assert leer(con, cid)["estado"] == "PAGADO"
    (e,) = pendientes(con, reloj=lambda: AHORA + 10**6)
    assert (e.tipo.value, e.datos) == ("COBRO_PAGADO", {"tardio": True, "no_aprobar_otro": False})
    assert pey.llamadas == [("consultar", "TX-1")]


async def test_vencido_pendiente_o_con_error_o_fuera_de_24_h_no_cambia(ruta_bd, con):
    _, pendiente = vencido(ruta_bd, con, tx_id="TX-P")
    await revisar_vencidos(ruta_bd, PeyFalso(tx=tx("PENDING", id_="TX-P")), lambda: AHORA + 3600)
    assert leer(con, pendiente)["estado"] == "VENCIDO"
    await revisar_vencidos(ruta_bd, PeyFalso(falla=PeyIncierto("caido")), lambda: AHORA + 3600)
    assert leer(con, pendiente)["estado"] == "VENCIDO"
    pey = PeyFalso(tx=tx("PAID", id_="TX-P"))
    await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 400 + 86_400)  # justo 24 h: ya no
    assert leer(con, pendiente)["estado"] == "VENCIDO" and pey.llamadas == []
    await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 400 + 86_399)
    assert leer(con, pendiente)["estado"] == "PAGADO"


async def test_vencido_con_transaccion_ajena_va_a_revision_y_el_429_corta(ruta_bd, con):
    _, a = vencido(ruta_bd, con, tx_id="TX-A")
    await revisar_vencidos(ruta_bd, PeyFalso(tx=tx("PAID", id_="TX-X")), lambda: AHORA + 3600)
    assert leer(con, a)["estado"] == "VENCIDO" and avisos(con) == ["REVISION_MANUAL"]
    _, b = vencido(ruta_bd, con, tx_id="TX-B")
    pey = PeyFalso(falla=PeyLimite("limite"))
    assert await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 3600) is True
    assert len(pey.llamadas) == 1


async def test_correr_reconsulta_los_vencidos_una_vez_por_hora(ruta_bd, con):
    vencido(ruta_bd, con)
    pey = PeyFalso(tx=tx("PENDING"))
    ahora = [AHORA + 100]
    pasadas = []

    class Fin(Exception):
        pass

    async def dormir(s):
        pasadas.append(ahora[0])
        if len(pasadas) == 5:
            raise Fin
        ahora[0] += 1800

    with pytest.raises(Fin):
        await correr(ruta_bd, pey, reloj=lambda: ahora[0], intervalo=60, dormir=dormir)
    assert [l for l in pey.llamadas if l[0] == "consultar"] == [("consultar", "TX-1")] * 3


def cobro_qr(ruta_bd, con, estado="INCIERTO", **kw):
    s, cid = cobro(ruta_bd, con, estado, tx_id=None, **kw)
    con.execute("INSERT INTO cobros_qr (cobro_id, qr_id, imagen) VALUES (?,?,?)", (cid, f"QR-{cid}", b"png"))
    return s, cid


def datos_de_avisos(con):
    return [(e.tipo.value, e.datos) for e in pendientes(con, reloj=lambda: AHORA + 10**6)]


DUPLICADO_TX2 = ("PAGO_DUPLICADO", {"monto_centavos": 19, "transaccion": "TX-2"})


async def test_qr_pagado_lo_cierra_el_conciliador_solo_y_guarda_el_rastreo(ruta_bd, con):
    s, cid = cobro_qr(ruta_bd, con)
    pey = PeyFalso(qr=[tx("PAID", clave_rastreo="0192191042")])
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    assert tuple(leer(con, cid))[:2] == ("PAGADO", "TX-1")
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
    assert [tuple(f) for f in con.execute("SELECT * FROM cobros_rastreo")] == [(cid, "0192191042")]
    assert pey.llamadas == [("qr", f"QR-{cid}")]


async def test_segundo_pago_del_qr_avisa_una_vez_aunque_se_repita_la_pasada(ruta_bd, con):
    _, cid = cobro_qr(ruta_bd, con)
    pey = PeyFalso(qr=[tx("PAID")])
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    pey.qr.insert(0, tx("PAID", id_="TX-2", clave_rastreo="OTRA"))
    for segundos in (70, 130, 360 + 120):
        await una_pasada(ruta_bd, pey, lambda: AHORA + segundos)
    await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 3600)
    assert [a[0] for a in datos_de_avisos(con)] == ["COBRO_PAGADO", "PAGO_DUPLICADO"]
    assert datos_de_avisos(con)[1] == DUPLICADO_TX2
    assert leer(con, cid)["pey_transaction_id"] == "TX-1"
    assert con.execute("SELECT COUNT(*) FROM cobros_rastreo").fetchone()[0] == 0


async def test_dos_pagos_antes_de_la_primera_pasada_el_mas_viejo_cierra(ruta_bd, con):
    _, cid = cobro_qr(ruta_bd, con)
    nuevo = Transaccion("TX-2", "PAID", 19, AHORA + 8, AHORA + 9, None)
    viejo = Transaccion("TX-1", "PAID", 19, AHORA + 8, AHORA + 5, None)
    await una_pasada(ruta_bd, PeyFalso(qr=[nuevo, viejo]), lambda: AHORA + 60)
    assert leer(con, cid)["pey_transaction_id"] == "TX-1"
    assert datos_de_avisos(con) == [("COBRO_PAGADO", {"tardio": False, "no_aprobar_otro": False}),
                                    DUPLICADO_TX2]


async def test_el_qr_pagado_se_revisa_hasta_vence_en_mas_120_y_luego_cada_hora_por_24_h(ruta_bd, con):
    _, cid = cobro_qr(ruta_bd, con)
    pey = PeyFalso(qr=[tx("PAID")])
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    for revisar, ahora, consultas in ((una_pasada, AHORA + 480, 1), (una_pasada, AHORA + 481, 0),
                                      (revisar_vencidos, AHORA + 5 + 86_399, 1),
                                      (revisar_vencidos, AHORA + 5 + 86_400, 0)):
        pey.llamadas.clear()
        await revisar(ruta_bd, pey, lambda: ahora)
        assert pey.llamadas == [("qr", f"QR-{cid}")] * consultas


async def test_qr_pendiente_no_guarda_su_id_y_lo_cierra_otra_transaccion(ruta_bd, con):
    _, cid = cobro_qr(ruta_bd, con)
    pey = PeyFalso(qr=[tx("PENDING", id_="TX-P")])
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    assert tuple(leer(con, cid)) == ("INCIERTO", None, AHORA + 360)
    pey.qr.insert(0, tx("PAID", id_="TX-9"))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 70)
    assert tuple(leer(con, cid))[:2] == ("PAGADO", "TX-9")
    assert avisos(con) == ["COBRO_PAGADO"]


async def test_qr_sin_pagos_vence_solo_pasado_el_plazo(ruta_bd, con):
    _, cid = cobro_qr(ruta_bd, con)
    await una_pasada(ruta_bd, PeyFalso(), lambda: AHORA + 480)
    assert leer(con, cid)["estado"] == "INCIERTO"
    await una_pasada(ruta_bd, PeyFalso(falla_qr=PeyIncierto("caido")), lambda: AHORA + 10_000)
    assert leer(con, cid)["estado"] == "INCIERTO"
    await una_pasada(ruta_bd, PeyFalso(), lambda: AHORA + 481)
    assert leer(con, cid)["estado"] == "VENCIDO" and avisos(con) == ["COBRO_VENCIDO"]


async def test_si_la_lista_del_qr_da_404_se_paga_por_clave_o_vence(ruta_bd, con):
    no_existe = PeyRechazo("no", tipo="NOT_FOUND", estado_http=404)
    _, pagado = cobro_qr(ruta_bd, con)
    pey = PeyFalso(falla_qr=no_existe, tx=tx("PAID"))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    assert leer(con, pagado)["estado"] == "PAGADO" and [l[0] for l in pey.llamadas] == ["qr", "todas"]
    _, perdido = cobro_qr(ruta_bd, con)
    await una_pasada(ruta_bd, PeyFalso(falla_qr=no_existe, tx=tx("PENDING", id_="TX-P")), lambda: AHORA + 10)
    assert tuple(leer(con, perdido))[:2] == ("INCIERTO", None)
    await una_pasada(ruta_bd, PeyFalso(falla_qr=no_existe), lambda: AHORA + 481)
    assert leer(con, perdido)["estado"] == "VENCIDO"


async def test_otro_rechazo_de_la_lista_no_busca_por_clave_ni_vence(ruta_bd, con):
    _, cid = cobro_qr(ruta_bd, con)
    pey = PeyFalso(falla_qr=PeyRechazo("no", tipo="INVALID_REQUEST"))
    await una_pasada(ruta_bd, pey, lambda: AHORA + 10_000)
    assert leer(con, cid)["estado"] == "INCIERTO" and [l[0] for l in pey.llamadas] == ["qr"]


async def test_qr_vencido_que_aparece_pagado_se_registra_como_tardio(ruta_bd, con):
    _, cid = cobro_qr(ruta_bd, con, "VENCIDO")
    await revisar_vencidos(ruta_bd, PeyFalso(qr=[tx("PAID")]), lambda: AHORA + 3600)
    assert leer(con, cid)["estado"] == "PAGADO"
    assert datos_de_avisos(con) == [("COBRO_PAGADO", {"tardio": True, "no_aprobar_otro": False})]


async def test_429_en_la_revision_de_duplicados_corta_y_no_cambia_nada(ruta_bd, con):
    cobro_qr(ruta_bd, con)
    await una_pasada(ruta_bd, PeyFalso(qr=[tx("PAID")]), lambda: AHORA + 10)
    _, vivo = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-VIVO")
    antes = [tuple(f) for f in con.execute("SELECT * FROM cobros")]
    pey = PeyFalso(falla_qr=PeyLimite("limite"), tx=tx("PENDING", id_="TX-VIVO"))
    assert await una_pasada(ruta_bd, pey, lambda: AHORA + 20) is True
    assert [tuple(f) for f in con.execute("SELECT * FROM cobros")] == antes
    assert [l[0] for l in pey.llamadas] == ["consultar", "qr"]  # los vivos van primero
    assert await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 20) is True


async def test_el_qr_guardado_a_media_pasada_no_se_trata_como_push(ruta_bd, con):
    _, primero = cobro(ruta_bd, con, "ENVIADO", tx_id="TX-A")
    _, segundo = cobro(ruta_bd, con, "CREADO", tx_id=None)

    def llega_el_qr():
        if con.execute("SELECT 1 FROM cobros_qr").fetchone() is None:
            con.execute("UPDATE cobros SET estado='INCIERTO' WHERE id=?", (segundo,))
            con.execute("INSERT INTO cobros_qr (cobro_id, qr_id, imagen) VALUES (?,'QR-X',?)", (segundo, b"png"))

    pey = PeyFalso(tx=tx("PENDING", id_="TX-A"), durante=llega_el_qr)
    await una_pasada(ruta_bd, pey, lambda: AHORA + 200)
    assert pey.llamadas == [("consultar", "TX-A"), ("qr", "QR-X")]
    assert leer(con, segundo)["estado"] == "INCIERTO"


async def test_push_vencido_sin_transaccion_conocida_se_busca_por_clave_cada_hora(ruta_bd, con):
    s, cid = cobro(ruta_bd, con, "VENCIDO", tx_id=None)
    pey = PeyFalso()
    await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 3600)
    assert leer(con, cid)["estado"] == "VENCIDO"
    pey.tx = tx("PAID", id_="TX-7")
    await revisar_vencidos(ruta_bd, pey, lambda: AHORA + 7200)
    assert tuple(leer(con, cid))[:2] == ("PAGADO", "TX-7")
    assert pey.llamadas == [("buscar", f"clave-{s.pedido_id}-1")] * 2
