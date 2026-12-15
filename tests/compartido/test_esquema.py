import sqlite3

import pytest

from chekalo.db import conectar, preparar, transaccion
from tests.compartido.semillas import AHORA, sembrar_pedido

INSERTAR_COBRO = (
    "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento, monto_centavos,"
    " num_ref, estado, vence_en, creado_en, actualizado_en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)")


def cobro(con, semilla, clave, intento, estado):
    con.execute(INSERTAR_COBRO, (clave, "PEDIDO", semilla.tienda_id, semilla.pedido_id,
                                 semilla.usuario_id, intento, 1, "1000001", estado,
                                 AHORA + 360, AHORA, AHORA))


def test_preparar_dos_veces_no_falla(tmp_path):
    ruta = str(tmp_path / "x" / "dos.db")
    preparar(ruta)
    preparar(ruta)
    con = conectar(ruta)
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    con.close()


def test_segundo_cobro_vivo_se_rechaza(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    with transaccion(con):
        cobro(con, s, "a", 1, "INCIERTO")
    with pytest.raises(sqlite3.IntegrityError):
        with transaccion(con):
            cobro(con, s, "b", 2, "CREADO")


def test_segundo_cobro_se_permite_si_el_primero_vencio(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    with transaccion(con):
        cobro(con, s, "a", 1, "VENCIDO")
        cobro(con, s, "b", 2, "CREADO")


def test_no_se_marca_pagado_sin_cobro_pagado(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    with pytest.raises(sqlite3.IntegrityError, match="sin cobro pagado"):
        with transaccion(con):
            con.execute("UPDATE pedidos SET estado='PAGADO' WHERE id=?", (s.pedido_id,))


def test_pedido_pagado_con_cobro_pagado_y_ya_no_sale_de_ahi(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "PAGADO")
    with pytest.raises(sqlite3.IntegrityError, match="ya pagado"):
        with transaccion(con):
            con.execute("UPDATE pedidos SET estado='ACEPTADO' WHERE id=?", (s.pedido_id,))


@pytest.mark.parametrize("sql", [
    "UPDATE pedido_lineas SET faltante=1 WHERE pedido_id=?",
    "DELETE FROM pedido_lineas WHERE pedido_id=?",
    "INSERT INTO pedido_lineas (articulo, cantidad, precio_centavos, pedido_id) VALUES ('x',1,1,?)",
])
def test_lineas_de_pedido_aceptado_estan_congeladas(ruta_bd, con, sql):
    s = sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=5)
    with pytest.raises(sqlite3.IntegrityError, match="congeladas"):
        with transaccion(con):
            con.execute(sql, (s.pedido_id,))


def test_lineas_de_pedido_en_ajuste_se_pueden_cambiar(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "EN_AJUSTE")
    with transaccion(con):
        con.execute("UPDATE pedido_lineas SET faltante=1 WHERE pedido_id=?", (s.pedido_id,))


def test_aceptado_exige_total_positivo(ruta_bd):
    with pytest.raises(sqlite3.IntegrityError):
        sembrar_pedido(ruta_bd, "ACEPTADO", total_centavos=0)


def test_semilla_demo_marca_proveedor_y_repartidor(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "POR_ACEPTAR", es_demo=True)
    fila = con.execute("SELECT p.repartidor_id, v.es_demo FROM pedidos p"
                       " JOIN proveedores v ON v.id=p.proveedor_id WHERE p.id=?",
                       (s.pedido_id,)).fetchone()
    assert tuple(fila) == (s.usuario_id, 1)


def test_transaccion_hace_rollback_si_falla(ruta_bd, con):
    with pytest.raises(ZeroDivisionError):
        with transaccion(con):
            con.execute("INSERT INTO proveedores (nombre, creado_en) VALUES ('x', 1)")
            1 / 0
    assert con.execute("SELECT COUNT(*) FROM proveedores").fetchone()[0] == 0


def pedido_con_folio(con, semilla, folio):
    p = con.execute("SELECT proveedor_id, tienda_id FROM pedidos WHERE id=?",
                    (semilla.pedido_id,)).fetchone()
    return con.execute(
        "INSERT INTO pedidos (proveedor_id, tienda_id, folio, creado_en, actualizado_en)"
        " VALUES (?,?,?,?,?)", (p[0], p[1], folio, AHORA, AHORA)).lastrowid


def test_folio_vivo_no_se_repite_y_el_de_un_cancelado_se_reutiliza(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "PENDIENTE")
    folio = con.execute("SELECT folio FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0]
    with pytest.raises(sqlite3.IntegrityError):
        pedido_con_folio(con, s, folio)
    con.execute("UPDATE pedidos SET estado='CANCELADO' WHERE id=?", (s.pedido_id,))
    nuevo = pedido_con_folio(con, s, folio)  # el folio quedó libre
    with pytest.raises(sqlite3.IntegrityError):
        pedido_con_folio(con, s, folio)  # y el nuevo, vivo, lo vuelve a ocupar
    assert nuevo != s.pedido_id


def test_una_base_anterior_gana_las_tablas_del_qr_sin_perder_datos(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "PAGADO")

    def datos():
        return ([tuple(f) for f in con.execute("SELECT * FROM pedidos")],
                [tuple(f) for f in con.execute("SELECT * FROM cobros")])

    antes = datos()
    assert antes[0] and antes[1]
    with transaccion(con):
        con.execute("DROP TABLE cobros_qr")
        con.execute("DROP TABLE cobros_rastreo")
    preparar(ruta_bd)
    tablas = {f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"cobros_qr", "cobros_rastreo"} <= tablas
    assert datos() == antes
    assert s.pedido_id == antes[0][0][0]


def test_un_qr_necesita_su_cobro_y_no_se_repite(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    insertar = "INSERT INTO cobros_qr (cobro_id, qr_id, imagen) VALUES (?,?,?)"
    with transaccion(con):
        cobro(con, s, "a", 1, "VENCIDO")
        cobro(con, s, "b", 2, "INCIERTO")
    a, b = [f[0] for f in con.execute("SELECT id FROM cobros ORDER BY id")]
    with transaccion(con):
        con.execute(insertar, (a, "qr-1", b"png"))
    with pytest.raises(sqlite3.IntegrityError):
        with transaccion(con):
            con.execute(insertar, (9999, "qr-2", b"png"))
    with pytest.raises(sqlite3.IntegrityError):
        with transaccion(con):
            con.execute(insertar, (b, "qr-1", b"png"))


def _pedido_pagado(ruta_bd):
    return sembrar_pedido(ruta_bd, "PAGADO")


def test_una_base_anterior_gana_las_tablas_nuevas_sin_perder_datos(ruta_bd, con):
    s = _pedido_pagado(ruta_bd)
    con.execute("DROP TABLE calificaciones")
    con.execute("DROP TABLE pedidos_faltantes")
    preparar(ruta_bd)
    tablas = {f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"pedidos_faltantes", "calificaciones"} <= tablas
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"


@pytest.mark.parametrize("estrellas, comentario", [(0, None), (6, None), (3, ""), (3, "x" * 301)])
def test_una_calificacion_invalida_no_entra(ruta_bd, con, estrellas, comentario):
    s = _pedido_pagado(ruta_bd)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO calificaciones VALUES (?, 'TIENDA', ?, ?, ?, 0)",
                    (s.pedido_id, estrellas, comentario, s.usuario_id))


def test_un_lado_califica_una_vez_y_un_pedido_se_pide_una_vez(ruta_bd, con):
    s = _pedido_pagado(ruta_bd)
    con.execute("INSERT INTO calificaciones VALUES (?, 'TIENDA', 4, NULL, ?, 0)", (s.pedido_id, s.usuario_id))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO calificaciones VALUES (?, 'TIENDA', 5, NULL, ?, 0)", (s.pedido_id, s.usuario_id))
    con.execute("INSERT INTO calificaciones VALUES (?, 'PROVEEDOR', 5, NULL, ?, 0)", (s.pedido_id, s.usuario_id))
    otro = _pedido_pagado(ruta_bd)
    con.execute("INSERT INTO pedidos_faltantes VALUES (?, ?, 0)", (s.pedido_id, otro.pedido_id))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO pedidos_faltantes VALUES (?, ?, 0)", (s.pedido_id, otro.pedido_id))


def test_una_base_anterior_gana_la_tabla_de_recordatorios_sin_perder_datos(ruta_bd, con):
    s = _pedido_pagado(ruta_bd)
    con.execute("DROP TABLE recordatorios")
    preparar(ruta_bd)
    assert con.execute("SELECT COUNT(*) FROM recordatorios").fetchone()[0] == 0
    assert con.execute("SELECT estado FROM pedidos WHERE id=?", (s.pedido_id,)).fetchone()[0] == "PAGADO"


@pytest.mark.parametrize("respuesta, nuevo", [("SI", False), (None, True), ("NO", True), ("TAL VEZ", False)])
def test_una_respuesta_inconsistente_no_entra(ruta_bd, con, respuesta, nuevo):
    s = _pedido_pagado(ruta_bd)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO recordatorios (tienda_id, enviado_por, lineas, respuesta, pedido_nuevo_id, creado_en)"
                    " VALUES (?,?,'[1]',?,?,0)", (s.tienda_id, s.usuario_id, respuesta, s.pedido_id if nuevo else None))


def test_un_pedido_nuevo_solo_responde_a_una_pregunta(ruta_bd, con):
    s = _pedido_pagado(ruta_bd)
    insertar = ("INSERT INTO recordatorios (tienda_id, enviado_por, lineas, respuesta, pedido_nuevo_id, creado_en)"
                " VALUES (?,?,'[1]','SI',?,0)")
    con.execute(insertar, (s.tienda_id, s.usuario_id, s.pedido_id))
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(insertar, (s.tienda_id, s.usuario_id, s.pedido_id))
