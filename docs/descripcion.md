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

Un proveedor surte a una tienda y no siempre llega lo que dice la nota: faltan piezas o algo viene dañado. La cuenta se corrige a mano, se discute después y el pago se cuadra contra el pedido días más tarde.

## Qué hace

cheKalo es un bot de Telegram que cobra por lo que de verdad se entregó:

1. El proveedor sube su pedido en un Excel.
2. Al entregar, el repartidor marca qué faltó o llegó dañado y manda una foto como evidencia.
3. El bot recalcula el total y la tienda ve el desglose por artículo y la foto.
4. Si la tienda acepta, recibe un cobro CoDi y lo aprueba en la app de su banco.
5. Al confirmarse el pago, el pedido queda pagado y ambos reciben el aviso.

El dinero va directo de la tienda a la cuenta del proveedor. cheKalo nunca lo guarda, y cada pago lo aprueba la tienda; no hay cargos automáticos.

## Cómo usamos la API de Pey

- **Cobro por push (`POST /codi/pn`).** Cada cobro lleva el monto ajustado, una referencia numérica propia y 6 minutos de vigencia.
- **Webhook firmado.** Verificamos la firma de cada aviso de pago y procesamos cada aviso una sola vez, aunque llegue repetido.
- **Consulta de transacciones (`GET /transaction/{id}`).** Un conciliador revisa cada minuto los cobros que siguen esperando, así que un aviso perdido no deja un pago sin registrar.
- **Cuentas receptoras (`bankAccountId`).** Cada proveedor cobra a su propia cuenta; en la demo, los centavos llegan a la cuenta del equipo.

## Cómo evitamos cobrar dos veces

- Un pedido no puede tener dos cobros activos; lo impide la base de datos, no solo el código.
- Si Pey no responde a tiempo, no se manda otro cobro: el pedido espera a que el conciliador sepa qué pasó.
- Solo una función marca un pedido como pagado, y lo hace igual venga el pago del webhook o del conciliador.
- Los montos se manejan en centavos enteros; el total lo calcula el código, no una IA.

Probamos estos casos con pruebas automáticas que mandan cobros simultáneos, cortan la respuesta de Pey y repiten avisos. [comprobar: número final de pruebas en `main`]

## Pruébalo

La página pública explica el recorrido paso a paso y enlaza al bot. En la demo, la persona hace de repartidor y de tienda en un pedido de ejemplo de 19 centavos, y solo puede cobrarse a su propio teléfono verificado. [comprobar: enlace de la demo y del bot]

Hace falta Telegram y un banco con CoDi activo en el mismo número.

## Para quién es

Proveedores pequeños y medianos que surten a tiendas de barrio, y tiendas que quieren pagar solo lo que recibieron, sin efectivo y con comprobante. [comprobar: qué dijeron las personas que lo probaron, citado con su permiso]

## Equipo

Rafael Soto Padilla y Jaaziel.
