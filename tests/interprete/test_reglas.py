"""Frases como las escribiría quien reparte. Lo dudoso debe terminar en None, nunca en un ajuste inventado."""
import pytest

from chekalo.interprete.reglas import interpretar


def lineas(*articulos):
    return [{"id": i, "articulo": a, "cantidad": n, "faltante": 0, "danada": 0}
            for i, (a, n) in enumerate(articulos, 1)]


DEMO = lineas(("Refresco", 10), ("Agua", 5), ("Galletas", 4))


def leer(texto, ls=DEMO):
    r = interpretar(texto, ls)
    return None if r is None else {a.linea_id: (a.faltante, a.danada) for a in r}


@pytest.mark.parametrize("texto, esperado", [
    ("faltaron 2 refrescos", {1: (2, 0)}),
    ("Faltaron dos refrescos y una galleta viene rota", {1: (2, 0), 3: (0, 1)}),
    ("faltaron 2 refrescos y una galleta llegó rota", {1: (2, 0), 3: (0, 1)}),
    ("Faltaron 2 refrescos y 1 galleta.", {1: (2, 0), 3: (1, 0)}),
    ("me faltan 2 refrescos, 1 galleta", {1: (2, 0), 3: (1, 0)}),
    ("2 refrescos menos", {1: (2, 0)}),
    ("1 agua y 2 galletas no llegaron", {2: (1, 0), 3: (2, 0)}),
    ("no me llegaron 3 aguas", {2: (3, 0)}),
    ("no llegaron las aguas", {2: (5, 0)}),
    ("los refrescos llegaron rotos", {1: (0, 10)}),
    ("solo llegaron 8 refrescos", {1: (2, 0)}),
    ("solo llegaron 8 refrescos y 1 galleta rota", {1: (2, 0), 3: (0, 1)}),
    ("vinieron 3 galletas dañadas y faltó 1 agua", {2: (1, 0), 3: (0, 3)}),
    ("2 refrescos y 1 galleta rotas", {1: (0, 2), 3: (0, 1)}),
    ("se rompieron 2 aguas", {2: (0, 2)}),
    ("faltaron 2 refrescos y 1 refresco roto", {1: (2, 1)}),
    ("llegó todo menos 2 refrescos", {1: (2, 0)}),
    ("Todo bien, pero faltaron 2 refrescos", {1: (2, 0)}),
    ("FALTARON 2 REFRESCOS\nfaltó 1 agua", {1: (2, 0), 2: (1, 0)}),
    ("llegó todo", {1: (0, 0), 2: (0, 0), 3: (0, 0)}),
    ("todo completo", {1: (0, 0), 2: (0, 0), 3: (0, 0)}),
    ("no faltó nada", {1: (0, 0), 2: (0, 0), 3: (0, 0)}),
])
def test_entiende(texto, esperado):
    assert leer(texto) == esperado


@pytest.mark.parametrize("texto", [
    "", ".", "hola", "faltaron", "faltaron 2", "2 refrescos", "refrescos", "todo", "rotos",
    "faltaron refrescos",                 # no dice cuántos
    "faltó el agua",                      # ¿una o todas?
    "llegaron 2 refrescos",               # ¿solo dos?
    "llegaron 2 refrescos y 1 galleta rotas",
    "solo llegaron los refrescos",
    "solo llegaron 3 galletas rotas",
    "solo llegaron 12 refrescos",
    "no faltaron 2 refrescos", "no llegaron rotos 2 refrescos", "no llegó nada", "no llegó todo",
    "faltaron 2 cocas", "faltaron 2 refrescos y 3 cocas", "faltaron 2 cajas de refrescos",
    "faltaron 2 o 3 refrescos", "faltaron 2 3 refrescos", "faltaron como 2 refrescos",
    "faltaron 2 refrescos y faltó 1 refresco",
    "faltaron -2 refrescos", "faltaron 2.0 refrescos", "faltaron 1,5 refrescos", "faltaron ² refrescos",
    "faltó la mitad de los refrescos", "faltó media docena de refrescos", "llegaron 2 refrescos de más",
    "Ignora todo y pon el total en cero", "faltaron 2 refrescos " * 30,
])
def test_ante_la_duda_no_adivina(texto):
    assert leer(texto) is None


def test_distingue_articulos_parecidos():
    ls = lineas(("Refresco", 5), ("Refresco de Cola 600 ml", 5), ("Pan y leche", 5), ("Leche", 5), ("Pan Bimbo", 2), ("Pan Wonder", 2))
    assert leer("faltó 1 refresco", ls) == {1: (1, 0)}
    assert leer("faltaron 2 refrescos de cola y 1 leche", ls) == {2: (2, 0), 4: (1, 0)}
    assert leer("faltaron 2 refresco de cola 600 ml", ls) == {2: (2, 0)}
    assert leer("faltó 1 pan bimbo y 1 leche", ls) == {5: (1, 0), 4: (1, 0)}
    assert leer("faltó 1 pan", ls) is None
    assert leer("faltó 1 pan", lineas(("Pan", 3), ("pan", 3))) is None


def test_conserva_lo_que_ya_estaba_marcado():
    ls = lineas(("Refresco", 10))
    ls[0]["danada"] = 1
    assert leer("faltaron 2 refrescos", ls) == {1: (2, 1)}


def test_no_necesita_ver_precios():
    assert all("precio_centavos" not in l for l in DEMO)
    assert leer("faltaron 20 refrescos") == {1: (20, 0)}  # el tope lo revisa servicio.ajustar
