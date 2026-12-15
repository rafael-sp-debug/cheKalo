"""«faltaron 2 refrescos y una galleta rota» → ajustes, con reglas y sin red.

Ante la duda devuelve None y el bot muestra los botones: una sola palabra desconocida basta para no
adivinar. No ve precios ni escribe en la base; quien reparte confirma el desglose después.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from chekalo.pedidos.servicio import Ajuste

LARGO_MAXIMO = 300

_NUMEROS = {p: n for n, p in enumerate(
    "cero un dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis"
    " diecisiete dieciocho diecinueve veinte".split())} | {"uno": 1, "una": 1}
_FALTA = set("falto faltaron falta faltan faltaba faltaban menos".split())
_DANO = set("roto rota rotos rotas rompio rompieron danado danada danados danadas golpeado golpeada golpeados"
            " golpeadas quebrado quebrada quebrados quebradas aplastado aplastada aplastados aplastadas"
            " reventado reventada reventados reventadas mojado mojada mojados mojadas abierto abierta"
            " abiertos abiertas".split())
_LLEGO = set("llego llegaron vino vinieron viene vienen trajo trajeron entrego entregaron entregue".split())
_SOLO = {"solo", "solamente", "nomas", "unicamente"}
_PLURAL = {"los", "las"}
_RELLENO = set("me nos se le hubo de del el la los las que en hola oye gracias pieza piezas tambien ademas"
               " estaba estaban esta estan salio salieron".split())
_CORTES = {"y", "e", "pero", ",", ";", ".", "\n"}
_TODO_BIEN = re.compile(
    r"(si )?(ya )?((llego|vino|esta|entregue) )?todo( (llego|vino|esta))?( (bien|completo|en orden))*"
    r"|(todo )?(completo|entrega completa|pedido completo)|no falto nada|nada falto")
_TODO_MENOS = re.compile(r"^(llego |vino |entregue )?todo( bien| completo)?( llego)? (menos|excepto|salvo) ")
_TODO_PERO = re.compile(r"^(llego |vino |entregue )?todo( bien| completo)?( llego)? ?,? ?pero ")


def _normal(texto: str) -> str:
    sin_acentos = "".join(ch for ch in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(ch))
    return re.sub(r"[ \t]+", " ", re.sub(r"[¡!¿?\"«»]", " ", sin_acentos)).strip(" .\n")


def _formas(palabra: str) -> set[str]:
    """Singular y plural: «panes» y «pan», «leches» y «leche»."""
    formas = {palabra}
    if len(palabra) > 3 and palabra.endswith("s"):
        formas.add(palabra[:-1])
    if len(palabra) > 4 and palabra.endswith("es"):
        formas.add(palabra[:-2])
    return formas


class _Duda(Exception):
    pass


class _Articulos:
    def __init__(self, lineas: list[dict]) -> None:
        self.palabras = {l["id"]: [_formas(p) for p in re.findall(r"[a-z0-9]+", _normal(l["articulo"]))]
                         for l in lineas}

    def _con(self, palabra: str, ids: set[int]) -> set[int]:
        formas = _formas(palabra)
        return {i for i in ids if any(formas & f for f in self.palabras[i])}

    def leer(self, piezas: list[str], i: int) -> Optional[tuple[int, int]]:
        """(línea, siguiente posición) si en `i` empieza el nombre de un artículo."""
        ids = self._con(piezas[i], set(self.palabras))
        if not ids or not piezas[i].isalpha():
            return None
        usadas, i = 1, i + 1
        while i < len(piezas):
            # «y» o «de» solo son parte del nombre si la palabra que sigue también lo es.
            salto = 2 if piezas[i] in ("y", "e", "de", "con") and i + 1 < len(piezas) else 1
            siguen = ids
            for p in piezas[i:i + salto]:
                siguen = self._con(p, siguen)
            if not siguen:
                break
            ids, i, usadas = siguen, i + salto, usadas + salto
        if len(ids) > 1:  # «Refresco» y «Refresco de cola»: gana el que se escribió completo
            ids = {x for x in ids if len(self.palabras[x]) == usadas}
        if len(ids) != 1:
            raise _Duda("varios artículos")
        return ids.pop(), i


def _tramos(piezas: list[str], articulos: _Articulos, cantidades: dict[int, int]):
    """Parte el mensaje en tramos (artículos con su cantidad, qué les pasó)."""
    tramos, cosas, hechos = [], [], set()
    numero, plural, negado = None, False, False

    def cerrar():
        nonlocal cosas, hechos, plural
        if numero is not None or negado:
            raise _Duda("algo quedó suelto")
        if cosas or hechos:
            tramos.append((cosas, hechos))
        cosas, hechos, plural = [], set(), False

    i = 0
    while i < len(piezas):
        p = piezas[i]
        i += 1
        if p in _CORTES:
            cerrar()
        elif p.isdigit() or p in _NUMEROS:
            if numero is not None:
                raise _Duda("dos cantidades seguidas")
            numero = int(p) if p.isdigit() else _NUMEROS[p]
        elif p == "no":
            negado = True
        elif p in _LLEGO:
            hechos.add("NO_LLEGO" if negado else "LLEGO")
            negado = False
        elif p in _FALTA or p in _DANO:
            if negado:
                raise _Duda("negación")
            hechos.add("FALTA" if p in _FALTA else "DANO")
        elif p in _SOLO:
            hechos.add("SOLO")
        elif p in _RELLENO:
            plural = plural or p in _PLURAL
        else:
            leido = articulos.leer(piezas, i - 1)
            if leido is None:
                raise _Duda(f"palabra desconocida: {p}")
            linea, i = leido
            if numero is None and not plural:
                raise _Duda("sin cantidad")
            cosas.append((linea, cantidades[linea] if numero is None else numero, numero is None))
            numero, plural = None, False
    cerrar()
    return tramos


def _hecho(hechos: set[str]) -> Optional[str]:
    if hechos in ({"FALTA"}, {"NO_LLEGO"}, {"FALTA", "SOLO"}):
        return "faltante"
    if hechos in ({"DANO"}, {"DANO", "LLEGO"}):
        return "danada"
    if hechos == {"LLEGO", "SOLO"}:
        return "llegaron"
    if not hechos:
        return None
    raise _Duda("no se sabe qué pasó")  # p. ej. «llegaron 2 refrescos», sin «solo»


def _leer(texto: str, lineas: list[dict]) -> list[Ajuste]:
    if len(texto) > LARGO_MAXIMO:
        raise _Duda("muy largo")
    t = _normal(texto)
    if t != "todo" and _TODO_BIEN.fullmatch(t):
        return [Ajuste(l["id"], 0, 0) for l in lineas]
    t = _TODO_PERO.sub("", _TODO_MENOS.sub("faltaron ", t))
    if re.search(r"\d[.,]\d|[^a-z0-9 ,;.\n]", t):  # decimales, negativos y símbolos
        raise _Duda("símbolos")
    cantidades = {l["id"]: l["cantidad"] for l in lineas}
    tramos = _tramos(re.findall(r"[a-z0-9]+|[,;.\n]", t), _Articulos(lineas), cantidades)
    if not tramos or any(not cosas for cosas, _ in tramos):
        raise _Duda("falta decir de qué artículo")

    hechos = [_hecho(h) for _, h in tramos]
    # «faltaron 2 refrescos, 1 galleta» hereda del anterior; «1 agua y 2 galletas no llegaron», del siguiente.
    for k in range(1, len(hechos)):
        hechos[k] = hechos[k] or hechos[k - 1]
    for k in range(len(hechos) - 2, -1, -1):
        hechos[k] = hechos[k] or hechos[k + 1]

    nuevos: dict[int, dict[str, int]] = {}
    for (cosas, _), hecho in zip(tramos, hechos):
        for linea, n, completa in cosas:
            if hecho is None or (hecho == "llegaron" and completa):
                raise _Duda("no se sabe qué pasó")
            campo, valor = ("faltante", cantidades[linea] - n) if hecho == "llegaron" else (hecho, n)
            if campo in nuevos.setdefault(linea, {}) or valor < 0:
                raise _Duda("repetido o de más")
            nuevos[linea][campo] = valor
    antes = {l["id"]: l for l in lineas}
    return [Ajuste(i, v.get("faltante", antes[i]["faltante"]), v.get("danada", antes[i]["danada"]))
            for i, v in nuevos.items()]


def interpretar(texto: str, lineas: list[dict]) -> Optional[list[Ajuste]]:
    """Valores finales por línea, o None si no es seguro lo que quiso decir."""
    try:
        return _leer(texto, lineas)
    except _Duda:
        return None
