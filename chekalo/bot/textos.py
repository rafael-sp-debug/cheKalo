"""Lo que lee la gente. Sin palabras técnicas; todo texto ajeno pasa por `escape` (va como HTML)."""
from __future__ import annotations

from html import escape

from chekalo.pedidos.calculo import importe, pesos

def rotulo(rol: str, texto: str) -> str:
    """En la demo una persona es repartidor y tienda; cada mensaje dice cuál es."""
    return f"<b>Como {rol}</b>\n{texto}"


AYUDA = ("Hola. Con este bot se cobra lo que de verdad llegó.\n"
         "• Proveedor: mándame tu Excel de pedidos. /invitar crea un enlace para tus repartidores.\n"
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
        detalle += [f"{l['danada']} dañadas"] if l["danada"] else []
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


def cobro(estado: str, monto_centavos: int, verificacion: bool = False) -> str:
    if estado == "ENVIADO":
        que = "la verificación de $0.01" if verificacion else f"el cobro de {pesos(monto_centavos)}"
        return f"Te mandamos {que}. Apruébalo en la app de tu banco; tienes 6 minutos."
    if estado in ("CREADO", "INCIERTO"):
        return ("Estamos confirmando si el cobro salió. Si te llegó, puedes aprobarlo; "
                "no te enviaremos otro por ahora.")
    if estado == "FALLIDO":
        return "No se pudo enviar el cobro."
    if estado == "PAGADO":
        return "Ya quedó pagado."
    return "El cobro venció sin pagarse."


def lista(p: dict) -> str:
    return f"{p['folio']} · {p['tienda']} · {ESTADOS[p['estado']]}"
