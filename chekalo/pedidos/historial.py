"""Lo que recibió cada tienda y lo que más pide a cada proveedor. Solo lee; los textos son del bot."""
from __future__ import annotations

from chekalo.contrato import SinPermiso
from chekalo.pedidos.accesos import es_tienda
from chekalo.pedidos.resumen import proveedor_de

VENTANA_S = 30 * 24 * 3600
MAX_ARTICULOS = 10
MAX_TIENDAS = 10
# El proveedor demo lo comparten todas las personas: de ahí cada quien ve solo sus pedidos.
_VALIDO = ("p.estado IN ('ACEPTADO', 'PAGADO') AND p.creado_en >= :desde"
           " AND (pr.es_demo=0 OR p.repartidor_id=:uid)")
_DE_LA_TIENDA = (" FROM usuarios u JOIN tiendas t ON t.telefono = u.telefono"
                 " JOIN proveedores pr ON pr.id = t.proveedor_id JOIN pedidos p ON p.tienda_id = t.id")


def recibido(con, uid: int, ahora: int) -> list[dict]:
    """Por proveedor de la tienda de `uid`: lo que llegó, faltó y se dañó, de lo más a lo menos recibido."""
    datos = {"uid": uid, "desde": ahora - VENTANA_S, "maximo": MAX_ARTICULOS}
    salida = []
    for pr in con.execute(
            "SELECT pr.id, pr.nombre, pr.es_demo, COUNT(DISTINCT p.id) AS pedidos" + _DE_LA_TIENDA
            + " WHERE u.telegram_user_id=:uid AND " + _VALIDO + " GROUP BY pr.id ORDER BY pr.id LIMIT :tiendas",
            {**datos, "tiendas": MAX_TIENDAS}).fetchall():
        filas = con.execute(
            "SELECT l.articulo, SUM(l.cantidad - l.faltante - l.danada) AS llegaron, SUM(l.faltante) AS faltante,"
            " SUM(l.danada) AS danada, COUNT(*) OVER () AS total" + _DE_LA_TIENDA
            + " JOIN pedido_lineas l ON l.pedido_id = p.id WHERE u.telegram_user_id=:uid AND pr.id=:pr AND "
            + _VALIDO + " GROUP BY l.articulo ORDER BY llegaron DESC, l.articulo LIMIT :maximo",
            {**datos, "pr": pr["id"]}).fetchall()
        salida.append({"proveedor": pr["nombre"], "es_demo": bool(pr["es_demo"]), "pedidos": pr["pedidos"],
                       "articulos": [{k: f[k] for k in ("articulo", "llegaron", "faltante", "danada")} for f in filas],
                       "otros": filas[0]["total"] - len(filas) if filas else 0})
    return salida


def tiendas(con, uid: int, ahora: int) -> dict | None:
    """Tiendas con pedidos aceptados o pagados, de la que lleva más tiempo sin pedir a la más reciente."""
    proveedor = proveedor_de(con, uid)
    if proveedor is None:
        return None
    filas = con.execute(
        "SELECT t.id, t.nombre, MAX(p.creado_en) AS ultimo, COUNT(*) OVER () AS total FROM tiendas t"
        " JOIN pedidos p ON p.tienda_id = t.id JOIN proveedores pr ON pr.id = t.proveedor_id"
        " WHERE t.proveedor_id=:proveedor AND p.estado <> 'CANCELADO' AND (pr.es_demo=0 OR p.repartidor_id=:uid)"
        " GROUP BY t.id HAVING SUM(p.estado IN ('ACEPTADO', 'PAGADO') AND p.creado_en >= :desde) > 0"
        " ORDER BY ultimo, t.id LIMIT :maximo",
        {"proveedor": proveedor["id"], "uid": uid, "desde": ahora - VENTANA_S, "maximo": MAX_TIENDAS}).fetchall()
    return {"es_demo": bool(proveedor["es_demo"]), "otras": filas[0]["total"] - len(filas) if filas else 0,
            "tiendas": [{k: f[k] for k in ("id", "nombre", "ultimo")} for f in filas]}


def ultimo_pedido(con, tienda_id: int, uid: int) -> int | None:
    """Cuándo se creó el pedido más reciente de la tienda que no esté cancelado."""
    return con.execute(
        "SELECT MAX(p.creado_en) FROM pedidos p JOIN proveedores pr ON pr.id = p.proveedor_id"
        " WHERE p.tienda_id=? AND p.estado <> 'CANCELADO' AND (pr.es_demo=0 OR p.repartidor_id=?)",
        (tienda_id, uid)).fetchone()[0]


def lo_mas_pedido(con, tienda_id: int, uid: int, ahora: int, maximo_centavos: int) -> list[dict]:
    """Por artículo, lo pedido y la línea más reciente. Los pedidos de faltantes no cuentan como demanda."""
    filas = con.execute(
        "SELECT g.articulo, g.pedidas, g.pedidos, g.linea_id, l.pedido_id, l.cantidad, l.precio_centavos FROM"
        " (SELECT l.articulo, SUM(l.cantidad) AS pedidas, COUNT(DISTINCT p.id) AS pedidos, MAX(l.id) AS linea_id"
        "  FROM pedidos p JOIN proveedores pr ON pr.id = p.proveedor_id JOIN pedido_lineas l ON l.pedido_id = p.id"
        "  WHERE p.tienda_id=:tienda AND " + _VALIDO
        + "  AND NOT EXISTS (SELECT 1 FROM pedidos_faltantes f WHERE f.pedido_nuevo_id = p.id)"
          "  GROUP BY l.articulo) g JOIN pedido_lineas l ON l.id = g.linea_id"
          " ORDER BY g.pedidas DESC, g.articulo",
        {"tienda": tienda_id, "uid": uid, "desde": ahora - VENTANA_S}).fetchall()
    elegidas, total = [], 0
    for f in filas:
        costo = f["cantidad"] * f["precio_centavos"]
        if len(elegidas) < MAX_ARTICULOS and total + costo <= maximo_centavos:
            elegidas.append(dict(f))
            total += costo
    return elegidas


def exigir_tienda_de(con, tienda_id: int, uid: int):
    """La tienda con `es_demo` y el nombre de su proveedor. SinPermiso, sin distinguir si existe, si no es suya."""
    t = con.execute("SELECT t.*, pr.nombre AS proveedor, pr.es_demo FROM tiendas t JOIN proveedores pr"
                    " ON pr.id = t.proveedor_id WHERE t.id=?", (tienda_id,)).fetchone()
    propio = proveedor_de(con, uid)
    if t is None or propio is None or propio["id"] != t["proveedor_id"] or (
            t["es_demo"] and not es_tienda(con, tienda_id, uid)):
        raise SinPermiso(f"tienda {tienda_id}")
    return t
