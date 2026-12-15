<!--
BORRADOR para el portal de entrega. Máximo 500 palabras (este comentario no cuenta: se borra al enviar).
Antes de enviar:
- Quitar este comentario.
- Confirmar cada punto marcado [comprobar] y borrar la marca, o quitar la frase si no se cumplió.
- Contar con: sed '/<!--/,/-->/d' docs/descripcion.md | wc -w
-->

# cheKalo

**Se cobra lo que llegó, y si algo faltó, queda la evidencia.**

## El problema

Un proveedor surte a una tienda y no siempre llega lo que dice la nota: faltan piezas o algo viene dañado. La cuenta se corrige a mano y el pago se cuadra contra el pedido días después.

## Qué hace

cheKalo es un bot de Telegram que cobra por lo que de verdad se entregó:

1. El proveedor sube su pedido en un Excel.
2. Al entregar, el repartidor marca qué faltó o llegó dañado y manda una foto como evidencia.
3. El bot recalcula el total y la tienda ve el desglose por artículo y la foto.
4. Si la tienda acepta, recibe un cobro CoDi y lo aprueba en la app de su banco.
5. Al confirmarse el pago, ambos reciben el aviso y la tienda, su comprobante. Puede volver a pedir lo que faltó, y ambos se califican en privado.

El dinero va directo de la tienda al proveedor; cheKalo nunca lo guarda y la tienda aprueba cada pago.

## Cómo usamos la API de Pey

- **Cobro por push (`POST /codi/pn`) o QR**, con el monto ajustado, una referencia propia y 6 minutos de vigencia.
- **Webhook firmado.** Verificamos la firma y procesamos cada aviso una sola vez, aunque llegue repetido.
- **Consulta de transacciones (`GET /transaction/{id}`).** Un conciliador revisa cada minuto los cobros pendientes: un aviso perdido no deja un pago sin registrar.
- **Cuentas receptoras (`bankAccountId`).** Cada proveedor cobra a su cuenta; en la demo, los centavos llegan a la del equipo.

## Cómo evitamos cobrar dos veces

- Un pedido no puede tener dos cobros activos; lo impide la base de datos, no solo el código.
- Si Pey no responde a tiempo, no se manda otro cobro hasta saber qué pasó.
- Una sola función marca el pedido como pagado, venga el pago del webhook o del conciliador.
- Los montos se manejan en centavos enteros; el total lo calcula el código, no una IA.

Lo cubren más de 800 pruebas automáticas, con cobros simultáneos, respuestas de Pey cortadas y avisos repetidos.

## Pruébalo

La página pública explica el recorrido y enlaza al bot. En la demo, la persona hace de repartidor y de tienda en un pedido de 19 centavos, y el cobro solo llega a su propio número, tomado del contacto que comparte en Telegram.

- Página: https://chekalo.duckdns.org
- Bot: https://t.me/chekalo_mx_bot

Hace falta Telegram y un banco con CoDi activo en el mismo número.

## Para quién es

Proveedores pequeños y medianos que surten a tiendas de barrio, y tiendas que quieren pagar solo lo que recibieron, sin efectivo y con comprobante. [comprobar: qué dijeron las personas que lo probaron, citado con su permiso]

Lo que sigue: llevar el mismo recorrido a WhatsApp y emitir la factura por lo que de verdad llegó.

## Equipo

Rafael Soto Padilla y Jaaziel.
