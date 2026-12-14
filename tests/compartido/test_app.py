import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from chekalo.app import crear_app
from chekalo.bot import BotCheKalo
from chekalo.config import ErrorConfig


def test_salud_arranca_sin_bot_y_crea_la_base(tmp_path):
    ruta = tmp_path / "datos" / "app.db"
    with TestClient(crear_app({"RUTA_BD": str(ruta)})) as cliente:
        r = cliente.get("/salud")
        assert r.status_code == 200
    assert ruta.exists()


def test_config_invalida_impide_arrancar(tmp_path):
    app = crear_app({"RUTA_BD": str(tmp_path / "x.db"), "PEY_MODO": "real"})
    with pytest.raises(ErrorConfig, match="PEY_API_KEY"):
        with TestClient(app):
            pass


async def _esperar(condicion):
    for _ in range(200):
        if condicion():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("la condicion no se cumplio a tiempo")


async def test_con_token_el_bot_arranca_y_aparece_en_salud(tmp_path, monkeypatch):
    from chekalo import bot
    from tests.bot.conftest import TelegramFalso

    tg = TelegramFalso()
    # La fabrica de produccion sin cambios; solo se le inyecta el Telegram falso.
    monkeypatch.setattr(bot, "crear_bot", lambda cfg, cobros: BotCheKalo(cfg, cobros, tg))
    entorno = {"RUTA_BD": str(tmp_path / "bot.db"), "TELEGRAM_BOT_TOKEN": "1:PRUEBA"}
    app = crear_app(entorno)
    async with app.router.lifespan_context(app):
        await _esperar(lambda: any(m == "getMe" for m, _ in tg.llamadas))
        assert set(app.state.tareas) == {"conciliador", "bot"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba") as http:
            assert (await http.get("/salud")).status_code == 200
        app.state.tareas["bot"].cancel()
        await asyncio.gather(app.state.tareas["bot"], return_exceptions=True)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba") as http:
            r = await http.get("/salud")
        assert r.status_code == 503 and "bot" in r.json()["estado"]


async def test_sin_token_no_hay_bot(tmp_path):
    app = crear_app({"RUTA_BD": str(tmp_path / "sin.db")})
    async with app.router.lifespan_context(app):
        assert set(app.state.tareas) == {"conciliador"}
