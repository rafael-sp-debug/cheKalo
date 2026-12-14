import sqlite3

import pytest

from chekalo.pedidos.calculo import importe, pesos, total_centavos


def test_ejemplo_del_readme():
    assert total_centavos([(10, 18000), (5, 9000), (4, 12000)]) == 273000
    assert total_centavos([(10, 18000, 2, 0), (5, 9000, 0, 0), (4, 12000, 0, 1)]) == 225000


def test_total_con_filas_de_la_base():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE pedido_lineas (cantidad, precio_centavos, faltante, danada)")
    con.executemany("INSERT INTO pedido_lineas VALUES (?, ?, ?, ?)", [(10, 18000, 2, 0), (5, 9000, 0, 0), (4, 12000, 0, 1)])
    filas = con.execute("SELECT cantidad, precio_centavos, faltante, danada FROM pedido_lineas").fetchall()
    assert total_centavos(filas) == 225000


def test_total_sin_lineas():
    assert total_centavos([]) == 0


@pytest.mark.parametrize("centavos, texto", [
    (273000, "$2,730.00"), (225000, "$2,250.00"), (16, "$0.16"), (5, "$0.05"), (0, "$0.00"), (123456789, "$1,234,567.89"),
])
def test_pesos(centavos, texto):
    assert pesos(centavos) == texto


@pytest.mark.parametrize("centavos", [-5, 1.5, "100", True, None])
def test_pesos_rechaza_lo_que_no_es_un_monto(centavos):
    with pytest.raises(ValueError):
        pesos(centavos)


def test_nada_llego():
    assert importe(4, 12000, faltante=3, danada=1) == 0


@pytest.mark.parametrize("valores", [(4, 100, 3, 2), (4, 100, -1, 0), (4, 100, 0, -1), (-1, 100), (4, -100)])
def test_cantidades_imposibles(valores):
    with pytest.raises(ValueError):
        importe(*valores)
