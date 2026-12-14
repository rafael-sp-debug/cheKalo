"""Máquina de estados del pedido y sus permisos. La transición ACEPTADO -> PAGADO es de cobros (A)."""
from __future__ import annotations

import time
from dataclasses import dataclass

from chekalo import eventos
from chekalo.contrato import ErrorCheKalo, EstadoPedido, MontoNoPermitido, SinPermiso, TipoEvento
from chekalo.db import transaccion
from chekalo.pedidos.accesos import es_tienda, guardar_consentimiento
from chekalo.pedidos.calculo import total_centavos
from chekalo.pedidos.excel import PedidoExcel

CANCELABLES = {"PENDIENTE", "EN_AJUSTE", "POR_ACEPTAR", "OBJETADO"}
MAX_MOTIVO = 500


class TransicionInvalida(ErrorCheKalo):
    codigo = "TRANSICION_INVALIDA"


class VersionObsoleta(ErrorCheKalo):
    """El botón es de una versión vieja del pedido."""
    codigo = "VERSION_OBSOLETA"


class CapturaInvalida(ErrorCheKalo):
    codigo = "CAPTURA_INVALIDA"


@dataclass(frozen=True)
class Ajuste:
    """Valores finales de una línea, no incrementos: repetir el mismo ajuste no cambia nada."""
    linea_id: int
    faltante: int
    danada: int


def importar(con, proveedor_id: int, pedidos: list[PedidoExcel]) -> list[int]:
    """Guarda los pedidos del Excel en PENDIENTE. Todo o nada."""
    if not pedidos:
        raise CapturaInvalida("no hay pedidos")
    ahora = int(time.time())
    folios = [p.folio for p in pedidos]
    ids = []
    with transaccion(con):
        repetidos = {f for (f,) in con.execute(
            f"SELECT folio FROM pedidos WHERE proveedor_id=? AND estado<>'CANCELADO'"
            f" AND folio IN ({','.join('?' * len(folios))})", (proveedor_id, *folios))}
        if repetidos:
            raise CapturaInvalida("Ya existen los pedidos: " + ", ".join(f for f in folios if f in repetidos))
        for p in pedidos:
            tienda = con.execute("SELECT id FROM tiendas WHERE proveedor_id=? AND telefono=?",
                                 (proveedor_id, p.telefono)).fetchone()
            tienda_id = tienda[0] if tienda else con.execute(
                "INSERT INTO tiendas (proveedor_id, nombre, telefono) VALUES (?,?,?)",
                (proveedor_id, p.tienda, p.telefono)).lastrowid
            pedido_id = con.execute(
                "INSERT INTO pedidos (proveedor_id, tienda_id, folio, creado_en, actualizado_en)"
                " VALUES (?,?,?,?,?)", (proveedor_id, tienda_id, p.folio, ahora, ahora)).lastrowid
            con.executemany(
                "INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos) VALUES (?,?,?,?)",
                [(pedido_id, l.articulo, l.cantidad, l.precio_centavos) for l in p.lineas])
            ids.append(pedido_id)
    return ids


def abrir_entrega(con, pedido_id: int, usuario_id: int) -> int:
    """Devuelve la version vigente, que llevan los botones."""
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_repartidor(con, p, usuario_id)
        _exigir(p, {"PENDIENTE"})
        return _cambiar(con, p, "EN_AJUSTE")


def ajustar(con, pedido_id: int, usuario_id: int, version: int, ajustes: list[Ajuste]) -> int:
    """Devuelve la nueva version."""
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_repartidor(con, p, usuario_id)
        _exigir(p, {"EN_AJUSTE"}, version)
        cantidades = dict(con.execute("SELECT id, cantidad FROM pedido_lineas WHERE pedido_id=?",
                                      (pedido_id,)).fetchall())
        _validar(ajustes, cantidades)
        con.executemany("UPDATE pedido_lineas SET faltante=?, danada=? WHERE id=?",
                        [(a.faltante, a.danada, a.linea_id) for a in ajustes])
        return _cambiar(con, p, "EN_AJUSTE", sube_version=True)


def agregar_evidencia(con, pedido_id: int, usuario_id: int, file_id: str) -> None:
    if not file_id:
        raise CapturaInvalida("foto sin file_id")
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_repartidor(con, p, usuario_id)
        _exigir(p, {"EN_AJUSTE"})
        con.execute("INSERT INTO evidencias (pedido_id, telegram_file_id, subida_por, creado_en)"
                    " VALUES (?,?,?,?)", (pedido_id, file_id, usuario_id, int(time.time())))


def confirmar(con, pedido_id: int, usuario_id: int, version: int, maximo_centavos: int) -> EstadoPedido:
    """Con total 0 cancela sin avisar a la tienda. Arriba de `maximo_centavos`: MontoNoPermitido."""
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_repartidor(con, p, usuario_id)
        _exigir(p, {"EN_AJUSTE"}, version)
        total = total_centavos(con.execute(
            "SELECT cantidad, precio_centavos, faltante, danada FROM pedido_lineas WHERE pedido_id=?",
            (pedido_id,)))
        if total == 0:
            _cambiar(con, p, "CANCELADO")
            return EstadoPedido.CANCELADO
        if total > maximo_centavos:
            raise MontoNoPermitido(f"pedido {pedido_id}: {total} centavos, máximo {maximo_centavos}")
        _cambiar(con, p, "POR_ACEPTAR", total_centavos=total)
        eventos.emitir(con, TipoEvento.PEDIDO_POR_ACEPTAR, pedido_id=pedido_id,
                       tienda_id=p["tienda_id"], datos={"version": p["version"]})
        return EstadoPedido.POR_ACEPTAR


def aceptar(con, pedido_id: int, usuario_id: int, version: int) -> None:
    """La tienda acepta el desglose; guarda también su consentimiento para recibir el cobro."""
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_tienda(con, p, usuario_id)
        _exigir(p, {"POR_ACEPTAR"}, version)
        _cambiar(con, p, "ACEPTADO")
        guardar_consentimiento(con, p["tienda_id"], int(time.time()))


def objetar(con, pedido_id: int, usuario_id: int, version: int, motivo: str) -> None:
    motivo = " ".join(motivo.split())
    if not motivo or len(motivo) > MAX_MOTIVO:
        raise CapturaInvalida(f"el motivo debe tener de 1 a {MAX_MOTIVO} caracteres")
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_tienda(con, p, usuario_id)
        _exigir(p, {"POR_ACEPTAR"}, version)
        _cambiar(con, p, "OBJETADO", objecion=motivo)
        eventos.emitir(con, TipoEvento.PEDIDO_OBJETADO, pedido_id=pedido_id,
                       tienda_id=p["tienda_id"], datos={"version": p["version"]})


def reabrir(con, pedido_id: int, usuario_id: int) -> int:
    """Vuelve a EN_AJUSTE conservando la objeción. Devuelve la nueva version."""
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_repartidor(con, p, usuario_id)
        _exigir(p, {"OBJETADO"})
        return _cambiar(con, p, "EN_AJUSTE", sube_version=True)


def cancelar(con, pedido_id: int, usuario_id: int) -> None:
    with transaccion(con):
        p = _pedido(con, pedido_id)
        if not _es_miembro(con, p, usuario_id, ("PROVEEDOR",)):
            raise SinPermiso(f"usuario {usuario_id} no es proveedor del pedido {pedido_id}")
        _exigir(p, CANCELABLES)
        _cambiar(con, p, "CANCELADO")


def exigir_acceso(con, pedido_id: int, usuario_id: int, estados: set[str] | None = None,
                  version: int | None = None):
    """Para mostrar un pedido o validar un botón: quien lo reparte o la tienda. Devuelve la fila."""
    p = _pedido(con, pedido_id)
    try:
        _exigir_repartidor(con, p, usuario_id)
    except SinPermiso:
        _exigir_tienda(con, p, usuario_id)
    if estados is not None:
        _exigir(p, estados, version)
    return p


def _pedido(con, pedido_id: int):
    p = con.execute("SELECT * FROM pedidos WHERE id=?", (pedido_id,)).fetchone()
    if p is None:
        raise SinPermiso(f"pedido {pedido_id}")  # no se distingue de uno ajeno
    return p


def _es_miembro(con, p, usuario_id: int, roles: tuple[str, ...]) -> bool:
    return con.execute(
        f"SELECT 1 FROM miembros WHERE proveedor_id=? AND telegram_user_id=?"
        f" AND rol IN ({','.join('?' * len(roles))})", (p["proveedor_id"], usuario_id, *roles)
    ).fetchone() is not None


def _exigir_repartidor(con, p, usuario_id: int) -> None:
    """Quien esté en repartidor_id; si es NULL, cualquier REPARTIDOR o PROVEEDOR del proveedor."""
    if p["repartidor_id"] is not None:
        puede = p["repartidor_id"] == usuario_id
    else:
        puede = _es_miembro(con, p, usuario_id, ("REPARTIDOR", "PROVEEDOR"))
    if not puede:
        raise SinPermiso(f"usuario {usuario_id} no reparte el pedido {p['id']}")


def _exigir_tienda(con, p, usuario_id: int) -> None:
    if not es_tienda(con, p["tienda_id"], usuario_id):
        raise SinPermiso(f"usuario {usuario_id} no es la tienda del pedido {p['id']}")


def _exigir(p, estados: set[str], version: int | None = None) -> None:
    if p["estado"] not in estados:
        raise TransicionInvalida(f"pedido {p['id']} está {p['estado']}")
    if version is not None and version != p["version"]:
        raise VersionObsoleta(f"pedido {p['id']}: versión {version}, vigente {p['version']}")


def _cambiar(con, p, estado: str, *, sube_version: bool = False, **columnas) -> int:
    """UPDATE condicionado por estado y version. Devuelve la version resultante."""
    asignaciones = "".join(f", {c}=?" for c in columnas)  # nombres fijos del código, nunca del usuario
    if con.execute(
            f"UPDATE pedidos SET estado=?, actualizado_en=?, version=version+?{asignaciones}"
            f" WHERE id=? AND estado=? AND version=?",
            (estado, int(time.time()), int(sube_version), *columnas.values(),
             p["id"], p["estado"], p["version"])).rowcount != 1:
        raise TransicionInvalida(f"pedido {p['id']} cambió mientras se leía")
    return p["version"] + sube_version


def _validar(ajustes: list[Ajuste], cantidades: dict[int, int]) -> None:
    if not ajustes:
        raise CapturaInvalida("sin ajustes")
    vistos = set()
    for a in ajustes:
        if a.linea_id not in cantidades or a.linea_id in vistos:
            raise CapturaInvalida(f"línea {a.linea_id} no es de este pedido o está repetida")
        vistos.add(a.linea_id)
        if any(type(v) is not int or v < 0 for v in (a.faltante, a.danada)):
            raise CapturaInvalida(f"línea {a.linea_id}: faltante y dañada deben ser enteros de 0 o más")
        if a.faltante + a.danada > cantidades[a.linea_id]:
            raise CapturaInvalida(f"línea {a.linea_id}: faltante y dañada suman más que lo pedido")
