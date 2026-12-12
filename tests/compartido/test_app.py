import pytest
from fastapi.testclient import TestClient

from chekalo.app import crear_app
from chekalo.config import ErrorConfig


def test_salud_arranca_sin_bot_y_crea_la_base(tmp_path):
    ruta = tmp_path / "datos" / "app.db"
    with TestClient(crear_app({"RUTA_BD": str(ruta)})) as cliente:
        r = cliente.get("/salud")
        assert r.status_code == 200
    assert ruta.exists()


def test_config_invalida_impide_arrancar(tmp_path):
    app = crear_app({"RUTA_BD": str(tmp_path / "x.db"), "PEY_MODO": "real"})
    with pytest.raises(ErrorConfig, match="PEY_API_KEY"):
        with TestClient(app):
            pass
