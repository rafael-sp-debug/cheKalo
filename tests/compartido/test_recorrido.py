"""Recorrido completo sin Telegram: Excel -> pedido -> ajuste -> aceptación -> cobro -> pago.

Corre el ServicioCobros y el servicio de pedidos reales; solo Pey es falso.
"""
import asyncio
import base64
import io
import json
import time
from dataclasses import replace
from datetime import datetime, timezone

import httpx
import openpyxl
import pytest
from fastapi import FastAPI
from standardwebhooks import Webhook

from chekalo.cobros import conciliador
from chekalo.cobros.pey import PushEnviado, Transaccion
from chekalo.cobros.servicio import ServicioCobros
from chekalo.cobros.webhook import crear_router
from chekalo.config import Config
from chekalo.contrato import EstadoCobro
from chekalo.db import conectar, preparar
from chekalo.pedidos import servicio as pedidos
from chekalo.pedidos.accesos import registrar_usuario, vincular_telefono
from chekalo.pedidos.excel import leer_pedidos
from tests.compartido.semillas import AHORA

PROVEEDOR, REPARTIDOR, TIENDA = 1, 2, 3
TELEFONO = "5512345678"
SECRETO = "whsec_" + base64.b64encode(b"secreto-de-prueba-0123456789").decode()
MAXIMO = 100_000_000
CONSULTA_DEL_ISSUE = ("SELECT pedido_id, count(*) FROM cobros WHERE estado='PAGADO' AND pedido_id IS NOT NULL"
                      " GROUP BY 1 HAVING count(*)>1")


class PeyFalso:
    def __init__(self):
        self.posts, self.transacciones = [], {}

    async def enviar_push(self, **datos):
        self.posts.append(datos)
        tx = Transaccion(id=f"TX-{len(self.posts)}", estado="PENDING", monto_centavos=datos["monto_centavos"],
                         creado_en=AHORA, pagado_en=None, cobro_clave=datos["cobro_clave"])
        self.transacciones[tx.id] = tx
        return PushEnviado(tx.id, f"CODI-{len(self.posts)}")

    async def consultar(self, transaction_id):
        return self.transacciones[transaction_id]

    async def buscar_por_clave(self, clave, creado_en):
        return next((t for t in self.transacciones.values() if t.cobro_clave == clave), None)

    def pagar(self, transaction_id):
        self.transacciones[transaction_id] = replace(
            self.transacciones[transaction_id], estado="PAID", pagado_en=AHORA + 5)


def excel() -> bytes:
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.append(["pedido", "tienda", "telefono", "articulo", "cantidad", "precio"])
    hoja.append(["A-1", "Abarrotes Lupita", TELEFONO, "Agua", 2, 15.5])
    hoja.append(["A-1", "Abarrotes Lupita", TELEFONO, "Refresco", 3, 20])
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


@pytest.fixture
def ruta_bd(tmp_path):
    ruta = str(tmp_path / "recorrido.db")
    preparar(ruta)
    return ruta


@pytest.fixture
def con(ruta_bd):
    conexion = conectar(ruta_bd)
    conexion.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (1, 'Sol', 1, 0)")
    for usuario in (PROVEEDOR, REPARTIDOR, TIENDA):
        registrar_usuario(conexion, usuario, usuario, f"Usuario {usuario}")
    conexion.executemany("INSERT INTO miembros VALUES (?,?,?)",
                         [(1, PROVEEDOR, "PROVEEDOR"), (1, REPARTIDOR, "REPARTIDOR")])
    vincular_telefono(conexion, TIENDA, TIENDA, TELEFONO)
    yield conexion
    conexion.close()


def aceptado_con_faltante(con) -> int:
    """Del Excel hasta ACEPTADO; el repartidor reporta 1 Refresco faltante: total 2*1550 + 2*2000."""
    (pedido_id,) = pedidos.importar(con, 1, leer_pedidos(excel()))
    con.execute("UPDATE tiendas SET verificada_en=1")
    v = pedidos.abrir_entrega(con, pedido_id, REPARTIDOR)
    refresco = con.execute("SELECT id FROM pedido_lineas WHERE articulo='Refresco'").fetchone()[0]
    v = pedidos.ajustar(con, pedido_id, REPARTIDOR, v, [pedidos.Ajuste(refresco, 1, 0)])
    pedidos.confirmar(con, pedido_id, REPARTIDOR, v, MAXIMO)
    v = con.execute("SELECT version FROM pedidos WHERE id=?", (pedido_id,)).fetchone()[0]
    pedidos.aceptar(con, pedido_id, TIENDA, v)
    return pedido_id


def firmado(cuerpo: bytes) -> dict:
    ts = datetime.fromtimestamp(time.time(), tz=timezone.utc)
    return {"webhook-id": "msg-1", "webhook-timestamp": str(int(ts.timestamp())),
            "webhook-signature": Webhook(SECRETO).sign("msg-1", ts, cuerpo),
            "content-type": "application/json"}


def verificar_resultado(con, pey, pedido_id):
    assert len(pey.posts) == 1
    assert pey.posts[0]["monto_centavos"] == 7100
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (pedido_id,)).fetchone()[0] == "PAGADO"
    pagados = con.execute("SELECT monto_centavos FROM cobros WHERE estado='PAGADO' AND pedido_id=?",
                          (pedido_id,)).fetchall()
    assert [f[0] for f in pagados] == [7100]
    assert con.execute("SELECT total_centavos FROM pedidos WHERE id=?", (pedido_id,)).fetchone()[0] == 7100
    assert con.execute(CONSULTA_DEL_ISSUE).fetchall() == []


async def cobrar_dos_veces(ruta_bd, pey, pedido_id):
    cobros = ServicioCobros(Config(ruta_bd=ruta_bd, cobros_activos=True, monto_maximo_centavos=MAXIMO), pey, reloj=lambda: AHORA)
    # Doble toque del botón: los dos piden cobrar a la vez.
    a, b = await asyncio.gather(cobros.cobrar_pedido(pedido_id, TIENDA), cobros.cobrar_pedido(pedido_id, TIENDA))
    assert a.id == b.id and a.estado is EstadoCobro.ENVIADO
    return a


async def test_del_excel_a_pagado_por_webhook(ruta_bd, con):
    pey = PeyFalso()
    pedido_id = aceptado_con_faltante(con)
    cobro = await cobrar_dos_veces(ruta_bd, pey, pedido_id)
    pey.pagar("TX-1")
    clave = con.execute("SELECT clave FROM cobros WHERE id=?", (cobro.id,)).fetchone()[0]
    cuerpo = json.dumps({"type": "codi.pn.payment_received", "transactionId": "TX-1", "amount": 71.0,
                         "datePaid": AHORA + 5, "metadata": {"externalMetadata": {"cobroClave": clave}}}).encode()
    app = FastAPI()
    app.include_router(crear_router(Config(ruta_bd=ruta_bd, pey_webhook_secret=SECRETO), ruta_bd, pey,
                                    reloj=lambda: AHORA))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba") as http:
        r = await http.post("/webhooks/pey", content=cuerpo, headers=firmado(cuerpo))
    assert r.status_code == 200 and r.json() == {"resultado": "APLICADO"}
    verificar_resultado(con, pey, pedido_id)


async def test_del_excel_a_pagado_por_conciliador(ruta_bd, con):
    pey = PeyFalso()
    pedido_id = aceptado_con_faltante(con)
    await cobrar_dos_veces(ruta_bd, pey, pedido_id)
    pey.pagar("TX-1")
    await conciliador.una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    verificar_resultado(con, pey, pedido_id)


async def test_demo_con_el_servicio_real_cobra_16_centavos_sin_verificacion(ruta_bd, con):
    """La demo usa el ServicioCobros real: sin el cobro de $0.01 y con el límite de la demo."""
    from chekalo.pedidos.demo import crear_pedido_demo
    jurado, telefono = 50, "5598765432"
    registrar_usuario(con, jurado, jurado, "Jurado")
    vincular_telefono(con, jurado, jurado, telefono)
    pedido_id = crear_pedido_demo(con, jurado, reloj=lambda: AHORA)
    v = pedidos.abrir_entrega(con, pedido_id, jurado)
    lineas = dict(con.execute("SELECT articulo, id FROM pedido_lineas WHERE pedido_id=?", (pedido_id,)).fetchall())
    refresco = next(i for a, i in lineas.items() if a.lower().startswith("refresco"))
    galleta = next(i for a, i in lineas.items() if a.lower().startswith("galleta"))
    v = pedidos.ajustar(con, pedido_id, jurado, v, [pedidos.Ajuste(refresco, 2, 0), pedidos.Ajuste(galleta, 0, 1)])
    pedidos.confirmar(con, pedido_id, jurado, v, MAXIMO)
    v = con.execute("SELECT version FROM pedidos WHERE id=?", (pedido_id,)).fetchone()[0]
    pedidos.aceptar(con, pedido_id, jurado, v)
    assert con.execute("SELECT verificada_en FROM tiendas t JOIN pedidos p ON p.tienda_id=t.id WHERE p.id=?",
                       (pedido_id,)).fetchone()[0] is None

    pey = PeyFalso()
    cobros = ServicioCobros(Config(ruta_bd=ruta_bd, cobros_activos=True), pey, reloj=lambda: AHORA)
    cobro = await cobros.cobrar_pedido(pedido_id, jurado)
    assert cobro.estado is EstadoCobro.ENVIADO
    assert [p["monto_centavos"] for p in pey.posts] == [16]
    assert pey.posts[0]["telefono"] == telefono
    pey.pagar("TX-1")
    await conciliador.una_pasada(ruta_bd, pey, lambda: AHORA + 10)
    assert con.execute("SELECT estado, total_centavos FROM pedidos WHERE id=?", (pedido_id,)).fetchone()[:] == ("PAGADO", 16)
    assert con.execute(CONSULTA_DEL_ISSUE).fetchall() == []
