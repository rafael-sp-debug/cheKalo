import asyncio
import base64
import json
import sqlite3
import time
from datetime import datetime, timezone

import httpx
import pytest
from fastapi import FastAPI
from standardwebhooks import Webhook

from chekalo.cobros import webhook as modulo
from chekalo.cobros.conciliador import una_pasada
from chekalo.cobros.pey import PeyIncierto, Transaccion
from chekalo.cobros.webhook import MAX_CUERPO_BYTES, crear_router
from chekalo.config import Config
from chekalo.db import conectar, preparar
from chekalo.eventos import pendientes
from tests.compartido.semillas import AHORA, sembrar_pedido

SECRETO = "whsec_" + base64.b64encode(b"secreto-de-prueba-0123456789").decode()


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


class PeyFalso:
    """Solo lee: el webhook consulta la transacción y nada más. `qr` es para el conciliador."""

    def __init__(self, tx="auto", falla=None, qr=()):
        self.tx, self.falla, self.qr, self.llamadas = tx, falla, qr, []

    async def transacciones_de_qr(self, qr_id):
        return list(self.qr)

    async def consultar(self, transaction_id):
        self.llamadas.append(transaction_id)
        if self.falla:
            raise self.falla
        return pagada(transaction_id) if self.tx == "auto" else self.tx


def pagada(id_="TX-1", monto=19, estado="PAID", clave=None, **kw):
    return Transaccion(id=id_, estado=estado, monto_centavos=monto, creado_en=AHORA,
                       pagado_en=AHORA + 5 if estado == "PAID" else None, cobro_clave=clave, **kw)


def cliente(ruta_bd, pey=None, secreto=SECRETO):
    app = FastAPI()
    app.include_router(crear_router(Config(ruta_bd=ruta_bd, pey_webhook_secret=secreto), ruta_bd,
                                    pey or PeyFalso(), reloj=lambda: AHORA))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba")


def cobro_enviado(ruta_bd, con, *, monto=19, estado="ENVIADO", tx="TX-1"):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=monto)
    cobro_id = con.execute(
        "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
        " monto_centavos, num_ref, estado, pey_transaction_id, vence_en, creado_en, actualizado_en)"
        " VALUES (?,?,?,?,?,1,?,?,?,?,?,?,?)",
        (f"clave-{s.pedido_id}", "PEDIDO", s.tienda_id, s.pedido_id, s.usuario_id, monto,
         "1000001", estado, tx if estado != "CREADO" else None, AHORA + 360, AHORA, AHORA)).lastrowid
    return s, cobro_id


def cuerpo_pago(clave, tx="TX-1", tipo="codi.pn.payment_received", **extra):
    """Forma de docs.pey.mx: todo en la raíz, sin sobre `data` ni desglose."""
    datos = {"type": tipo, "transactionId": tx, "amount": 0.19, "datePaid": AHORA + 5,
             "numRef": "4567", "concept": "Pedido", "apiKeyId": "01M3", "bankAccountId": "01JB",
             "metadata": {"clabe": "012345678901234567", "bankCode": 40012, "accountType": 40,
                          "description": "Pedido", "trackingKey": "0192191042",
                          "externalMetadata": {"cobroClave": clave}}}
    datos.update(extra)
    return json.dumps(datos).encode()


def firmar(cuerpo, msg_id="msg-1", antes=0):
    ts = datetime.fromtimestamp(time.time() - antes, tz=timezone.utc)
    firma = Webhook(SECRETO).sign(msg_id, ts, cuerpo)
    return {"webhook-id": msg_id, "webhook-timestamp": str(int(ts.timestamp())),
            "webhook-signature": firma, "content-type": "application/json"}


def sin_escrituras(con):
    return [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("webhooks_recibidos", "eventos")] == [0, 0]


async def test_pago_firmado_marca_cobro_y_pedido_y_un_solo_aviso_con_diez_a_la_vez(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    async with cliente(ruta_bd) as c:
        respuestas = await asyncio.gather(*(c.post("/webhooks/pey", content=cuerpo,
                                                   headers=firmar(cuerpo)) for _ in range(10)))
    assert [r.status_code for r in respuestas] == [200] * 10
    assert sorted(r.json()["resultado"] for r in respuestas) == ["APLICADO"] + ["DUPLICADO"] * 9
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "PAGADO"
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"
    assert [e.tipo.value for e in pendientes(con, reloj=lambda: AHORA)] == ["COBRO_PAGADO"]
    assert con.execute("SELECT COUNT(*) FROM webhooks_recibidos").fetchone()[0] == 1


# Ejemplo PN de docs.pey.mx, sin cambios salvo los ids del cobro de la prueba.
CUERPO_DOCUMENTADO = (b'{"amount": 100, "apiKeyId": "01M3", "bankAccountId": "01JB",'
                      b' "concept": "(dev) Order 45", "datePaid": 1790724758,'
                      b' "metadata": {"clabe": "000000000000000000", "bankCode": 40012,'
                      b' "accountType": 40, "description": "(dev) Order 45",'
                      b' "trackingKey": "0192191042", "externalMetadata": {"orderId": "12345"}},'
                      b' "numRef": "4567", "transactionId": "01M3QR5E7XHXMNZDEPFH3JAWS0",'
                      b' "type": "codi.pn.payment_received"}')


async def test_cuerpo_documentado_se_encuentra_por_transaction_id(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con, monto=10000, tx="01M3QR5E7XHXMNZDEPFH3JAWS0")
    pey = PeyFalso(tx=pagada("01M3QR5E7XHXMNZDEPFH3JAWS0", monto=10000))
    async with cliente(ruta_bd, pey) as c:
        r = await c.post("/webhooks/pey", content=CUERPO_DOCUMENTADO,
                         headers=firmar(CUERPO_DOCUMENTADO))
    assert (r.status_code, r.json()["resultado"]) == (200, "APLICADO")
    assert pey.llamadas == ["01M3QR5E7XHXMNZDEPFH3JAWS0"]
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "PAGADO"


async def test_el_monto_sale_de_la_consulta_y_no_del_webhook(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}", amount=999)
    async with cliente(ruta_bd, PeyFalso(tx=pagada(monto=19))) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "APLICADO"
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "PAGADO"


async def test_un_cuerpo_con_data_no_se_acepta(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = json.dumps({"type": "codi.pn.payment_received",
                         "data": json.loads(cuerpo_pago(f"clave-{s.pedido_id}"))}).encode()
    pey = PeyFalso()
    async with cliente(ruta_bd, pey) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "REVISION" and pey.llamadas == []
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"


async def test_sin_transaction_id_no_se_usa_el_id_alterno(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = json.dumps({"type": "codi.pn.payment_received", "id": "TX-1",
                         "metadata": {"externalMetadata": {"cobroClave": f"clave-{s.pedido_id}"}}}).encode()
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "REVISION"
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"


@pytest.mark.parametrize("caso", ["firma", "cuerpo", "viejo", "sin_cabeceras", "grande"])
async def test_rechazos_no_escriben_en_la_base(ruta_bd, con, caso):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    cabeceras = firmar(cuerpo)
    esperado = 400
    if caso == "firma":
        cabeceras["webhook-signature"] = "v1," + base64.b64encode(b"x" * 32).decode()
    elif caso == "cuerpo":
        cuerpo = cuerpo.replace(b"0.19", b"0.01")
    elif caso == "viejo":
        cabeceras = firmar(cuerpo, antes=600)
    elif caso == "grande":
        cuerpo = b" " * (MAX_CUERPO_BYTES + 1)
        cabeceras, esperado = firmar(cuerpo), 413
    else:
        cuerpo, cabeceras = b"{}", {}
    pey = PeyFalso()
    async with cliente(ruta_bd, pey) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=cabeceras)
    assert r.status_code == esperado
    assert sin_escrituras(con) and pey.llamadas == []
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"


async def test_la_firma_es_sobre_los_bytes_crudos_no_sobre_el_json_canonico(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    canonico = json.loads(cuerpo_pago(f"clave-{s.pedido_id}"))
    cuerpo = ("\n  " + json.dumps(dict(reversed(list(canonico.items()))), indent=3)
              .replace(", ", " ,")).encode()
    assert cuerpo != json.dumps(canonico).encode()
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert (r.status_code, r.json()["resultado"]) == (200, "APLICADO")


@pytest.mark.parametrize("cuerpo", [b"no-json", b"9" * 6000, b"[" * 60000])
async def test_cuerpo_que_no_es_json_con_firma_mala_da_400_sin_parsearlo(ruta_bd, con, monkeypatch,
                                                                         cuerpo):
    def no_debe_parsear(_):
        raise AssertionError("se parseo antes de verificar la firma")

    monkeypatch.setattr(modulo, "_json", no_debe_parsear)
    cabeceras = firmar(b"otro-cuerpo")
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=cabeceras)
    assert r.status_code == 400 and sin_escrituras(con)


@pytest.mark.parametrize("cuerpo", [b"no-json", b"9" * 6000, b"[" * 60000])
async def test_cuerpo_ilegible_pero_firmado_se_registra_como_ignorado(ruta_bd, con, cuerpo):
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert (r.status_code, r.json()["resultado"]) == (200, "IGNORADO")


@pytest.mark.parametrize("secreto", ["", "whsec_a", "whsec_"])
async def test_sin_secreto_valido_responde_503_y_no_valida_firmas(ruta_bd, con, secreto):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    pey = PeyFalso()
    async with cliente(ruta_bd, pey, secreto=secreto) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.status_code == 503 and sin_escrituras(con) and pey.llamadas == []
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"


async def test_cobro_creado_se_encuentra_por_clave_y_se_completa_el_id(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con, estado="CREADO")
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}", tx="TX-9")
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "APLICADO"
    f = con.execute("SELECT estado, pey_transaction_id FROM cobros WHERE id=?", (cobro_id,)).fetchone()
    assert tuple(f) == ("PAGADO", "TX-9")


async def test_si_registrar_pago_falla_responde_500_y_no_guarda_el_id(ruta_bd, con, monkeypatch):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    real = modulo.registrar_pago

    def falla_despues_de_aplicar(*a, **k):
        real(*a, **k)
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(modulo, "registrar_pago", falla_despues_de_aplicar)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.status_code == 500
    assert sin_escrituras(con)
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"

    monkeypatch.setattr(modulo, "registrar_pago", real)  # Pey reintenta con el mismo id
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "APLICADO"


async def test_si_falla_guardar_el_webhook_id_se_deshace_el_pago(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    con.execute("CREATE TRIGGER falla_insert BEFORE INSERT ON webhooks_recibidos"
                " BEGIN SELECT RAISE(ABORT, 'disco lleno'); END")
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.status_code == 500
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "ACEPTADO"
    assert con.execute("SELECT COUNT(*) FROM eventos").fetchone()[0] == 0


async def test_si_la_consulta_a_pey_falla_responde_500_sin_efectos_y_el_reintento_aplica(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    pey = PeyFalso(falla=PeyIncierto("caido"))
    async with cliente(ruta_bd, pey) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
        assert r.status_code == 500 and sin_escrituras(con)
        assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"
        pey.falla = None
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "APLICADO"


async def test_si_pey_dice_pendiente_no_se_marca_pagado(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    async with cliente(ruta_bd, PeyFalso(tx=pagada(estado="PENDING"))) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert (r.status_code, r.json()["resultado"]) == (200, "REVISION")
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "ACEPTADO"
    assert "COBRO_PAGADO" not in [e.tipo.value for e in pendientes(con, reloj=lambda: AHORA)]
    assert con.execute("SELECT resultado FROM webhooks_recibidos").fetchone()[0] == "REVISION"


async def test_transaccion_ajena_con_la_clave_de_otro_cobro_va_a_revision(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con, tx="TX-A")
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}", tx="TX-B")
    async with cliente(ruta_bd, PeyFalso(tx=pagada("TX-B"))) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "REVISION"
    f = con.execute("SELECT estado, pey_transaction_id FROM cobros WHERE id=?", (cobro_id,)).fetchone()
    assert tuple(f) == ("ENVIADO", "TX-A")
    assert [e.tipo.value for e in pendientes(con, reloj=lambda: AHORA)] == ["REVISION_MANUAL"]


async def test_si_pey_devuelve_otra_transaccion_que_la_pedida_va_a_revision(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    async with cliente(ruta_bd, PeyFalso(tx=pagada("TX-OTRA"))) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "REVISION"
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"


async def test_pedido_que_no_esta_aceptado_va_a_revision_y_no_deja_escrituras_a_medias(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    con.execute("UPDATE pedidos SET estado='CANCELADO' WHERE id=?", (s.pedido_id,))
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert (r.status_code, r.json()["resultado"]) == (200, "REVISION")
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"
    assert [e.tipo.value for e in pendientes(con, reloj=lambda: AHORA)] == ["REVISION_MANUAL"]


async def test_otro_tipo_y_cobro_desconocido_responden_200_y_se_registran(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    pey = PeyFalso()
    async with cliente(ruta_bd, pey) as c:
        enlace = cuerpo_pago(f"clave-{s.pedido_id}", tipo="payment_link.status_update")
        r1 = await c.post("/webhooks/pey", content=enlace, headers=firmar(enlace, "m-enlace"))
        raro = cuerpo_pago("no-existe", tx="TX-X")
        r2 = await c.post("/webhooks/pey", content=raro, headers=firmar(raro, "m-raro"))
    assert (r1.status_code, r1.json()["resultado"]) == (200, "IGNORADO")
    assert (r2.status_code, r2.json()["resultado"]) == (200, "DESCONOCIDO")
    assert pey.llamadas == []
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"
    assert con.execute("SELECT COUNT(*) FROM eventos").fetchone()[0] == 0


async def test_monto_distinto_en_pey_va_a_revision_y_no_guarda_la_clabe(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    async with cliente(ruta_bd, PeyFalso(tx=pagada(monto=20))) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "REVISION"
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "ENVIADO"
    assert [e.tipo.value for e in pendientes(con, reloj=lambda: AHORA)] == ["REVISION_MANUAL"]
    volcado = json.dumps([list(map(str, f)) for t in ("webhooks_recibidos", "eventos")
                          for f in con.execute(f"SELECT * FROM {t}")])
    assert "0123456789" not in volcado


async def test_se_usa_la_base_del_desglose_y_no_el_total_con_comision(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con)
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}")
    tx = pagada(monto=22, base_centavos=19, comision_centavos=3)
    async with cliente(ruta_bd, PeyFalso(tx=tx)) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "APLICADO"


async def test_pago_tardio_de_vencido_con_otro_intento_vivo_avisa_no_aprobar_otro(ruta_bd, con):
    s, viejo = cobro_enviado(ruta_bd, con, estado="VENCIDO", tx="TX-V")
    con.execute(
        "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento, monto_centavos,"
        " num_ref, estado, pey_transaction_id, vence_en, creado_en, actualizado_en)"
        " VALUES ('otra','PEDIDO',?,?,?,2,19,'1000002','ENVIADO','TX-2',?,?,?)",
        (s.tienda_id, s.pedido_id, s.usuario_id, AHORA + 360, AHORA, AHORA))
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}", tx="TX-V")
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "APLICADO"
    (e,) = pendientes(con, reloj=lambda: AHORA)
    assert (e.tipo.value, e.datos) == ("COBRO_PAGADO", {"tardio": True, "no_aprobar_otro": True})


async def test_el_cobro_se_busca_primero_por_transaction_id_y_despues_por_clave(ruta_bd, con):
    sa, a = cobro_enviado(ruta_bd, con, tx="TX-A")
    sb, b = cobro_enviado(ruta_bd, con, tx="TX-B")
    cuerpo = cuerpo_pago(f"clave-{sa.pedido_id}", tx="TX-B")
    async with cliente(ruta_bd, PeyFalso(tx=pagada("TX-B"))) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "APLICADO"
    estados = [con.execute("SELECT estado FROM cobros WHERE id=?", (i,)).fetchone()[0] for i in (a, b)]
    assert estados == ["ENVIADO", "PAGADO"]


async def test_cuerpo_sin_content_length_que_pasa_del_tope_da_413(ruta_bd, con):
    async def trozos():
        for _ in range(MAX_CUERPO_BYTES // 1024 + 2):
            yield b" " * 1024

    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=trozos(), headers=firmar(b""))
    assert r.status_code == 413 and sin_escrituras(con)


async def test_content_length_declarado_sobre_el_tope_da_413_sin_leer_el_cuerpo(ruta_bd, con):
    cuerpo = b"{}"
    cabeceras = {**firmar(cuerpo), "content-length": str(MAX_CUERPO_BYTES + 1)}
    async with cliente(ruta_bd) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=cabeceras)
    assert r.status_code == 413


async def test_transaccion_con_la_clave_de_otro_cobro_en_pey_va_a_revision(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con, estado="CREADO")
    cuerpo = cuerpo_pago(f"clave-{s.pedido_id}", tx="TX-9")
    async with cliente(ruta_bd, PeyFalso(tx=pagada("TX-9", clave="clave-de-otro"))) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo))
    assert r.json()["resultado"] == "REVISION"
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "CREADO"


def cobro_qr(ruta_bd, con):
    s, cobro_id = cobro_enviado(ruta_bd, con, estado="INCIERTO", tx=None)
    con.execute("INSERT INTO cobros_qr (cobro_id, qr_id, imagen) VALUES (?,'QR-1',?)", (cobro_id, b"png"))
    return s, cobro_id


async def avisar_qr(ruta_bd, pey, clave, tx, msg_id):
    cuerpo = cuerpo_pago(clave, tx=tx, tipo="codi.qr.payment_received", codiQrId="QR-1")
    async with cliente(ruta_bd, pey) as c:
        r = await c.post("/webhooks/pey", content=cuerpo, headers=firmar(cuerpo, msg_id))
    return r.status_code, r.json()["resultado"]


def avisos(con):
    return [(e.tipo.value, e.datos) for e in pendientes(con, reloj=lambda: AHORA)]


async def test_qr_pagado_lo_cierra_el_webhook_solo_y_guarda_el_rastreo(ruta_bd, con):
    s, cobro_id = cobro_qr(ruta_bd, con)
    pey = PeyFalso(tx=pagada("TX-1", clave=f"clave-{s.pedido_id}", clave_rastreo="0192191042"))
    assert await avisar_qr(ruta_bd, pey, f"clave-{s.pedido_id}", "TX-1", "m1") == (200, "APLICADO")
    f = con.execute("SELECT estado, pey_transaction_id FROM cobros WHERE id=?", (cobro_id,)).fetchone()
    assert tuple(f) == ("PAGADO", "TX-1")
    assert con.execute("SELECT estado FROM pedidos").fetchone()[0] == "PAGADO"
    assert [tuple(r) for r in con.execute("SELECT * FROM cobros_rastreo")] == [(cobro_id, "0192191042")]


@pytest.mark.parametrize("clave", [None, "clave-que-no-existe"])
async def test_qr_sin_clave_util_en_la_metadata_se_encuentra_por_codi_qr_id(ruta_bd, con, clave):
    s, cobro_id = cobro_qr(ruta_bd, con)
    assert await avisar_qr(ruta_bd, PeyFalso(), clave, "TX-1", "m1") == (200, "APLICADO")
    assert con.execute("SELECT estado FROM cobros WHERE id=?", (cobro_id,)).fetchone()[0] == "PAGADO"


async def test_qr_pagado_dos_veces_por_webhook_y_conciliador_avisa_un_solo_duplicado(ruta_bd, con):
    s, cobro_id = cobro_qr(ruta_bd, con)
    clave = f"clave-{s.pedido_id}"
    pey = PeyFalso(qr=[pagada("TX-2"), pagada("TX-1")])
    assert await avisar_qr(ruta_bd, pey, clave, "TX-1", "m1") == (200, "APLICADO")
    assert await avisar_qr(ruta_bd, pey, clave, "TX-2", "m2") == (200, "APLICADO")
    assert await avisar_qr(ruta_bd, pey, clave, "TX-2", "m3") == (200, "REPETIDO")
    for _ in range(2):
        await una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    esperado = [("COBRO_PAGADO", {"tardio": False, "no_aprobar_otro": False}),
                ("PAGO_DUPLICADO", {"monto_centavos": 19, "transaccion": "TX-2"})]
    assert avisos(con) == esperado
