"""Pedido de ejemplo para el jurado: la persona es repartidor y tienda, y se cobra solo a sí misma."""
from __future__ import annotations

import time
from typing import Callable

from chekalo.contrato import ErrorCheKalo, SinPermiso
from chekalo.db import transaccion

MAX_PEDIDOS_DEMO = 10
VENTANA_S = 24 * 3600
# 10 refrescos, 5 aguas y 4 galletas a 1 centavo: $0.19 pedido, $0.16 si llegan 8, 5 y 3.
LINEAS = (("Refresco", 10), ("Agua", 5), ("Galletas", 4))
PRECIO_CENTAVOS = 1


class LimiteDemo(ErrorCheKalo):
    codigo = "LIMITE_DEMO"

    def __init__(self, mensaje: str, reintentar_en: int = 3600) -> None:
        super().__init__(mensaje)
        self.reintentar_en = reintentar_en  # segundos


def _ahora() -> int:
    return int(time.time())


def exigir_cupo(con, proveedor_id: int, usuario_id: int, telefono: str, ahora: int) -> None:
    """LimiteDemo si la persona ya creó 10 pedidos demo en 24 h. Va dentro de la transacción de quien crea."""
    # Cuenta por persona y por teléfono: pasar el número a otra cuenta no reinicia el límite.
    recientes = [f[0] for f in con.execute(
        "SELECT creado_en FROM pedidos WHERE proveedor_id=? AND creado_en>? AND (repartidor_id=?"
        " OR tienda_id IN (SELECT id FROM tiendas WHERE proveedor_id=? AND telefono=?))"
        " ORDER BY creado_en DESC LIMIT ?",
        (proveedor_id, ahora - VENTANA_S, usuario_id, proveedor_id, telefono, MAX_PEDIDOS_DEMO))]
    if len(recientes) >= MAX_PEDIDOS_DEMO:
        raise LimiteDemo(f"usuario {usuario_id}: {MAX_PEDIDOS_DEMO} pedidos demo en 24 h",
                         max(1, recientes[-1] + VENTANA_S - ahora))


def crear_pedido_demo(con, usuario_id: int, *, reloj: Callable[[], int] = _ahora) -> int:
    """Crea un pedido PENDIENTE para `usuario_id` y devuelve su id.

    La tienda usa el teléfono del contacto propio que la persona compartió; sin él, SinPermiso.
    """
    ahora = reloj()
    with transaccion(con):
        u = con.execute("SELECT telefono FROM usuarios WHERE telegram_user_id=?", (usuario_id,)).fetchone()
        if u is None or u["telefono"] is None:
            raise SinPermiso(f"usuario {usuario_id} no ha compartido su contacto")
        fila = con.execute("SELECT id FROM proveedores WHERE es_demo=1 ORDER BY id LIMIT 1").fetchone()
        proveedor_id = fila[0] if fila else con.execute(
            "INSERT INTO proveedores (nombre, es_demo, usa_cuenta_de_llave, creado_en) VALUES (?,1,1,?)",
            ("cheKalo demo", ahora)).lastrowid
        exigir_cupo(con, proveedor_id, usuario_id, u["telefono"], ahora)
        tienda = con.execute("SELECT id FROM tiendas WHERE proveedor_id=? AND telefono=?",
                             (proveedor_id, u["telefono"])).fetchone()
        tienda_id = tienda[0] if tienda else con.execute(
            "INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (?,?,?)",
            (proveedor_id, "Tienda demo", u["telefono"])).lastrowid
        previos = con.execute("SELECT COUNT(*) FROM pedidos WHERE proveedor_id=? AND repartidor_id=?",
                              (proveedor_id, usuario_id)).fetchone()[0]
        pedido_id = con.execute(
            "INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en, actualizado_en)"
            " VALUES (?,?,?,?,?,?)",
            (proveedor_id, tienda_id, f"DEMO-{usuario_id}-{previos + 1}", usuario_id, ahora, ahora)).lastrowid
        con.executemany("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos) VALUES (?,?,?,?)",
                        [(pedido_id, articulo, cantidad, PRECIO_CENTAVOS) for articulo, cantidad in LINEAS])
    return pedido_id
