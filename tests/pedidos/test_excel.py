import datetime
import io
import re
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook

from chekalo.pedidos.calculo import total_centavos
from chekalo.pedidos.excel import COLUMNAS, ExcelInvalido, LineaExcel, leer_pedidos

EJEMPLO = Path(__file__).parents[2] / "ejemplos" / "pedidos.xlsx"
BUENA = ("A-1", "Tienda Uno", 5500000001, "Agua", 5, 90)


def archivo(*filas, encabezado=COLUMNAS):
    libro, salida = Workbook(), io.BytesIO()
    for fila in (encabezado, *filas):
        libro.active.append(fila)
    libro.save(salida)
    return salida.getvalue()


def cambiar(**cambios):
    return tuple({**dict(zip(COLUMNAS, BUENA)), **cambios}.values())


def reescribir(contenido, cambio):
    """Copia el .xlsx aplicando `cambio` al XML de la primera hoja."""
    salida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(contenido)) as origen, \
            zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as destino:
        for nombre in origen.namelist():
            datos = origen.read(nombre)
            destino.writestr(nombre, cambio(datos) if nombre.endswith("sheet1.xml") else datos)
    return salida.getvalue()


def errores(contenido):
    with pytest.raises(ExcelInvalido) as info:
        leer_pedidos(contenido)
    return info.value.errores


def test_archivo_de_ejemplo():
    pedidos = leer_pedidos(EJEMPLO.read_bytes())
    assert [p.folio for p in pedidos] == ["A-101", "A-102"]
    assert total_centavos((l.cantidad, l.precio_centavos) for l in pedidos[0].lineas) == 273000


def test_agrupa_por_folio_aunque_no_esten_juntas():
    pedidos = leer_pedidos(archivo(BUENA, cambiar(pedido="A-2"), (None,) * 6, cambiar(articulo="Pan", cantidad=1)))
    assert [(p.folio, [l.articulo for l in p.lineas]) for p in pedidos] == [("A-1", ["Agua", "Pan"]), ("A-2", ["Agua"])]


def test_acepta_numeros_y_textos_como_los_guarda_excel():
    (pedido,) = leer_pedidos(archivo((1001, "  Tienda   Uno ", "55 0000-0001", "Agua", "5", 1.1 * 3)))
    assert (pedido.folio, pedido.tienda, pedido.telefono) == ("1001", "Tienda Uno", "5500000001")
    assert pedido.lineas == (LineaExcel("Agua", 5, 330),)


@pytest.mark.parametrize("precio, centavos", [(0.1, 10), (19.99, 1999), (180, 18000)])
def test_precio_exacto(precio, centavos):
    assert leer_pedidos(archivo(cambiar(precio=precio)))[0].lineas[0].precio_centavos == centavos


def test_enteros_guardados_con_punto_cero():
    contenido = reescribir(archivo(cambiar(pedido=1001, telefono=5512345678)),
                           lambda xml: re.sub(rb"<v>(1001|5512345678)</v>", rb"<v>\1.0</v>", xml))
    (pedido,) = leer_pedidos(contenido)
    assert (pedido.folio, pedido.telefono) == ("1001", "5512345678")


@pytest.mark.parametrize("columna, valor", [
    ("pedido", None), ("pedido", datetime.datetime(2026, 12, 5)), ("tienda", "   "), ("articulo", "#N/A"),
    ("telefono", 551234567), ("telefono", "+52 5500000001"), ("telefono", "٥٥٠٠٠٠٠٠٠١"),
    ("cantidad", 0), ("cantidad", -1), ("cantidad", 1.5), ("articulo", True), ("cantidad", "1e999999"),
    ("precio", 0), ("precio", 1.005), ("precio", "$90"), ("precio", "NaN"), ("precio", None), ("precio", 1_000_001),
])
def test_valor_invalido_dice_fila_y_columna(columna, valor):
    (error,) = errores(archivo(BUENA, cambiar(**{columna: valor})))
    assert error.startswith(f"Fila 3, {columna}: ")


@pytest.mark.parametrize("extra", [("descuento 10%",), (None, None, "=F2*0.9")])
def test_datos_fuera_de_las_columnas_rechazan_la_fila(extra):
    assert errores(archivo(BUENA, (*BUENA, *extra))) == ["Fila 3: hay datos fuera de las columnas esperadas."]


def test_pedido_no_se_puede_modificar():
    (pedido,) = leer_pedidos(archivo(BUENA))
    with pytest.raises(AttributeError):
        pedido.lineas.append(pedido.lineas[0])


def test_junta_todos_los_errores():
    assert len(errores(archivo(cambiar(cantidad=0, precio="x"), BUENA, cambiar(telefono=1)))) == 3


@pytest.mark.parametrize("cambio", [{"tienda": "Otra"}, {"telefono": 5500000002}])
def test_mismo_folio_con_otra_tienda(cambio):
    assert errores(archivo(BUENA, cambiar(**cambio)))[0].startswith("Fila 3: el pedido A-1")


def test_formulas_sin_valor_guardado_no_pasan_por_fila_vacia():
    assert len(errores(archivo(BUENA, ("=A2", "=B2", "=C2", "=D2", "=E2", "=F2")))) == 6


def test_no_pierde_filas_si_el_archivo_declara_mal_su_tamano():
    contenido = reescribir(archivo(BUENA, cambiar(pedido="A-2")),
                           lambda xml: re.sub(rb'<dimension ref="[^"]*"', b'<dimension ref="A1"', xml))
    assert len(leer_pedidos(contenido)) == 2


@pytest.mark.parametrize("encabezado", [COLUMNAS[:5], (*COLUMNAS, "descuento"), COLUMNAS[::-1], ()])
def test_encabezado_distinto(encabezado):
    assert errores(archivo(BUENA, encabezado=encabezado))[0].startswith("Fila 1: ")


def test_limite_de_filas():
    assert len(leer_pedidos(archivo(*[BUENA] * 500))[0].lineas) == 500
    assert "500 filas" in errores(archivo(*[BUENA] * 501))[0]


def test_archivos_que_no_se_pueden_leer():
    assert "no tiene pedidos" in errores(archivo())[0]
    assert "1 MB" in errores(b"x" * (1024 * 1024 + 1))[0]
    bomba = reescribir(archivo(BUENA), lambda xml: xml + b" " * (21 * 1024 * 1024))
    roto = reescribir(archivo(BUENA), lambda xml: xml[:-40])
    for contenido in (b"", b"no es excel", bomba, roto):
        assert "No se pudo leer" in errores(contenido)[0]
