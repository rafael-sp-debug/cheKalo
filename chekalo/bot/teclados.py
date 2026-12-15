"""Botones. Cada uno lleva `accion:pedido:version[:linea]`, que cabe en los 64 bytes de Telegram."""
from __future__ import annotations

from telegram import InlineKeyboardButton as Boton
from telegram import InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from chekalo.bot.textos import lista
from chekalo.pedidos.calculo import pesos


def _teclado(*filas: list[Boton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([f for f in filas if f])


def contacto() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([[KeyboardButton("Compartir mi teléfono", request_contact=True)]],
                               resize_keyboard=True, one_time_keyboard=True)


def inicio_entrega(p: dict) -> InlineKeyboardMarkup:
    i, v = p["id"], p["version"]
    return _teclado([Boton("Entrega completa", callback_data=f"completa:{i}:{v}")],
                    [Boton("Hubo un problema", callback_data=f"problema:{i}:{v}")])


def ajuste(p: dict) -> InlineKeyboardMarkup:
    i, v = p["id"], p["version"]
    filas = [[Boton(f"Faltó 1 {l['articulo'][:24]}", callback_data=f"falta:{i}:{v}:{l['id']}"),
              Boton("Dañado 1", callback_data=f"dano:{i}:{v}:{l['id']}")] for l in p["lineas"]]
    filas.append([Boton("Reiniciar", callback_data=f"reiniciar:{i}:{v}"),
                  Boton("Listo", callback_data=f"listo:{i}:{v}")])
    return _teclado(*filas)


def sin_foto(p: dict) -> InlineKeyboardMarkup:
    return _teclado([Boton("Seguir sin foto", callback_data=f"sinfoto:{p['id']}:{p['version']}")])


def confirmar(p: dict) -> InlineKeyboardMarkup:
    i, v = p["id"], p["version"]
    return _teclado([Boton(f"Confirmar {pesos(p['total'])}", callback_data=f"confirmar:{i}:{v}")],
                    [Boton("Corregir", callback_data=f"problema:{i}:{v}")])


def tienda(p: dict) -> InlineKeyboardMarkup:
    i, v = p["id"], p["version"]
    return _teclado([Boton(f"Aceptar y pagar {pesos(p['total'])}", callback_data=f"aceptar:{i}:{v}")],
                    [Boton("Aceptar y pagar con código QR", callback_data=f"aceptarqr:{i}:{v}")],
                    [Boton("Objetar", callback_data=f"objetar:{i}:{v}")])


def reabrir(p: dict) -> InlineKeyboardMarkup:
    return _teclado([Boton("Reabrir la entrega", callback_data=f"reabrir:{p['id']}")])


def cobrar(pedido_id: int, texto: str = "Enviar cobro") -> InlineKeyboardMarkup:
    return _teclado([Boton(texto, callback_data=f"cobrar:{pedido_id}")],
                    [Boton("Pagar con código QR", callback_data=f"qr:{pedido_id}")])


def consentir(tienda_id: int, proveedor: str) -> InlineKeyboardMarkup:
    return _teclado([Boton(f"Acepto recibir cobros de {proveedor[:30]}", callback_data=f"consentir:{tienda_id}")])


def verificar(tienda_id: int, texto: str = "Verificar con $0.01") -> InlineKeyboardMarkup:
    return _teclado([Boton(texto, callback_data=f"verificar:{tienda_id}")])


def excel() -> InlineKeyboardMarkup:
    return _teclado([Boton("Guardar", callback_data="excel:si"), Boton("Descartar", callback_data="excel:no")])


def entregas(pedidos: list[dict]) -> InlineKeyboardMarkup:
    return _teclado(*[[Boton(lista(p), callback_data=f"abrir:{p['id']}")] for p in pedidos])


def cancelar(pedidos: list[dict]) -> InlineKeyboardMarkup:
    return _teclado(*[[Boton(f"Cancelar {p['folio']}", callback_data=f"cancelar:{p['id']}")] for p in pedidos])


_ACCIONES_DE_LADO = {"TIENDA": ("estentrega", "comentrega"), "PROVEEDOR": ("esttienda", "comtienda")}


def abrir(p: dict) -> InlineKeyboardMarkup:
    return _teclado([Boton("Abrir el pedido", callback_data=f"abrir:{p['id']}")])


def pagado_tienda(p: dict) -> InlineKeyboardMarkup:
    faltó = any(l["faltante"] + l["danada"] for l in p["lineas"])
    return _teclado([Boton("Pedir lo que faltó", callback_data=f"pedirfalta:{p['id']}")] if faltó else [],
                    [Boton("Calificar la entrega", callback_data=f"calentrega:{p['id']}")])


def calificar_entrega(pedido_id: int) -> InlineKeyboardMarkup:
    return _teclado([Boton("Calificar la entrega", callback_data=f"calentrega:{pedido_id}")])


def calificar_tienda(pedido_id: int) -> InlineKeyboardMarkup:
    return _teclado([Boton("Calificar a la tienda", callback_data=f"caltienda:{pedido_id}")])


def estrellas(pedido_id: int, lado: str) -> InlineKeyboardMarkup:
    accion = _ACCIONES_DE_LADO[lado][0]
    return _teclado([Boton(f"{n} ★", callback_data=f"{accion}:{pedido_id}:{n}") for n in range(1, 6)])


def comentar(pedido_id: int, lado: str) -> InlineKeyboardMarkup:
    return _teclado([Boton("Agregar un comentario", callback_data=f"{_ACCIONES_DE_LADO[lado][1]}:{pedido_id}")])


def recibido() -> InlineKeyboardMarkup:
    return _teclado([Boton("Ver lo que he recibido", callback_data="recibido")])


def piden_tiendas() -> InlineKeyboardMarkup:
    return _teclado([Boton("Lo que piden mis tiendas", callback_data="tiendas")])


def tiendas(lista_tiendas: list[dict]) -> InlineKeyboardMarkup:
    return _teclado(*[[Boton(t["nombre"][:40], callback_data=f"pide:{t['id']}")] for t in lista_tiendas])


def preguntar(tienda_id: int) -> InlineKeyboardMarkup:
    return _teclado([Boton("Preguntarle si quiere lo mismo", callback_data=f"preguntar:{tienda_id}")])


def recordatorio(recordatorio_id: int) -> InlineKeyboardMarkup:
    return _teclado([Boton("Sí, mándame lo mismo", callback_data=f"otrosi:{recordatorio_id}")],
                    [Boton("Ahora no", callback_data=f"otrono:{recordatorio_id}")])
