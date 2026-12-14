import asyncio
import base64
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chekalo import app as modulo_app
from chekalo import db
from chekalo.app import crear_app
from chekalo.cobros import conciliador
from chekalo.cobros.pey import PeyCliente
from chekalo.config import ErrorConfig
from chekalo.web import paginas
from tests.compartido.semillas import sembrar_pedido

RAIZ = Path(__file__).resolve().parents[2]
AUTH_BUENA = {"Authorization": "Basic " + base64.b64encode(b"admin:clave-larga").decode()}
AUTH_MALA = {"Authorization": "Basic " + base64.b64encode(b"admin:otra").decode()}


def entorno(tmp_path, **extra):
    return {"RUTA_BD": str(tmp_path / "web.db"), **extra}


def test_arranque_y_cierre_limpios_sin_red(tmp_path, monkeypatch):
    def sin_red(*a, **k):
        raise AssertionError("el modo falso no debe abrir conexiones")
    monkeypatch.setattr(socket.socket, "connect", sin_red)
    app = crear_app(entorno(tmp_path))
    with TestClient(app) as cliente:
        assert cliente.get("/salud").json() == {"estado": "ok"}
        tareas = dict(app.state.tareas)
        assert set(tareas) == {"conciliador"}
    assert all(t.done() for t in tareas.values())


def test_api_publica_solo_pedidos_demo_sin_datos_personales(tmp_path):
    ruta = str(tmp_path / "web.db")
    sembrar_pedido(ruta, "PAGADO", total_centavos=19, es_demo=True)
    sembrar_pedido(ruta, "ACEPTADO", total_centavos=987654, es_demo=False)
    con = db.conectar(ruta)
    privados = [f[0] for f in con.execute(
        "SELECT telefono FROM tiendas UNION SELECT nombre FROM tiendas"
        " UNION SELECT nombre FROM usuarios UNION SELECT nombre FROM proveedores"
        " UNION SELECT folio FROM pedidos")]
    con.close()
    with TestClient(crear_app({"RUTA_BD": ruta})) as cliente:
        r = cliente.get("/api/publico/pedidos-demo")
    assert r.status_code == 200
    assert r.json() == [{"estado": "PAGADO", "pedido_centavos": 19, "entregado_centavos": 19,
                         "pagado": True, "creado_en": 1_800_000_000}]
    for secreto in privados:
        assert secreto not in r.text
    assert "987654" not in r.text


def test_api_publica_limita_a_diez(tmp_path):
    ruta = str(tmp_path / "web.db")
    for _ in range(12):
        sembrar_pedido(ruta, "PENDIENTE", es_demo=True)
    with TestClient(crear_app({"RUTA_BD": ruta})) as cliente:
        assert len(cliente.get("/api/publico/pedidos-demo").json()) == 10


def test_api_config_solo_dos_campos(tmp_path):
    with TestClient(crear_app(entorno(tmp_path))) as cliente:
        assert cliente.get("/api/publico/config").json() == {"bot_usuario": None, "video_url": None}
    env = entorno(tmp_path, TELEGRAM_BOT_USUARIO="chekalo_bot", TELEGRAM_BOT_TOKEN="x",
                  PANEL_CLAVE="", VIDEO_URL="https://ejemplo.invalid/v.mp4")
    with TestClient(crear_app(env)) as cliente:
        assert cliente.get("/api/publico/config").json() == {
            "bot_usuario": "chekalo_bot", "video_url": "https://ejemplo.invalid/v.mp4"}


def test_video_con_esquema_peligroso_se_ignora(tmp_path):
    with TestClient(crear_app(entorno(tmp_path, VIDEO_URL="javascript:alert(1)"))) as cliente:
        assert cliente.get("/api/publico/config").json()["video_url"] is None


def test_sin_frontend_la_raiz_avisa_que_se_construye(tmp_path):
    with TestClient(crear_app(entorno(tmp_path), frontend_dist=tmp_path / "nada")) as cliente:
        r = cliente.get("/")
    assert r.status_code == 200 and "se está construyendo" in r.text


def test_estaticos_no_tapan_las_rutas_de_la_app(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<p>pagina-react</p>")
    (dist / "app.js").write_text("// js")
    env = entorno(tmp_path, PANEL_USUARIO="admin", PANEL_CLAVE="clave-larga")
    with TestClient(crear_app(env, frontend_dist=dist)) as cliente:
        assert "pagina-react" in cliente.get("/").text
        assert cliente.get("/app.js").status_code == 200
        assert cliente.get("/salud").json() == {"estado": "ok"}
        assert cliente.get("/panel").status_code == 401
        assert cliente.get("/api/publico/pedidos-demo").json() == []
        assert cliente.post("/webhooks/pey", content="{}").status_code == 503


def test_panel_sin_variables_es_404(tmp_path):
    with TestClient(crear_app(entorno(tmp_path))) as cliente:
        assert cliente.get("/panel").status_code == 404
        assert cliente.get("/panel", headers=AUTH_BUENA).status_code == 404


def test_panel_exige_clave_y_enmascara_telefonos(tmp_path):
    ruta = str(tmp_path / "web.db")
    sembrar_pedido(ruta, "PAGADO", total_centavos=19, es_demo=True)
    con = db.conectar(ruta)
    telefono = con.execute("SELECT telefono FROM tiendas").fetchone()[0]
    con.close()
    env = {"RUTA_BD": ruta, "PANEL_USUARIO": "admin", "PANEL_CLAVE": "clave-larga"}
    with TestClient(crear_app(env)) as cliente:
        sin = cliente.get("/panel")
        assert sin.status_code == 401 and "Basic" in sin.headers["www-authenticate"]
        assert cliente.get("/panel", headers=AUTH_MALA).status_code == 401
        r = cliente.get("/panel", headers=AUTH_BUENA)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert telefono not in r.text and "******" + telefono[-4:] in r.text
    assert "conciliador: viva" in r.text


def test_salud_503_si_el_conciliador_muere(tmp_path, monkeypatch):
    async def muere(*a, **k):
        raise RuntimeError("fallo de prueba")
    monkeypatch.setattr(conciliador, "correr", muere)
    with TestClient(crear_app(entorno(tmp_path))) as cliente:
        limite = time.monotonic() + 5
        while cliente.get("/salud").status_code != 503 and time.monotonic() < limite:
            time.sleep(0.05)
        r = cliente.get("/salud")
        r_head = cliente.head("/salud")
    assert r.status_code == 503
    assert "conciliador" in r.json()["estado"]
    assert r_head.status_code == 503


def test_salud_503_si_la_base_no_responde(tmp_path):
    app = crear_app(entorno(tmp_path))
    with TestClient(app) as cliente:
        app.state.config = type(app.state.config)(ruta_bd=str(tmp_path / "no" / "hay.db"))
        assert cliente.get("/salud").status_code == 503


def test_tarea_extra_se_lanza_con_token_y_se_detiene(tmp_path):
    corriendo = []

    async def bot():
        corriendo.append(True)
        await asyncio.sleep(3600)

    app = crear_app(entorno(tmp_path, TELEGRAM_BOT_TOKEN="x"), lambda cfg, pey: {"bot": bot()})
    with TestClient(app) as cliente:
        assert cliente.get("/salud").status_code == 200
        limite = time.monotonic() + 5
        while not corriendo and time.monotonic() < limite:
            time.sleep(0.05)
        assert corriendo == [True]
        tarea = app.state.tareas["bot"]
    assert tarea.cancelled()


def test_webhook_con_secreto_rechaza_cuerpo_sin_firma(tmp_path):
    env = entorno(tmp_path, PEY_MODO="real", PEY_API_KEY="llave-de-prueba",
                  PEY_WEBHOOK_SECRET="whsec_" + base64.b64encode(b"secreto-de-prueba-123456").decode())
    with TestClient(crear_app(env)) as cliente:
        assert cliente.post("/webhooks/pey", content="{}").status_code == 400


def test_webhook_sin_secreto_en_modo_falso_es_503(tmp_path):
    with TestClient(crear_app(entorno(tmp_path))) as cliente:
        assert cliente.post("/webhooks/pey", content="{}").status_code == 503


def test_head_salud_y_raiz_responden_200_con_y_sin_dist(tmp_path):
    with TestClient(crear_app(entorno(tmp_path), frontend_dist=tmp_path / "nada")) as cliente:
        assert cliente.head("/salud").status_code == 200
        assert cliente.head("/").status_code == 200
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<p>pagina-react</p>")
    with TestClient(crear_app(entorno(tmp_path), frontend_dist=dist)) as cliente:
        assert cliente.head("/salud").status_code == 200
        assert cliente.head("/").status_code == 200


def test_rutas_del_cliente_devuelven_index_sin_salir_de_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<p>pagina-react</p>")
    (dist / "assets" / "a.js").write_text("// js")
    (tmp_path / "secreto.txt").write_text("fuera-de-dist")
    (dist / "enlace").symlink_to(tmp_path / "secreto.txt")
    env = entorno(tmp_path, PANEL_USUARIO="admin", PANEL_CLAVE="clave-larga")
    with TestClient(crear_app(env, frontend_dist=dist)) as cliente:
        for ruta in ("/pedidos/3", "/no-existe", "/assets", "/%2e%2e/secreto.txt",
                     "/..%2fsecreto.txt", "/assets/..%2f..%2fsecreto.txt", "/enlace",
                     "//etc/passwd"):
            r = cliente.get(ruta)
            assert r.status_code == 200 and r.text == "<p>pagina-react</p>", ruta
        assert cliente.get("/assets/a.js").text == "// js"
        assert cliente.get("/salud").json() == {"estado": "ok"}
        assert cliente.get("/panel").status_code == 401
        for ruta in ("/api/no-existe", "/api", "/webhooks/otro", "/salud/", "/panel/"):
            r = cliente.get(ruta)
            assert r.status_code == 404 and r.json() == {"detail": "Not Found"}, ruta
        assert cliente.head("/api/no-existe").status_code == 404


def test_index_se_revalida_y_los_assets_se_guardan(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<p>pagina-react</p>")
    (dist / "assets" / "index-abc123.js").write_text("// js")
    (dist / "favicon.svg").write_text("<svg/>")
    with TestClient(crear_app(entorno(tmp_path), frontend_dist=dist)) as cliente:
        for ruta in ("/", "/index.html", "/pedidos/3"):
            r = cliente.get(ruta)
            assert r.text == "<p>pagina-react</p>", ruta
            assert r.headers["cache-control"] == "no-cache", ruta
        assert cliente.head("/").headers["cache-control"] == "no-cache"
        js = cliente.get("/assets/index-abc123.js")
        assert js.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert "immutable" not in cliente.get("/favicon.svg").headers.get("cache-control", "")
    with TestClient(crear_app(entorno(tmp_path), frontend_dist=tmp_path / "nada")) as cliente:
        assert cliente.get("/").headers["cache-control"] == "no-cache"


def test_sin_dist_las_rutas_del_cliente_son_404(tmp_path):
    with TestClient(crear_app(entorno(tmp_path), frontend_dist=tmp_path / "nada")) as cliente:
        assert cliente.get("/pedidos/3").status_code == 404


def test_modo_real_crea_un_solo_pey_y_lo_comparte(tmp_path, monkeypatch):
    creados = []

    class PeyContado(PeyCliente):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            creados.append(self)

    recibidos = {}

    async def correr_falso(ruta_bd, pey, **k):
        recibidos["conciliador"] = pey
        await asyncio.sleep(3600)

    crear_webhook = modulo_app.crear_router_webhook

    def webhook_espiado(cfg, ruta_bd, pey, *a, **k):
        recibidos["webhook"] = pey
        return crear_webhook(cfg, ruta_bd, pey, *a, **k)

    monkeypatch.setattr(modulo_app, "PeyCliente", PeyContado)
    monkeypatch.setattr(modulo_app, "crear_router_webhook", webhook_espiado)
    monkeypatch.setattr(conciliador, "correr", correr_falso)
    env = entorno(tmp_path, PEY_MODO="real", PEY_API_KEY="llave-de-prueba",
                  PEY_WEBHOOK_SECRET="whsec_" + base64.b64encode(b"secreto-de-prueba-123456").decode(),
                  TELEGRAM_BOT_TOKEN="x")

    async def bot_falso():
        await asyncio.sleep(3600)

    def fabrica(cfg, pey):
        recibidos["bot"] = pey
        return {"bot": bot_falso()}

    with TestClient(crear_app(env, fabrica)) as cliente:
        limite = time.monotonic() + 5
        while "conciliador" not in recibidos and time.monotonic() < limite:
            time.sleep(0.05)
        assert cliente.get("/salud").status_code == 200
    assert len(creados) == 1
    assert recibidos["webhook"] is recibidos["conciliador"] is recibidos["bot"] is creados[0]


def test_recuperar_al_arrancar_corre_antes_del_conciliador(tmp_path, monkeypatch):
    orden = []

    def recuperar(ruta_bd, *a, **k):
        orden.append("recuperar")
        return 0

    async def correr_falso(ruta_bd, pey, **k):
        orden.append("conciliador")
        await asyncio.sleep(3600)

    monkeypatch.setattr(conciliador, "recuperar_al_arrancar", recuperar)
    monkeypatch.setattr(conciliador, "correr", correr_falso)
    with TestClient(crear_app(entorno(tmp_path))):
        limite = time.monotonic() + 5
        while "conciliador" not in orden and time.monotonic() < limite:
            time.sleep(0.05)
    assert orden == ["recuperar", "conciliador"]


def test_config_invalida_hace_fallar_el_arranque(tmp_path):
    app = crear_app(entorno(tmp_path, PEY_MODO="real"))
    with pytest.raises(ErrorConfig, match="PEY_API_KEY"):
        with TestClient(app):
            pass
    assert not hasattr(app.state, "tareas")


def test_panel_escapa_el_html_de_los_datos(tmp_path):
    ruta = str(tmp_path / "web.db")
    sembrar_pedido(ruta, "PAGADO", total_centavos=19, es_demo=True)
    con = db.conectar(ruta)
    with con:
        con.execute("INSERT INTO eventos (tipo, datos, creado_en, proximo_intento_en)"
                    " VALUES ('REVISION_MANUAL', ?, 1800000000, 1800000000)",
                    ("<script>alert(1)</script>",))
    con.close()
    env = {"RUTA_BD": ruta, "PANEL_USUARIO": "admin", "PANEL_CLAVE": "clave-larga"}
    with TestClient(crear_app(env)) as cliente:
        r = cliente.get("/panel", headers=AUTH_BUENA)
    assert r.status_code == 200
    assert "<script>alert(1)</script>" not in r.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text


def test_panel_compara_usuario_y_clave_con_compare_digest(tmp_path, monkeypatch):
    llamadas = []
    real = paginas.secrets.compare_digest

    def espia(a, b):
        llamadas.append((a, b))
        return real(a, b)

    monkeypatch.setattr(paginas.secrets, "compare_digest", espia)
    env = {"RUTA_BD": str(tmp_path / "web.db"), "PANEL_USUARIO": "admin", "PANEL_CLAVE": "clave-larga"}
    with TestClient(crear_app(env)) as cliente:
        mala = {"Authorization": "Basic " + base64.b64encode(b"otro:otra").decode()}
        assert cliente.get("/panel", headers=mala).status_code == 401
    # Con las dos equivocadas se comparan igual las dos: no se revela cuál falló.
    assert llamadas == [(b"otro", b"admin"), (b"otra", b"clave-larga")]


def test_el_cierre_cancela_las_tareas_sin_colgarse(tmp_path):
    # Subproceso con límite: un cierre que no cancela se queda colgado y mataría la suite entera.
    guion = """
import asyncio, sys
from fastapi.testclient import TestClient
from chekalo.app import crear_app

async def terca():
    while True:
        await asyncio.sleep(3600)

app = crear_app({"RUTA_BD": sys.argv[1], "TELEGRAM_BOT_TOKEN": "x"}, lambda cfg, pey: {"bot": terca()})
with TestClient(app):
    tareas = dict(app.state.tareas)
assert tareas and all(t.cancelled() for t in tareas.values()), tareas
"""
    try:
        r = subprocess.run([sys.executable, "-c", guion, str(tmp_path / "web.db")],
                           capture_output=True, text=True, timeout=20, cwd=RAIZ)
    except subprocess.TimeoutExpired:
        pytest.fail("el cierre de la app no cancela las tareas de fondo: se colgó")
    assert r.returncode == 0, r.stderr
