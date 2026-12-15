"""Cómo va el día del proveedor. Solo lee; los textos son del bot."""
from __future__ import annotations

from typing import Optional

DIA_S = 24 * 3600
# UTC-6 fijo: México no cambia de horario desde 2022 y así no depende de los datos de zona del servidor.
DESFASE_S = 6 * 3600
MAX_INCIDENCIAS = 5
# El proveedor demo lo comparten todas las personas: de ahí cada quien ve solo sus pedidos.
_ALCANCE = (" FROM pedidos p JOIN proveedores pr ON pr.id = p.proveedor_id"
            "{extra} WHERE p.proveedor_id=:proveedor AND (pr.es_demo=0 OR p.repartidor_id=:uid)")


def resumen_del_dia(con, uid: int, ahora: int) -> Optional[dict]:
    """Cobrado hoy, por cobrar, incidencias de hoy y calificación recibida. None si la persona no puede ver nada."""
    proveedor = proveedor_de(con, uid)
    if proveedor is None:
        return None
    inicio = (ahora - DESFASE_S) // DIA_S * DIA_S + DESFASE_S
    datos = {"proveedor": proveedor["id"], "uid": uid, "inicio": inicio, "fin": inicio + DIA_S}
    # Cuenta el primer pago de cada pedido: un pago repetido no infla la cifra.
    cobrado = con.execute(
        "SELECT COALESCE(SUM(p.total_centavos), 0), COUNT(*)" + _ALCANCE.format(
            extra=" JOIN (SELECT pedido_id, MIN(pagado_en) AS primero FROM cobros WHERE tipo='PEDIDO'"
                  " AND estado='PAGADO' GROUP BY pedido_id) k ON k.pedido_id = p.id")
        + " AND k.primero >= :inicio AND k.primero < :fin", datos).fetchone()
    por_cobrar = con.execute("SELECT COALESCE(SUM(p.total_centavos), 0), COUNT(*)" + _ALCANCE.format(extra="")
                             + " AND p.estado='ACEPTADO'", datos).fetchone()
    incidencias = con.execute(
        "SELECT l.articulo, SUM(l.faltante) AS faltante, SUM(l.danada) AS danada"
        + _ALCANCE.format(extra=" JOIN pedido_lineas l ON l.pedido_id = p.id")
        + " AND p.estado IN ('POR_ACEPTAR', 'ACEPTADO', 'PAGADO')"
          " AND p.actualizado_en >= :inicio AND p.actualizado_en < :fin"
          " GROUP BY l.articulo HAVING SUM(l.faltante + l.danada) > 0"
          " ORDER BY SUM(l.faltante + l.danada) DESC, l.articulo LIMIT :maximo",
        {**datos, "maximo": MAX_INCIDENCIAS}).fetchall()
    # Las calificaciones son de siempre, no de hoy: un promedio de un solo día diría muy poco.
    cal = con.execute("SELECT AVG(c.estrellas), COUNT(*)" + _ALCANCE.format(
        extra=" JOIN calificaciones c ON c.pedido_id = p.id AND c.lado='TIENDA'"), datos).fetchone()
    return {"cobrado_centavos": cobrado[0], "pedidos_cobrados": cobrado[1],
            "por_cobrar_centavos": por_cobrar[0], "pedidos_por_cobrar": por_cobrar[1],
            "es_demo": bool(proveedor["es_demo"]), "incidencias": [dict(f) for f in incidencias],
            "calificacion": {"promedio": cal[0], "total": cal[1]} if cal[1] else None}


def proveedor_de(con, uid: int):
    """Misma regla que manejadores._proveedor; sin membresía, la demo de quien tiene pedidos de ejemplo."""
    demo = con.execute("SELECT pr.id, pr.es_demo FROM pedidos p JOIN proveedores pr ON pr.id = p.proveedor_id"
                       " WHERE pr.es_demo=1 AND p.repartidor_id=? LIMIT 1", (uid,)).fetchone()
    propio = con.execute("SELECT pr.id, pr.es_demo FROM miembros m JOIN proveedores pr ON pr.id = m.proveedor_id"
                         " WHERE m.telegram_user_id=? AND m.rol='PROVEEDOR' ORDER BY pr.id LIMIT 1",
                         (uid,)).fetchone()
    # Un miembro del proveedor demo sin pedidos propios tampoco tiene nada que ver.
    return demo if propio is None or propio["es_demo"] else propio
