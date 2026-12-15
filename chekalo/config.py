"""Variables de entorno, validadas al arrancar."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional


class ErrorConfig(Exception):
    """La configuración es inválida. El mensaje nombra variables, nunca valores."""


@dataclass(frozen=True)
class Config:
    pey_modo: str = "falso"
    pey_api_key: str = field(default="", repr=False)
    pey_webhook_secret: str = field(default="", repr=False)
    cobros_activos: bool = False
    monto_maximo_centavos: int = 100
    telegram_bot_token: str = field(default="", repr=False)
    telegram_bot_usuario: str = ""
    url_publica: str = ""
    ruta_bd: str = "data/chekalo.db"
    panel_usuario: str = ""
    panel_clave: str = field(default="", repr=False)
    ia_activa: bool = False
    ia_api_key: str = field(default="", repr=False)


def leer_dotenv(ruta: str = ".env") -> dict[str, str]:
    """Lee CLAVE=valor; sin .env devuelve {}. No hay comillas ni expansión."""
    p = Path(ruta)
    if not p.is_file():
        return {}
    valores = {}
    for n, linea in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        clave, sep, valor = linea.partition("=")
        if not sep:
            raise ErrorConfig(f"{ruta}: la línea {n} no tiene la forma CLAVE=valor")
        valores[clave.strip()] = valor.strip()
    return valores


def cargar(entorno: Optional[Mapping[str, str]] = None) -> Config:
    """Sin argumento, mezcla `.env` con el entorno del proceso (gana el proceso)."""
    if entorno is None:
        entorno = {**leer_dotenv(), **os.environ}
    errores: list[str] = []

    def texto(nombre: str, omision: str = "") -> str:
        return entorno.get(nombre, "").strip() or omision

    def booleano(nombre: str) -> bool:
        valor = texto(nombre, "0")
        if valor not in ("0", "1"):
            errores.append(f"{nombre} debe ser 0 o 1")
        return valor == "1"

    pey_modo = texto("PEY_MODO", "falso")
    if pey_modo not in ("falso", "real"):
        errores.append("PEY_MODO debe ser falso o real")
    monto = 100
    try:
        monto = int(texto("MONTO_MAXIMO_CENTAVOS", "100"))
        if monto <= 0:
            raise ValueError
    except ValueError:
        errores.append("MONTO_MAXIMO_CENTAVOS debe ser un entero mayor que 0")
        monto = 100

    cfg = Config(
        pey_modo=pey_modo, pey_api_key=texto("PEY_API_KEY"),
        pey_webhook_secret=texto("PEY_WEBHOOK_SECRET"), cobros_activos=booleano("COBROS_ACTIVOS"),
        monto_maximo_centavos=monto, telegram_bot_token=texto("TELEGRAM_BOT_TOKEN"),
        telegram_bot_usuario=texto("TELEGRAM_BOT_USUARIO"), url_publica=texto("URL_PUBLICA"),
        ruta_bd=texto("RUTA_BD", "data/chekalo.db"), panel_usuario=texto("PANEL_USUARIO"),
        panel_clave=texto("PANEL_CLAVE"), ia_activa=booleano("IA_ACTIVA"),
        ia_api_key=texto("IA_API_KEY"))

    if cfg.pey_modo == "real":
        for nombre, valor in (("PEY_API_KEY", cfg.pey_api_key),
                              ("PEY_WEBHOOK_SECRET", cfg.pey_webhook_secret)):
            if not valor:
                errores.append(f"{nombre} es obligatoria con PEY_MODO=real")
    if cfg.pey_modo == "falso" and cfg.url_publica.lower().startswith("https://"):
        errores.append("URL_PUBLICA empieza con https:// y PEY_MODO=falso: "
                       "no se publica una demo simulada")
    if bool(cfg.panel_usuario) != bool(cfg.panel_clave):
        errores.append("PANEL_USUARIO y PANEL_CLAVE se llenan las dos o ninguna")
    if cfg.ia_activa and not cfg.ia_api_key:
        errores.append("IA_API_KEY es obligatoria con IA_ACTIVA=1")
    if errores:
        raise ErrorConfig("Configuración inválida: " + "; ".join(errores))
    return cfg


class _TaparSecretos(logging.Filter):
    """Cambia los secretos por *** en el mensaje y en la traza: python-telegram-bot, por ejemplo,
    pone el token en el texto de InvalidToken."""

    def __init__(self, secretos: tuple[str, ...]) -> None:
        super().__init__()
        self.secretos = secretos

    def _tapar(self, texto: str) -> str:
        for secreto in self.secretos:
            texto = texto.replace(secreto, "***")
        return texto

    def _tapar_valor(self, valor):
        """Igual que llegó, salvo que su texto contenga un secreto: el formateador de accesos
        de uvicorn desempaca `record.args` y falla si se los quitan."""
        texto = str(valor)
        return self._tapar(texto) if any(s in texto for s in self.secretos) else valor

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._tapar_valor(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._tapar_valor(a) for a in record.args)
        elif isinstance(record.args, dict):  # logging acepta un solo dict como argumentos
            record.args = {k: self._tapar_valor(v) for k, v in record.args.items()}
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = self._tapar(record.exc_text)
        return True


def configurar_registro(secretos: tuple[str, ...] = ()) -> None:
    logging.basicConfig(level=logging.INFO)
    # Los cortos no se tapan: reemplazarlos borraría texto normal.
    filtro = _TaparSecretos(tuple(s for s in secretos if len(s) >= 8))
    for nombre in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for manejador in logging.getLogger(nombre).handlers:
            # Al llamarse de nuevo (otra app en el mismo proceso) se reemplaza el filtro anterior.
            for viejo in [f for f in manejador.filters if isinstance(f, _TaparSecretos)]:
                manejador.removeFilter(viejo)
            manejador.addFilter(filtro)
    # httpx registra las URLs de Telegram, que llevan el token del bot.
    logging.getLogger("httpx").setLevel(logging.WARNING)
