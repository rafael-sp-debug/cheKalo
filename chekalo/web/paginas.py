"""Página pública y panel de solo lectura. Solo lee la base; nunca escribe ni llama a Pey."""
from __future__ import annotations

import logging
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Mapping, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from jinja2 import Environment, FileSystemLoader, select_autoescape

from chekalo.config import Config
from chekalo.db import conectar

log = logging.getLogger(__name__)

PLANTILLAS = Path(__file__).with_name("plantillas")
_entorno = Environment(loader=FileSystemLoader(PLANTILLAS), autoescape=select_autoescape(["html"]))

ESTADOS_PEDIDO = {
    "PENDIENTE": "Esperando la entrega", "EN_AJUSTE": "Ajustando faltantes",
    "POR_ACEPTAR": "Esperando que la tienda acepte", "OBJETADO": "La tienda objetó",
    "ACEPTADO": "Aceptado, por cobrar", "PAGADO": "Pagado", "CANCELADO": "Cancelado",
}
_VIDEO_DIRECTO = (".mp4", ".webm")


def dinero(centavos: Optional[int]) -> str:
    if centavos is None:
        return "sin total"
    return f"${centavos // 100:,}.{centavos % 100:02d}"


def enmascarar(telefono: Optional[str]) -> str:
    return f"******{telefono[-4:]}" if telefono else "—"


def _fecha(segundos: Optional[int]) -> str:
    if not segundos:
        return "—"
    return datetime.fromtimestamp(segundos, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


_entorno.filters["dinero"] = dinero
_entorno.filters["fecha"] = _fecha


def _pagina(plantilla: str, **datos: object) -> HTMLResponse:
    return HTMLResponse(_entorno.get_template(plantilla).render(**datos))


def _consultar(ruta_bd: str, sql: str, parametros: tuple = ()) -> list[sqlite3.Row]:
    con = conectar(ruta_bd)
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.close()


def crear_router(config: Config, ruta_bd: str, tareas: Callable[[], Mapping[str, str]],
                 video_url: str = "") -> APIRouter:
    router = APIRouter()
    basico = HTTPBasic(auto_error=False)
    # Solo un video por https; cualquier otra cosa se ignora.
    video = video_url if video_url.lower().startswith("https://") else None

    @router.get("/api/publico/config")
    def publico_config() -> dict[str, Optional[str]]:
        return {"bot_usuario": config.telegram_bot_usuario or None, "video_url": video}

    @router.get("/api/publico/pedidos-demo")
    def pedidos_demo() -> list[dict[str, object]]:
        # Sin nombres, teléfonos, folios ni ids: lo único que sale es lo de este SELECT.
        filas = _consultar(
            ruta_bd,
            "SELECT p.estado, p.total_centavos, p.creado_en,"
            " (SELECT COALESCE(SUM(l.cantidad * l.precio_centavos), 0) FROM pedido_lineas l"
            "  WHERE l.pedido_id = p.id) AS pedido_centavos"
            " FROM pedidos p JOIN proveedores v ON v.id = p.proveedor_id"
            " WHERE v.es_demo = 1 ORDER BY p.id DESC LIMIT 10")
        return [{"estado": f["estado"], "pedido_centavos": f["pedido_centavos"],
                 "entregado_centavos": f["total_centavos"], "pagado": f["estado"] == "PAGADO",
                 "creado_en": f["creado_en"]} for f in filas]

    def exigir_panel(credenciales: Optional[HTTPBasicCredentials] = Depends(basico)) -> None:
        if not config.panel_usuario:
            raise HTTPException(404)
        usuario = credenciales.username if credenciales else ""
        clave = credenciales.password if credenciales else ""
        # Se comparan las dos siempre, para no revelar cuál falló.
        u = secrets.compare_digest(usuario.encode(), config.panel_usuario.encode())
        k = secrets.compare_digest(clave.encode(), config.panel_clave.encode())
        if credenciales is None or not (u and k):
            raise HTTPException(401, headers={"WWW-Authenticate": 'Basic realm="cheKalo"'})

    @router.get("/panel", response_class=HTMLResponse, dependencies=[Depends(exigir_panel)])
    def panel() -> HTMLResponse:
        pedidos = _consultar(
            ruta_bd, "SELECT id, estado, total_centavos, creado_en FROM pedidos"
            " ORDER BY id DESC LIMIT 30")
        cobros = [dict(f) | {"telefono": enmascarar(f["telefono"])} for f in _consultar(
            ruta_bd,
            "SELECT c.id, c.tipo, c.estado, c.monto_centavos, c.intento, c.creado_en, t.telefono"
            " FROM cobros c JOIN tiendas t ON t.id = c.tienda_id ORDER BY c.id DESC LIMIT 30")]
        revision = _consultar(
            ruta_bd,
            "SELECT id, pedido_id, cobro_id, datos, creado_en FROM eventos"
            " WHERE tipo = 'REVISION_MANUAL' ORDER BY id DESC LIMIT 30")
        respuesta = _pagina("panel.html", pedidos=pedidos, cobros=cobros, revision=revision,
                            tareas=dict(tareas()), estados=ESTADOS_PEDIDO)
        respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    return router
