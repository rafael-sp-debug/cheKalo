import re
import uuid

from chekalo.codigo import codigo_de_cobro, concepto_de_cobro

CLAVE = "7f3a0000-0000-4000-8000-000000000000"


def test_valores_exactos():
    assert codigo_de_cobro(CLAVE) == "7F3A"
    assert concepto_de_cobro(57, CLAVE) == "Pedido 57 codigo 7F3A"
    assert concepto_de_cobro(None, CLAVE) == "Verificacion codigo 7F3A"


def test_el_concepto_siempre_cabe_en_lo_que_admite_pey():
    for _ in range(100):
        concepto = concepto_de_cobro(999_999_999_999, str(uuid.uuid4()))
        assert re.fullmatch(r"[A-Za-z0-9 ]{1,40}", concepto)


def test_claves_distintas_dan_codigos_distintos():
    assert codigo_de_cobro(CLAVE) != codigo_de_cobro("8" + CLAVE[1:])
