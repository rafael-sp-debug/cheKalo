import re

import pytest

from chekalo import admin
from chekalo.contrato import SinPermiso
from chekalo.db import conectar, preparar
from chekalo.pedidos import accesos as a

AHORA = 1_800_000_000


@pytest.fixture
def con(tmp_path):
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    conexion = conectar(ruta)
    conexion.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (1, 'P', 1, 0)")
    for usuario in (10, 11):
        a.registrar_usuario(conexion, usuario, usuario, f"Usuario {usuario}")
    yield conexion
    conexion.close()


@pytest.mark.parametrize("texto", ["+52 1 55 1234 5678", "525512345678", "5512345678", "55-1234-5678"])
def test_telefonos_mexicanos(texto):
    assert a.normalizar_telefono(texto) == "5512345678"


@pytest.mark.parametrize("texto", ["+1 415 555 0100", "551234567", "+52 1 55 1234 56789", "", "٥٥١٢٣٤٥٦٧٨"])
def test_telefonos_rechazados(texto):
    with pytest.raises(ValueError):
        a.normalizar_telefono(texto)


def test_invitacion_de_un_uso(con):
    token = a.crear_invitacion(con, 1, "REPARTIDOR", reloj=lambda: AHORA)
    assert a.usar_invitacion(con, token, 10, reloj=lambda: AHORA + 60) == (1, "REPARTIDOR")
    assert tuple(con.execute("SELECT * FROM miembros").fetchone()) == (1, 10, "REPARTIDOR")
    with pytest.raises(SinPermiso):
        a.usar_invitacion(con, token, 11, reloj=lambda: AHORA + 60)
    assert con.execute("SELECT COUNT(*) FROM miembros").fetchone()[0] == 1


def test_invitacion_vencida_o_inventada(con):
    token = a.crear_invitacion(con, 1, "PROVEEDOR", reloj=lambda: AHORA)
    with pytest.raises(SinPermiso):
        a.usar_invitacion(con, token, 10, reloj=lambda: AHORA + 48 * 3600)
    with pytest.raises(SinPermiso):
        a.usar_invitacion(con, "inventado", 10, reloj=lambda: AHORA)
    assert con.execute("SELECT COUNT(*) FROM miembros").fetchone()[0] == 0


def test_el_token_no_se_guarda_en_claro(con):
    token = a.crear_invitacion(con, 1, "PROVEEDOR")
    guardado = [str(v) for fila in con.execute("SELECT * FROM invitaciones") for v in fila]
    assert not any(token in v for v in guardado)
    assert len(token) + len("p_") <= 64  # límite de ?start= en Telegram


def test_solo_se_vincula_el_contacto_propio(con):
    with pytest.raises(SinPermiso):
        a.vincular_telefono(con, 10, 11, "5512345678")
    with pytest.raises(SinPermiso):
        a.vincular_telefono(con, 10, None, "5512345678")
    assert con.execute("SELECT telefono FROM usuarios WHERE telegram_user_id=10").fetchone()[0] is None


def test_el_numero_pasa_a_la_cuenta_nueva(con):
    a.vincular_telefono(con, 10, 10, "+52 1 55 1234 5678")
    assert a.vincular_telefono(con, 11, 11, "5512345678") == "5512345678"
    assert [tuple(f) for f in con.execute("SELECT telegram_user_id, telefono FROM usuarios ORDER BY 1")] == [
        (10, None), (11, "5512345678")]


def test_aceptar_cobros_solo_la_tienda(con):
    con.execute("INSERT INTO tiendas (id, proveedor_id, nombre, telefono) VALUES (1, 1, 'T', '5512345678')")
    a.vincular_telefono(con, 10, 10, "5512345678")
    with pytest.raises(SinPermiso):
        a.aceptar_cobros(con, 1, 11)
    a.aceptar_cobros(con, 1, 10, reloj=lambda: AHORA)
    a.aceptar_cobros(con, 1, 10, reloj=lambda: AHORA + 1)
    assert con.execute("SELECT acepto_cobros_en FROM tiendas").fetchone()[0] == AHORA


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # sin el .env de quien corre las pruebas
    monkeypatch.setenv("RUTA_BD", str(tmp_path / "admin.db"))
    monkeypatch.setenv("TELEGRAM_BOT_USUARIO", "chekalo_bot")
    return str(tmp_path / "admin.db")


@pytest.mark.parametrize("cuenta, esperado", [(["--cuenta-llave"], (1, None)), (["--cuenta-pey", "01ABC"], (0, "01ABC"))])
def test_admin_crea_proveedor_con_invitacion(entorno, capsys, cuenta, esperado):
    admin.main(["crear-proveedor", "--nombre", "Abarrotes X", *cuenta])
    token = re.search(r"https://t\.me/chekalo_bot\?start=p_(\S+)", capsys.readouterr().out).group(1)
    con = conectar(entorno)
    try:
        assert tuple(con.execute("SELECT nombre, usa_cuenta_de_llave, pey_bank_account_id FROM proveedores")
                     .fetchone()) == ("Abarrotes X", *esperado)
        a.registrar_usuario(con, 10, 10, "Dueño")
        assert a.usar_invitacion(con, token, 10) == (1, "PROVEEDOR")
    finally:
        con.close()


@pytest.mark.parametrize("argumentos", [
    ["crear-proveedor", "--nombre", "X"],                                       # sin cuenta
    ["crear-proveedor", "--nombre", "X", "--cuenta-llave", "--cuenta-pey", "1"],  # las dos
    ["crear-proveedor", "--nombre", "  ", "--cuenta-llave"],
])
def test_admin_rechaza_argumentos(entorno, argumentos):
    with pytest.raises(SystemExit):
        admin.main(argumentos)


def test_admin_sin_usuario_del_bot(entorno, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_USUARIO", "")
    with pytest.raises(SystemExit):
        admin.main(["crear-proveedor", "--nombre", "X", "--cuenta-llave"])
