import re

import pytest
from fastapi.testclient import TestClient

from chekalo import db
from chekalo.app import crear_app
from tests.compartido.semillas import AHORA, sembrar_pedido

CLAVE = "0b9f5c1e-6d0a-4a57-9c3e-2f6b1d8a7c44"
PAGADO_EN = AHORA + 5
CABECERAS = {"cache-control": "no-store", "x-robots-tag": "noindex"}


def sembrar_cobro(ruta, estado, *, tipo="PEDIDO", es_demo=True, rastreo=None, lineas=None):
    """Pedido con líneas a medida y un cobro `estado` con CLAVE. Las líneas se ajustan en PENDIENTE."""
    s = sembrar_pedido(ruta, "PENDIENTE", es_demo=es_demo)
    con = db.conectar(ruta)
    try:
        with db.transaccion(con):
            con.execute("DELETE FROM pedido_lineas WHERE pedido_id=?", (s.pedido_id,))
            for art, cant, precio, falta, dan in lineas or [("Refresco", 10, 1, 2, 0), ("Galleta", 3, 3, 0, 1)]:
                con.execute("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos,"
                            " faltante, danada) VALUES (?,?,?,?,?,?)", (s.pedido_id, art, cant, precio, falta, dan))
            con.execute("UPDATE pedidos SET estado='ACEPTADO', total_centavos=16 WHERE id=?", (s.pedido_id,))
            transaccion = "PEYTX-SECRETO-77" if estado in ("PAGADO", "ENVIADO") else None
            cobro = con.execute(
                "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento, monto_centavos,"
                " num_ref, estado, pey_transaction_id, vence_en, pagado_en, creado_en, actualizado_en)"
                " VALUES (?,?,?,?,?,1,16,'1000001',?,?,?,?,?,?)",
                (CLAVE, tipo, s.tienda_id, s.pedido_id if tipo == "PEDIDO" else None, s.usuario_id, estado,
                 transaccion, AHORA + 360, PAGADO_EN if estado == "PAGADO" else None, AHORA, AHORA)).lastrowid
            if rastreo:
                con.execute("INSERT INTO cobros_rastreo (cobro_id, clave_rastreo) VALUES (?,?)", (cobro, rastreo))
            con.execute("UPDATE proveedores SET nombre='cheKalo demo' WHERE id=(SELECT proveedor_id FROM pedidos WHERE id=?)",
                        (s.pedido_id,))
            con.execute("UPDATE tiendas SET nombre='Abarrotes Doña Lupita' WHERE id=?", (s.tienda_id,))
            con.execute("UPDATE pedidos SET folio=? WHERE id=?",
                        (f"DEMO-{s.usuario_id}-1" if es_demo else "F-REAL-9", s.pedido_id))
    finally:
        con.close()
    return s


def pedir(ruta, clave=CLAVE):
    with TestClient(crear_app({"RUTA_BD": ruta})) as cliente:
        return cliente.get(f"/api/publico/comprobante/{clave}")


def test_json_exacto_con_faltantes_y_danados(tmp_path):
    ruta = str(tmp_path / "c.db")
    sembrar_cobro(ruta, "PAGADO", rastreo="0192191042")
    r = pedir(ruta)
    assert r.status_code == 200
    assert r.json() == {
        "proveedor": "cheKalo demo", "folio": "Demo", "es_demo": True,
        "lineas": [
            {"articulo": "Refresco", "pedido": 10, "llego": 8, "faltante": 2, "danada": 0, "importe_centavos": 8},
            {"articulo": "Galleta", "pedido": 3, "llego": 2, "faltante": 0, "danada": 1, "importe_centavos": 6},
        ],
        "pedido_centavos": 19, "pagado_centavos": 16, "pagado_en": PAGADO_EN, "clave_rastreo": "0192191042"}
    for nombre, valor in CABECERAS.items():
        assert r.headers[nombre] == valor


def test_sin_clave_de_rastreo_es_null(tmp_path):
    ruta = str(tmp_path / "c.db")
    sembrar_cobro(ruta, "PAGADO")
    assert pedir(ruta).json()["clave_rastreo"] is None


def test_pedido_real_muestra_su_folio(tmp_path):
    ruta = str(tmp_path / "c.db")
    sembrar_cobro(ruta, "PAGADO", es_demo=False)
    cuerpo = pedir(ruta).json()
    assert (cuerpo["folio"], cuerpo["es_demo"]) == ("F-REAL-9", False)


@pytest.mark.parametrize("estado,tipo", [
    ("ENVIADO", "PEDIDO"), ("INCIERTO", "PEDIDO"), ("VENCIDO", "PEDIDO"), ("PAGADO", "VERIFICACION")])
def test_lo_que_no_es_un_pedido_pagado_da_el_mismo_404(tmp_path, estado, tipo):
    ruta = str(tmp_path / "c.db")
    sembrar_cobro(ruta, estado, tipo=tipo)
    inexistente = pedir(ruta, "no-existe")
    r = pedir(ruta)
    assert r.status_code == 404
    assert inexistente.status_code == 404
    assert r.content == inexistente.content
    assert r.headers.get("cache-control") == "no-store"


def test_privacidad_ningun_dato_personal_en_la_respuesta(tmp_path):
    ruta = str(tmp_path / "c.db")
    s = sembrar_cobro(ruta, "PAGADO", rastreo="0192191042")
    con = db.conectar(ruta)
    telefono = con.execute("SELECT telefono FROM tiendas WHERE id=?", (s.tienda_id,)).fetchone()[0]
    con.close()
    texto = pedir(ruta).text
    assert telefono not in texto
    assert "Usuario 1000" not in texto
    assert "Abarrotes Doña Lupita" not in texto and "Abarrotes Do\\u00f1a Lupita" not in texto
    assert "PEYTX-SECRETO-77" not in texto
    assert "DEMO-" not in texto
    assert not re.search(rf"\b{s.usuario_id}\b", texto)
