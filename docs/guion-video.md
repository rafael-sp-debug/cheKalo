# Guion del video (máximo 3:00)

Una propuesta para grabar en una sola tarde. Los tiempos suman 3:00; si algo se alarga, se recorta la última escena.
El video **debe** mostrar un cobro CoDi completo con dinero real: creación, aprobación en el banco y aviso de pagado.

## Antes de grabar

- Servidor desplegado con `COBROS_ACTIVOS=1` y el bot de producción.
- Dos teléfonos: uno de **repartidor** y otro de **tienda** con CoDi. Si solo hay uno, usar la demo (`/demo`), donde
  una persona hace los dos papeles.
- Telegram y la app del banco en modo "no molestar", sin notificaciones ajenas.
- **Nada de datos privados en pantalla:** tapar o recortar teléfonos, saldos, CLABE, nombres de contactos y la barra
  de notificaciones. La app del banco se graba solo en la pantalla de la solicitud y la de confirmación.
- Grabar la pantalla de cada teléfono (no con otra cámara) y la página en la computadora a 1280 de ancho.

## Escenas

| Tiempo | Escena | En pantalla | Voz (idea, no texto fijo) |
|---|---|---|---|
| 0:00–0:20 | El problema | Portada de la página: "Se cobra lo que llegó", nota 10 → llegaron 8 | El proveedor surte, la nota no cuadra con lo que llegó y la cuenta se corrige a mano. |
| 0:20–1:05 | El repartidor marca lo que faltó | Teléfono del repartidor: pedido, «Hubo un problema», «Faltó 1» dos veces en refrescos y una en galletas, «Listo», foto, «Confirmar $0.16» | Marca con botones lo que faltó y manda la foto como evidencia. El total lo calcula el código, no el chat. |
| 1:05–1:50 | La tienda acepta y aprueba en su banco | Teléfono de la tienda: desglose y foto, «Aceptar y pagar $0.16», solicitud CoDi en la app del banco, aprobar | La tienda ve qué llegó y la foto. Le llega un cobro CoDi por lo que de verdad recibió y lo aprueba ella. |
| 1:50–2:10 | Pagado | Los dos teléfonos con el aviso de pagado; la lista de la página con el pedido en «Pagado» | El dinero va directo al proveedor; cheKalo no lo guarda. |
| 2:10–2:40 | Qué pasa si algo falla | Página, sección "Cómo viaja el cobro", tocando "Aviso de pago" y "Pey" | Si el cobro vence, se ofrece otro y el pedido solo se paga una vez. Si se pierde el aviso de Pey, un proceso revisa cada minuto y lo cierra igual. |
| 2:40–3:00 | Para quién es | Portada o los últimos pedidos de la demo | Proveedores que surten a tiendas de barrio, y tiendas que quieren pagar solo lo que recibieron. Pruébalo en la demo. |

## Después de grabar

- Revisar cuadro por cuadro que no se vea ningún dato privado.
- Subir como "no listado" o público, y abrir el enlace en una ventana privada sin sesión.
- Poner el enlace en `VIDEO_URL` del `.env` del servidor para que la página lo muestre, y reiniciar el servicio.
