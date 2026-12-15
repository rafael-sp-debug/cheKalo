"""Telegram falso (sin red) y una escena con proveedor, repartidor, tienda y un pedido guardado."""
import asyncio
import io
import itertools
import json

import openpyxl
import pytest
from telegram import Update
from telegram.request import BaseRequest

from chekalo import config
from chekalo import contrato as c
from chekalo.bot import crear_bot
from chekalo.codigo import concepto_de_cobro
from chekalo.db import conectar, preparar, transaccion
from chekalo.dobles import CobrosFalsos
from chekalo.pedidos.accesos import crear_invitacion

PROVEEDOR, TIENDA, REPARTIDOR, AJENO = 101, 102, 103, 104
TELEFONO_TIENDA = "5512345678"


class TelegramFalso(BaseRequest):
    """Contesta como la API de Telegram y anota cada llamada."""

    def __init__(self):
        self.llamadas, self.archivos, self._ids = [], {}, itertools.count(1)
        self.imagenes = []  # (chat_id, bytes, texto) de cada foto subida, no reenviada por file_id

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    @property
    def read_timeout(self):
        return 1.0

    async def do_request(self, url, method, request_data=None, **_):
        if "/file/bot" in url:
            return 200, self.archivos[url.rsplit("/", 1)[1]]
        metodo, p = url.rsplit("/", 1)[1], (request_data.parameters if request_data else {})
        self.llamadas.append((metodo, p))
        if metodo == "sendPhoto" and request_data.multipart_data:
            (_, imagen, _), = request_data.multipart_data.values()
            self.imagenes.append((p["chat_id"], imagen, p["caption"]))
        if metodo == "getMe":
            r = {"id": 1, "is_bot": True, "first_name": "cheKalo", "username": "chekalo_bot"}
        elif metodo == "getFile":
            r = {"file_id": p["file_id"], "file_unique_id": p["file_id"], "file_path": p["file_id"]}
        elif metodo.startswith(("send", "edit")):
            r = {"message_id": next(self._ids), "date": 0, "text": p.get("text", ""),
                 "chat": {"id": p.get("chat_id", 0), "type": "private"}}
        else:
            r = True
        return 200, json.dumps({"ok": True, "result": r}).encode()


class CobrosConQr(CobrosFalsos):
    """Agrega `cobrar_con_qr` con la firma de la especificación: INCIERTO más su fila en cobros_qr."""

    def __init__(self, ruta_bd, **extra):
        super().__init__(ruta_bd, **extra)
        self.codigos_qr = 0  # `envios` queda solo para los push
        self.falla_qr = False

    async def cobrar_con_qr(self, pedido_id, solicitado_por):
        previo, envios, resultado = self.ultimo_cobro(pedido_id), self.envios, self.resultado
        self.resultado = c.EstadoCobro.FALLIDO if self.falla_qr else c.EstadoCobro.INCIERTO
        try:
            cobro = await self.cobrar_pedido(pedido_id, solicitado_por)
        finally:
            self.envios, self.resultado = envios, resultado
        if cobro.estado is c.EstadoCobro.INCIERTO and (previo is None or previo.id != cobro.id):
            con = conectar(self.ruta_bd)
            try:
                con.execute("INSERT INTO cobros_qr (cobro_id, qr_id, imagen) VALUES (?,?,?)",
                            (cobro.id, f"QR-{cobro.id}", b"\x89PNG\r\n\x1a\nqr-%d" % cobro.id))
            finally:
                con.close()
            self.codigos_qr += 1
        return cobro


class Escena:
    def __init__(self, ruta_bd, tg):
        self.ruta_bd, self.tg = ruta_bd, tg
        self.cobros = CobrosConQr(ruta_bd)
        self.cfg = config.cargar({"RUTA_BD": ruta_bd, "TELEGRAM_BOT_TOKEN": "1:PRUEBA",
                                  "TELEGRAM_BOT_USUARIO": "chekalo_bot",
                                  "MONTO_MAXIMO_CENTAVOS": "1000000"})
        self._ids = itertools.count(1)
        self.bot = None

    async def arrancar(self):
        """También sirve para simular un reinicio: un bot nuevo sobre la misma base."""
        self.bot = crear_bot(self.cfg, self.cobros, request=self.tg)
        await self.bot.app.initialize()

    async def procesar(self, datos, esperar=True):
        datos["update_id"] = next(self._ids)
        await self.bot.app.process_update(Update.de_json(datos, self.bot.app.bot))
        if esperar:
            await self.esperar()

    async def esperar(self):
        """Espera a los manejadores con block=False."""
        otras = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        await asyncio.gather(*otras)

    def _mensaje(self, uid, **extra):
        return {"message": {"message_id": next(self._ids), "date": 0, "from": _usuario(uid),
                            "chat": {"id": uid, "type": "private"}, **extra}}

    async def escribir(self, uid, texto):
        extra = {"text": texto}
        if texto.startswith("/"):
            extra["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texto.split()[0])}]
        await self.procesar(self._mensaje(uid, **extra))

    async def contacto(self, uid, de_quien, telefono):
        await self.procesar(self._mensaje(uid, contact={"phone_number": telefono, "first_name": "X",
                                                        "user_id": de_quien}))

    async def foto(self, uid, file_id):
        await self.procesar(self._mensaje(uid, photo=[{"file_id": file_id, "file_unique_id": file_id,
                                                        "width": 1, "height": 1}]))

    async def documento(self, uid, nombre, datos):
        file_id = f"doc{next(self._ids)}"
        self.tg.archivos[file_id] = datos
        await self.procesar(self._mensaje(uid, document={"file_id": file_id, "file_unique_id": file_id,
                                                          "file_name": nombre}))

    async def tocar(self, uid, data, esperar=True):
        await self.procesar({"callback_query": {
            "id": str(next(self._ids)), "from": _usuario(uid), "chat_instance": "x", "data": data,
            "message": {"message_id": 1, "date": 0, "chat": {"id": uid, "type": "private"}, "text": "x"}}},
            esperar)

    async def avisos(self):
        from chekalo.bot import avisos
        await avisos.una_pasada(self.bot.app.bot, self.ruta_bd, self.cfg.url_publica)

    # --- Lo que recibió cada quien ---
    def mensajes(self, uid):
        return [p for m, p in self.tg.llamadas
                if m in ("sendMessage", "editMessageText") and p.get("chat_id") == uid]

    def ultimo(self, uid):
        return self.mensajes(uid)[-1]["text"]

    def imagenes(self, uid):
        """(bytes, texto) de cada código QR que recibió."""
        return [(imagen, texto) for chat, imagen, texto in self.tg.imagenes if chat == uid]

    def codigo(self):
        """El código del último cobro, sacado del concepto que ve la tienda en su banco."""
        pedido_id, clave = self.sql("SELECT pedido_id, clave FROM cobros ORDER BY id DESC LIMIT 1")[0]
        return concepto_de_cobro(pedido_id, clave).split()[-1]

    def boton(self, uid, prefijo):
        """El callback_data más reciente que empieza con `prefijo` en los mensajes de `uid`."""
        for p in reversed(self.mensajes(uid)):
            for fila in (p.get("reply_markup") or {}).get("inline_keyboard", []):
                for b in fila:
                    if b["callback_data"].startswith(prefijo):
                        return b["callback_data"]
        raise AssertionError(f"{uid} no tiene un botón {prefijo}")

    def pedido(self):
        con = conectar(self.ruta_bd)
        try:
            return dict(con.execute("SELECT * FROM pedidos ORDER BY id DESC LIMIT 1").fetchone())
        finally:
            con.close()

    def sql(self, consulta, *args):
        con = conectar(self.ruta_bd)
        try:
            return [tuple(f) for f in con.execute(consulta, args)]
        finally:
            con.close()


def _usuario(uid):
    return {"id": uid, "is_bot": False, "first_name": f"Usuario {uid}"}


def excel(telefono=TELEFONO_TIENDA):
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.append(["pedido", "tienda", "telefono", "articulo", "cantidad", "precio"])
    hoja.append(["A-1", "Abarrotes Lupita", telefono, "<b>Agua & más", 2, 15.5])
    hoja.append(["A-1", "Abarrotes Lupita", telefono, "Refresco", 3, 20])
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


@pytest.fixture
async def escena(tmp_path):
    ruta = str(tmp_path / "bot.db")
    preparar(ruta)
    e = Escena(ruta, TelegramFalso())
    await e.arrancar()
    return e


@pytest.fixture
async def mundo(escena):
    """Proveedor y repartidor invitados, tienda con su teléfono y el pedido A-1 ($91.00) guardado."""
    e = escena
    con = conectar(e.ruta_bd)
    try:
        with transaccion(con):
            prov = con.execute("INSERT INTO proveedores (nombre, usa_cuenta_de_llave, creado_en)"
                               " VALUES ('Distribuidora Sol', 1, 0)").lastrowid
            tokens = crear_invitacion(con, prov, "PROVEEDOR"), crear_invitacion(con, prov, "REPARTIDOR")
    finally:
        con.close()
    await e.escribir(PROVEEDOR, f"/start p_{tokens[0]}")
    await e.escribir(REPARTIDOR, f"/start r_{tokens[1]}")
    await e.escribir(TIENDA, "/start tienda")
    await e.contacto(TIENDA, TIENDA, "+52 1 55 1234 5678")
    await e.documento(PROVEEDOR, "pedidos.xlsx", excel())
    assert "Leí 1 pedidos por $91.00" in e.ultimo(PROVEEDOR)
    await e.tocar(PROVEEDOR, "excel:si")
    assert "Guardé 1 pedidos" in e.ultimo(PROVEEDOR)
    return e


def listo_para_cobrar(e):
    """La tienda ya aceptó cobros y pagó la verificación (eso se prueba aparte)."""
    con = conectar(e.ruta_bd)
    try:
        con.execute("UPDATE tiendas SET acepto_cobros_en=1, verificada_en=1")
    finally:
        con.close()
