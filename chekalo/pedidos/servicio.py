"""Máquina de estados del pedido y sus permisos. La transición ACEPTADO -> PAGADO es de cobros (A)."""
from __future__ import annotations

import itertools
import json
import time
from dataclasses import dataclass

from chekalo import eventos
from chekalo.contrato import ErrorCheKalo, EstadoPedido, MontoNoPermitido, SinPermiso, TipoEvento
from chekalo.db import transaccion
from chekalo.pedidos import demo, historial
from chekalo.pedidos.accesos import es_tienda, guardar_consentimiento
from chekalo.pedidos.calculo import total_centavos
from chekalo.pedidos.excel import PedidoExcel

CANCELABLES = {"PENDIENTE", "EN_AJUSTE", "POR_ACEPTAR", "OBJETADO"}
MAX_MOTIVO = 500
MAX_COMENTARIO = 300
ESPERA_S = 7 * 24 * 3600  # entre una pregunta y otra a la misma tienda, y lo que dura una pregunta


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


def pedir_faltantes(con, pedido_id: int, usuario_id: int) -> tuple[int, bool]:
    """La tienda vuelve a pedir lo que faltó o llegó dañado. Devuelve (pedido nuevo, si se creó ahora)."""
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_tienda(con, p, usuario_id)
        _exigir(p, {"PAGADO"})
        previo = con.execute("SELECT pedido_nuevo_id FROM pedidos_faltantes WHERE pedido_id=?",
                             (pedido_id,)).fetchone()
        if previo:
            return previo[0], False
        piezas = con.execute(
            "SELECT articulo, faltante + danada, precio_centavos FROM pedido_lineas"
            " WHERE pedido_id=? AND faltante + danada > 0 ORDER BY id", (pedido_id,)).fetchall()
        if not piezas:
            raise TransicionInvalida(f"pedido {pedido_id}: no faltó nada")
        ahora = int(time.time())
        if con.execute("SELECT es_demo FROM proveedores WHERE id=?", (p["proveedor_id"],)).fetchone()[0]:
            telefono = con.execute("SELECT telefono FROM tiendas WHERE id=?", (p["tienda_id"],)).fetchone()[0]
            demo.exigir_cupo(con, p["proveedor_id"], p["repartidor_id"], telefono, ahora)
        folios = (f"{p['folio']}-F" + (str(n) if n > 1 else "") for n in itertools.count(1))
        nuevo = _crear_pedido(con, p["proveedor_id"], p["tienda_id"], p["repartidor_id"], folios, piezas, ahora)
        con.execute("INSERT INTO pedidos_faltantes (pedido_id, pedido_nuevo_id, creado_en) VALUES (?,?,?)",
                    (pedido_id, nuevo, ahora))
        _avisar(con, "FALTANTES", nuevo, p["tienda_id"])
        return nuevo, True


def _crear_pedido(con, proveedor_id: int, tienda_id: int, repartidor_id: int | None, folios, piezas,
                  ahora: int) -> int:
    """PENDIENTE con el primer folio libre de `folios`. `piezas`: (artículo, cantidad, precio_centavos)."""
    folio = next(f for f in folios if not con.execute(
        "SELECT 1 FROM pedidos WHERE proveedor_id=? AND folio=? AND estado<>'CANCELADO'",
        (proveedor_id, f)).fetchone())
    nuevo = con.execute(
        "INSERT INTO pedidos (proveedor_id, tienda_id, folio, repartidor_id, creado_en, actualizado_en)"
        " VALUES (?,?,?,?,?,?)", (proveedor_id, tienda_id, folio, repartidor_id, ahora, ahora)).lastrowid
    con.executemany("INSERT INTO pedido_lineas (pedido_id, articulo, cantidad, precio_centavos) VALUES (?,?,?,?)",
                    [(nuevo, *pieza) for pieza in piezas])
    return nuevo


def leer_recordatorio(con, recordatorio_id: int) -> dict | None:
    """La pregunta con sus piezas, la tienda y el proveedor. No revisa permisos."""
    r = con.execute(
        "SELECT r.*, t.nombre AS tienda, t.proveedor_id, t.telefono, pr.nombre AS proveedor, pr.es_demo"
        " FROM recordatorios r JOIN tiendas t ON t.id = r.tienda_id JOIN proveedores pr ON pr.id = t.proveedor_id"
        " WHERE r.id=?", (recordatorio_id,)).fetchone()
    if r is None:
        return None
    ids = json.loads(r["lineas"])
    piezas = [dict(l) for l in con.execute(
        f"SELECT articulo, cantidad, precio_centavos FROM pedido_lineas WHERE id IN ({','.join('?' * len(ids))})"
        " ORDER BY id", ids)]
    return {**dict(r), "piezas": piezas}


def preguntar(con, tienda_id: int, usuario_id: int, maximo_centavos: int) -> str:
    """El proveedor le pregunta a su tienda si quiere lo mismo. ENVIADO, SIN_BOT, ESPERA o SIN_PIEZAS."""
    with transaccion(con):
        t = historial.exigir_tienda_de(con, tienda_id, usuario_id)
        if con.execute("SELECT 1 FROM usuarios WHERE telefono=?", (t["telefono"],)).fetchone() is None:
            return "SIN_BOT"
        ahora = int(time.time())
        ultima = con.execute("SELECT creado_en, respuesta FROM recordatorios WHERE tienda_id=?"
                             " AND (?=0 OR enviado_por=?) ORDER BY id DESC LIMIT 1",
                             (tienda_id, t["es_demo"], usuario_id)).fetchone()
        # En la demo la persona se pregunta a sí misma: basta con que ya haya contestado la anterior.
        if ultima and ultima["creado_en"] > ahora - ESPERA_S and (not t["es_demo"] or ultima["respuesta"] is None):
            return "ESPERA"
        piezas = historial.lo_mas_pedido(con, tienda_id, usuario_id, ahora, maximo_centavos)
        if not piezas:
            return "SIN_PIEZAS"
        rid = con.execute("INSERT INTO recordatorios (tienda_id, enviado_por, lineas, creado_en) VALUES (?,?,?,?)",
                          (tienda_id, usuario_id, json.dumps([x["linea_id"] for x in piezas]), ahora)).lastrowid
        _avisar(con, "RECORDATORIO", max(x["pedido_id"] for x in piezas), tienda_id, recordatorio=rid)
        return "ENVIADO"


def contestar(con, recordatorio_id: int, usuario_id: int, quiere: bool) -> tuple[str, int | None]:
    """La tienda contesta. SI, NO, YA_SI, YA_NO o VENCIDO, y el pedido nuevo si lo hay. La primera respuesta manda."""
    with transaccion(con):
        r = leer_recordatorio(con, recordatorio_id)
        if r is None or not es_tienda(con, r["tienda_id"], usuario_id) or (
                r["es_demo"] and r["enviado_por"] != usuario_id):
            raise SinPermiso(f"recordatorio {recordatorio_id}")
        if r["respuesta"] is not None:
            return ("YA_SI", r["pedido_nuevo_id"]) if r["respuesta"] == "SI" else ("YA_NO", None)
        ahora = int(time.time())
        if ahora - r["creado_en"] > ESPERA_S:
            return "VENCIDO", None
        if not quiere:
            con.execute("UPDATE recordatorios SET respuesta='NO' WHERE id=?", (recordatorio_id,))
            return "NO", None
        if r["es_demo"]:
            demo.exigir_cupo(con, r["proveedor_id"], usuario_id, r["telefono"], ahora)
        folios = (f"R-{recordatorio_id}" + (f"-{n}" if n > 1 else "") for n in itertools.count(1))
        nuevo = _crear_pedido(con, r["proveedor_id"], r["tienda_id"], usuario_id if r["es_demo"] else None, folios,
                              [(x["articulo"], x["cantidad"], x["precio_centavos"]) for x in r["piezas"]], ahora)
        con.execute("UPDATE recordatorios SET respuesta='SI', pedido_nuevo_id=? WHERE id=?", (nuevo, recordatorio_id))
        _avisar(con, "OTRO_PEDIDO", nuevo, r["tienda_id"])
        return "SI", nuevo


def calificar(con, pedido_id: int, usuario_id: int, lado: str, estrellas: int) -> bool:
    """False si ese lado ya calificó el pedido: no cambia nada ni avisa."""
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_lado(con, p, usuario_id, lado)
        _exigir(p, {"PAGADO"})
        if type(estrellas) is not int or not 1 <= estrellas <= 5:  # el dato del botón viene de fuera
            raise CapturaInvalida("las estrellas van de 1 a 5")
        if con.execute("SELECT 1 FROM calificaciones WHERE pedido_id=? AND lado=?", (pedido_id, lado)).fetchone():
            return False
        con.execute("INSERT INTO calificaciones (pedido_id, lado, estrellas, usuario_id, creado_en)"
                    " VALUES (?,?,?,?,?)", (pedido_id, lado, estrellas, usuario_id, int(time.time())))
        _avisar(con, "CALIFICACION", pedido_id, p["tienda_id"], lado)
        return True


def comentar(con, pedido_id: int, usuario_id: int, lado: str, comentario: str) -> None:
    """Una sola vez y solo de quien puso las estrellas."""
    comentario = " ".join(comentario.split())
    if not comentario or len(comentario) > MAX_COMENTARIO:
        raise CapturaInvalida(f"el comentario debe tener de 1 a {MAX_COMENTARIO} caracteres")
    with transaccion(con):
        p = _pedido(con, pedido_id)
        _exigir_lado(con, p, usuario_id, lado)
        if con.execute("UPDATE calificaciones SET comentario=? WHERE pedido_id=? AND lado=? AND usuario_id=?"
                       " AND comentario IS NULL", (comentario, pedido_id, lado, usuario_id)).rowcount != 1:
            raise TransicionInvalida(f"pedido {pedido_id}: no hay calificación tuya sin comentario")
        _avisar(con, "COMENTARIO", pedido_id, p["tienda_id"], lado)


def _avisar(con, aviso: str, pedido_id: int, tienda_id: int, lado: str | None = None, **extra: int) -> None:
    # Reusa PEDIDO_OBJETADO porque el contrato no tiene tipos para esto; `aviso` los separa en avisos.py.
    # El comentario nunca va en `datos`: el aviso lo lee de calificaciones.
    datos = {"aviso": aviso, "version": 1, **extra}
    if lado:
        datos["lado"] = lado
    eventos.emitir(con, TipoEvento.PEDIDO_OBJETADO, pedido_id=pedido_id, tienda_id=tienda_id, datos=datos)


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


def exigir_lado(con, pedido_id: int, usuario_id: int, lado: str, estados: set[str]) -> None:
    """Para mostrar una calificación: solo quien es de ese lado, y con el pedido en `estados`."""
    p = _pedido(con, pedido_id)
    _exigir_lado(con, p, usuario_id, lado)
    _exigir(p, estados)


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


def _exigir_lado(con, p, usuario_id: int, lado: str) -> None:
    if lado == "TIENDA":
        _exigir_tienda(con, p, usuario_id)
    elif lado == "PROVEEDOR":
        _exigir_repartidor(con, p, usuario_id)
    else:
        raise CapturaInvalida(f"lado desconocido: {lado}")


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
