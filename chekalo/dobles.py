"""Doble de ServicioCobros. Solo para pruebas y desarrollo local; nunca llama a Pey."""
from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from chekalo import contrato as c
from chekalo import eventos
from chekalo.db import conectar, transaccion

VIVOS = ("CREADO", "ENVIADO", "INCIERTO")


class CobrosFalsos:
    def __init__(self, ruta_bd: str, *, resultado: c.EstadoCobro = c.EstadoCobro.ENVIADO,
                 error: Optional[c.ErrorCheKalo] = None,
                 reloj: Callable[[], int] = lambda: int(time.time())) -> None:
        self.ruta_bd, self.resultado, self.error, self.reloj = ruta_bd, resultado, error, reloj
        self.envios = 0  # cuántos cobros habrían salido

    async def cobrar_pedido(self, pedido_id: int, solicitado_por: int) -> c.Cobro:
        con = conectar(self.ruta_bd)
        try:
            p = con.execute("SELECT * FROM pedidos WHERE id=?", (pedido_id,)).fetchone()
            if p is not None and p["estado"] == "PAGADO":
                raise c.PedidoYaPagado(str(pedido_id))
            if p is None or p["estado"] != "ACEPTADO":
                raise c.PedidoNoCobrable(str(pedido_id))
            t = self._tienda_cobrable(con, p["tienda_id"], solicitado_por)
            if t["verificada_en"] is None and not t["es_demo"]:
                raise c.TiendaSinVerificar(str(p["tienda_id"]))
            return self._crear(con, "PEDIDO", p["tienda_id"], pedido_id,
                               p["total_centavos"], solicitado_por)
        finally:
            con.close()

    async def verificar_tienda(self, tienda_id: int, solicitado_por: int) -> c.Cobro:
        con = conectar(self.ruta_bd)
        try:
            t = self._tienda_cobrable(con, tienda_id, solicitado_por)
            if t["verificada_en"] is not None:
                raise c.TiendaYaVerificada(str(tienda_id))
            return self._crear(con, "VERIFICACION", tienda_id, None, 1, solicitado_por)
        finally:
            con.close()

    def ultimo_cobro(self, pedido_id: int) -> Optional[c.Cobro]:
        con = conectar(self.ruta_bd)
        try:
            f = con.execute("SELECT * FROM cobros WHERE pedido_id=? ORDER BY intento DESC LIMIT 1",
                            (pedido_id,)).fetchone()
            return a_cobro(f) if f else None
        finally:
            con.close()

    def simular_pago(self, cobro_id: int) -> None:
        con, ahora = conectar(self.ruta_bd), self.reloj()
        try:
            with transaccion(con):
                f = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
                if f["estado"] == "PAGADO":
                    return  # aviso repetido: sin efectos
                con.execute("UPDATE cobros SET estado='PAGADO', pagado_en=?, actualizado_en=? WHERE id=?",
                            (ahora, ahora, cobro_id))
                if f["tipo"] == "VERIFICACION":
                    con.execute("UPDATE tiendas SET verificada_en=? WHERE id=?", (ahora, f["tienda_id"]))
                    eventos.emitir(con, c.TipoEvento.VERIFICACION_PAGADA,
                                   tienda_id=f["tienda_id"], cobro_id=cobro_id)
                    return
                p = con.execute("SELECT estado FROM pedidos WHERE id=?", (f["pedido_id"],)).fetchone()
                if p["estado"] == "PAGADO":
                    eventos.emitir(con, c.TipoEvento.PAGO_DUPLICADO, pedido_id=f["pedido_id"],
                                   tienda_id=f["tienda_id"], cobro_id=cobro_id,
                                   datos={"monto_centavos": f["monto_centavos"]})
                    return
                con.execute("UPDATE pedidos SET estado='PAGADO', actualizado_en=? WHERE id=?",
                            (ahora, f["pedido_id"]))
                eventos.emitir(con, c.TipoEvento.COBRO_PAGADO, pedido_id=f["pedido_id"],
                               tienda_id=f["tienda_id"], cobro_id=cobro_id,
                               datos={"tardio": f["estado"] == "VENCIDO", "no_aprobar_otro": False})
        finally:
            con.close()

    def simular_vencimiento(self, cobro_id: int) -> None:
        con, ahora = conectar(self.ruta_bd), self.reloj()
        try:
            with transaccion(con):
                f = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
                con.execute("UPDATE cobros SET estado='VENCIDO', actualizado_en=? WHERE id=?",
                            (ahora, cobro_id))
                tipo = (c.TipoEvento.COBRO_VENCIDO if f["tipo"] == "PEDIDO"
                        else c.TipoEvento.VERIFICACION_VENCIDA)
                eventos.emitir(con, tipo, pedido_id=f["pedido_id"],
                               tienda_id=f["tienda_id"], cobro_id=cobro_id)
        finally:
            con.close()

    def _tienda_cobrable(self, con, tienda_id: int, solicitado_por: int):
        t = con.execute(
            "SELECT t.*, p.es_demo, p.usa_cuenta_de_llave, p.pey_bank_account_id"
            " FROM tiendas t JOIN proveedores p ON p.id = t.proveedor_id"
            " JOIN usuarios u ON u.telefono = t.telefono"
            " WHERE t.id=? AND u.telegram_user_id=?", (tienda_id, solicitado_por)).fetchone()
        if t is None:
            raise c.SinPermiso(str(tienda_id))
        if t["acepto_cobros_en"] is None:
            raise c.TiendaSinConsentimiento(str(tienda_id))
        if not t["usa_cuenta_de_llave"] and t["pey_bank_account_id"] is None:
            raise c.CuentaNoLista(str(tienda_id))
        return t

    def _crear(self, con, tipo: str, tienda_id: int, pedido_id: Optional[int],
               monto: int, solicitado_por: int) -> c.Cobro:
        if self.error is not None:
            raise self.error
        ahora = self.reloj()
        with transaccion(con):
            previos = con.execute(
                "SELECT * FROM cobros WHERE tipo=? AND tienda_id=? AND pedido_id IS ? ORDER BY id",
                (tipo, tienda_id, pedido_id)).fetchall()
            for f in previos:
                if f["estado"] in VIVOS:
                    return a_cobro(f)
            cobro_id = con.execute(
                "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
                " monto_centavos, num_ref, estado, pey_transaction_id, vence_en, creado_en,"
                " actualizado_en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), tipo, tienda_id, pedido_id, solicitado_por, len(previos) + 1,
                 monto, "1000001", self.resultado.value,
                 f"FALSO-{uuid.uuid4()}" if self.resultado is c.EstadoCobro.ENVIADO else None,
                 ahora + 360, ahora, ahora)).lastrowid
            if self.resultado is not c.EstadoCobro.FALLIDO:
                self.envios += 1
            return a_cobro(con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone())


def a_cobro(f) -> c.Cobro:
    return c.Cobro(id=f["id"], tipo=c.TipoCobro(f["tipo"]), tienda_id=f["tienda_id"],
                   pedido_id=f["pedido_id"], intento=f["intento"],
                   monto_centavos=f["monto_centavos"], estado=c.EstadoCobro(f["estado"]),
                   vence_en=f["vence_en"], pagado_en=f["pagado_en"],
                   error_codigo=f["error_codigo"])
