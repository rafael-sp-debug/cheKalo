"""De «Aceptar con QR» en el chat al comprobante público. Bot, cobros y página reales; Pey y Telegram, falsos."""
import re
import time

import httpx
import pytest
from fastapi import FastAPI

from chekalo.cobros import conciliador
from chekalo.cobros.pey import QrCreado, Transaccion
from chekalo.cobros.servicio import ServicioCobros
from chekalo.config import Config
from chekalo.web.paginas import crear_router
from tests.bot.conftest import Escena, TelegramFalso

pytestmark = pytest.mark.filterwarnings("ignore:Tasks created via:UserWarning")
JURADO, URL = 201, "https://chekalo.example"
IMAGEN = b"\x89PNG\r\n\x1a\nqr-de-prueba"


class PeyFalso:
    """Solo conoce el QR: pedirle un push falla por atributo inexistente."""

    def __init__(self):
        self.posts, self.pagos = [], []

    async def crear_qr(self, **datos):
        self.posts.append(datos)
        return QrCreado(qr_id=f"QR-{len(self.posts)}", imagen=IMAGEN)

    async def transacciones_de_qr(self, qr_id):
        assert qr_id == "QR-1"
        return list(self.pagos)

    def pagar(self):
        ahora = int(time.time())
        self.pagos.append(Transaccion(
            id="TX-1", estado="PAID", monto_centavos=self.posts[0]["monto_centavos"], creado_en=ahora,
            pagado_en=ahora, cobro_clave=self.posts[0]["cobro_clave"], clave_rastreo="0192191042"))


async def test_de_aceptar_con_qr_al_comprobante(ruta_bd):
    pey = PeyFalso()
    cfg = Config(ruta_bd=ruta_bd, cobros_activos=True, telegram_bot_token="1:PRUEBA", url_publica=URL)
    e = Escena(ruta_bd, TelegramFalso())
    e.cfg, e.cobros = cfg, ServicioCobros(cfg, pey)
    await e.arrancar()

    await e.escribir(JURADO, "/demo")
    await e.contacto(JURADO, JURADO, "5599990001")
    await e.escribir(JURADO, "faltaron 2 refrescos y 1 galleta")
    for boton in ("listo:", "sinfoto:", "confirmar:"):
        await e.tocar(JURADO, e.boton(JURADO, boton))
    await e.avisos()
    aceptar = e.boton(JURADO, "aceptarqr:")
    await e.tocar(JURADO, aceptar)
    await e.tocar(JURADO, aceptar)

    assert [p["monto_centavos"] for p in pey.posts] == [16]
    assert [imagen for imagen, _ in e.imagenes(JURADO)] == [IMAGEN, IMAGEN]
    texto = e.imagenes(JURADO)[0][1]
    # El código del chat es el que Pey manda al banco en el concepto.
    assert re.search(r"busca el código (\w{4})\.", texto)[1] == pey.posts[0]["concepto"].split()[-1]

    await conciliador.una_pasada(ruta_bd, pey)
    assert e.pedido()["estado"] == "ACEPTADO"
    pey.pagar()
    await conciliador.una_pasada(ruta_bd, pey)
    await conciliador.una_pasada(ruta_bd, pey)  # repetir la revisión no avisa dos veces
    assert e.pedido()["estado"] == "PAGADO"
    antes = len(e.mensajes(JURADO))
    await e.avisos()
    assert len(e.mensajes(JURADO)) == antes + 1 and "No vuelvas a pagar ese código." in e.ultimo(JURADO)

    enlace = re.search(r"Comprobante: (\S+)", e.ultimo(JURADO))[1]
    assert enlace.startswith(f"{URL}/comprobante/")
    app = FastAPI()
    app.include_router(crear_router(cfg, ruta_bd, dict))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=URL) as http:
        r = await http.get(enlace.replace(URL, "/api/publico"))
    assert r.status_code == 200
    datos = r.json()
    assert (datos["pedido_centavos"], datos["pagado_centavos"]) == (19, 16)
    assert datos["clave_rastreo"] == "0192191042" and datos["es_demo"] is True

    await e.escribir(JURADO, "/resumen")
    assert "Cobrado hoy: $0.16 (1 pedido)" in e.ultimo(JURADO)
