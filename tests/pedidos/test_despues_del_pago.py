"""Pedir lo que faltó y calificarse, en el servicio y con la base real."""
import json
import threading
import time

import pytest

from chekalo import contrato as c
from chekalo import eventos
from chekalo.db import conectar, preparar
from chekalo.pedidos import demo
from chekalo.pedidos import servicio as s
from chekalo.pedidos.accesos import registrar_usuario, vincular_telefono

PROVEEDOR, REPARTIDOR, TIENDA, AJENO, DEMOSTRADOR = 1, 2, 3, 4, 5
# (artículo, cantidad, precio, faltante, danada): faltan 2 refrescos y llega 1 agua dañada.
LINEAS = (("Refresco", 10, 100, 2, 0), ("Agua", 5, 200, 0, 1), ("Galletas", 4, 50, 0, 0))


@pytest.fixture
def ruta(tmp_path):
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    con = conectar(ruta)
    con.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (1, 'Sol', 1, 0)")
    con.execute("INSERT INTO proveedores (id, nombre, es_demo, usa_cuenta_de_llave, creado_en)"
                " VALUES (2, 'Demo', 1, 1, 0)")
    for uid in (PROVEEDOR, REPARTIDOR, TIENDA, AJENO, DEMOSTRADOR):
        registrar_usuario(con, uid, uid, f"Usuario {uid}")
    con.executemany("INSERT INTO miembros VALUES (?,?,?)",
                    [(1, PROVEEDOR, "PROVEEDOR"), (1, REPARTIDOR, "REPARTIDOR")])
    vincular_telefono(con, TIENDA, TIENDA, "5500000003")
    vincular_telefono(con, DEMOSTRADOR, DEMOSTRADOR, "5500000005")
    con.close()
    return ruta


@pytest.fixture
def con(ruta):
    conexion = conectar(ruta)
    yield conexion
    conexion.close()


def pagado(con, folio="A-1", lineas=LINEAS, estado="PAGADO", proveedor=1, telefono="5500000003", repartidor=None):
    tienda = con.execute("SELECT id FROM tiendas WHERE proveedor_id=? AND telefono=?",
                         (proveedor, telefono)).fetchone()
    tienda = tienda[0] if tienda else con.execute(
        "INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (?,?,?)",
        (proveedor, "Abarrotes <Lupita>", telefono)).lastrowid
    pid = con.execute("INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en, actualizado_en)"
                      " VALUES (?,?,?,?,0,0)", (proveedor, tienda, folio, repartidor)).lastrowid
    con.executemany("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos, faltante, danada)"
                    " VALUES (?,?,?,?,?,?)", [(pid, *l) for l in lineas])
    total = sum((cant - f - d) * precio for _, cant, precio, f, d in lineas)
    if estado in ("ACEPTADO", "PAGADO"):
        con.execute("UPDATE pedidos SET estado='ACEPTADO', total_centavos=? WHERE id=?", (total, pid))
    if estado == "PAGADO":
        con.execute("INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
                    " monto_centavos, num_ref, estado, vence_en, pagado_en, creado_en, actualizado_en)"
                    " VALUES (?,?,?,?,?,1,?,'1000001','PAGADO',0,0,0,0)",
                    (f"k-{pid}", "PEDIDO", tienda, pid, TIENDA, total))
        con.execute("UPDATE pedidos SET estado='PAGADO' WHERE id=?", (pid,))
    return pid


def foto(con):
    """Todo lo que podría cambiar, nuevas tablas incluidas."""
    return [[tuple(f) for f in con.execute(f"SELECT * FROM {t} ORDER BY rowid")]
            for t in ("pedidos", "pedido_lineas", "cobros", "eventos", "pedidos_faltantes", "calificaciones")]


def avisos(con):
    return [(f["pedido_id"], json.loads(f["datos"])) for f in con.execute("SELECT * FROM eventos ORDER BY id")]


# --- A. Pedir lo que faltó ---

def test_crea_un_pedido_solo_con_lo_que_faltó_y_deja_el_original_igual(con):
    pid = pagado(con)
    antes = [tuple(f) for f in con.execute("SELECT * FROM pedidos WHERE id=?", (pid,))]
    antes_lineas = [tuple(f) for f in con.execute("SELECT * FROM pedido_lineas WHERE pedido_id=?", (pid,))]
    antes_cobros = [tuple(f) for f in con.execute("SELECT * FROM cobros")]
    nuevo, creado = s.pedir_faltantes(con, pid, TIENDA)
    assert creado and nuevo != pid
    p = con.execute("SELECT * FROM pedidos WHERE id=?", (nuevo,)).fetchone()
    o = con.execute("SELECT * FROM pedidos WHERE id=?", (pid,)).fetchone()
    assert (p["estado"], p["folio"], p["tienda_id"], p["proveedor_id"]) == ("PENDIENTE", "A-1-F", o["tienda_id"], 1)
    assert p["repartidor_id"] == o["repartidor_id"]
    assert [tuple(f) for f in con.execute(
        "SELECT articulo, cantidad, precio_centavos, faltante, danada FROM pedido_lineas WHERE pedido_id=?"
        " ORDER BY id", (nuevo,))] == [("Refresco", 2, 100, 0, 0), ("Agua", 1, 200, 0, 0)]
    assert [tuple(f) for f in con.execute("SELECT * FROM pedidos WHERE id=?", (pid,))] == antes
    assert [tuple(f) for f in con.execute("SELECT * FROM pedido_lineas WHERE pedido_id=?", (pid,))] == antes_lineas
    assert [tuple(f) for f in con.execute("SELECT * FROM cobros")] == antes_cobros
    assert [tuple(f) for f in con.execute("SELECT * FROM pedidos_faltantes")][0][:2] == (pid, nuevo)


def test_el_aviso_es_del_pedido_nuevo_con_un_tipo_que_ya_existe(con):
    nuevo, _ = s.pedir_faltantes(con, pagado(con), TIENDA)
    fila = con.execute("SELECT tipo, pedido_id, tienda_id FROM eventos").fetchone()
    assert (fila["tipo"], fila["pedido_id"]) == ("PEDIDO_OBJETADO", nuevo)
    assert avisos(con) == [(nuevo, {"aviso": "FALTANTES", "version": 1})]
    assert [e.datos["aviso"] for e in eventos.pendientes(con)] == ["FALTANTES"]


def test_tocar_dos_veces_deja_un_pedido_y_un_evento_incluso_si_el_nuevo_se_cancela(con):
    pid = pagado(con)
    nuevo, _ = s.pedir_faltantes(con, pid, TIENDA)
    assert s.pedir_faltantes(con, pid, TIENDA) == (nuevo, False)
    s.cancelar(con, nuevo, PROVEEDOR)
    assert s.pedir_faltantes(con, pid, TIENDA) == (nuevo, False)
    assert con.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0] == 2
    assert len(avisos(con)) == 1


def _en_dos_hilos(ruta, trabajo):
    """Cada hilo con su propia conexión, todos a la vez."""
    barrera, resultados, errores = threading.Barrier(2), [None, None], []

    def correr(i):
        con = conectar(ruta)
        try:
            barrera.wait()
            resultados[i] = trabajo(con, i)
        except BaseException as e:  # se reporta en el hilo principal
            errores.append(e)
        finally:
            con.close()
    hilos = [threading.Thread(target=correr, args=(i,)) for i in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert not errores, errores
    return resultados


def test_carrera_de_dos_toques_crea_un_solo_pedido(tmp_path):
    for vuelta in range(20):
        ruta = str(tmp_path / f"c{vuelta}.db")
        preparar(ruta)
        con = conectar(ruta)
        con.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (1, 'Sol', 1, 0)")
        registrar_usuario(con, TIENDA, TIENDA, "T")
        vincular_telefono(con, TIENDA, TIENDA, "5500000003")
        pid = pagado(con)
        con.close()
        resultados = _en_dos_hilos(ruta, lambda con, i: s.pedir_faltantes(con, pid, TIENDA))
        con = conectar(ruta)
        assert resultados[0][0] == resultados[1][0] and sorted(r[1] for r in resultados) == [False, True]
        assert con.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0] == 2
        assert len(avisos(con)) == 1
        con.close()


@pytest.mark.parametrize("quien", [AJENO, REPARTIDOR, PROVEEDOR])
def test_solo_la_tienda_pide_lo_que_faltó(con, quien):
    pid = pagado(con)
    antes = foto(con)
    with pytest.raises(c.SinPermiso):
        s.pedir_faltantes(con, pid, quien)
    assert foto(con) == antes


def test_un_pedido_que_no_existe_se_ve_como_uno_ajeno(con):
    with pytest.raises(c.SinPermiso):
        s.pedir_faltantes(con, 999, TIENDA)


def test_la_tienda_no_pide_en_aceptado_ni_con_todo_completo(con):
    aceptado = pagado(con, "A-2", estado="ACEPTADO")
    completo = pagado(con, "A-3", lineas=(("Refresco", 3, 100, 0, 0),))
    antes = foto(con)
    for pid in (aceptado, completo):
        with pytest.raises(s.TransicionInvalida):
            s.pedir_faltantes(con, pid, TIENDA)
    assert foto(con) == antes


def test_con_el_folio_ocupado_usa_f2(con):
    pid = pagado(con)
    pagado(con, "A-1-F", estado="PENDIENTE")
    nuevo, _ = s.pedir_faltantes(con, pid, TIENDA)
    assert con.execute("SELECT folio FROM pedidos WHERE id=?", (nuevo,)).fetchone()[0] == "A-1-F2"


def test_si_falla_el_aviso_no_queda_ni_pedido_ni_fila(con, monkeypatch):
    pid = pagado(con)
    antes = foto(con)

    def falla(*a, **k):
        raise RuntimeError("sin bandeja")
    monkeypatch.setattr(s.eventos, "emitir", falla)
    with pytest.raises(RuntimeError):
        s.pedir_faltantes(con, pid, TIENDA)
    assert foto(con) == antes and not con.in_transaction


def _demo_pagado(con, folio="DEMO-5-1"):
    return pagado(con, folio, proveedor=2, telefono="5500000005", repartidor=DEMOSTRADOR)


def test_en_la_demo_el_pedido_nuevo_cuenta_para_el_limite_de_10(con):
    pid = _demo_pagado(con)
    for i in range(demo.MAX_PEDIDOS_DEMO - 1):
        pagado(con, f"X-{i}", proveedor=2, telefono="5500000005", repartidor=DEMOSTRADOR, estado="PENDIENTE")
    con.execute("UPDATE pedidos SET creado_en=?", (int(time.time()),))
    antes = foto(con)
    with pytest.raises(demo.LimiteDemo):
        s.pedir_faltantes(con, pid, DEMOSTRADOR)
    assert foto(con) == antes


def test_en_la_demo_con_cupo_conserva_a_la_misma_persona(con):
    pid = _demo_pagado(con)
    con.execute("UPDATE pedidos SET creado_en=?", (int(time.time()),))
    nuevo, creado = s.pedir_faltantes(con, pid, DEMOSTRADOR)
    assert creado and con.execute("SELECT repartidor_id FROM pedidos WHERE id=?", (nuevo,)).fetchone()[0] == DEMOSTRADOR


# --- B. Calificarse ---

def test_cada_lado_califica_una_vez_y_avisa(con):
    pid = pagado(con)
    assert s.calificar(con, pid, TIENDA, "TIENDA", 4) is True
    assert s.calificar(con, pid, TIENDA, "TIENDA", 1) is False
    assert s.calificar(con, pid, REPARTIDOR, "PROVEEDOR", 5) is True
    assert s.calificar(con, pid, PROVEEDOR, "PROVEEDOR", 2) is False  # otra persona del equipo
    assert [tuple(f) for f in con.execute("SELECT lado, estrellas, usuario_id FROM calificaciones ORDER BY lado")] \
        == [("PROVEEDOR", 5, REPARTIDOR), ("TIENDA", 4, TIENDA)]
    assert avisos(con) == [(pid, {"aviso": "CALIFICACION", "version": 1, "lado": "TIENDA"}),
                           (pid, {"aviso": "CALIFICACION", "version": 1, "lado": "PROVEEDOR"})]


def test_carrera_de_dos_calificaciones_deja_una_fila_y_gana_la_primera(tmp_path):
    for vuelta in range(20):
        ruta = str(tmp_path / f"k{vuelta}.db")
        preparar(ruta)
        con = conectar(ruta)
        con.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (1, 'Sol', 1, 0)")
        registrar_usuario(con, TIENDA, TIENDA, "T")
        vincular_telefono(con, TIENDA, TIENDA, "5500000003")
        pid = pagado(con)
        con.close()
        resultados = _en_dos_hilos(ruta, lambda con, i: s.calificar(con, pid, TIENDA, "TIENDA", i + 1) and i + 1)
        con = conectar(ruta)
        ganadora = [r for r in resultados if r][0]
        assert sorted(map(bool, resultados)) == [False, True]
        assert [tuple(f) for f in con.execute("SELECT estrellas FROM calificaciones")] == [(ganadora,)]
        assert len(avisos(con)) == 1
        con.close()


@pytest.mark.parametrize("quien, lado", [(AJENO, "TIENDA"), (AJENO, "PROVEEDOR"), (REPARTIDOR, "TIENDA"),
                                          (PROVEEDOR, "TIENDA"), (TIENDA, "PROVEEDOR")])
def test_cada_lado_califica_solo_lo_suyo(con, quien, lado):
    pid = pagado(con)
    antes = foto(con)
    with pytest.raises(c.SinPermiso):
        s.calificar(con, pid, quien, lado, 5)
    assert foto(con) == antes


@pytest.mark.parametrize("estrellas", [0, 6, 99, -1, True, "5", None])
def test_estrellas_fuera_de_1_a_5_no_guardan_nada(con, estrellas):
    pid = pagado(con)
    antes = foto(con)
    with pytest.raises(s.CapturaInvalida):
        s.calificar(con, pid, TIENDA, "TIENDA", estrellas)
    assert foto(con) == antes


def test_no_se_califica_un_pedido_sin_pagar(con):
    pid = pagado(con, estado="ACEPTADO")
    with pytest.raises(s.TransicionInvalida):
        s.calificar(con, pid, TIENDA, "TIENDA", 5)
    assert con.execute("SELECT COUNT(*) FROM calificaciones").fetchone()[0] == 0


def test_el_comentario_se_junta_se_guarda_y_no_viaja_en_el_aviso(con):
    pid = pagado(con)
    s.calificar(con, pid, TIENDA, "TIENDA", 3)
    s.comentar(con, pid, TIENDA, "TIENDA", "  llegó   <b>tarde</b>\n pero bien ")
    assert con.execute("SELECT comentario FROM calificaciones").fetchone()[0] == "llegó <b>tarde</b> pero bien"
    assert "tarde" not in json.dumps(avisos(con)) and avisos(con)[-1][1]["aviso"] == "COMENTARIO"


@pytest.mark.parametrize("texto, bien", [("", False), ("   \n ", False), ("x" * 300, True), ("x" * 301, False)])
def test_el_comentario_va_de_1_a_300_caracteres(con, texto, bien):
    pid = pagado(con)
    s.calificar(con, pid, TIENDA, "TIENDA", 3)
    if bien:
        s.comentar(con, pid, TIENDA, "TIENDA", texto)
        return
    with pytest.raises(s.CapturaInvalida):
        s.comentar(con, pid, TIENDA, "TIENDA", texto)
    assert con.execute("SELECT comentario FROM calificaciones").fetchone()[0] is None
    s.comentar(con, pid, TIENDA, "TIENDA", "ya sí")  # se puede reescribir


def test_el_comentario_es_de_quien_calificó_y_se_agrega_una_sola_vez(con):
    pid = pagado(con)
    s.calificar(con, pid, REPARTIDOR, "PROVEEDOR", 5)
    antes = foto(con)
    with pytest.raises(s.TransicionInvalida):  # otra persona del mismo proveedor
        s.comentar(con, pid, PROVEEDOR, "PROVEEDOR", "yo no califiqué")
    with pytest.raises(c.SinPermiso):
        s.comentar(con, pid, AJENO, "PROVEEDOR", "hola")
    with pytest.raises(c.SinPermiso):
        s.comentar(con, pid, TIENDA, "PROVEEDOR", "hola")
    assert foto(con) == antes
    s.comentar(con, pid, REPARTIDOR, "PROVEEDOR", "gracias")
    with pytest.raises(s.TransicionInvalida):
        s.comentar(con, pid, REPARTIDOR, "PROVEEDOR", "otra vez")
    assert con.execute("SELECT comentario FROM calificaciones").fetchone()[0] == "gracias"


def test_no_se_comenta_sin_calificar(con):
    pid = pagado(con)
    with pytest.raises(s.TransicionInvalida):
        s.comentar(con, pid, TIENDA, "TIENDA", "hola")


# --- /resumen ---

def test_el_resumen_promedia_solo_las_calificaciones_de_la_tienda_del_proveedor(con):
    from chekalo.pedidos.resumen import resumen_del_dia
    ahora = int(time.time())
    assert resumen_del_dia(con, PROVEEDOR, ahora)["calificacion"] is None
    uno, dos = pagado(con, "A-1"), pagado(con, "A-2", telefono="5500000007")
    registrar_usuario(con, 7, 7, "Otra tienda")
    vincular_telefono(con, 7, 7, "5500000007")
    s.calificar(con, uno, TIENDA, "TIENDA", 4)
    s.calificar(con, dos, 7, "TIENDA", 5)
    s.calificar(con, uno, REPARTIDOR, "PROVEEDOR", 1)  # es de la tienda, no del proveedor
    con.execute("INSERT INTO proveedores (id, nombre, usa_cuenta_de_llave, creado_en) VALUES (3, 'Luna', 1, 0)")
    con.execute("INSERT INTO miembros VALUES (3, ?, 'PROVEEDOR')", (AJENO,))
    ajeno = pagado(con, "L-1", proveedor=3, telefono="5500000008")
    registrar_usuario(con, 8, 8, "Tienda de Luna")
    vincular_telefono(con, 8, 8, "5500000008")
    s.calificar(con, ajeno, 8, "TIENDA", 1)
    assert resumen_del_dia(con, PROVEEDOR, ahora)["calificacion"] == {"promedio": 4.5, "total": 2}
    assert resumen_del_dia(con, AJENO, ahora)["calificacion"] == {"promedio": 1, "total": 1}


def test_en_la_demo_el_resumen_solo_cuenta_las_calificaciones_propias(con):
    from chekalo.pedidos.resumen import resumen_del_dia
    vincular_telefono(con, AJENO, AJENO, "5500000009")
    mio = pagado(con, "D-1", proveedor=2, telefono="5500000005", repartidor=DEMOSTRADOR)
    otro = pagado(con, "D-2", proveedor=2, telefono="5500000009", repartidor=AJENO)
    s.calificar(con, mio, DEMOSTRADOR, "TIENDA", 5)
    s.calificar(con, otro, AJENO, "TIENDA", 1)
    ahora = int(time.time())
    assert resumen_del_dia(con, DEMOSTRADOR, ahora)["calificacion"] == {"promedio": 5, "total": 1}
    assert resumen_del_dia(con, AJENO, ahora)["calificacion"] == {"promedio": 1, "total": 1}
