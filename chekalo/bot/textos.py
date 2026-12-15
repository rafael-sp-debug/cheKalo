"""Lo que lee la gente. Sin palabras técnicas; todo texto ajeno pasa por `escape` (va como HTML)."""
from __future__ import annotations

from html import escape

from chekalo.pedidos.calculo import importe, pesos
from chekalo.pedidos.resumen import DESFASE_S, DIA_S

def rotulo(rol: str, texto: str) -> str:
    """En la demo una persona es repartidor y tienda; cada mensaje dice cuál es."""
    return f"<b>Como {rol}</b>\n{texto}"


AYUDA = ("Hola. Con este bot se cobra lo que de verdad llegó.\n"
         "• Proveedor: mándame tu Excel de pedidos. /invitar crea un enlace para tus repartidores "
         "y /resumen muestra cómo va tu día.\n"
         "• Repartidor: /entregas muestra tus pedidos.\n"
         "• Tienda: /pedidos muestra lo que tienes por revisar o pagar.\n"
         "• ¿Quieres probarlo? /demo crea un pedido de ejemplo y te cobra unos centavos.")
# Menú «/» de Telegram. La página muestra los mismos en frontend/src/components/Comandos.tsx.
COMANDOS = (
    ("demo", "Probar con un pedido de ejemplo"),
    ("pedidos", "Tienda: lo que tienes por revisar o pagar"),
    ("entregas", "Repartidor: tus entregas pendientes"),
    ("invitar", "Proveedor: enlace para un repartidor"),
    ("cancelar", "Proveedor: cancelar un pedido"),
    ("resumen", "Proveedor: cómo va tu día"),
    ("ayuda", "Qué puede hacer el bot"),
)
PEDIR_CONTACTO = ("Para ver tus pedidos necesito tu número. Toca «Compartir mi teléfono».\n"
                  "Debe ser el mismo número de tu banco con CoDi.")
CONTACTO_AJENO = "Solo puedo usar tu propio número. Tócalo con el botón «Compartir mi teléfono»."
NUMERO_NO_MEXICANO = "Ese número no es de México y no puede recibir cobros CoDi."
SIN_PEDIDOS_TIENDA = "Por ahora no tienes pedidos. Te aviso cuando llegue uno."
SIN_ENTREGAS = "No tienes entregas pendientes."
PEDIR_FOTO = "Mándame una foto de lo que llegó dañado o de lo que sí se entregó."
PEDIR_MOTIVO = "Escribe qué estuvo mal con la entrega."
USA_LOS_BOTONES = ("No entendí el mensaje. Escríbelo así: «faltaron 2 refrescos y 1 galleta rota», "
                   "o usa los botones para marcar lo que faltó o llegó dañado.")
ENTENDI = "Esto entendí. Si está bien, toca «Listo». Si no, escríbelo de nuevo o usa los botones."
NO_CABEN = "Son más piezas de las que trae el pedido. Revisa la cantidad."
NO_QUEDAN = "Ya no quedan piezas de ese artículo por marcar."
OBJECION_ENVIADA = "Listo. Le avisé al repartidor."
DESGLOSE_ENVIADO = "Listo. Le mandé el desglose a la tienda."
NADA_ENTREGADO = "No se entregó nada, así que el pedido quedó cancelado."
CANCELADO = "Pedido cancelado."
CONSENTIMIENTO_GUARDADO = "Listo. Ya puedes recibir cobros de este proveedor."
EXCEL_DESCARTADO = "Descarté el archivo."
SOLO_XLSX = "Mándame el archivo en formato .xlsx."
SOLO_PROVEEDORES = "Solo un proveedor puede subir pedidos o invitar repartidores."
ALGO_FALLO = "Algo falló de nuestro lado. Intenta de nuevo en un momento."
YA_CAMBIO = "Esto ya cambió. Así está ahora:"
INVITACION_INVALIDA = "Ese enlace ya se usó o venció. Pide uno nuevo."
NUMERO_GUARDADO = "Gracias, ya tengo tu número."
VERIFICAR = ("Para cobrarte, primero verificamos tu número con un cobro de $0.01 "
             "que llega a la app de tu banco.")
VERIFICADA = "Listo, tu número quedó verificado. Usa /pedidos para ver lo que tienes por pagar."
DEMO_PEDIR_CONTACTO = ("Para la demo necesito tu número: el cobro de unos centavos llega solo a ti. "
                       "Toca «Compartir mi teléfono». Debe ser el mismo número de tu banco con CoDi.")
DEMO_INTRO = ("Vas a hacer todo el recorrido tú solo. Primero, como repartidor, marca qué llegó y confirma; "
              "luego, como tienda, acepta y paga unos centavos desde la app de tu banco.\n"
              "Para ver cómo se cobra solo lo que llegó, escribe «faltaron 2 refrescos y 1 galleta» "
              "o toca «Hubo un problema» y márcalo con los botones: el cobro baja de $0.19 a $0.16.")
SIN_RESUMEN = ("El resumen es para proveedores. ¿Quieres verlo con un ejemplo? Usa /demo, haz el recorrido "
               "y vuelve a tocar /resumen.")
QR_FALLIDO = "No se pudo crear el código QR. Puedes intentarlo otra vez o pedir que el cobro llegue a tu banco."
QR_PREPARANDO = "Tu cobro se está preparando. Espera unos segundos. Si no te llega nada, vuelve a tocar el botón."
QR_VENCIDO = ("Ese código QR ya venció; no lo uses. En unos minutos puedes pedir otro.\n"
              "Si ya lo pagaste, espera: te aviso cuando se confirme.")
QR_VIGENTE = ("No mandamos el cobro a tu banco porque este código sigue vigente. Paga con él o espera a que venza "
              "para pedir el cobro en tu banco.")
QR_ESPERA = "Si prefieres pagar con código QR, podrás pedirlo cuando este cobro venza."
MAX_FOLIO_FOTO = 60  # el texto de una foto no pasa de 1024 caracteres y el folio del Excel no tiene límite
FOTO_SIN_PEDIDO = "No sé de qué pedido es la foto. Abre uno con /entregas."

# Por `codigo`, no por clase: así el bot no importa nada de cobros.
ERRORES = {
    "ERROR": ALGO_FALLO,
    "SIN_PERMISO": "No tienes permiso para hacer eso.",
    "PEDIDO_NO_COBRABLE": "Este pedido todavía no se puede cobrar.",
    "PEDIDO_YA_PAGADO": "Este pedido ya quedó pagado.",
    "TIENDA_SIN_CONSENTIMIENTO": "Primero acepta recibir cobros de este proveedor. Usa /pedidos.",
    "TIENDA_SIN_VERIFICAR": "Primero verifica tu número con un cobro de $0.01.",
    "TIENDA_YA_VERIFICADA": "Tu número ya está verificado.",
    "CUENTA_NO_LISTA": "El proveedor todavía no tiene lista su cuenta para recibir pagos.",
    "MONTO_NO_PERMITIDO": "Ese monto es más alto de lo que se puede cobrar. El proveedor puede dividir el pedido.",
    "COBROS_DESACTIVADOS": "Los cobros están pausados por ahora. Intenta más tarde.",
    "PEY_NO_DISPONIBLE": "No pudimos revisar el cobro anterior, así que no mandamos otro. Intenta en unos minutos.",
    "LIMITE_DEMO": rotulo("repartidor", "Ya creaste muchos pedidos de ejemplo hoy. Vuelve en {horas}."),
    "LIMITE_EXCEDIDO": "Ya se pidieron muchos cobros. Intenta de nuevo en {horas}.",
    "TRANSICION_INVALIDA": "Eso ya no se puede hacer con este pedido.",
    "VERSION_OBSOLETA": YA_CAMBIO,
    "CAPTURA_INVALIDA": "Revisa los datos: {detalle}",
    "PEY_ERROR": "No pudimos comunicarnos con el sistema de cobros. Intenta de nuevo en un momento.",
    "PEY_RECHAZO": "No se pudo enviar el cobro.",
    "PEY_LIMITE": "Hay muchos cobros en este momento. Intenta en unos minutos.",
    "PEY_INCIERTO": "Estamos confirmando si el cobro salió.",
    "PEY_BUSQUEDA_AGOTADA": "Estamos confirmando si el cobro salió.",
}

ESTADOS = {
    "PENDIENTE": "por entregar", "EN_AJUSTE": "en entrega", "POR_ACEPTAR": "esperando a la tienda",
    "OBJETADO": "con objeción", "ACEPTADO": "por pagar", "PAGADO": "pagado", "CANCELADO": "cancelado",
}


def demo_no_mexicano(url_publica: str) -> str:
    texto = ("Ese número no es de México, así que no puedes pagar la demo: el cobro CoDi solo llega "
             "a bancos mexicanos.")
    if url_publica:
        return texto + f"\nPuedes ver el recorrido en nuestra página: {escape(url_publica)}"
    return texto + "\nCuando tengas un número mexicano con CoDi, vuelve a abrir /demo."


ROL_REPARTIDOR = ("PENDIENTE", "EN_AJUSTE", "OBJETADO", "CANCELADO")


def error(e: Exception) -> str:
    plantilla = ERRORES.get(getattr(e, "codigo", "ERROR"), ALGO_FALLO)
    horas = max(1, round(getattr(e, "reintentar_en", 3600) / 3600))
    return plantilla.format(horas=f"{horas} h", detalle=escape(str(e)))


def pedido(p: dict, rotular: bool = True) -> str:
    """Desglose por artículo. `p` sale de `manejadores.leer_pedido`."""
    # shortcut: más de ~40 artículos pasa el límite de 4096 caracteres de un mensaje; partirlo si pasa.
    renglones = [f"<b>Pedido {escape(p['folio'])}</b> · {escape(p['tienda'])}"]
    for l in p["lineas"]:
        buenas = l["cantidad"] - l["faltante"] - l["danada"]
        detalle = [f"faltaron {l['faltante']}"] if l["faltante"] else []
        detalle += [_danadas(l["danada"])] if l["danada"] else []
        llegaron = f"llegaron {buenas} de {l['cantidad']}" + (f" ({', '.join(detalle)})" if detalle else "")
        monto = importe(l["cantidad"], l["precio_centavos"], l["faltante"], l["danada"])
        renglones.append(f"• {escape(l['articulo'])}: {llegaron} · {pesos(monto)}")
    renglones.append(f"<b>Total: {pesos(p['total'])}</b>")
    if p["objecion"]:
        renglones.append(f"La tienda objetó: «{escape(p['objecion'])}»")
    texto = "\n".join(renglones)
    if rotular and p.get("es_demo"):
        return rotulo("repartidor" if p["estado"] in ROL_REPARTIDOR else "tienda", texto)
    return texto


def para_tienda(p: dict) -> str:
    foto = "" if p["fotos"] else "\nSin foto."
    texto = f"El repartidor registró esta entrega:\n\n{pedido(p, rotular=False)}{foto}\n\nRevisa y acepta u objeta."
    return rotulo("tienda", texto) if p.get("es_demo") else texto


def buscar_codigo(codigo: str) -> str:
    return f"En tu banco busca el código {codigo}. Si ves otro código, no lo apruebes."


def foto_qr(folio: str, monto_centavos: int, segundos: int, codigo: str) -> str:
    if len(folio) > MAX_FOLIO_FOTO:
        folio = folio[:MAX_FOLIO_FOTO] + "…"
    minutos = segundos // 60  # hacia abajo: nunca promete más tiempo del que queda
    quedan = ("Te queda menos de 1 minuto" if minutos < 1 else "Te queda 1 minuto" if minutos == 1
              else f"Te quedan {minutos} minutos")
    return (f"<b>Paga {pesos(monto_centavos)} con este código QR</b>\nPedido {escape(folio)}\n"
            f"{quedan} para pagarlo.\n\n"
            "Escanéalo con la app de tu banco. Si tu banco está en este mismo teléfono, abre este chat en una "
            "computadora o reenvía la imagen a otra pantalla.\n\n"
            f"Págalo una sola vez.\n{buscar_codigo(codigo)}")


def cobro(estado: str, monto_centavos: int, codigo: str, verificacion: bool = False,
          error_codigo: str | None = None) -> str:
    if estado == "ENVIADO":
        que = "la verificación de $0.01" if verificacion else f"el cobro de {pesos(monto_centavos)}"
        return f"Te mandamos {que}. Apruébalo en la app de tu banco; tienes 6 minutos.\n{buscar_codigo(codigo)}"
    if estado in ("CREADO", "INCIERTO"):
        return ("Estamos confirmando si el cobro salió. Si te llegó, puedes aprobarlo; "
                f"no te enviaremos otro por ahora.\n{buscar_codigo(codigo)}")
    if estado == "FALLIDO" and error_codigo == "CREATE_CODI_PN_ERROR":  # Pey lo rechazó, pero pudo salir
        return ("No pudimos confirmar si el cobro salió. Si te llegó a la app de tu banco, apruébalo y no pidas "
                f"otro. Si no te llegó, intenta de nuevo en unos minutos.\n{buscar_codigo(codigo)}")
    if estado == "FALLIDO":
        return "No se pudo enviar el cobro."
    if estado == "PAGADO":
        return "Ya quedó pagado."
    return "El cobro venció sin pagarse."


def resumen(r: dict) -> str:
    """`r` sale de `pedidos.resumen.resumen_del_dia`."""
    renglones = ["<b>Tu resumen de hoy</b>",
                 f"Cobrado hoy: {pesos(r['cobrado_centavos'])} ({_pedidos(r['pedidos_cobrados'])})",
                 f"Por cobrar, de hoy y de antes: {pesos(r['por_cobrar_centavos'])}"
                 f" ({_pedidos(r['pedidos_por_cobrar'])})", ""]
    if r["incidencias"]:
        renglones.append("Lo que más faltó o llegó dañado en los pedidos con movimiento hoy:")
        for i in r["incidencias"]:
            detalle = [f"faltaron {i['faltante']}"] if i["faltante"] else []
            detalle += [_danadas(i["danada"])] if i["danada"] else []
            renglones.append(f"• {escape(i['articulo'])}: {', '.join(detalle)}")
    else:
        renglones.append("Nada faltó ni llegó dañado en los pedidos con movimiento hoy.")
    if r.get("calificacion"):  # `.get`: los datos de antes de esta función no traen la clave
        k = r["calificacion"]
        n = "1 calificación" if k["total"] == 1 else f"{k['total']} calificaciones"
        renglones.insert(3, f"Tus entregas: {k['promedio']:.1f} de 5 ({n})")
    texto = "\n".join(renglones)
    if r["es_demo"]:
        return rotulo("proveedor", f"{texto}\n\nSon solo tus pedidos de ejemplo.")
    return texto


def estrellas(n: int) -> str:
    return "★" * n + "☆" * (5 - n)


def _piezas(lineas: list[dict]) -> str:
    return "\n".join(f"• {escape(_corto(l['articulo'], 60))}: {l['cantidad']}" for l in lineas)


def faltantes_hecho(nuevo: dict) -> str:
    return ("Listo. Le pedí a tu proveedor lo que faltó o llegó dañado:\n" + _piezas(nuevo["lineas"])
            + f"\nEs el pedido {escape(nuevo['folio'])}. Se cobra aparte y solo pagas lo que llegue.")


def faltantes_repetido(nuevo: dict) -> str:
    return (f"Ya habías pedido lo que faltó. Es el pedido {escape(nuevo['folio'])}"
            f" y está {ESTADOS[nuevo['estado']]}.")


def faltantes_para_proveedor(nuevo: dict, folio_original: str) -> str:
    return (f"<b>La tienda pide lo que faltó</b>\n{escape(nuevo['tienda'])} necesita estas piezas del pedido"
            f" {escape(folio_original)}:\n{_piezas(nuevo['lineas'])}\nEs el pedido {escape(nuevo['folio'])}."
            " Ábrelo cuando lo entregues; también está en /entregas."
            " Si no lo van a mandar, el proveedor puede cancelarlo con /cancelar.")


def pregunta_calificar(lado: str, folio: str) -> str:
    cuerpo = ("¿Cómo estuvo la entrega del pedido {}?" if lado == "TIENDA"
              else "¿Cómo te fue con la tienda en el pedido {}?")
    return cuerpo.format(escape(folio)) + "\n1 es mal y 5 es excelente."


def gracias_calificacion(n: int) -> str:
    return f"Gracias. Calificaste con {estrellas(n)} ({n} de 5)."


YA_CALIFICASTE = "Este pedido ya tiene tu calificación."
YA_CALIFICO_TU_EQUIPO = "Este pedido ya tiene calificación de tu equipo."
COMENTARIO_GUARDADO = "Listo. Envié tu comentario."


def pedir_comentario(lado: str) -> str:
    quien = "la tienda" if lado == "PROVEEDOR" else "el proveedor"
    return ("Escribe tu comentario en un solo mensaje. Puede ser una felicitación o una sugerencia."
            f" Lo verá {quien}.")


def aviso_calificacion(lado: str, tienda: str, folio: str, n: int) -> str:
    cierre = f"{estrellas(n)} ({n} de 5)."
    if lado == "TIENDA":
        return f"{escape(tienda)} calificó la entrega del pedido {escape(folio)}: {cierre}"
    return f"El proveedor te calificó por el pedido {escape(folio)}: {cierre}"


def aviso_comentario(lado: str, tienda: str, folio: str, comentario: str) -> str:
    quien = f"de {escape(tienda)}" if lado == "TIENDA" else "del proveedor"
    return f"Comentario {quien} sobre el pedido {escape(folio)}:\n«{escape(comentario)}»"


RECIBIDO_ENTRADA = "¿Quieres ver qué has recibido en los últimos 30 días?"
SIN_RECIBIDO = "Todavía no tienes pedidos recibidos en los últimos 30 días."
SIN_TIENDAS = "Ninguna tienda ha aceptado pedidos en los últimos 30 días."


def _corto(texto: str, maximo: int) -> str:
    """El texto ajeno se corta antes de `escape`, para no partir una entidad."""
    return texto if len(texto) <= maximo else texto[:maximo] + "…"


def _hace(desde: int, ahora: int) -> str:
    dias = (ahora - DESFASE_S) // DIA_S - (desde - DESFASE_S) // DIA_S  # días de calendario, como en resumen.py
    return "hoy" if dias <= 0 else "ayer" if dias == 1 else f"hace {dias} días"


def _mas(n: int, uno: str, varios: str) -> str:
    return f"…y {n} {uno if n == 1 else varios} más."


def recibido(r: dict) -> str:
    """`r` es un elemento de `historial.recibido`."""
    n = r["pedidos"]
    renglones = [f"<b>Lo que has recibido de {escape(_corto(r['proveedor'], 60))}</b>",
                 f"{'Pedido que aceptaste' if n == 1 else 'Pedidos que aceptaste'}, de los últimos 30 días: {n}."]
    for a in r["articulos"]:
        detalle = [f"{'llegó' if a['llegaron'] == 1 else 'llegaron'} {a['llegaron']}"]
        detalle += [f"{'faltó' if a['faltante'] == 1 else 'faltaron'} {a['faltante']}"] if a["faltante"] else []
        detalle += [_danadas(a["danada"])] if a["danada"] else []
        renglones.append(f"• {escape(_corto(a['articulo'], 60))}: {' · '.join(detalle)}")
    if r["otros"]:
        renglones.append(_mas(r["otros"], "artículo", "artículos"))
    renglones.append("Es lo que llegó, no lo que te queda en la tienda.")
    texto = "\n".join(renglones)
    return rotulo("tienda", texto) if r["es_demo"] else texto


def tiendas_lista(r: dict, ahora: int) -> str:
    """`r` sale de `historial.tiendas` y trae al menos una tienda."""
    renglones = ["<b>Lo que piden tus tiendas</b>",
                 "Últimos 30 días. Primero, las que llevan más tiempo sin pedir:"]
    renglones += [f"• {escape(_corto(t['nombre'], 40))}: último pedido {_hace(t['ultimo'], ahora)}"
                  for t in r["tiendas"]]
    if r["otras"]:
        renglones.append(_mas(r["otras"], "tienda", "tiendas"))
    renglones.append("Toca una para ver qué pide más.")
    texto = "\n".join(renglones)
    return rotulo("proveedor", texto) if r["es_demo"] else texto


def sin_piezas(tienda: str) -> str:
    return f"No hay artículos que le pueda proponer a {escape(_corto(tienda, 40))}."


def _total(piezas: list[dict]) -> int:
    return sum(x["cantidad"] * x["precio_centavos"] for x in piezas)


def detalle_tienda(tienda: dict, ultimo: int, ahora: int, piezas: list[dict]) -> str:
    """`piezas` sale de `historial.lo_mas_pedido`."""
    renglones = [f"<b>Lo que más pide {escape(_corto(tienda['nombre'], 40))}</b>",
                 f"Últimos 30 días. Último pedido: {_hace(ultimo, ahora)}."]
    renglones += [f"• {escape(_corto(x['articulo'], 60))}: {x['pedidas']} en {_pedidos(x['pedidos'])}."
                  f" La última vez, {x['cantidad']} a {pesos(x['precio_centavos'])}" for x in piezas]
    renglones += [f"Si le preguntas, le propongo las piezas y precios de la última vez: {pesos(_total(piezas))}"
                  " en total. Van hasta 10 artículos que quepan en un cobro.",
                  "Si un precio ya cambió, mejor sube tu Excel."]
    texto = "\n".join(renglones)
    return rotulo("proveedor", texto) if tienda["es_demo"] else texto


def _del_proveedor(tienda: dict, texto: str) -> str:
    return rotulo("proveedor", texto) if tienda["es_demo"] else texto


def pregunta_enviada(tienda: dict) -> str:
    texto = f"Listo. Le pregunté a {escape(_corto(tienda['nombre'], 40))}. Si dice que sí, te llega el pedido."
    return _del_proveedor(tienda, texto + (" Ahora te llega la pregunta como tienda." if tienda["es_demo"] else ""))


def pregunta_en_espera(tienda: dict) -> str:
    if tienda["es_demo"]:
        return _del_proveedor(tienda, "Ya le preguntaste. Contesta primero la pregunta que te llegó como tienda.")
    return (f"Ya le preguntaste a {escape(_corto(tienda['nombre'], 40))} hace poco. Para no molestarla, espera 7 días"
            " entre una pregunta y otra.")


def pregunta_sin_bot(tienda: dict, enlace: str) -> str:
    return _del_proveedor(tienda, f"{escape(_corto(tienda['nombre'], 40))} todavía no entra a este chat, así que no le"
                                  f" puedo preguntar. Mándale este enlace: {escape(enlace)}")


def pregunta_sin_piezas(tienda: dict) -> str:
    return _del_proveedor(tienda, sin_piezas(tienda["nombre"]))


def _con_precio(piezas: list[dict]) -> str:
    return "\n".join(f"• {escape(_corto(x['articulo'], 60))}: {x['cantidad']} a {pesos(x['precio_centavos'])}"
                      for x in piezas)


def pregunta_para_tienda(r: dict) -> str:
    """`r` sale de `servicio.leer_recordatorio`."""
    texto = (f"<b>¿Quieres lo mismo?</b>\n{escape(_corto(r['proveedor'], 60))} te pregunta si te manda lo que más"
             f" pides:\n{_con_precio(r['piezas'])}\nSi llega todo, serían {pesos(_total(r['piezas']))}."
             " Solo pagas lo que llegue.")
    return rotulo("tienda", texto) if r["es_demo"] else texto


def recordatorio_si(nuevo: dict) -> str:
    return ("Listo. Le avisé a tu proveedor. Pediste:\n" + _piezas(nuevo["lineas"])
            + f"\nEs el pedido {escape(nuevo['folio'])}. Solo pagas lo que llegue.")


def recordatorio_ya_si(nuevo: dict) -> str:
    return f"Ya lo habías pedido. Es el pedido {escape(nuevo['folio'])} y está {ESTADOS[nuevo['estado']]}."


RECORDATORIO_NO = "Listo. No pedí nada."
RECORDATORIO_YA_NO = "Ya habías contestado que ahora no. Si lo necesitas, díselo a tu proveedor."
RECORDATORIO_VENCIDO = "Esta pregunta ya venció. Si lo necesitas, díselo a tu proveedor."


def otro_pedido_para_proveedor(nuevo: dict) -> str:
    return (f"<b>{escape(_corto(nuevo['tienda'], 40))} quiere lo mismo</b>\n{_piezas(nuevo['lineas'])}\n"
            f"Es el pedido {escape(nuevo['folio'])}. Ábrelo cuando lo entregues; también está en /entregas."
            " Si ya lo tenías en tu Excel, cancela uno de los dos con /cancelar.")


def _danadas(n: int) -> str:
    return "1 dañada" if n == 1 else f"{n} dañadas"


def _pedidos(n: int) -> str:
    return "1 pedido" if n == 1 else f"{n} pedidos"


def lista(p: dict) -> str:
    return f"{p['folio']} · {p['tienda']} · {ESTADOS[p['estado']]}"
