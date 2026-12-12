import pytest

from chekalo.pedidos.calculo import importe, pesos


def test_ejemplo_del_readme():
    assert importe(10, 18000) + importe(5, 9000) + importe(4, 12000) == 273000
    assert importe(10, 18000, faltante=2) + importe(5, 9000) + importe(4, 12000, danada=1) == 225000


@pytest.mark.parametrize("centavos, texto", [
    (273000, "$2,730.00"), (225000, "$2,250.00"), (16, "$0.16"), (5, "$0.05"), (0, "$0.00"), (123456789, "$1,234,567.89"),
])
def test_pesos(centavos, texto):
    assert pesos(centavos) == texto


def test_nada_llego():
    assert importe(4, 12000, faltante=3, danada=1) == 0


@pytest.mark.parametrize("valores", [(4, 100, 3, 2), (4, 100, -1, 0), (4, 100, 0, -1), (-1, 100), (4, -100)])
def test_cantidades_imposibles(valores):
    with pytest.raises(ValueError):
        importe(*valores)
