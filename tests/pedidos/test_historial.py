"""Historial de lo recibido y lo que más pide cada tienda, con la base real."""
import json
import threading
import time

import pytest

from chekalo import contrato as c
from chekalo import eventos
from chekalo.db import conectar, preparar
from chekalo.pedidos import demo
from chekalo.pedidos import historial as h
from chekalo.pedidos import servicio as sv
from chekalo.pedidos.accesos import registrar_usuario, vincular_telefono

SOL, LUNA, DEMO = 1, 2, 3
PROVEEDOR, REPARTIDOR, TIENDA, AJENO, OTRO_PROVEEDOR, DEMOSTRADOR, OTRO_DEMO = 11, 12, 13, 14, 15, 16, 17
AHORA = int(time.time())  # el servicio lee el reloj real
DIA = 24 * 3600
MAXIMO = 1_000_000


@pytest.fixture
def con(tmp_path):
    ruta = str(tmp_path / "prueba.db")
    preparar(ruta)
    conexion = conectar(ruta)
    conexion.execute("INSERT INTO proveedores (id, nombre, es_demo, usa_cuenta_de_llave, creado_en)"
                     " VALUES (1, 'Sol', 0, 1, 0), (2, 'Luna', 0, 1, 0), (3, 'Demo', 1, 1, 0)")
    for uid in (PROVEEDOR, REPARTIDOR, TIENDA, AJENO, OTRO_PROVEEDOR, DEMOSTRADOR, OTRO_DEMO):
        registrar_usuario(conexion, uid, uid, f"Usuario {uid}")
    conexion.executemany("INSERT INTO miembros VALUES (?,?,?)", [
        (SOL, PROVEEDOR, "PROVEEDOR"), (SOL, REPARTIDOR, "REPARTIDOR"), (LUNA, OTRO_PROVEEDOR, "PROVEEDOR")])
    vincular_telefono(conexion, TIENDA, TIENDA, "5500000003")
    vincular_telefono(conexion, DEMOSTRADOR, DEMOSTRADOR, "5500000006")
    vincular_telefono(conexion, OTRO_DEMO, OTRO_DEMO, "5500000007")
    yield conexion
    conexion.close()


def tienda(con, proveedor=SOL, telefono="5500000003", nombre="Abarrotes Lupita"):
    fila = con.execute("SELECT id FROM tiendas WHERE proveedor_id=? AND telefono=?", (proveedor, telefono)).fetchone()
    return fila[0] if fila else con.execute("INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (?,?,?)",
                                            (proveedor, nombre, telefono)).lastrowid


def pedido(con, lineas, *, estado="PAGADO", hace=DIA, t=None, proveedor=SOL, folio=None, repartidor=None):
    """`lineas`: (artículo, cantidad, precio, faltante, danada)."""
    t = t or tienda(con, proveedor)
    pid = con.execute("INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en, actualizado_en)"
                      " VALUES (?,?,?,?,?,?)", (proveedor, t, folio or f"P{con.execute('SELECT COUNT(*) FROM pedidos').fetchone()[0]}",
                                                repartidor, AHORA - hace, AHORA - hace)).lastrowid
    con.executemany("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos, faltante, danada)"
                    " VALUES (?,?,?,?,?,?)", [(pid, *l) for l in lineas])
    if estado in ("ACEPTADO", "PAGADO", "POR_ACEPTAR"):
        con.execute("UPDATE pedidos SET estado=?, total_centavos=100 WHERE id=?",
                    ("ACEPTADO" if estado == "PAGADO" else estado, pid))
    elif estado != "PENDIENTE":
        con.execute("UPDATE pedidos SET estado=? WHERE id=?", (estado, pid))
    if estado == "PAGADO":
        con.execute("INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento, monto_centavos,"
                    " num_ref, estado, vence_en, pagado_en, creado_en, actualizado_en)"
                    " VALUES (?,?,?,?,?,1,100,'1000001','PAGADO',0,0,0,0)", (f"k-{pid}", "PEDIDO", t, pid, TIENDA))
        con.execute("UPDATE pedidos SET estado='PAGADO' WHERE id=?", (pid,))
    return pid


def faltantes_de(con, original, nuevo):
    con.execute("INSERT INTO pedidos_faltantes VALUES (?,?,0)", (original, nuevo))


def articulos(r):
    return {a["articulo"]: (a["llegaron"], a["faltante"], a["danada"]) for a in r["articulos"]}


# --- Lo recibido ---

def test_suma_lo_que_llego_falto_y_se_dano_solo_de_pedidos_aceptados_o_pagados_en_30_dias(con):
    pedido(con, [("Refresco", 10, 100, 2, 0), ("Agua", 5, 200, 0, 1)])
    pedido(con, [("Refresco", 20, 100, 1, 3)], estado="ACEPTADO", hace=29 * DIA)
    for estado in ("PENDIENTE", "POR_ACEPTAR", "OBJETADO", "CANCELADO"):
        pedido(con, [("Refresco", 99, 100, 9, 9)], estado=estado)
    pedido(con, [("Refresco", 99, 100, 9, 9)], hace=31 * DIA)
    (r,) = h.recibido(con, TIENDA, AHORA)
    assert (r["proveedor"], r["pedidos"], r["otros"], r["es_demo"]) == ("Sol", 2, 0, False)
    assert articulos(r) == {"Refresco": (24, 3, 3), "Agua": (4, 0, 1)}
    assert [a["articulo"] for a in r["articulos"]] == ["Refresco", "Agua"]


def test_sin_pedidos_en_la_ventana_el_proveedor_no_sale(con):
    pedido(con, [("Refresco", 1, 100, 0, 0)], hace=31 * DIA)
    assert h.recibido(con, TIENDA, AHORA) == [] and h.recibido(con, AJENO, AHORA) == []


def test_una_tienda_con_dos_proveedores_ve_cada_uno_por_separado(con):
    pedido(con, [("Refresco", 1, 100, 0, 0)])
    pedido(con, [("Galletas", 2, 100, 0, 0)], proveedor=LUNA)
    sol, luna = h.recibido(con, TIENDA, AHORA)
    assert (sol["proveedor"], articulos(sol)) == ("Sol", {"Refresco": (1, 0, 0)})
    assert (luna["proveedor"], articulos(luna)) == ("Luna", {"Galletas": (2, 0, 0)})


def test_los_articulos_que_no_caben_se_cuentan_como_otros(con):
    pedido(con, [(f"A{n:02d}", n + 1, 100, 0, 0) for n in range(h.MAX_ARTICULOS + 3)])
    (r,) = h.recibido(con, TIENDA, AHORA)
    assert len(r["articulos"]) == h.MAX_ARTICULOS and r["otros"] == 3
    assert r["articulos"][0]["articulo"] == f"A{h.MAX_ARTICULOS + 2:02d}"


def test_en_la_demo_cada_persona_ve_solo_sus_pedidos_aunque_el_telefono_pase_a_otra_cuenta(con):
    t = tienda(con, DEMO, "5500000006", "Tienda demo")
    pedido(con, [("Refresco", 1, 1, 0, 0)], proveedor=DEMO, t=t, repartidor=DEMOSTRADOR)
    assert len(h.recibido(con, DEMOSTRADOR, AHORA)) == 1
    vincular_telefono(con, OTRO_DEMO, OTRO_DEMO, "5500000006")  # el número pasa a otra cuenta
    assert h.recibido(con, OTRO_DEMO, AHORA) == [] and h.recibido(con, DEMOSTRADOR, AHORA) == []


# --- Lo más pedido ---

def test_los_pedidos_de_faltantes_cuentan_como_recibidos_y_no_como_demanda(con):
    original = pedido(con, [("Refresco", 10, 100, 2, 0)])
    repuesto = pedido(con, [("Refresco", 2, 100, 0, 0)], folio="P0-F")
    faltantes_de(con, original, repuesto)
    (r,) = h.recibido(con, TIENDA, AHORA)
    assert (r["pedidos"], articulos(r)) == (2, {"Refresco": (10, 2, 0)})
    (x,) = h.lo_mas_pedido(con, tienda(con), PROVEEDOR, AHORA, MAXIMO)
    assert (x["pedidas"], x["pedidos"], x["cantidad"]) == (10, 1, 10)


def test_propone_la_linea_mas_reciente_sin_promediar_ni_sumar(con):
    pedido(con, [("Refresco", 10, 1550, 0, 0)], hace=10 * DIA)
    ultimo = pedido(con, [("Refresco", 4, 1600, 0, 0)], estado="ACEPTADO", hace=2 * DIA)
    (x,) = h.lo_mas_pedido(con, tienda(con), PROVEEDOR, AHORA, MAXIMO)
    assert (x["pedidas"], x["pedidos"], x["pedido_id"], x["cantidad"], x["precio_centavos"]) == (14, 2, ultimo, 4, 1600)
    assert x["linea_id"] == con.execute("SELECT MAX(id) FROM pedido_lineas").fetchone()[0]


def test_ordena_por_lo_pedido_y_desempata_por_nombre(con):
    pedido(con, [("Zumo", 5, 100, 0, 0), ("Agua", 5, 100, 0, 0), ("Pan", 9, 100, 0, 0)])
    assert [x["articulo"] for x in h.lo_mas_pedido(con, tienda(con), PROVEEDOR, AHORA, MAXIMO)] == ["Pan", "Agua", "Zumo"]


def test_un_articulo_que_pasaria_el_maximo_se_salta_y_el_siguiente_que_cabe_entra(con):
    pedido(con, [("Caro", 10, 100, 0, 0), ("Medio", 5, 100, 0, 0), ("Barato", 1, 100, 0, 0)])
    # Caro: 1000; con máximo 1200 entra Caro, Medio (500) ya no cabe y Barato (100) sí.
    assert [x["articulo"] for x in h.lo_mas_pedido(con, tienda(con), PROVEEDOR, AHORA, 1200)] == ["Caro", "Barato"]
    assert h.lo_mas_pedido(con, tienda(con), PROVEEDOR, AHORA, 50) == []


def test_propone_a_lo_mas_diez_articulos(con):
    pedido(con, [(f"A{n:02d}", 1, 100, 0, 0) for n in range(h.MAX_ARTICULOS + 2)])
    assert len(h.lo_mas_pedido(con, tienda(con), PROVEEDOR, AHORA, MAXIMO)) == h.MAX_ARTICULOS


# --- Tiendas ---

def test_lista_primero_a_la_tienda_que_lleva_mas_tiempo_sin_pedir(con):
    reciente, vieja = tienda(con, telefono="5500000020", nombre="Reciente"), tienda(con, telefono="5500000021", nombre="Vieja")
    pedido(con, [("A", 1, 1, 0, 0)], t=reciente, hace=1 * DIA)
    pedido(con, [("A", 1, 1, 0, 0)], t=vieja, hace=20 * DIA)
    pedido(con, [("A", 1, 1, 0, 0)], t=vieja, hace=5 * DIA, estado="PENDIENTE")  # cuenta para el último pedido
    pedido(con, [("A", 1, 1, 0, 0)], t=vieja, hace=1 * DIA, estado="CANCELADO")  # este no
    r = h.tiendas(con, PROVEEDOR, AHORA)
    assert [(t["nombre"], t["ultimo"]) for t in r["tiendas"]] == [("Vieja", AHORA - 5 * DIA), ("Reciente", AHORA - DIA)]
    assert (r["otras"], r["es_demo"]) == (0, False)


def test_solo_salen_tiendas_con_pedidos_aceptados_o_pagados_en_la_ventana(con):
    for n, (estado, hace) in enumerate([("PENDIENTE", DIA), ("CANCELADO", DIA), ("OBJETADO", DIA), ("PAGADO", 31 * DIA)]):
        pedido(con, [("A", 1, 1, 0, 0)], t=tienda(con, telefono=f"55000001{n:02d}"), estado=estado, hace=hace)
    assert h.tiendas(con, PROVEEDOR, AHORA)["tiendas"] == []


def test_las_tiendas_de_mas_se_cuentan_como_otras(con):
    for n in range(h.MAX_TIENDAS + 2):
        pedido(con, [("A", 1, 1, 0, 0)], t=tienda(con, telefono=f"55000002{n:02d}"), hace=(n + 1) * DIA)
    r = h.tiendas(con, PROVEEDOR, AHORA)
    assert len(r["tiendas"]) == h.MAX_TIENDAS and r["otras"] == 2


@pytest.mark.parametrize("uid", [AJENO, REPARTIDOR, TIENDA])
def test_quien_no_es_proveedor_no_tiene_lista(con, uid):
    pedido(con, [("A", 1, 1, 0, 0)])
    assert h.tiendas(con, uid, AHORA) is None


# --- Permisos ---

@pytest.mark.parametrize("uid", [AJENO, REPARTIDOR, TIENDA, OTRO_PROVEEDOR])
def test_solo_el_proveedor_de_la_tienda_la_ve_y_no_se_distingue_de_una_que_no_existe(con, uid):
    t = tienda(con)
    with pytest.raises(c.SinPermiso) as ajena:
        h.exigir_tienda_de(con, t, uid)
    with pytest.raises(c.SinPermiso) as falsa:
        h.exigir_tienda_de(con, 9999, uid)
    assert str(ajena.value).replace(str(t), "N") == str(falsa.value).replace("9999", "N")


def test_el_proveedor_recibe_su_tienda_con_el_nombre_del_proveedor(con):
    t = h.exigir_tienda_de(con, tienda(con), PROVEEDOR)
    assert (t["nombre"], t["proveedor"], t["es_demo"]) == ("Abarrotes Lupita", "Sol", 0)


def test_en_la_demo_solo_la_persona_dueña_de_esa_tienda_entra(con):
    mia = tienda(con, DEMO, "5500000006", "Tienda demo")
    pedido(con, [("A", 1, 1, 0, 0)], proveedor=DEMO, t=mia, repartidor=DEMOSTRADOR)
    assert h.exigir_tienda_de(con, mia, DEMOSTRADOR)["es_demo"] == 1
    otra = tienda(con, DEMO, "5500000007", "Tienda demo")
    pedido(con, [("A", 1, 1, 0, 0)], proveedor=DEMO, t=otra, repartidor=OTRO_DEMO)
    for uid, t in ((DEMOSTRADOR, otra), (OTRO_DEMO, mia)):
        with pytest.raises(c.SinPermiso):
            h.exigir_tienda_de(con, t, uid)
    assert [t["id"] for t in h.tiendas(con, DEMOSTRADOR, AHORA)["tiendas"]] == [mia]
    assert h.lo_mas_pedido(con, mia, OTRO_DEMO, AHORA, MAXIMO) == []


# --- El recordatorio ---

def avisos(con):
    return [(f["pedido_id"], f["tienda_id"], json.loads(f["datos"])) for f in con.execute("SELECT * FROM eventos ORDER BY id")]


def lo_pedido(con, n=1):
    """Una tienda con `n` artículos que ya aceptó: lo que se propone y de dónde salen sus líneas."""
    return pedido(con, [(f"Art{i}", 10 + i, 1550 + i, 0, 0) for i in range(n)])


def foto(con):
    return [[tuple(f) for f in con.execute(f"SELECT * FROM {t} ORDER BY rowid")]
            for t in ("pedidos", "pedido_lineas", "recordatorios", "eventos")]


def vencer(con, dias):
    con.execute("UPDATE recordatorios SET creado_en=creado_en-?", (int(dias * DIA),))


def test_preguntar_guarda_las_lineas_y_avisa_a_la_tienda_una_vez(con):
    origen = lo_pedido(con, 2)
    assert sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO) == "ENVIADO"
    (r,) = con.execute("SELECT * FROM recordatorios").fetchall()
    lineas = [f[0] for f in con.execute("SELECT id FROM pedido_lineas WHERE pedido_id=? ORDER BY id", (origen,))]
    assert (r["tienda_id"], r["enviado_por"], sorted(json.loads(r["lineas"])), r["respuesta"]) == (
        tienda(con), PROVEEDOR, lineas, None)
    assert avisos(con) == [(origen, tienda(con), {"aviso": "RECORDATORIO", "recordatorio": r["id"], "version": 1})]
    assert sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO) == "ESPERA"  # doble toque
    assert con.execute("SELECT COUNT(*) FROM recordatorios").fetchone()[0] == 1 and len(avisos(con)) == 1


def test_el_aviso_apunta_al_pedido_mas_reciente_de_los_que_dan_las_piezas(con):
    pedido(con, [("Agua", 1, 100, 0, 0)], hace=9 * DIA)
    nuevo = pedido(con, [("Pan", 1, 100, 0, 0)], hace=2 * DIA)
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    assert avisos(con)[0][0] == nuevo


def test_el_si_crea_un_pedido_con_lo_que_vio_la_tienda_aunque_el_precio_cambie_despues(con):
    lo_pedido(con, 2)
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    visto = sv.leer_recordatorio(con, 1)["piezas"]
    pedido(con, [("Art0", 99, 9999, 0, 0)], estado="ACEPTADO", hace=0)  # llega otro pedido con otro precio
    resultado, nuevo = sv.contestar(con, 1, TIENDA, True)
    assert resultado == "SI"
    p = con.execute("SELECT * FROM pedidos WHERE id=?", (nuevo,)).fetchone()
    assert (p["folio"], p["estado"], p["repartidor_id"], p["tienda_id"], p["proveedor_id"]) == (
        "R-1", "PENDIENTE", None, tienda(con), SOL)
    assert [dict(l) for l in con.execute("SELECT articulo, cantidad, precio_centavos FROM pedido_lineas"
                                         " WHERE pedido_id=? ORDER BY id", (nuevo,))] == visto
    assert tuple(con.execute("SELECT respuesta, pedido_nuevo_id FROM recordatorios").fetchone()) == ("SI", nuevo)
    assert avisos(con)[-1] == (nuevo, tienda(con), {"aviso": "OTRO_PEDIDO", "version": 1})


def test_un_segundo_si_o_un_no_despues_no_crea_nada(con):
    lo_pedido(con)
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    _, nuevo = sv.contestar(con, 1, TIENDA, True)
    antes = foto(con)
    assert sv.contestar(con, 1, TIENDA, True) == ("YA_SI", nuevo)
    assert sv.contestar(con, 1, TIENDA, False) == ("YA_SI", nuevo)
    assert foto(con) == antes


def test_despues_de_ahora_no_un_si_viejo_no_crea_pedido(con):
    lo_pedido(con)
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    assert sv.contestar(con, 1, TIENDA, False) == ("NO", None)
    antes = foto(con)
    assert sv.contestar(con, 1, TIENDA, True) == ("YA_NO", None)
    assert foto(con) == antes


def test_una_pregunta_de_mas_de_7_dias_vence_y_no_crea_nada(con):
    lo_pedido(con)
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    vencer(con, 7.1)
    antes = foto(con)
    assert sv.contestar(con, 1, TIENDA, True) == ("VENCIDO", None)
    assert sv.contestar(con, 1, TIENDA, False) == ("VENCIDO", None)
    assert foto(con) == antes


def test_el_tope_es_de_7_dias_por_tienda_aunque_haya_contestado_y_lo_comparte_la_empresa(con):
    lo_pedido(con)
    con.execute("INSERT INTO miembros VALUES (?,?,'PROVEEDOR')", (SOL, REPARTIDOR))  # otra persona de la empresa
    assert sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO) == "ENVIADO"
    sv.contestar(con, 1, TIENDA, False)
    vencer(con, 6)
    assert sv.preguntar(con, tienda(con), REPARTIDOR, MAXIMO) == "ESPERA"
    vencer(con, 1.1)
    assert sv.preguntar(con, tienda(con), REPARTIDOR, MAXIMO) == "ENVIADO"
    assert con.execute("SELECT COUNT(*) FROM recordatorios").fetchone()[0] == 2


def test_las_piezas_que_pasarian_el_maximo_no_se_proponen_y_sin_ninguna_no_hay_fila(con):
    pedido(con, [("Caro", 10, 100, 0, 0), ("Medio", 5, 100, 0, 0), ("Barato", 1, 100, 0, 0)])
    assert sv.preguntar(con, tienda(con), PROVEEDOR, 50) == "SIN_PIEZAS"
    assert foto(con)[2:] == [[], []]
    assert sv.preguntar(con, tienda(con), PROVEEDOR, 1200) == "ENVIADO"
    assert [x["articulo"] for x in sv.leer_recordatorio(con, 1)["piezas"]] == ["Caro", "Barato"]


def test_una_tienda_que_no_ha_entrado_al_bot_no_recibe_fila_ni_aviso(con):
    sin_bot = tienda(con, telefono="5500000031", nombre="Sin bot")
    pedido(con, [("A", 1, 100, 0, 0)], t=sin_bot)
    antes = foto(con)
    assert sv.preguntar(con, sin_bot, PROVEEDOR, MAXIMO) == "SIN_BOT"
    assert foto(con) == antes
    lo_pedido(con)  # y no gasta el tope: la tienda que sí entró pregunta sin problema
    assert sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO) == "ENVIADO"


@pytest.mark.parametrize("quien", [AJENO, REPARTIDOR, TIENDA, OTRO_PROVEEDOR])
def test_solo_el_proveedor_de_la_tienda_pregunta(con, quien):
    lo_pedido(con)
    antes = foto(con)
    with pytest.raises(c.SinPermiso):
        sv.preguntar(con, tienda(con), quien, MAXIMO)
    assert foto(con) == antes


@pytest.mark.parametrize("quien", [AJENO, REPARTIDOR, PROVEEDOR, OTRO_PROVEEDOR, DEMOSTRADOR])
@pytest.mark.parametrize("quiere", [True, False])
def test_solo_la_tienda_contesta_y_un_id_que_no_existe_se_ve_igual(con, quien, quiere):
    lo_pedido(con)
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    antes = foto(con)
    for rid in (1, 999):
        with pytest.raises(c.SinPermiso):
            sv.contestar(con, rid, quien, quiere)
    assert foto(con) == antes


def test_si_falla_el_aviso_no_queda_ni_pregunta_ni_pedido_ni_respuesta(con, monkeypatch):
    lo_pedido(con)
    antes = foto(con)

    def falla(*a, **k):
        raise RuntimeError("sin bandeja")
    monkeypatch.setattr(eventos, "emitir", falla)
    with pytest.raises(RuntimeError):
        sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    assert foto(con) == antes
    monkeypatch.undo()
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    antes = foto(con)
    monkeypatch.setattr(eventos, "emitir", falla)
    with pytest.raises(RuntimeError):
        sv.contestar(con, 1, TIENDA, True)
    assert foto(con) == antes


def test_con_el_folio_ocupado_usa_r_n_2(con):
    lo_pedido(con)
    sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
    pedido(con, [("X", 1, 1, 0, 0)], estado="PENDIENTE", folio="R-1")
    _, nuevo = sv.contestar(con, 1, TIENDA, True)
    assert con.execute("SELECT folio FROM pedidos WHERE id=?", (nuevo,)).fetchone()[0] == "R-1-2"


def _demo(con, hace=DIA):
    t = tienda(con, DEMO, "5500000006", "Tienda demo")
    pedido(con, [("Refresco", 10, 1, 0, 0)], proveedor=DEMO, t=t, repartidor=DEMOSTRADOR, hace=hace)
    return t


def test_en_la_demo_se_puede_preguntar_otra_vez_solo_si_ya_contesto_y_el_pedido_es_de_esa_persona(con):
    t = _demo(con)
    assert sv.preguntar(con, t, DEMOSTRADOR, MAXIMO) == "ENVIADO"
    assert sv.preguntar(con, t, DEMOSTRADOR, MAXIMO) == "ESPERA"
    with pytest.raises(c.SinPermiso):
        sv.contestar(con, 1, OTRO_DEMO, True)
    resultado, nuevo = sv.contestar(con, 1, DEMOSTRADOR, True)
    assert resultado == "SI"
    p = con.execute("SELECT repartidor_id, estado FROM pedidos WHERE id=?", (nuevo,)).fetchone()
    assert tuple(p) == (DEMOSTRADOR, "PENDIENTE")
    assert sv.preguntar(con, t, DEMOSTRADOR, MAXIMO) == "ENVIADO"


def test_en_la_demo_sin_cupo_el_si_falla_y_la_pregunta_sigue_sin_respuesta(con):
    t = _demo(con)
    sv.preguntar(con, t, DEMOSTRADOR, MAXIMO)
    for n in range(demo.MAX_PEDIDOS_DEMO):
        pedido(con, [("A", 1, 1, 0, 0)], proveedor=DEMO, t=t, repartidor=DEMOSTRADOR, hace=3600)
    antes = foto(con)
    with pytest.raises(demo.LimiteDemo):
        sv.contestar(con, 1, DEMOSTRADOR, True)
    assert foto(con) == antes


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
    for t in hilos:
        t.start()
    for t in hilos:
        t.join()
    assert not errores, errores
    return resultados


def _limpiar(con):
    con.execute("DELETE FROM eventos")
    con.execute("DELETE FROM recordatorios")
    con.execute("DELETE FROM pedido_lineas WHERE pedido_id IN (SELECT id FROM pedidos WHERE folio LIKE 'R-%')")
    con.execute("DELETE FROM pedidos WHERE folio LIKE 'R-%'")


def _contar(con, tabla, donde="1"):
    return con.execute(f"SELECT COUNT(*) FROM {tabla} WHERE {donde}").fetchone()[0]


def test_carrera_de_dos_preguntas_deja_una_fila_y_un_aviso(con):
    lo_pedido(con)
    ruta = con.execute("PRAGMA database_list").fetchone()["file"]
    for _ in range(20):
        _limpiar(con)
        resultados = _en_dos_hilos(ruta, lambda c2, i: sv.preguntar(c2, tienda(c2), PROVEEDOR, MAXIMO))
        assert sorted(resultados) == ["ENVIADO", "ESPERA"]
        assert _contar(con, "recordatorios") == 1 and _contar(con, "eventos") == 1


def test_carrera_de_dos_si_deja_un_pedido_y_un_aviso(con):
    lo_pedido(con)
    ruta = con.execute("PRAGMA database_list").fetchone()["file"]
    for _ in range(20):
        _limpiar(con)
        sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
        resultados = _en_dos_hilos(ruta, lambda c2, i: sv.contestar(c2, 1, TIENDA, True))
        assert sorted(r[0] for r in resultados) == ["SI", "YA_SI"] and resultados[0][1] == resultados[1][1]
        assert _contar(con, "pedidos", "folio LIKE 'R-%'") == 1
        assert _contar(con, "eventos", "pedido_id=%d" % resultados[0][1]) == 1


def test_carrera_de_un_si_contra_un_no_guarda_una_respuesta_que_coincide(con):
    lo_pedido(con)
    ruta = con.execute("PRAGMA database_list").fetchone()["file"]
    for _ in range(20):
        _limpiar(con)
        sv.preguntar(con, tienda(con), PROVEEDOR, MAXIMO)
        resultados = _en_dos_hilos(ruta, lambda c2, i: sv.contestar(c2, 1, TIENDA, i == 0))
        r = con.execute("SELECT respuesta, pedido_nuevo_id FROM recordatorios").fetchone()
        pedidos_r = _contar(con, "pedidos", "folio LIKE 'R-%'")
        if r["respuesta"] == "SI":
            assert pedidos_r == 1 and resultados[0][0] == "SI" and resultados[1] == ("YA_SI", r["pedido_nuevo_id"])
        else:
            assert (r["respuesta"], pedidos_r) == ("NO", 0) and resultados == [("YA_NO", None), ("NO", None)]
