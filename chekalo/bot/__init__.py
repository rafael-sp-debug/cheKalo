"""Bot de Telegram (B). Recibe ServicioCobros como parámetro y nunca importa la mitad de cobros (A).

En app.py, que sí une las dos mitades:
`tareas_extra=lambda cfg, pey: {"bot": crear_bot(cfg, ServicioCobros(cfg, pey)).correr()}`.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from telegram.error import TelegramError
from telegram.ext import Application
from telegram.request import BaseRequest

from chekalo.bot import avisos, manejadores, textos
from chekalo.config import Config
from chekalo.contrato import ServicioCobros

log = logging.getLogger(__name__)


class BotCheKalo:
    def __init__(self, cfg: Config, cobros: ServicioCobros, request: Optional[BaseRequest] = None) -> None:
        constructor = Application.builder().token(cfg.telegram_bot_token)
        if request is not None:  # las pruebas pasan un Telegram falso, sin red
            constructor = constructor.request(request).get_updates_request(request)
        self.app = constructor.build()
        self.app.bot_data.update(cfg=cfg, cobros=cobros)
        manejadores.registrar(self.app)
        self._avisos: Optional[asyncio.Task] = None

    async def poner_menu(self) -> None:
        """El menú es un adorno: si Telegram lo rechaza, el bot arranca igual."""
        try:
            await self.app.bot.set_my_commands(textos.COMANDOS)
        except TelegramError as e:
            log.warning("no se pudo poner el menu de comandos: %s", e)

    async def iniciar(self) -> None:
        await self.app.initialize()
        await self.poner_menu()
        await self.app.start()
        await self.app.updater.start_polling()
        cfg = self.app.bot_data["cfg"]
        self._avisos = asyncio.create_task(avisos.correr(self.app.bot, cfg.ruta_bd, cfg.url_publica))

    async def detener(self) -> None:
        if self._avisos is not None:
            self._avisos.cancel()
        if self.app.updater.running:
            await self.app.updater.stop()
        if self.app.running:
            await self.app.stop()
        await self.app.shutdown()

    async def correr(self) -> None:
        """Para las tareas de fondo de app.py: arranca y se detiene cuando cancelan la tarea."""
        await self.iniciar()
        try:
            await asyncio.Event().wait()
        finally:
            await self.detener()


def crear_bot(config: Config, cobros: ServicioCobros, *, request: Optional[BaseRequest] = None) -> BotCheKalo:
    return BotCheKalo(config, cobros, request)
