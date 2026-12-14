"""Bot local con CobrosFalsos, sin Pey ni servidor: python -m chekalo.bot.local

/simular_pago solo existe aquí: paga el último cobro que pidió quien lo escribe.
"""
from __future__ import annotations

import asyncio

from telegram.ext import CommandHandler

from chekalo import config, db
from chekalo.bot import crear_bot, manejadores
from chekalo.dobles import CobrosFalsos


def main() -> None:
    cfg = config.cargar()
    if cfg.pey_modo != "falso":
        raise SystemExit("chekalo.bot.local solo corre con PEY_MODO=falso")
    if not cfg.telegram_bot_token:
        raise SystemExit("falta TELEGRAM_BOT_TOKEN en .env")
    config.configurar_registro((cfg.telegram_bot_token,))
    db.preparar(cfg.ruta_bd)
    cobros = CobrosFalsos(cfg.ruta_bd)
    bot = crear_bot(cfg, cobros)

    @manejadores.manejador
    async def simular_pago(update, context, con, uid):
        f = con.execute("SELECT id FROM cobros WHERE solicitado_por=? AND estado IN ('ENVIADO', 'VENCIDO')"
                        " ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
        if f is None:
            return await manejadores.enviar(update, "No tienes cobros por pagar.")
        cobros.simular_pago(f["id"])
        await manejadores.enviar(update, "Simulé el pago. En unos segundos llega el aviso.")

    bot.app.add_handler(CommandHandler("simular_pago", simular_pago))
    print(f"Bot local listo: https://t.me/{cfg.telegram_bot_usuario} (Ctrl+C para salir)")
    asyncio.run(bot.correr())


if __name__ == "__main__":
    main()
