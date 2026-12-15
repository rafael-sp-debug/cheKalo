import itertools
from calendar import timegm

import pytest

from chekalo.db import conectar, preparar
from chekalo.pedidos.accesos import registrar_usuario
from chekalo.pedidos.resumen import resumen_del_dia

SOL, LUNA, DEMO = 1, 2, 3
ANA, BETO, CARLA, DIEGO = 11, 12, 13, 14
MEDIANOCHE = timegm((2026, 12, 14, 6, 0, 0))  # 00:00 del 14 de diciembre en el centro de México
AHORA = MEDIANOCHE + 10 * 3600
_n = itertools.count(1)


@pytest.fixture
def con(tmp_path):
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    conexion = conectar(ruta)
    conexion.execute("INSERT INTO proveedores (id, nombre, es_demo, usa_cuenta_de_llave, creado_en)"
                     " VALUES (1, 'Sol', 0, 1, 0), (2, 'Luna', 0, 1, 0), (3, 'Demo', 1, 1, 0)")
    for uid in (ANA, BETO, CARLA, DIEGO):
        registrar_usuario(conexion, uid, uid, f"Usuario {uid}")
    conexion.execute("INSERT INTO miembros VALUES (1, ?, 'PROVEEDOR'), (2, ?, 'PROVEEDOR'), (1, ?, 'REPARTIDOR')",
                     (ANA, BETO, CARLA))
    yield conexion
    conexion.close()


def pedido(con, proveedor, estado="ACEPTADO", *, total=100, pagos=(), repartidor=None, movido=AHORA,
           lineas=(("Refresco", 0, 0),)):
    """`pagos`: cuándo se pagó cada cobro del pedido."""
    n = next(_n)
    tienda = con.execute("INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (?,?,?)",
                         (proveedor, f"T{n}", f"55{n:08d}")).lastrowid
    pid = con.execute("INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en,"
                      " actualizado_en) VALUES (?,?,?,?,0,0)", (proveedor, tienda, f"F{n}", repartidor)).lastrowid
    con.executemany("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos, faltante, danada)"
                    " VALUES (?,?,50,1,?,?)", [(pid, *l) for l in lineas])
    for intento, pagado_en in enumerate(pagos, 1):
        _pago(con, tienda, pid, intento, total, pagado_en)
    con.execute("UPDATE pedidos SET estado=?, total_centavos=?, actualizado_en=? WHERE id=?",
                (estado, total, movido, pid))
    return tienda


def _pago(con, tienda, pid, intento, monto, pagado_en):
    con.execute("INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento, monto_centavos,"
                " num_ref, estado, vence_en, pagado_en, creado_en, actualizado_en)"
                " VALUES (?,?,?,?,?,?,?,'1000001','PAGADO',0,?,0,0)",
                (f"clave-{next(_n)}", "PEDIDO" if pid else "VERIFICACION", tienda, pid, ANA, intento, monto, pagado_en))


def cobrado(con, uid, ahora=AHORA):
    r = resumen_del_dia(con, uid, ahora)
    return r["cobrado_centavos"], r["pedidos_cobrados"]


def test_hoy_empieza_a_las_06_utc(con):
    pedido(con, SOL, "PAGADO", total=100, pagos=[MEDIANOCHE - 1])
    pedido(con, SOL, "PAGADO", total=250, pagos=[MEDIANOCHE])
    assert cobrado(con, ANA) == (250, 1)
    assert cobrado(con, ANA, MEDIANOCHE) == (250, 1)
    assert cobrado(con, ANA, MEDIANOCHE - 1) == (100, 1)
    assert cobrado(con, ANA, MEDIANOCHE + 24 * 3600 - 1) == (250, 1)
    assert cobrado(con, ANA, MEDIANOCHE + 24 * 3600) == (0, 0)


def test_un_pedido_pagado_dos_veces_cuenta_una_y_el_dia_del_primer_pago(con):
    pedido(con, SOL, "PAGADO", total=300, pagos=[AHORA - 60, AHORA])
    pedido(con, SOL, "PAGADO", total=700, pagos=[MEDIANOCHE - 10, AHORA])  # el primero fue ayer
    assert cobrado(con, ANA) == (300, 1)


def test_las_verificaciones_no_cuentan(con):
    _pago(con, pedido(con, SOL), None, 1, 1, AHORA)
    assert cobrado(con, ANA) == (0, 0)


def test_por_cobrar_suma_los_aceptados_de_cualquier_dia(con):
    pedido(con, SOL, total=100, movido=0)
    pedido(con, SOL, total=200)
    pedido(con, SOL, "POR_ACEPTAR", total=900)
    r = resumen_del_dia(con, ANA, AHORA)
    assert (r["por_cobrar_centavos"], r["pedidos_por_cobrar"]) == (300, 2)


def test_dos_proveedores_no_se_mezclan(con):
    pedido(con, SOL, "PAGADO", total=100, pagos=[AHORA], lineas=[("Agua", 1, 0)])
    pedido(con, LUNA, "PAGADO", total=900, pagos=[AHORA], lineas=[("Pan", 2, 0)])
    pedido(con, LUNA, total=50)
    assert resumen_del_dia(con, ANA, AHORA) == {
        "cobrado_centavos": 100, "pedidos_cobrados": 1, "por_cobrar_centavos": 0, "pedidos_por_cobrar": 0,
        "es_demo": False, "incidencias": [{"articulo": "Agua", "faltante": 1, "danada": 0}],
        "calificacion": None}
    assert cobrado(con, BETO) == (900, 1)


def test_incidencias_de_hoy_por_articulo_de_mayor_a_menor_y_maximo_cinco(con):
    pedido(con, SOL, lineas=[("A", 1, 0), ("B", 2, 1), ("C", 0, 0), ("D", 4, 0)])
    pedido(con, SOL, "POR_ACEPTAR", lineas=[("A", 0, 6), ("E", 2, 0), ("F", 1, 0), ("G", 0, 5)])
    pedido(con, SOL, lineas=[("Z", 40, 0)], movido=MEDIANOCHE - 1)
    for estado in ("OBJETADO", "CANCELADO", "EN_AJUSTE"):
        pedido(con, SOL, estado, lineas=[("Z", 40, 0)])
    r = resumen_del_dia(con, ANA, AHORA)["incidencias"]
    assert [(i["articulo"], i["faltante"], i["danada"]) for i in r] == [
        ("A", 1, 6), ("G", 0, 5), ("D", 4, 0), ("B", 2, 1), ("E", 2, 0)]


@pytest.mark.parametrize("miembro_de_la_demo", [False, True])
def test_en_la_demo_cada_quien_ve_solo_lo_suyo(con, miembro_de_la_demo):
    if miembro_de_la_demo:
        con.execute("INSERT INTO miembros VALUES (3, ?, 'PROVEEDOR')", (DIEGO,))
    pedido(con, DEMO, "PAGADO", total=16, pagos=[AHORA], repartidor=DIEGO, lineas=[("Refresco", 2, 0)])
    pedido(con, DEMO, total=19, repartidor=CARLA, lineas=[("Agua", 1, 0)])
    diego, carla = (resumen_del_dia(con, uid, AHORA) for uid in (DIEGO, CARLA))
    assert diego["es_demo"] and carla["es_demo"]
    assert (diego["cobrado_centavos"], diego["por_cobrar_centavos"]) == (16, 0)
    assert (carla["cobrado_centavos"], carla["por_cobrar_centavos"]) == (0, 19)
    assert [i["articulo"] for i in diego["incidencias"]] == ["Refresco"]
    assert [i["articulo"] for i in carla["incidencias"]] == ["Agua"]


def test_sin_membresia_ni_pedidos_de_ejemplo_no_hay_resumen(con):
    pedido(con, SOL, repartidor=CARLA)  # repartidora de Sol, con un pedido real
    pedido(con, DEMO, repartidor=BETO)
    con.execute("INSERT INTO miembros VALUES (3, ?, 'PROVEEDOR')", (DIEGO,))  # de la demo, sin pedidos propios
    assert resumen_del_dia(con, CARLA, AHORA) is None
    assert resumen_del_dia(con, DIEGO, AHORA) is None


def test_un_proveedor_real_ve_su_negocio_aunque_haya_hecho_la_demo(con):
    pedido(con, DEMO, total=16, repartidor=ANA)
    pedido(con, SOL, total=500)
    r = resumen_del_dia(con, ANA, AHORA)
    assert not r["es_demo"] and r["por_cobrar_centavos"] == 500
