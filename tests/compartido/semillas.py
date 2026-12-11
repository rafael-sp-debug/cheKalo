"""Siembra datos mínimos para pruebas de ambas mitades. Respeta los disparadores del esquema."""
from __future__ import annotations

from typing import NamedTuple

from chekalo.db import conectar, preparar, transaccion

AHORA = 1_800_000_000


class Semilla(NamedTuple):
    pedido_id: int
    tienda_id: int
    usuario_id: int


def sembrar_pedido(ruta_bd: str, estado: str, *, total_centavos: int = 1,
                   es_demo: bool = False) -> Semilla:
    """Crea proveedor, usuario, tienda y un pedido de una línea (precio = total) en `estado`.

    Las líneas se crean con el pedido PENDIENTE y el estado se cambia después, porque los
    disparadores congelan las líneas fuera de PENDIENTE y EN_AJUSTE. PAGADO agrega un cobro pagado.
    """
    preparar(ruta_bd)
    con = conectar(ruta_bd)
    try:
        with transaccion(con):
            n = con.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0] + 1
            prov = con.execute(
                "INSERT INTO proveedores (nombre, es_demo, usa_cuenta_de_llave, creado_en)"
                " VALUES (?,?,1,?)", (f"Proveedor {n}", int(es_demo), AHORA)).lastrowid
            usuario = 1000 + con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
            telefono = f"55{n:08d}"  # el doble de cobros exige que el usuario sea el dueño del teléfono
            con.execute("INSERT INTO usuarios (telegram_user_id, chat_id, nombre, telefono, actualizado_en)"
                        " VALUES (?,?,?,?,?)", (usuario, usuario, f"Usuario {usuario}", telefono, AHORA))
            tienda = con.execute(
                "INSERT INTO tiendas (proveedor_id, nombre, telefono, acepto_cobros_en, verificada_en)"
                " VALUES (?,?,?,?,?)", (prov, f"Tienda {n}", telefono, AHORA, AHORA)).lastrowid
            pedido = con.execute(
                "INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en,"
                " actualizado_en) VALUES (?,?,?,?,?,?)",
                (prov, tienda, f"F{n}", usuario if es_demo else None, AHORA, AHORA)).lastrowid
            con.execute("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos)"
                        " VALUES (?,?,1,?)", (pedido, "Refresco", total_centavos))
            if estado == "PAGADO":
                con.execute("UPDATE pedidos SET estado='ACEPTADO', total_centavos=? WHERE id=?",
                            (total_centavos, pedido))
                con.execute(
                    "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
                    " monto_centavos, num_ref, estado, pey_transaction_id, vence_en, pagado_en,"
                    " creado_en, actualizado_en) VALUES (?,?,?,?,?,1,?,?,?,?,?,?,?,?)",
                    (f"semilla-{pedido}", "PEDIDO", tienda, pedido, usuario, total_centavos,
                     "1000001", "PAGADO", f"SEMILLA-{pedido}", AHORA + 360, AHORA, AHORA, AHORA))
            con.execute("UPDATE pedidos SET estado=?, total_centavos=? WHERE id=?",
                        (estado, total_centavos, pedido))
    finally:
        con.close()
    return Semilla(pedido, tienda, usuario)
