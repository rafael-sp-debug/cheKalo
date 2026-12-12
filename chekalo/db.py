"""Conexión SQLite, transacciones y arranque del esquema."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

VERSION_MINIMA = (3, 37, 0)  # STRICT
ESQUEMA = Path(__file__).with_name("esquema.sql")


def conectar(ruta: str) -> sqlite3.Connection:
    # isolation_level=None: las transacciones las abre `transaccion`, no el módulo sqlite3.
    con = sqlite3.connect(ruta, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=5000")  # antes de WAL: cambiar el modo también puede chocar con otro escritor
    con.execute("PRAGMA journal_mode=WAL")
    return con


def preparar(ruta: str) -> None:
    if sqlite3.sqlite_version_info < VERSION_MINIMA:
        raise RuntimeError(
            f"SQLite {sqlite3.sqlite_version} es muy viejo; se necesita 3.37 o superior")
    if ruta != ":memory:":
        Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    con = conectar(ruta)
    try:
        con.executescript(ESQUEMA.read_text(encoding="utf-8"))
    finally:
        con.close()


@contextmanager
def transaccion(con: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    try:
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
