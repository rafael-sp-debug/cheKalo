import faulthandler

import pytest


@pytest.fixture(autouse=True)
def _tope_de_tiempo():
    # Un cierre de app que no cancela sus tareas deja el hilo del TestClient colgado para siempre:
    # mejor abortar la suite con el traceback a los 60 s que dejarla colgada.
    faulthandler.dump_traceback_later(60, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()
