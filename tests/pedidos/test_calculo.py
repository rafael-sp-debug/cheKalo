import pytest

from chekalo.pedidos.calculo import importe


def test_ejemplo_del_readme():
    assert importe(10, 18000) + importe(5, 9000) + importe(4, 12000) == 273000
    assert importe(10, 18000, faltante=2) + importe(5, 9000) + importe(4, 12000, danada=1) == 225000


def test_nada_llego():
    assert importe(4, 12000, faltante=3, danada=1) == 0


@pytest.mark.parametrize("valores", [(4, 100, 3, 2), (4, 100, -1, 0), (4, 100, 0, -1), (-1, 100), (4, -100)])
def test_cantidades_imposibles(valores):
    with pytest.raises(ValueError):
        importe(*valores)
