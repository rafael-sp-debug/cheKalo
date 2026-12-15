import asyncio
import base64
import json
import logging
from decimal import Decimal

import httpx
import pytest

from chekalo.cobros.pey import (
    IMAGEN_MAXIMA_BYTES, PeyBusquedaAgotada, PeyCliente, PeyError, PeyIncierto, PeyLimite, PeyRechazo,
    centavos_de, pesos)

LLAVE = "llave-secreta-xyz-123"
TELEFONO = "5512345678"
BUENO = {"transactionId": "01J5KXYZ", "codiId": "12345678901234567890"}


class Servidor:
    """Transporte falso que guarda cada petición y contesta con `respuesta`."""

    def __init__(self, respuesta):
        self.peticiones = []
        self.respuesta = respuesta

    def __call__(self, peticion: httpx.Request) -> httpx.Response:
        self.peticiones.append(peticion)
        r = self.respuesta
        if isinstance(r, Exception):
            raise r
        return r(peticion) if callable(r) else r

    def cliente(self):
        return PeyCliente(LLAVE, "prueba", transporte=httpx.MockTransport(self))

    @property
    def posts(self):
        return [p for p in self.peticiones if p.method == "POST"]


def push(c, **extra):
    datos = dict(cobro_id=7, cobro_clave="clave-1", telefono=TELEFONO, monto_centavos=100,
                 concepto="Pedido 7")
    datos.update(extra)
    return c.enviar_push(**datos)


def error_pey(estado, tipo):
    return httpx.Response(estado, json={"error": {"message": "x", "type": tipo, "requestId": "r1"}})


async def test_200_devuelve_ids_y_manda_una_sola_peticion():
    s = Servidor(httpx.Response(200, json=BUENO))
    r = await push(s.cliente())
    assert (r.transaction_id, r.codi_id) == ("01J5KXYZ", "12345678901234567890")
    assert len(s.posts) == 1 and len(s.peticiones) == 1
    assert s.peticiones[0].headers["Authorization"] == f"Bearer {LLAVE}"


@pytest.mark.parametrize("respuesta,clase,tipo", [
    (error_pey(400, "INVALID_PARAMETER"), PeyRechazo, "INVALID_PARAMETER"),
    (error_pey(429, "CALL_LIMIT_REACHED"), PeyLimite, "CALL_LIMIT_REACHED"),
    (error_pey(500, "INTERNAL_SERVER_ERROR"), PeyIncierto, "INTERNAL_SERVER_ERROR"),
    (error_pey(503, "SERVICE_UNAVAILABLE"), PeyIncierto, "SERVICE_UNAVAILABLE"),
    (httpx.Response(502, text="<html>"), PeyIncierto, None),
    (httpx.Response(400, text="no es json"), PeyIncierto, None),
    (httpx.Response(408), PeyIncierto, None),
    (httpx.Response(429, text="slow down"), PeyIncierto, None),
    (error_pey(400, "TIPO_NUEVO"), PeyIncierto, "TIPO_NUEVO"),
    (error_pey(401, "AUTH_ERROR"), PeyIncierto, "AUTH_ERROR"),
    (error_pey(400, "PEY_CONSISTENCY_ERROR"), PeyRechazo, "PEY_CONSISTENCY_ERROR"),
    (error_pey(400, "CREATE_CODI_PN_ERROR"), PeyRechazo, "CREATE_CODI_PN_ERROR"),
    (error_pey(500, "CREATE_CODI_PN_ERROR"), PeyIncierto, "CREATE_CODI_PN_ERROR"),
    (httpx.Response(200, json={"codiId": "1"}), PeyIncierto, None),
    (httpx.Response(200, text="<html>"), PeyIncierto, None),
    (httpx.Response(201, json=BUENO), PeyIncierto, None),
    (httpx.ReadTimeout("lento"), PeyIncierto, None),
    (httpx.WriteTimeout("lento"), PeyIncierto, None),
    (httpx.RemoteProtocolError("cortada"), PeyIncierto, None),
    (httpx.ConnectError("rechazada"), PeyRechazo, None),
    (httpx.ConnectTimeout("sin ruta"), PeyRechazo, None),
])
async def test_cada_resultado_es_el_error_correcto_con_un_solo_post(respuesta, clase, tipo):
    s = Servidor(respuesta)
    with pytest.raises(PeyRechazo if clase is not PeyIncierto else PeyIncierto) as e:
        await push(s.cliente())
    assert type(e.value) is clase
    assert e.value.tipo == tipo
    assert len(s.posts) == 1 and len(s.peticiones) == 1


def test_jerarquia_y_codigos():
    assert issubclass(PeyLimite, PeyRechazo) and not issubclass(PeyIncierto, PeyRechazo)
    assert len({PeyRechazo.codigo, PeyLimite.codigo, PeyIncierto.codigo}) == 3


async def test_el_error_conserva_la_causa():
    causa = httpx.ReadTimeout("lento")
    with pytest.raises(PeyIncierto) as e:
        await push(Servidor(causa).cliente())
    assert e.value.causa is causa
    with pytest.raises(PeyRechazo) as e:
        await push(Servidor(httpx.ConnectError("x")).cliente())
    assert isinstance(e.value.causa, httpx.ConnectError)


async def test_cuerpo_enviado_es_exacto():
    s = Servidor(httpx.Response(200, json=BUENO))
    await push(s.cliente(), monto_centavos=225000, bank_account_id="01CUENTA")
    crudo = s.posts[0].content.decode()
    assert '"amount":2250.0' in crudo
    cuerpo = json.loads(crudo)
    assert cuerpo == {
        "amount": 2250.0, "phoneNumber": TELEFONO, "concept": "Pedido 7", "expiration": 360,
        "numRef": "1000007", "metadata": {"cobroClave": "clave-1", "entorno": "prueba"},
        "bankAccountId": "01CUENTA"}


async def test_sin_cuenta_no_manda_bank_account_id_y_un_centavo_es_0_01():
    s = Servidor(httpx.Response(200, json=BUENO))
    await push(s.cliente(), monto_centavos=1)
    crudo = s.posts[0].content.decode()
    assert '"amount":0.01' in crudo
    assert "bankAccountId" not in json.loads(crudo)


@pytest.mark.parametrize("extra", [
    {"concepto": "Café"}, {"concepto": "a" * 41}, {"concepto": ""}, {"concepto": "uno-dos"},
    {"telefono": "55123"}, {"monto_centavos": 0}, {"monto_centavos": 100_000_001},
    {"monto_centavos": 1.5}, {"cobro_id": 0}, {"cobro_id": 9_000_000}, {"cobro_clave": ""}])
async def test_datos_invalidos_ni_salen(extra):
    s = Servidor(httpx.Response(200, json=BUENO))
    with pytest.raises(ValueError):
        await push(s.cliente(), **extra)
    assert s.peticiones == []


def test_conversion_de_dinero():
    assert pesos(225000) == 2250.0 and pesos(1) == 0.01
    assert centavos_de(Decimal("0.01")) == 1 and centavos_de(2250) == 225000
    assert centavos_de(Decimal("2250.0")) == 225000
    for inexacto in ("0.015", "0.0100000000000000000000000000001"):
        with pytest.raises(ValueError):
            centavos_de(Decimal(inexacto))


def transaccion(monto="0.01", **extra):
    base = {"id": "T1", "status": "PENDING", "amount": 0, "dateCreated": 1_000,
            "metadata": {"clabe": "000000000000000000",
                         "externalMetadata": {"cobroClave": "clave-1", "entorno": "prueba"}}}
    base.update(extra)
    texto = json.dumps(base).replace('"amount": 0,', f'"amount": {monto},')
    return texto


async def test_consultar_lee_centavos_exactos():
    s = Servidor(httpx.Response(200, text=transaccion("102.5", status="PAID", datePaid=1_060)))
    t = await s.cliente().consultar("T1")
    assert (t.id, t.estado, t.monto_centavos, t.pagado_en, t.cobro_clave) == (
        "T1", "PAID", 10250, 1060, "clave-1")
    assert s.peticiones[0].url.path == "/transaction/T1"


async def test_consultar_expone_base_y_comision():
    texto = transaccion("102.5", amountBreakdown="DESGLOSE").replace(
        '"DESGLOSE"', '{"base": 100, "fee": 2.5}')
    t = await Servidor(httpx.Response(200, text=texto)).cliente().consultar("T1")
    assert (t.monto_centavos, t.base_centavos, t.comision_centavos) == (10250, 10000, 250)
    sin = await Servidor(httpx.Response(200, text=transaccion("1"))).cliente().consultar("T1")
    assert sin.base_centavos is None and sin.comision_centavos is None


async def test_consultar_con_monto_inexacto_lanza_error():
    with pytest.raises(PeyIncierto):
        await Servidor(httpx.Response(200, text=transaccion("0.015"))).cliente().consultar("T1")


async def test_lecturas_clasifican_igual_los_4xx():
    for respuesta, clase in ((httpx.Response(408), PeyIncierto), (error_pey(400, "OTRO"), PeyIncierto),
                             (error_pey(429, "CALL_LIMIT_REACHED"), PeyLimite),
                             (error_pey(400, "INVALID_REQUEST"), PeyRechazo)):
        for llamada in (lambda c: c.consultar("T1"), lambda c: c.buscar_por_clave("c", 1_000)):
            with pytest.raises(PeyError) as e:
                await llamada(Servidor(respuesta).cliente())
            assert type(e.value) is clase


async def test_tope_total_corta_un_transporte_colgado_con_un_solo_post():
    peticiones = []

    async def colgado(peticion):
        peticiones.append(peticion)
        await asyncio.sleep(5)

    c = PeyCliente(LLAVE, "prueba", transporte=httpx.MockTransport(colgado), tope_segundos=0.05)
    with pytest.raises(PeyIncierto):
        await push(c)
    assert len(peticiones) == 1


async def test_consultar_404_es_rechazo_y_estado_desconocido_es_ilegible():
    with pytest.raises(PeyRechazo) as e:
        await Servidor(error_pey(404, "NOT_FOUND")).cliente().consultar("T1")
    assert e.value.estado_http == 404
    with pytest.raises(PeyIncierto):
        await Servidor(httpx.Response(200, text=transaccion(status="REFUNDED"))).cliente().consultar("T1")


def pagina(items, siguiente):
    return httpx.Response(200, json={"items": items, "nextToken": siguiente})


def item(id_, creado, clave=None):
    meta = {"externalMetadata": {"cobroClave": clave}} if clave else {}
    return {"id": id_, "status": "PENDING", "amount": 1, "dateCreated": creado, "metadata": meta}


async def test_buscar_encuentra_en_la_pagina_2():
    def responder(p):
        if p.url.params.get("nextToken") == "t2":
            return pagina([item("A", 990), item("B", 980, "clave-1")], None)
        return pagina([item("C", 1_100), item("D", 1_050)], "t2")
    s = Servidor(responder)
    t = await s.cliente().buscar_por_clave("clave-1", creado_en=1_000)
    assert t.id == "B" and t.estado == "PENDING"
    assert len(s.peticiones) == 2 and not s.posts


async def test_buscar_devuelve_none_si_ya_paso_la_fecha_sin_pedir_mas():
    s = Servidor(lambda p: pagina([item("C", 1_100), item("D", 600)], "t2"))
    assert await s.cliente().buscar_por_clave("clave-1", creado_en=1_000) is None
    assert len(s.peticiones) == 1


async def test_buscar_devuelve_none_al_acabar_la_lista():
    s = Servidor(pagina([item("C", 1_100)], None))
    assert await s.cliente().buscar_por_clave("clave-1", creado_en=1_000) is None


async def test_buscar_lanza_error_si_agota_5_paginas():
    s = Servidor(lambda p: pagina([item("C", 1_100)], "siguiente"))
    with pytest.raises(PeyBusquedaAgotada):
        await s.cliente().buscar_por_clave("clave-1", creado_en=1_000)
    assert len(s.peticiones) == 5


@pytest.mark.parametrize("estado", ["PAID", "PENDING"])
async def test_transacciones_de_clave_al_agotar_paginas_solo_devuelve_lo_hallado_si_hay_un_pago(estado):
    hallada = {**item("B", 1_100, "clave-1"), "status": estado}
    s = Servidor(lambda p: pagina([item("C", 1_100)] if p.url.params else [hallada], "siguiente"))
    if estado == "PAID":
        assert [t.id for t in await s.cliente().transacciones_de_clave("clave-1", 1_000)] == ["B"]
    else:
        with pytest.raises(PeyBusquedaAgotada):
            await s.cliente().transacciones_de_clave("clave-1", 1_000)
    assert len(s.peticiones) == 5


async def test_buscar_propaga_fallo_de_pey():
    with pytest.raises(PeyIncierto):
        await Servidor(error_pey(500, "INTERNAL_SERVER_ERROR")).cliente().buscar_por_clave("c", 1_000)


async def test_el_mensaje_de_error_enmascara_el_telefono():
    s = Servidor(httpx.Response(400, json={"error": {"message": f"telefono {TELEFONO} mal",
                                                    "type": "INVALID_PARAMETER"}}))
    with pytest.raises(PeyRechazo) as e:
        await push(s.cliente())
    assert TELEFONO not in str(e.value) and "••••5678" in str(e.value)


async def test_registro_en_debug_no_filtra_llave_ni_telefono(caplog):
    caplog.set_level(logging.DEBUG)
    s = Servidor(httpx.Response(200, json=BUENO))
    cliente = PeyCliente(LLAVE, "prueba", cliente=httpx.AsyncClient(transport=httpx.MockTransport(s)))
    await push(cliente)
    for respuesta in (
            httpx.Response(400, json={"error": {"message": f"telefono {TELEFONO} mal",
                                                "type": "INVALID_PARAMETER"}}),
            httpx.ReadTimeout("lento")):
        s.respuesta = respuesta
        with pytest.raises((PeyRechazo, PeyIncierto)) as e:
            await push(cliente)
        assert TELEFONO not in str(e.value)
    assert caplog.records
    assert LLAVE not in caplog.text and "Bearer" not in caplog.text
    assert TELEFONO not in caplog.text
    assert "••••5678" in caplog.text


def test_constructor_exige_llave_y_un_solo_origen():
    with pytest.raises(ValueError):
        PeyCliente("", "prueba")
    with pytest.raises(ValueError):
        PeyCliente(LLAVE, "prueba", cliente=httpx.AsyncClient(),
                   transporte=httpx.MockTransport(lambda p: None))


def test_probar_se_niega_sin_modo_real(monkeypatch, capsys):
    from chekalo.cobros import probar
    monkeypatch.setattr(probar.config, "cargar", lambda: probar.config.Config(pey_modo="falso"))
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("no debe preguntar nada"))
    assert probar.principal() == 2
    assert "PEY_MODO=real" in capsys.readouterr().out
    assert probar.MONTO_CENTAVOS == 1


def _probar_con(monkeypatch, respuesta, tiempo=None):
    from chekalo.cobros import probar
    s = Servidor(respuesta)
    monkeypatch.setattr(
        probar, "PeyCliente", lambda llave, entorno: PeyCliente(
            llave, entorno, transporte=httpx.MockTransport(s)))

    async def sin_espera(_):
        return None
    monkeypatch.setattr(probar.asyncio, "sleep", sin_espera)
    cfg = probar.config.Config(pey_modo="real", pey_api_key=LLAVE)
    return probar, s, cfg


async def test_probar_envia_un_centavo_y_muestra_monto_base_y_comision(monkeypatch, capsys):
    def responder(p):
        if p.method == "POST":
            return httpx.Response(200, json=BUENO)
        if p.url.path == "/transaction/api-key":
            return pagina([], None)
        return httpx.Response(200, text=transaccion(
            "1.02", status="PAID", datePaid=1_060, amountBreakdown="D").replace(
                '"D"', '{"base": 1, "fee": 0.02}'))
    probar, s, cfg = _probar_con(monkeypatch, responder)
    assert await probar._probar(cfg, TELEFONO) == 0
    assert json.loads(s.posts[0].content)["amount"] == 0.01
    assert '"amount":0.01' in s.posts[0].content.decode()
    salida = capsys.readouterr().out
    assert "Monto: $1.02" in salida and "Base: $1.00" in salida and "Comisión: $0.02" in salida


@pytest.mark.parametrize("fallo", [httpx.ReadTimeout("lento"), error_pey(500, "INTERNAL_SERVER_ERROR")])
async def test_probar_ante_envio_incierto_avisa_busca_y_no_repite_el_post(monkeypatch, capsys, fallo):
    def responder(p):
        if p.method == "POST":
            if isinstance(fallo, Exception):
                raise fallo
            return fallo
        return pagina([item("A", 2_000_000_000, "no-es-la-clave")], None)
    probar, s, cfg = _probar_con(monkeypatch, responder)
    assert await probar._probar(cfg, TELEFONO) == probar.SALIDA_INCIERTO != probar.SALIDA_RECHAZO
    salida = capsys.readouterr().out
    assert "No se sabe si el cobro salió" in salida and "NO vuelvas a correr" in salida
    assert "banco" in salida and "falló" not in salida and "NO aparece" in salida
    assert len(s.posts) == 1
    assert [p.url.path for p in s.peticiones if p.method == "GET"] == ["/transaction/api-key"]


async def test_probar_ante_rechazo_sale_con_codigo_de_rechazo(monkeypatch, capsys):
    probar, s, cfg = _probar_con(monkeypatch, error_pey(400, "INVALID_PARAMETER"))
    assert await probar._probar(cfg, TELEFONO) == probar.SALIDA_RECHAZO
    assert "no salió" in capsys.readouterr().out and len(s.peticiones) == 1


PNG = b"\x89PNG\r\n\x1a\n" + b"datos-del-png"
QR_BUENO = {"id": "AB12CD34EF", "qrString": "cadena-secreta-del-qr", "qrImage": base64.b64encode(PNG).decode()}


def qr(c, **extra):
    datos = dict(cobro_id=57, cobro_clave="clave-1", monto_centavos=16, concepto="Pedido 57 codigo 7F3A")
    datos.update(extra)
    return c.crear_qr(**datos)


async def test_crear_qr_manda_el_cuerpo_exacto_y_devuelve_la_imagen():
    s = Servidor(httpx.Response(201, json=QR_BUENO))
    r = await qr(s.cliente())
    assert (r.qr_id, r.imagen) == ("AB12CD34EF", PNG)
    assert "PNG" not in repr(r)
    assert [(p.method, p.url.path) for p in s.peticiones] == [("POST", "/codi/qr")]
    assert json.loads(s.posts[0].content) == {
        "amount": 0.16, "concept": "Pedido 57 codigo 7F3A", "expiration": 360, "numRef": "1000057",
        "generateImage": True, "metadata": {"cobroClave": "clave-1", "entorno": "prueba"}}
    await qr(s.cliente(), bank_account_id="01CUENTA")
    assert json.loads(s.posts[1].content)["bankAccountId"] == "01CUENTA"


@pytest.mark.parametrize("respuesta,clase", [
    (error_pey(400, "INVALID_AMOUNT"), PeyRechazo),
    (error_pey(429, "CALL_LIMIT_REACHED"), PeyLimite),
    (error_pey(500, "INTERNAL_SERVER_ERROR"), PeyIncierto),
    (httpx.ReadTimeout("lento"), PeyIncierto),
    (httpx.Response(200, json=QR_BUENO), PeyIncierto),
    (httpx.Response(201, json=[]), PeyIncierto),
    (httpx.Response(201, json={**QR_BUENO, "id": ""}), PeyIncierto),
    (httpx.Response(201, json={**QR_BUENO, "id": "a/b"}), PeyIncierto),
    (httpx.Response(201, json={**QR_BUENO, "qrImage": None}), PeyIncierto),
    (httpx.Response(201, json={**QR_BUENO, "qrImage": "no es base64 !"}), PeyIncierto),
    (httpx.Response(201, json={**QR_BUENO, "qrImage": base64.b64encode(b"GIF89a").decode()}), PeyIncierto),
    (httpx.Response(201, json={**QR_BUENO, "qrImage": base64.b64encode(
        PNG + b"0" * IMAGEN_MAXIMA_BYTES).decode()}), PeyIncierto),
])
async def test_crear_qr_clasifica_cada_fallo_con_un_solo_post(respuesta, clase):
    s = Servidor(respuesta)
    with pytest.raises(PeyError) as e:
        await qr(s.cliente())
    assert type(e.value) is clase and len(s.peticiones) == 1


@pytest.mark.parametrize("extra", [{"concepto": "Café"}, {"monto_centavos": 0}, {"cobro_id": 9_000_000},
                                   {"cobro_clave": ""}])
async def test_crear_qr_con_datos_invalidos_ni_sale(extra):
    s = Servidor(httpx.Response(201, json=QR_BUENO))
    with pytest.raises(ValueError):
        await qr(s.cliente(), **extra)
    assert s.peticiones == []


async def test_transacciones_de_qr_lee_la_lista_y_rechaza_ids_que_cambian_la_ruta():
    s = Servidor(pagina([item("B", 1_100), item("A", 1_000, "clave-1")], None))
    txs = await s.cliente().transacciones_de_qr("AB12CD34EF")
    assert [(t.id, t.cobro_clave) for t in txs] == [("B", None), ("A", "clave-1")]
    assert s.peticiones[0].url.path == "/transaction/codi/qr/AB12CD34EF"
    for malo in ("", "a/b", "../api-key"):
        with pytest.raises(ValueError):
            await s.cliente().transacciones_de_qr(malo)
    assert len(s.peticiones) == 1


@pytest.mark.parametrize("respuesta,clase", [
    (error_pey(404, "NOT_FOUND"), PeyRechazo), (error_pey(400, "INVALID_PARAMETERS"), PeyRechazo),
    (error_pey(429, "CALL_LIMIT_REACHED"), PeyLimite), (httpx.Response(404), PeyIncierto),
    (httpx.Response(200, json={}), PeyIncierto)])
async def test_transacciones_de_qr_clasifica_los_fallos(respuesta, clase):
    with pytest.raises(PeyError) as e:
        await Servidor(respuesta).cliente().transacciones_de_qr("AB12")
    assert type(e.value) is clase


@pytest.mark.parametrize("valor,esperado", [
    ("0192191042", "0192191042"), ("a" * 40, "a" * 40), (192191042, None), ("", None), ("AB-12", None),
    ("a" * 41, None), ("AB12\n", None), (None, None)])
async def test_la_clave_de_rastreo_rara_se_omite_sin_perder_el_pago(valor, esperado):
    texto = transaccion(status="PAID", datePaid=1_060, metadata={"trackingKey": valor})
    t = await Servidor(httpx.Response(200, text=texto)).cliente().consultar("T1")
    assert (t.estado, t.clave_rastreo) == ("PAID", esperado)
