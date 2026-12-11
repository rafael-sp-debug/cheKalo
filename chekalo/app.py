"""Punto de entrada: compone la app. Siempre un solo worker de uvicorn."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Mapping, Optional

from fastapi import FastAPI

from chekalo import config, db


def crear_app(entorno: Optional[Mapping[str, str]] = None) -> FastAPI:
    @asynccontextmanager
    async def vida(app: FastAPI):
        cfg = config.cargar(entorno)
        config.configurar_registro()
        db.preparar(cfg.ruta_bd)
        app.state.config = cfg
        yield

    app = FastAPI(lifespan=vida)

    @app.get("/salud")
    def salud() -> dict[str, str]:
        return {"estado": "ok"}

    return app


app = crear_app()
