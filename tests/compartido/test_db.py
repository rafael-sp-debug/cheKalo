import sqlite3

import pytest

from chekalo.db import conectar, transaccion


def test_transaccion_toma_el_candado_de_escritura_al_abrir(ruta_bd, con):
    otra = conectar(ruta_bd)
    otra.execute("PRAGMA busy_timeout=50")
    try:
        with transaccion(con):
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                otra.execute("BEGIN IMMEDIATE")
        otra.execute("BEGIN IMMEDIATE")  # liberado al cerrar la transacción
        otra.execute("ROLLBACK")
    finally:
        otra.close()


def test_si_falla_el_commit_se_hace_rollback_y_se_relanza(ruta_bd):
    con = conectar(ruta_bd)
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("CREATE TABLE padre (id INTEGER PRIMARY KEY)")
    con.execute("CREATE TABLE hijo (p INTEGER REFERENCES padre(id) DEFERRABLE INITIALLY DEFERRED)")
    try:
        with pytest.raises(sqlite3.IntegrityError):
            with transaccion(con):
                con.execute("INSERT INTO hijo VALUES (99)")  # la llave falla recién en el COMMIT
        assert not con.in_transaction
        with transaccion(con):  # la conexión sigue usable
            con.execute("INSERT INTO padre VALUES (1)")
    finally:
        con.close()
