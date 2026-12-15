import pytest

from chekalo.config import ErrorConfig, cargar, leer_dotenv


def test_omisiones_sin_entorno():
    c = cargar({})
    assert (c.pey_modo, c.cobros_activos, c.monto_maximo_centavos, c.ruta_bd, c.ia_activa) == (
        "falso", False, 100, "data/chekalo.db", False)
    assert c.telegram_bot_token == ""


def test_pey_real_sin_llave_nombra_la_variable():
    with pytest.raises(ErrorConfig) as e:
        cargar({"PEY_MODO": "real", "PEY_WEBHOOK_SECRET": "ultrasecreto"})
    assert "PEY_API_KEY" in str(e.value)
    assert "ultrasecreto" not in str(e.value)


def test_pey_falso_con_url_https_no_arranca():
    with pytest.raises(ErrorConfig, match="URL_PUBLICA"):
        cargar({"PEY_MODO": "falso", "URL_PUBLICA": "https://x"})


@pytest.mark.parametrize("url", ["https://x", "HTTPS://x", "Https://x"])
def test_pey_falso_con_url_https_en_cualquier_mayuscula_no_arranca(url):
    with pytest.raises(ErrorConfig, match="URL_PUBLICA"):
        cargar({"PEY_MODO": "falso", "URL_PUBLICA": url})


def test_pey_real_completo_con_https_arranca():
    c = cargar({"PEY_MODO": "real", "PEY_API_KEY": "k", "PEY_WEBHOOK_SECRET": "s",
                "URL_PUBLICA": "https://x"})
    assert c.pey_modo == "real"


def test_valores_invalidos_no_se_imprimen():
    with pytest.raises(ErrorConfig) as e:
        cargar({"COBROS_ACTIVOS": "quizá", "MONTO_MAXIMO_CENTAVOS": "abc",
                "PANEL_USUARIO": "ana", "IA_ACTIVA": "1", "TELEGRAM_BOT_TOKEN": "123:TOKEN"})
    msg = str(e.value)
    for nombre in ("COBROS_ACTIVOS", "MONTO_MAXIMO_CENTAVOS", "PANEL_CLAVE", "IA_API_KEY"):
        assert nombre in msg
    assert "TOKEN" not in msg and "quizá" not in msg


def test_repr_no_muestra_secretos():
    c = cargar({"PEY_MODO": "real", "PEY_API_KEY": "llave-x", "PEY_WEBHOOK_SECRET": "sec-y",
                "TELEGRAM_BOT_TOKEN": "tok-z"})
    assert not any(s in repr(c) for s in ("llave-x", "sec-y", "tok-z"))


def test_dotenv(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# nota\nRUTA_BD=x.db\n\nPEY_MODO=falso\n")
    assert leer_dotenv(str(p)) == {"RUTA_BD": "x.db", "PEY_MODO": "falso"}
    assert leer_dotenv(str(tmp_path / "no-existe")) == {}
    p.write_text("sin igual\n")
    with pytest.raises(ErrorConfig):
        leer_dotenv(str(p))


def test_el_registro_tapa_los_secretos_en_mensaje_y_traza():
    import io
    import logging
    from chekalo.config import configurar_registro
    token = "123456789:AAsecreto_del_bot_0123456789abcdefghi"
    salida = io.StringIO()
    raiz = logging.getLogger()
    manejador = logging.StreamHandler(salida)
    raiz.addHandler(manejador)
    try:
        configurar_registro((token, "corto"))
        try:
            raise RuntimeError(f"The token `{token}` was rejected by the server.")
        except RuntimeError as e:
            logging.getLogger("chekalo.app").error("la tarea de fondo %s murio con %s", "bot", token, exc_info=e)
        logging.getLogger("x").warning("texto corto normal")
    finally:
        raiz.removeHandler(manejador)
    texto = salida.getvalue()
    assert token not in texto
    assert texto.count("***") >= 2 and "RuntimeError" in texto
    assert "texto corto normal" in texto


def test_el_registro_de_accesos_de_uvicorn_sigue_funcionando():
    """El formateador de accesos desempaca record.args; antes cada petición dejaba un TypeError."""
    import io
    import logging
    from uvicorn.logging import AccessFormatter
    from chekalo.config import configurar_registro
    token = "123456789:AAsecreto_del_bot_0123456789abcdefghi"
    salida, errores = io.StringIO(), []
    accesos = logging.getLogger("uvicorn.access")
    manejador = logging.StreamHandler(salida)
    manejador.setFormatter(AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s',
                                           use_colors=False))
    manejador.handleError = errores.append  # logging se traga el error; aquí se anota
    accesos.addHandler(manejador)
    nivel = accesos.level
    accesos.setLevel(logging.INFO)  # como lo deja uvicorn al arrancar
    try:
        configurar_registro((token,))
        accesos.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", "/salud", "1.1", 200)
        accesos.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", f"/bot{token}/getMe", "1.1", 404)
    finally:
        accesos.removeHandler(manejador)
        accesos.setLevel(nivel)
    lineas = salida.getvalue().splitlines()
    assert errores == []
    assert lineas[0] == '127.0.0.1:5000 - "GET /salud HTTP/1.1" 200 OK'
    assert token not in lineas[1] and "/bot***/getMe" in lineas[1]
