"""Bandeja de avisos entre las dos mitades. Entrega al menos una vez."""
from __future__ import annotations

import json
import logging
import time
from typing import Callable

from chekalo.contrato import Evento, TipoEvento, ValorDato

log = logging.getLogger(__name__)

# Segundos de espera tras el fallo 1, 2 y 3. Al cuarto fallo el aviso se abandona.
ESPERAS = (10, 60, 300)
MAX_INTENTOS = len(ESPERAS) + 1


def _ahora() -> int:
    return int(time.time())


def emitir(con, tipo: TipoEvento, *, pedido_id: int | None = None, tienda_id: int | None = None,
           cobro_id: int | None = None, datos: dict[str, ValorDato] | None = None,
           reloj: Callable[[], int] = _ahora) -> int:
    """Debe llamarse dentro de la transacción de quien cambia el estado."""
    if not con.in_transaction:
        raise RuntimeError("emitir exige una transacción abierta")
    ahora = reloj()
    return con.execute(
        "INSERT INTO eventos (tipo, pedido_id, tienda_id, cobro_id, datos, creado_en,"
        " proximo_intento_en) VALUES (?,?,?,?,?,?,?)",
        (TipoEvento(tipo).value, pedido_id, tienda_id, cobro_id,
         json.dumps(datos or {}, sort_keys=True), ahora, ahora)).lastrowid


def pendientes(con, limite: int = 20, *, reloj: Callable[[], int] = _ahora) -> list[Evento]:
    filas = con.execute(
        "SELECT * FROM eventos WHERE entregado_en IS NULL AND intentos < ?"
        " AND proximo_intento_en <= ? ORDER BY id LIMIT ?",
        (MAX_INTENTOS, reloj(), limite)).fetchall()
    salida = []
    for f in filas:
        try:
            datos = json.loads(f["datos"])
            if not isinstance(datos, dict):
                raise ValueError("datos no es un objeto")
            salida.append(Evento(id=f["id"], tipo=TipoEvento(f["tipo"]), pedido_id=f["pedido_id"],
                                 tienda_id=f["tienda_id"], cobro_id=f["cobro_id"],
                                 creado_en=f["creado_en"], datos=datos))
        except ValueError as e:
            # Una fila ilegible no debe bloquear a las demás: se aparta con su error.
            con.execute("UPDATE eventos SET intentos=?, ultimo_error=? WHERE id=?",
                        (MAX_INTENTOS, f"ilegible: {type(e).__name__}", f["id"]))
            log.warning("evento %s ilegible, se aparta de pendientes", f["id"])
    return salida


def marcar_entregado(con, evento_id: int, *, reloj: Callable[[], int] = _ahora) -> None:
    _una_fila(con.execute("UPDATE eventos SET entregado_en=? WHERE id=?", (reloj(), evento_id)),
              evento_id)


def marcar_fallo(con, evento_id: int, error: str, *, reloj: Callable[[], int] = _ahora) -> None:
    # Un solo UPDATE: dos procesos no pueden leer el mismo contador y pisarse.
    fila = con.execute(
        "UPDATE eventos SET intentos = intentos + 1, ultimo_error = ?,"
        " proximo_intento_en = ? + CASE intentos WHEN 0 THEN ? WHEN 1 THEN ? WHEN 2 THEN ? ELSE 0 END"
        " WHERE id = ? RETURNING intentos, tipo",
        (error[:500], reloj(), *ESPERAS, evento_id)).fetchone()
    if fila is None:
        raise LookupError(f"evento {evento_id} no existe")
    if fila["intentos"] >= MAX_INTENTOS:
        log.warning("evento %s (%s) abandonado tras %s intentos", evento_id, fila["tipo"],
                    fila["intentos"])


def _una_fila(cursor, evento_id: int) -> None:
    if cursor.rowcount != 1:
        raise LookupError(f"evento {evento_id} no existe")
