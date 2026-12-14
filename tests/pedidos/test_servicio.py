import dataclasses
import itertools

import pytest

from chekalo.contrato import EstadoPedido, MontoNoPermitido, SinPermiso
from chekalo.db import conectar, preparar
from chekalo.pedidos import servicio as s
from chekalo.pedidos.accesos import registrar_usuario, vincular_telefono
from chekalo.pedidos.excel import LineaExcel, PedidoExcel

PROVEEDOR, REPARTIDOR, TIENDA, AJENO = 1, 2, 3, 4
MAXIMO = 100_000_000
PEDIDO = PedidoExcel("A-101", "Tienda Uno", "5500000001",
                     (LineaExcel("Refresco", 10, 18000), LineaExcel("Agua", 5, 9000)))


@pytest.fixture
def con(tmp_path):
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    conexion = conectar(ruta)
    conexion.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en)"
                     " VALUES (1, 'Proveedor', 1, 0), (2, 'Otro proveedor', 1, 0)")
    for usuario in (PROVEEDOR, REPARTIDOR, TIENDA, AJENO):
        registrar_usuario(conexion, usuario, usuario, f"Usuario {usuario}")
    conexion.executemany("INSERT INTO miembros VALUES (?,?,?)", [
        (1, PROVEEDOR, "PROVEEDOR"), (1, REPARTIDOR, "REPARTIDOR"), (2, AJENO, "REPARTIDOR")])
    vincular_telefono(conexion, TIENDA, TIENDA, "5500000001")
    vincular_telefono(conexion, AJENO, AJENO, "5500000009")
    yield conexion
    conexion.close()


def version(con, pedido_id):
    return con.execute("SELECT version FROM pedidos WHERE id=?", (pedido_id,)).fetchone()[0]


def estado(con, pedido_id):
    return con.execute("SELECT estado FROM pedidos WHERE id=?", (pedido_id,)).fetchone()[0]


def lineas(con, pedido_id):
    return [f[0] for f in con.execute("SELECT id FROM pedido_lineas WHERE pedido_id=? ORDER BY id", (pedido_id,))]


def foto(con):
    """Todo lo que una acción podría cambiar."""
    return [[tuple(f) for f in con.execute(f"SELECT * FROM {t} ORDER BY rowid")]
            for t in ("pedidos", "pedido_lineas", "evidencias", "eventos", "tiendas")]


ACCIONES = {
    "abrir_entrega": lambda con, p: s.abrir_entrega(con, p, REPARTIDOR),
    "ajustar": lambda con, p: s.ajustar(con, p, REPARTIDOR, version(con, p), [s.Ajuste(lineas(con, p)[0], 1, 0)]),
    "agregar_evidencia": lambda con, p: s.agregar_evidencia(con, p, REPARTIDOR, "foto-1"),
    "confirmar": lambda con, p: s.confirmar(con, p, REPARTIDOR, version(con, p), MAXIMO),
    "aceptar": lambda con, p: s.aceptar(con, p, TIENDA, version(con, p)),
    "objetar": lambda con, p: s.objetar(con, p, TIENDA, version(con, p), "Faltó una caja"),
    "reabrir": lambda con, p: s.reabrir(con, p, REPARTIDOR),
    "cancelar": lambda con, p: s.cancelar(con, p, PROVEEDOR),
}

# Arquitectura, sección 3: (acción, estado de origen) -> estado final.
TABLA = {
    ("abrir_entrega", "PENDIENTE"): "EN_AJUSTE",
    ("ajustar", "EN_AJUSTE"): "EN_AJUSTE",
    ("agregar_evidencia", "EN_AJUSTE"): "EN_AJUSTE",
    ("confirmar", "EN_AJUSTE"): "POR_ACEPTAR",
    ("aceptar", "POR_ACEPTAR"): "ACEPTADO",
    ("objetar", "POR_ACEPTAR"): "OBJETADO",
    ("reabrir", "OBJETADO"): "EN_AJUSTE",
    **{("cancelar", e): "CANCELADO" for e in ("PENDIENTE", "EN_AJUSTE", "POR_ACEPTAR", "OBJETADO")},
}

CAMINO = {
    "PENDIENTE": [],
    "EN_AJUSTE": ["abrir_entrega"],
    "POR_ACEPTAR": ["abrir_entrega", "confirmar"],
    "OBJETADO": ["abrir_entrega", "confirmar", "objetar"],
    "ACEPTADO": ["abrir_entrega", "confirmar", "aceptar"],
    "PAGADO": ["abrir_entrega", "confirmar", "aceptar"],
    "CANCELADO": ["cancelar"],
}


def pedido_en(con, destino, pedido=PEDIDO):
    (pedido_id,) = s.importar(con, 1, [pedido])
    for accion in CAMINO[destino]:
        ACCIONES[accion](con, pedido_id)
    if destino == "PAGADO":  # lo hace cobros (A); aquí se simula con un cobro pagado
        con.execute(
            "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento, monto_centavos,"
            " num_ref, estado, pey_transaction_id, vence_en, pagado_en, creado_en, actualizado_en)"
            " SELECT 'c1', 'PEDIDO', tienda_id, id, ?, 1, total_centavos, '1000001', 'PAGADO', 't1', 0, 0, 0, 0"
            " FROM pedidos WHERE id=?", (TIENDA, pedido_id))
        con.execute("UPDATE pedidos SET estado='PAGADO' WHERE id=?", (pedido_id,))
    assert estado(con, pedido_id) == destino
    return pedido_id


@pytest.mark.parametrize("accion, origen", list(itertools.product(ACCIONES, [e.value for e in EstadoPedido])))
def test_cada_accion_en_cada_estado(con, accion, origen):
    pedido_id = pedido_en(con, origen)
    antes = foto(con)
    if (accion, origen) in TABLA:
        ACCIONES[accion](con, pedido_id)
        assert estado(con, pedido_id) == TABLA[accion, origen]
    else:
        with pytest.raises(s.TransicionInvalida):
            ACCIONES[accion](con, pedido_id)
        assert foto(con) == antes


def test_confirmar_guarda_el_total_y_avisa_a_la_tienda(con):
    pedido_id = pedido_en(con, "EN_AJUSTE")
    v = s.ajustar(con, pedido_id, REPARTIDOR, version(con, pedido_id), [s.Ajuste(lineas(con, pedido_id)[0], 2, 1)])
    assert s.confirmar(con, pedido_id, REPARTIDOR, v, MAXIMO) is EstadoPedido.POR_ACEPTAR
    assert con.execute("SELECT total_centavos FROM pedidos").fetchone()[0] == 7 * 18000 + 5 * 9000
    assert [tuple(e) for e in con.execute("SELECT tipo, tienda_id, datos FROM eventos")] == [
        ("PEDIDO_POR_ACEPTAR", 1, f'{{"version": {v}}}')]


def test_version_vieja(con):
    pedido_id = pedido_en(con, "EN_AJUSTE")
    vieja = version(con, pedido_id)
    s.ajustar(con, pedido_id, REPARTIDOR, vieja, [s.Ajuste(lineas(con, pedido_id)[0], 1, 0)])
    with pytest.raises(s.VersionObsoleta):
        s.confirmar(con, pedido_id, REPARTIDOR, vieja, MAXIMO)

    s.confirmar(con, pedido_id, REPARTIDOR, version(con, pedido_id), MAXIMO)
    s.objetar(con, pedido_id, TIENDA, version(con, pedido_id), "Faltó una caja")
    vista_por_la_tienda = version(con, pedido_id)
    s.reabrir(con, pedido_id, REPARTIDOR)
    s.confirmar(con, pedido_id, REPARTIDOR, version(con, pedido_id), MAXIMO)
    antes = foto(con)
    with pytest.raises(s.VersionObsoleta):
        s.aceptar(con, pedido_id, TIENDA, vista_por_la_tienda)
    assert foto(con) == antes


def test_total_cero_cancela_sin_avisar(con):
    pedido_id = pedido_en(con, "EN_AJUSTE")
    v = s.ajustar(con, pedido_id, REPARTIDOR, version(con, pedido_id),
                  [s.Ajuste(i, c, 0) for i, c in zip(lineas(con, pedido_id), (10, 5))])
    assert s.confirmar(con, pedido_id, REPARTIDOR, v, MAXIMO) is EstadoPedido.CANCELADO
    assert estado(con, pedido_id) == "CANCELADO"
    assert con.execute("SELECT COUNT(*) FROM eventos").fetchone()[0] == 0


def test_monto_arriba_del_maximo_no_llega_a_la_tienda(con):
    pedido_id = pedido_en(con, "EN_AJUSTE")
    antes = foto(con)
    with pytest.raises(MontoNoPermitido):
        s.confirmar(con, pedido_id, REPARTIDOR, version(con, pedido_id), 100)
    assert foto(con) == antes


def test_objetar_avisa_y_reabrir_conserva_la_objecion(con):
    pedido_id = pedido_en(con, "POR_ACEPTAR")
    v = version(con, pedido_id)
    s.objetar(con, pedido_id, TIENDA, v, "  Faltó   una caja ")
    assert tuple(con.execute("SELECT tipo, datos FROM eventos ORDER BY id DESC").fetchone()) == (
        "PEDIDO_OBJETADO", f'{{"version": {v}}}')
    assert s.reabrir(con, pedido_id, REPARTIDOR) == v + 1
    assert tuple(con.execute("SELECT estado, objecion FROM pedidos").fetchone()) == ("EN_AJUSTE", "Faltó una caja")


@pytest.mark.parametrize("motivo", ["", "   ", "x" * 501])
def test_objecion_sin_motivo(con, motivo):
    pedido_id = pedido_en(con, "POR_ACEPTAR")
    with pytest.raises(s.CapturaInvalida):
        s.objetar(con, pedido_id, TIENDA, version(con, pedido_id), motivo)


def test_aceptar_guarda_el_consentimiento_una_vez(con):
    pedido_en(con, "ACEPTADO")
    assert con.execute("SELECT acepto_cobros_en FROM tiendas").fetchone()[0] is not None
    con.execute("UPDATE tiendas SET acepto_cobros_en=123")
    pedido_en(con, "ACEPTADO", dataclasses.replace(PEDIDO, folio="A-102"))
    assert con.execute("SELECT acepto_cobros_en FROM tiendas").fetchone()[0] == 123


@pytest.mark.parametrize("origen, accion, usuario", [
    ("PENDIENTE", lambda con, p, u: s.abrir_entrega(con, p, u), AJENO),       # repartidor de otro proveedor
    ("PENDIENTE", lambda con, p, u: s.abrir_entrega(con, p, u), TIENDA),      # la tienda no reparte
    ("POR_ACEPTAR", lambda con, p, u: s.aceptar(con, p, u, version(con, p)), AJENO),   # otro teléfono
    ("POR_ACEPTAR", lambda con, p, u: s.objetar(con, p, u, version(con, p), "x"), REPARTIDOR),
    ("PENDIENTE", lambda con, p, u: s.cancelar(con, p, u), REPARTIDOR),       # solo el proveedor cancela
])
def test_sin_permiso(con, origen, accion, usuario):
    pedido_id = pedido_en(con, origen)
    antes = foto(con)
    with pytest.raises(SinPermiso):
        accion(con, pedido_id, usuario)
    assert foto(con) == antes


def test_con_repartidor_asignado_solo_ese_reparte(con):
    pedido_id = pedido_en(con, "PENDIENTE")
    con.execute("UPDATE pedidos SET repartidor_id=?", (TIENDA,))
    with pytest.raises(SinPermiso):
        s.abrir_entrega(con, pedido_id, REPARTIDOR)
    s.abrir_entrega(con, pedido_id, TIENDA)


def test_pedido_que_no_existe(con):
    with pytest.raises(SinPermiso):
        s.abrir_entrega(con, 999, REPARTIDOR)


@pytest.mark.parametrize("ajustes", [
    [],
    [("ajena", 1, 0)],
    [(0, 1, 0), (0, 2, 0)],     # línea repetida
    [(0, -1, 0)], [(0, 0, True)], [(0, 1.0, 0)],
    [(0, 6, 5)],                # 11 de 10 refrescos
])
def test_ajuste_invalido(con, ajustes):
    pedido_id = pedido_en(con, "EN_AJUSTE")
    mias = lineas(con, pedido_id)
    antes = foto(con)
    with pytest.raises(s.CapturaInvalida):
        s.ajustar(con, pedido_id, REPARTIDOR, version(con, pedido_id),
                  [s.Ajuste(9999 if i == "ajena" else mias[i], f, d) for i, f, d in ajustes])
    assert foto(con) == antes


def test_importar_dos_veces_nombra_los_folios_y_no_deja_nada(con):
    otro = PedidoExcel("B-7", "Tienda Dos", "5500000002", (LineaExcel("Pan", 1, 500),))
    s.importar(con, 1, [PEDIDO, otro])
    antes = foto(con)
    nuevo = PedidoExcel("C-1", "Tienda Tres", "5500000003", (LineaExcel("Pan", 1, 500),))
    with pytest.raises(s.CapturaInvalida, match="A-101, B-7"):
        s.importar(con, 1, [PEDIDO, nuevo, otro])
    assert foto(con) == antes


def test_importar_reutiliza_la_tienda_y_su_nombre(con):
    s.importar(con, 1, [PEDIDO])
    s.importar(con, 1, [PedidoExcel("A-102", "Nombre nuevo", PEDIDO.telefono, PEDIDO.lineas)])
    assert [tuple(f) for f in con.execute("SELECT id, nombre FROM tiendas")] == [(1, "Tienda Uno")]
    assert [f[0] for f in con.execute("SELECT tienda_id FROM pedidos")] == [1, 1]


def test_un_folio_cancelado_se_puede_volver_a_subir(con):
    pedido_en(con, "CANCELADO")
    s.importar(con, 1, [PEDIDO])
    assert con.execute("SELECT COUNT(*) FROM pedidos WHERE folio='A-101'").fetchone()[0] == 2
