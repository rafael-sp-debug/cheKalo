"""Punto de entrada: compone la app. Siempre un solo worker de uvicorn."""
from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable, Coroutine, Mapping, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from chekalo import config, db
from chekalo.cobros import conciliador
from chekalo.cobros.pey import PeyCliente, PeyError
from chekalo.cobros.webhook import crear_router as crear_router_webhook
from chekalo.web.paginas import crear_router as crear_router_paginas

log = logging.getLogger(__name__)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

# Entorno que PeyCliente anota en los metadatos de cada cobro real.
ENTORNO_PEY = "produccion"

# Rutas de la app que el fallback del cliente de React nunca debe tapar.
_PREFIJOS_RESERVADOS = ("api/", "webhooks/")
_RUTAS_RESERVADAS = ("api", "webhooks", "panel", "salud")

# Recibe la config y el cliente de Pey compartido, y devuelve las corrutinas de fondo por nombre.
FabricaTareas = Callable[[config.Config, Any], Mapping[str, Coroutine[Any, Any, None]]]


def _tareas_bot(cfg: config.Config, pey: Any) -> Mapping[str, Coroutine[Any, Any, None]]:
    # Import tardio: sin token no se carga python-telegram-bot.
    from chekalo.bot import crear_bot
    from chekalo.cobros.servicio import ServicioCobros
    return {"bot": crear_bot(cfg, ServicioCobros(cfg, pey)).correr()}


class _PeyApagado:
    """Con PEY_MODO=falso nada sale a la red: toda consulta falla como un Pey caído."""

    async def _no(self, *args: object, **kwargs: object) -> None:
        raise PeyError("PEY_MODO=falso: no hay conexion con Pey")

    consultar = buscar_por_clave = enviar_push = crear_qr = transacciones_de_qr = _no

    async def cerrar(self) -> None:
        return None


def _al_terminar(nombre: str, tarea: asyncio.Task) -> None:
    if tarea.cancelled():
        return
    error = tarea.exception()
    if error is not None:
        log.error("la tarea de fondo %s murio", nombre, exc_info=error)
    else:
        log.error("la tarea de fondo %s termino sola", nombre)


def _estado_tareas(app: FastAPI) -> dict[str, str]:
    return {n: ("viva" if not t.done() else "muerta") for n, t in app.state.tareas.items()}


def _en_construccion() -> str:
    return ('<!doctype html><html lang="es-MX"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            "<title>cheKalo</title><p>La página de cheKalo se está construyendo.</p></html>")


# index.html se revalida siempre para que un despliegue se vea sin recargar a la fuerza;
# los archivos de assets/ llevan hash en el nombre, así que pueden guardarse un año.
_SIN_CACHE = {"Cache-Control": "no-cache"}
_INMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}


def _servir_cliente(dist: Path) -> Callable[[str], Response]:
    """Archivo de dist si existe; si no, index.html para que React resuelva la ruta."""
    raiz = dist.resolve()
    index = raiz / "index.html"
    assets = raiz / "assets"

    def servir(ruta: str) -> Response:
        if ruta.rstrip("/") in _RUTAS_RESERVADAS or ruta.startswith(_PREFIJOS_RESERVADOS):
            raise HTTPException(404)
        if not index.is_file():
            if ruta == "":
                return HTMLResponse(_en_construccion(), headers=_SIN_CACHE)
            raise HTTPException(404)
        # resolve() sigue enlaces simbólicos: nada que apunte fuera de dist se sirve.
        candidato = (raiz / ruta).resolve()
        if candidato.is_relative_to(raiz) and candidato.is_file() and candidato != index:
            cabeceras = _INMUTABLE if candidato.is_relative_to(assets) else None
            return FileResponse(candidato, headers=cabeceras)
        return FileResponse(index, headers=_SIN_CACHE)

    return servir


def crear_app(entorno: Optional[Mapping[str, str]] = None,
              tareas_extra: Optional[FabricaTareas] = None,
              frontend_dist: Path = FRONTEND_DIST) -> FastAPI:
    @asynccontextmanager
    async def vida(app: FastAPI):
        env = entorno if entorno is not None else {**config.leer_dotenv(), **os.environ}
        cfg = config.cargar(env)
        config.configurar_registro((cfg.telegram_bot_token, cfg.pey_api_key, cfg.pey_webhook_secret))
        db.preparar(cfg.ruta_bd)
        conciliador.recuperar_al_arrancar(cfg.ruta_bd)
        app.state.config = cfg
        app.state.tareas = {}
        # Un solo cliente de Pey para el webhook, el conciliador y el bot.
        pey = PeyCliente(cfg.pey_api_key, ENTORNO_PEY) if cfg.pey_modo == "real" else _PeyApagado()

        def lanzar(nombre: str, corrutina: Coroutine[Any, Any, None]) -> None:
            tarea = asyncio.create_task(corrutina, name=nombre)
            tarea.add_done_callback(lambda t: _al_terminar(nombre, t))
            app.state.tareas[nombre] = tarea

        try:
            app.include_router(crear_router_webhook(cfg, cfg.ruta_bd, pey))
            app.include_router(crear_router_paginas(
                cfg, cfg.ruta_bd, lambda: _estado_tareas(app),
                video_url=env.get("VIDEO_URL", "").strip()))
            # Ruta comodín al final: no tapa /salud, /panel, /api ni /webhooks, que ya están registradas.
            app.add_api_route("/{ruta:path}", _servir_cliente(frontend_dist),
                              methods=["GET", "HEAD"], include_in_schema=False)
            lanzar("conciliador", conciliador.correr(cfg.ruta_bd, pey))
            if cfg.telegram_bot_token:
                for nombre, corrutina in (tareas_extra or _tareas_bot)(cfg, pey).items():
                    lanzar(nombre, corrutina)
            yield
        finally:
            # Al revés del arranque: primero lo que usa a Pey desde arriba, el cliente al final.
            for nombre, tarea in reversed(list(app.state.tareas.items())):
                tarea.cancel()
                try:
                    await tarea
                except asyncio.CancelledError:
                    pass
                except Exception:
                    log.exception("la tarea de fondo %s fallo al detenerse", nombre)
            await pey.cerrar()

    app = FastAPI(lifespan=vida, docs_url=None, redoc_url=None, openapi_url=None)

    @app.api_route("/salud", methods=["GET", "HEAD"])
    def salud() -> JSONResponse:
        try:
            con = db.conectar(app.state.config.ruta_bd)
            try:
                con.execute("SELECT 1").fetchone()
            finally:
                con.close()
        except sqlite3.Error:
            log.exception("/salud: la base no responde")
            return JSONResponse({"estado": "base no responde"}, status_code=503)
        muertas = [n for n, e in _estado_tareas(app).items() if e != "viva"]
        if muertas:
            return JSONResponse({"estado": "tareas caidas: " + ", ".join(muertas)}, status_code=503)
        return JSONResponse({"estado": "ok"})

    return app


app = crear_app()
