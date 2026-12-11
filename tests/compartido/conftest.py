import pytest

from chekalo.db import conectar, preparar


@pytest.fixture
def ruta_bd(tmp_path):
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    return ruta


@pytest.fixture
def con(ruta_bd):
    conexion = conectar(ruta_bd)
    yield conexion
    conexion.close()
