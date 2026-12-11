import pytest

from chekalo import eventos
from chekalo.contrato import TipoEvento
from chekalo.db import transaccion
from tests.compartido.semillas import sembrar_pedido


class FallaDePrueba(Exception):
    pass


class Reloj:
    def __init__(self, t=1_800_000_000):
        self.t = t

    def __call__(self):
        return self.t


def test_aviso_de_transaccion_fallida_no_se_guarda(con):
    reloj = Reloj()
    with pytest.raises(FallaDePrueba):
        with transaccion(con):
            eventos.emitir(con, TipoEvento.COBRO_VENCIDO, reloj=reloj)
            assert con.execute("SELECT COUNT(*) FROM eventos").fetchone()[0] == 1
            raise FallaDePrueba("falla después de emitir")
    assert eventos.pendientes(con, reloj=reloj) == []
    assert con.execute("SELECT COUNT(*) FROM eventos").fetchone()[0] == 0


def test_emitir_fuera_de_transaccion_falla(con):
    with pytest.raises(RuntimeError, match="transacción"):
        eventos.emitir(con, TipoEvento.COBRO_VENCIDO)


def test_emitir_y_leer_pendientes_con_datos(ruta_bd, con):
    s = sembrar_pedido(ruta_bd, "ACEPTADO")
    reloj = Reloj()
    with transaccion(con):
        eid = eventos.emitir(con, TipoEvento.COBRO_PAGADO, pedido_id=s.pedido_id,
                             tienda_id=s.tienda_id, datos={"tardio": False, "no_aprobar_otro": True},
                             reloj=reloj)
    [e] = eventos.pendientes(con, reloj=reloj)
    assert (e.id, e.tipo, e.pedido_id, e.tienda_id) == (eid, TipoEvento.COBRO_PAGADO,
                                                        s.pedido_id, s.tienda_id)
    assert e.datos == {"tardio": False, "no_aprobar_otro": True}


def test_entregado_ya_no_sale(con):
    reloj = Reloj()
    with transaccion(con):
        eid = eventos.emitir(con, TipoEvento.COBRO_VENCIDO, reloj=reloj)
    with transaccion(con):
        eventos.marcar_entregado(con, eid, reloj=reloj)
    assert eventos.pendientes(con, reloj=reloj) == []


def test_marcar_fallo_reintenta_a_10s_60s_300s_y_luego_se_detiene(con):
    reloj = Reloj()
    with transaccion(con):
        eid = eventos.emitir(con, TipoEvento.COBRO_VENCIDO, reloj=reloj)

    for espera in (10, 60, 300):
        assert [e.id for e in eventos.pendientes(con, reloj=reloj)] == [eid]
        with transaccion(con):
            eventos.marcar_fallo(con, eid, "sin red", reloj=reloj)
        reloj.t += espera - 1
        assert eventos.pendientes(con, reloj=reloj) == [], f"salió antes de {espera} s"
        reloj.t += 1
    assert [e.id for e in eventos.pendientes(con, reloj=reloj)] == [eid]

    with transaccion(con):
        eventos.marcar_fallo(con, eid, "sin red", reloj=reloj)
    reloj.t += 10_000
    assert eventos.pendientes(con, reloj=reloj) == []
    fila = con.execute("SELECT intentos, ultimo_error FROM eventos WHERE id=?", (eid,)).fetchone()
    assert tuple(fila) == (4, "sin red")


def test_marcar_sobre_evento_inexistente_falla(con):
    with pytest.raises(LookupError):
        with transaccion(con):
            eventos.marcar_entregado(con, 999)
    with pytest.raises(LookupError):
        with transaccion(con):
            eventos.marcar_fallo(con, 999, "x")


def test_fila_ilegible_se_aparta_y_no_bloquea_a_las_demas(con, caplog):
    reloj = Reloj()
    ahora = reloj()
    con.execute("INSERT INTO eventos (tipo, datos, creado_en, proximo_intento_en) VALUES (?,?,?,?)",
                ("TIPO_QUE_NO_EXISTE", "{}", ahora, ahora))
    con.execute("INSERT INTO eventos (tipo, datos, creado_en, proximo_intento_en) VALUES (?,?,?,?)",
                ("COBRO_VENCIDO", "{no es json", ahora, ahora))
    with transaccion(con):
        bueno = eventos.emitir(con, TipoEvento.COBRO_PAGADO, reloj=reloj)
    with caplog.at_level("WARNING", logger="chekalo.eventos"):
        assert [e.id for e in eventos.pendientes(con, reloj=reloj)] == [bueno]
    assert caplog.text.count("ilegible") == 2
    filas = con.execute("SELECT ultimo_error FROM eventos WHERE id < ? ORDER BY id", (bueno,)).fetchall()
    assert all(f[0] and f[0].startswith("ilegible") for f in filas)
    assert [e.id for e in eventos.pendientes(con, reloj=reloj)] == [bueno]


def test_abandonar_un_aviso_deja_un_warning_sin_datos(con, caplog):
    reloj = Reloj()
    with transaccion(con):
        eid = eventos.emitir(con, TipoEvento.COBRO_VENCIDO, datos={"nombre": "Ana Pérez"}, reloj=reloj)
    with caplog.at_level("WARNING", logger="chekalo.eventos"):
        for _ in range(eventos.MAX_INTENTOS - 1):
            with transaccion(con):
                eventos.marcar_fallo(con, eid, "sin red", reloj=reloj)
        assert caplog.records == []
        with transaccion(con):
            eventos.marcar_fallo(con, eid, "sin red", reloj=reloj)
    [r] = caplog.records
    assert str(eid) in r.getMessage() and "COBRO_VENCIDO" in r.getMessage()
    assert "Ana" not in r.getMessage()
