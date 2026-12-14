"""Quién es quién: usuarios, invitaciones, teléfono verificado y consentimiento de la tienda."""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from typing import Callable

from chekalo.contrato import SinPermiso
from chekalo.db import transaccion

DURACION_INVITACION = 48 * 3600


def _ahora() -> int:
    return int(time.time())


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def registrar_usuario(con, telegram_user_id: int, chat_id: int, nombre: str, *,
                      reloj: Callable[[], int] = _ahora) -> None:
    """Alta o actualización de quien le escribe al bot. Va antes de cualquier otra acción."""
    con.execute(
        "INSERT INTO usuarios (telegram_user_id, chat_id, nombre, actualizado_en) VALUES (?,?,?,?)"
        " ON CONFLICT (telegram_user_id) DO UPDATE SET chat_id=excluded.chat_id,"
        " nombre=excluded.nombre, actualizado_en=excluded.actualizado_en",
        (telegram_user_id, chat_id, nombre, reloj()))


def crear_invitacion(con, proveedor_id: int, rol: str, *, reloj: Callable[[], int] = _ahora) -> str:
    """Devuelve el token para el enlace. En la base solo queda su hash.

    No revisa quién invita: quien llama confirma antes que es PROVEEDOR de ese proveedor.
    """
    token = secrets.token_urlsafe(24)  # 32 caracteres: cabe en el ?start= de Telegram (64)
    con.execute("INSERT INTO invitaciones (token_hash, proveedor_id, rol, expira_en) VALUES (?,?,?,?)",
                (_hash(token), proveedor_id, rol, reloj() + DURACION_INVITACION))
    return token


def usar_invitacion(con, token: str, usuario_id: int, *,
                    reloj: Callable[[], int] = _ahora) -> tuple[int, str]:
    """Hace miembro a `usuario_id`. Devuelve (proveedor_id, rol)."""
    with transaccion(con):
        # Un solo UPDATE: dos personas con el mismo enlace no pueden usarlo las dos.
        filas = con.execute(
            "UPDATE invitaciones SET usada_por=? WHERE token_hash=? AND usada_por IS NULL"
            " AND expira_en > ? RETURNING proveedor_id, rol",
            (usuario_id, _hash(token), reloj())).fetchall()
        if not filas:
            raise SinPermiso("invitación inválida, usada o vencida")
        proveedor_id, rol = filas[0]
        con.execute("INSERT OR IGNORE INTO miembros (proveedor_id, telegram_user_id, rol) VALUES (?,?,?)",
                    (proveedor_id, usuario_id, rol))
    return proveedor_id, rol


def normalizar_telefono(texto: str) -> str:
    """Número mexicano de 10 dígitos. ValueError si no lo es, porque no podría recibir CoDi."""
    digitos = re.sub(r"[^0-9]", "", texto)
    if len(digitos) == 13 and digitos.startswith("521"):
        digitos = digitos[3:]
    elif len(digitos) == 12 and digitos.startswith("52"):
        digitos = digitos[2:]
    if len(digitos) != 10:
        raise ValueError("no es un número mexicano de 10 dígitos")
    return digitos


def vincular_telefono(con, usuario_id: int, contacto_user_id: int | None, telefono: str, *,
                      reloj: Callable[[], int] = _ahora) -> str:
    """Guarda el teléfono del contacto que compartió la persona. Solo acepta su propio contacto."""
    if contacto_user_id != usuario_id:
        raise SinPermiso("el contacto no es de quien lo envía")
    numero = normalizar_telefono(telefono)
    ahora = reloj()
    with transaccion(con):
        # Si el número estaba en otra cuenta, esa cuenta lo pierde.
        con.execute("UPDATE usuarios SET telefono=NULL, actualizado_en=? WHERE telefono=?"
                    " AND telegram_user_id<>?", (ahora, numero, usuario_id))
        if con.execute("UPDATE usuarios SET telefono=?, actualizado_en=? WHERE telegram_user_id=?",
                       (numero, ahora, usuario_id)).rowcount != 1:
            raise SinPermiso(f"usuario {usuario_id} no registrado")
    return numero


def es_tienda(con, tienda_id: int, usuario_id: int) -> bool:
    return con.execute(
        "SELECT 1 FROM tiendas t JOIN usuarios u ON u.telefono = t.telefono"
        " WHERE t.id=? AND u.telegram_user_id=?", (tienda_id, usuario_id)).fetchone() is not None


def guardar_consentimiento(con, tienda_id: int, ahora: int) -> None:
    """Dentro de la transacción de quien llama. Conserva la fecha del primer consentimiento."""
    con.execute("UPDATE tiendas SET acepto_cobros_en=COALESCE(acepto_cobros_en, ?) WHERE id=?",
                (ahora, tienda_id))


def aceptar_cobros(con, tienda_id: int, usuario_id: int, *, reloj: Callable[[], int] = _ahora) -> None:
    """La tienda acepta recibir cobros; va antes del cobro de verificación."""
    with transaccion(con):
        if not es_tienda(con, tienda_id, usuario_id):
            raise SinPermiso(f"usuario {usuario_id} no es la tienda {tienda_id}")
        guardar_consentimiento(con, tienda_id, reloj())
