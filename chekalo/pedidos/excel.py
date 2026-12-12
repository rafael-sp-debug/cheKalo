"""Lee el Excel de pedidos del proveedor. Todo o nada: con un error no se acepta ninguna fila."""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from itertools import islice

from openpyxl import load_workbook
from openpyxl.cell.cell import ERROR_CODES

COLUMNAS = ("pedido", "tienda", "telefono", "articulo", "cantidad", "precio")
MAX_BYTES = 1024 * 1024
MAX_BYTES_DESCOMPRIMIDO = 20 * 1024 * 1024
MAX_FILAS = 500
MAX_NUMERO = 1_000_000


@dataclass(frozen=True)
class LineaExcel:
    articulo: str
    cantidad: int
    precio_centavos: int


@dataclass(frozen=True)
class PedidoExcel:
    folio: str
    tienda: str
    telefono: str
    lineas: list[LineaExcel]


class ExcelInvalido(Exception):
    """`errores` son textos listos para mostrar al proveedor."""

    def __init__(self, errores: list[str]) -> None:
        super().__init__("; ".join(errores))
        self.errores = errores


def leer(contenido: bytes) -> list[PedidoExcel]:
    if len(contenido) > MAX_BYTES:
        raise ExcelInvalido(["El archivo pesa más de 1 MB."])
    try:
        encabezado, filas = _abrir(contenido)
    except Exception as error:  # openpyxl lanza de todo con un archivo dañado
        raise ExcelInvalido(["No se pudo leer el archivo. Guárdalo en Excel como .xlsx."]) from error

    if encabezado != COLUMNAS:
        raise ExcelInvalido([f"Fila 1: debe decir exactamente: {', '.join(COLUMNAS)}."])
    if not filas:
        raise ExcelInvalido(["El archivo no tiene pedidos."])
    if len(filas) > MAX_FILAS:
        raise ExcelInvalido([f"El archivo tiene más de {MAX_FILAS} filas."])

    pedidos: dict[str, PedidoExcel] = {}
    errores: list[str] = []
    for numero, fila in filas:
        valores = {}
        for columna, leer_valor, valor in zip(COLUMNAS, _LECTORES, fila):
            try:
                valores[columna] = leer_valor(valor)
            except ValueError as error:
                errores.append(f"Fila {numero}, {columna}: {error}.")
        if len(valores) < len(COLUMNAS):
            continue
        folio, tienda, telefono, articulo, cantidad, precio = valores.values()
        pedido = pedidos.setdefault(folio, PedidoExcel(folio, tienda, telefono, []))
        if (pedido.tienda, pedido.telefono) != (tienda, telefono):
            errores.append(f"Fila {numero}: el pedido {folio} ya tiene otra tienda o teléfono.")
        pedido.lineas.append(LineaExcel(articulo, cantidad, precio))
    if errores:
        raise ExcelInvalido(errores)
    return list(pedidos.values())


def _abrir(contenido: bytes) -> tuple[tuple[str, ...], list[tuple[int, tuple]]]:
    """Encabezado y filas con datos, cada una con su número en Excel."""
    with zipfile.ZipFile(io.BytesIO(contenido)) as comprimido:
        if sum(parte.file_size for parte in comprimido.infolist()) > MAX_BYTES_DESCOMPRIMIDO:
            raise ValueError("descomprimido pesa demasiado")

    hojas = []
    for solo_valores in (True, False):
        hoja = load_workbook(io.BytesIO(contenido), read_only=True, data_only=solo_valores).worksheets[0]
        hoja.reset_dimensions()  # si el archivo declara mal su tamaño, se perderían filas sin aviso
        hojas.append(hoja.iter_rows(values_only=True))
    valores, formulas = hojas

    encabezado = [str(v or "").strip().lower() for v in next(valores, ())]
    next(formulas, None)
    while encabezado and not encabezado[-1]:
        encabezado.pop()
    # Se decide con las fórmulas: una sin valor guardado es un error, no una fila vacía.
    con_datos = ((numero, (fila + (None,) * len(COLUMNAS))[:len(COLUMNAS)])
                 for numero, (fila, cruda) in enumerate(zip(valores, formulas), start=2)
                 if any(str(v).strip() for v in cruda if v is not None))
    return tuple(encabezado), list(islice(con_datos, MAX_FILAS + 1))


def _texto(valor: object) -> str:
    if valor is None or not str(valor).strip():
        raise ValueError("está vacío o es una fórmula sin valor guardado")
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float)) or valor in ERROR_CODES:
        raise ValueError("no es un texto; ponle formato de texto a la celda")
    if isinstance(valor, float):
        # Excel trabaja con 15 cifras: 1.1 * 3 se guarda como 3.3000000000000003 y un teléfono puede traer ".0".
        return format(valor, ".15g")
    return " ".join(str(valor).split())


def _telefono(valor: object) -> str:
    telefono = re.sub(r"[\s().-]", "", _texto(valor))
    if not re.fullmatch(r"[0-9]{10}", telefono):
        raise ValueError("debe tener 10 dígitos")
    return telefono


def _numero(valor: object) -> Decimal:
    texto = _texto(valor)
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        raise ValueError("no es un número") from None
    if not numero.is_finite() or not 0 < numero <= MAX_NUMERO:
        raise ValueError(f"debe ser mayor que 0 y no pasar de {MAX_NUMERO:,}")
    return numero


def _cantidad(valor: object) -> int:
    numero = _numero(valor)
    if numero % 1:
        raise ValueError("debe ser un número entero")
    return int(numero)


def _precio(valor: object) -> int:
    centavos = _numero(valor) * 100
    if centavos % 1:
        raise ValueError("debe tener máximo dos decimales")
    return int(centavos)


_LECTORES = (_texto, _texto, _telefono, _texto, _cantidad, _precio)
