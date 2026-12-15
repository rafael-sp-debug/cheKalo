<!--
BORRADOR para el portal de entrega. Máximo 1000 palabras (este comentario no cuenta: se borra al enviar).
Antes de enviar:
- Quitar este comentario.
- Cambiar <página> y <bot> por los enlaces reales y probarlos desde un teléfono que nunca los abrió.
- Seguir los pasos con alguien ajeno al equipo y corregir lo que no entienda.
- Contar con: sed '/<!--/,/-->/d' docs/instrucciones-de-prueba.md | wc -w
-->

# Cómo probar cheKalo

La prueba completa toma unos 5 minutos. Haces de repartidor y de tienda en un pedido de ejemplo, y al final pagas
16 centavos desde la app de tu banco con CoDi.

## Qué necesitas

- Un teléfono con **Telegram**.
- Un **banco con CoDi activo** en el **mismo número** que usas en Telegram. Sin CoDi puedes hacer todo el recorrido
  menos el pago.
- Un número de México: CoDi no cobra a números de otros países.

El cobro llega a la cuenta del equipo, que hace de proveedor. cheKalo no guarda dinero ni pide datos bancarios.

## Antes de empezar: la página

Abre **<página>**. Al bajar, la página cuenta el mismo recorrido que vas a hacer, en 6 pasos, y cómo viaja el cobro
entre el bot, cheKalo, Pey y tu banco. Al final están los últimos pedidos de la demo, sin nombres ni teléfonos.

## La demo, paso a paso

1. **Entra al bot.** Toca «Probar la demo» en la página, o abre **<bot>** en Telegram y escribe `/demo`.
2. **Comparte tu número.** Toca el botón «Compartir mi teléfono». El bot toma el número de tu cuenta de Telegram; no
   se puede escribir a mano, así que nadie puede mandarle cobros a otra persona.
3. **Como repartidor, revisa el pedido.** El bot muestra un pedido de ejemplo: 10 refrescos, 5 aguas y 4 galletas, a
   un centavo cada pieza. Total: $0.19. Cada mensaje dice si te habla como repartidor o como tienda.
4. **Marca lo que faltó.** Escribe «faltaron 2 refrescos y 1 galleta», o toca «Hubo un problema». Toca dos veces «Faltó 1» en los refrescos y una vez en las
   galletas (o «Dañado 1» si prefieres marcarla rota). Cada toque actualiza el desglose. Si te equivocas, toca
   «Reiniciar». Al terminar, toca «Listo».
5. **Manda la evidencia.** El bot pide una foto de lo dañado o de lo que sí llegó. Manda cualquier foto o toca
   «Seguir sin foto». La foto acompaña al desglose; no cambia el total.
6. **Confirma el total.** El bot recalcula con lo que llegó y muestra **$0.16**. Toca «Confirmar $0.16».
7. **Como tienda, revisa y acepta.** Ahora el bot te habla como tienda: ves el desglose por artículo y la foto. Toca
   «Aceptar y pagar $0.16». También puedes tocar «Objetar» y escribir el motivo; el pedido regresa al repartidor
   para corregirlo.
8. **Aprueba en tu banco.** Te llega una solicitud de cobro CoDi por $0.16 en la app de tu banco. Tienes **6
   minutos** para aprobarla. Antes compara el código de 4 caracteres del chat con el que muestre tu banco: si ves
   otro, no la apruebes.
   **O paga con QR:** en el paso 7 toca «Aceptar y pagar con código QR». El bot manda una imagen; ábrela en una
   computadora y escanéala con la app de tu banco. Págala una sola vez.
9. **Listo.** Al confirmarse el pago, el bot avisa que el pedido quedó pagado, y el pedido aparece como «Pagado» en
   la lista de la página (toca «Actualizar lista»). Abre el enlace «Comprobante» del aviso: muestra lo que se pidió,
   lo que llegó y lo que pagaste.
10. **Pide lo que faltó y califica.** En el aviso de pago toca «Pedir lo que faltó»: se crea un pedido con las piezas
    que no llegaron. Entrégalo, págalo y toca «Calificar la entrega».
11. **Mira el día del proveedor.** Escribe `/resumen`: lo cobrado hoy, lo que falta por cobrar y lo que más faltó,
    solo con tus pedidos de ejemplo.

## Qué conviene observar

- **El total sale del código, no del chat.** Se calcula pieza por pieza con lo que marcaste, y lo confirma una
  persona antes de cobrar.
- **Nunca se cobra dos veces.** Toca «Aceptar y pagar» varias veces seguidas: llega una sola solicitud.
- **El pago se registra aunque se pierda un aviso.** Si el aviso de Pey no llega, un proceso revisa cada minuto
  los cobros pendientes y cierra el pedido igual.
- **Si no apruebas a tiempo,** el bot avisa que el cobro venció y ofrece «Enviar otro cobro». El pedido solo puede
  quedar pagado una vez.

## Si algo no sale

| Ves esto | Qué pasa |
|---|---|
| «Ese número no es de México…» | CoDi solo cobra a números mexicanos. |
| «Ya creaste muchos pedidos de ejemplo hoy» | La demo tiene un límite diario por persona para cuidar los cobros reales. |
| «Estamos confirmando si el cobro salió» | Pey no respondió a tiempo. No se manda otro cobro hasta saber qué pasó; espera un minuto. |
| No llega nada a tu banco | Revisa que CoDi esté activo en el mismo número que Telegram. Cuando el bot avise que el cobro venció (unos 8 minutos), toca «Pagar con código QR» o pide otro cobro. |
| «Los cobros están pausados por ahora» | El equipo detuvo los cobros reales; el resto del recorrido funciona. |

Para volver a empezar, escribe `/demo` otra vez.

## El flujo real del proveedor

En la demo una sola persona hace todos los papeles. En el uso real:

- El **proveedor** sube un Excel con folio, tienda, teléfono, artículo, cantidad y precio, e invita a sus
  repartidores con un enlace.
- La **tienda** acepta recibir cobros de ese proveedor y verifica su número con un cobro de $0.01.
- El **repartidor** abre la entrega con `/entregas` y la **tienda** ve sus pedidos con `/pedidos`.

Este flujo se muestra en el video.

## Probarlo sin teléfono

El código está en el repositorio. Con Python 3.10 y Node 26:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
cd frontend && npm ci && npm run build && cd ..
uvicorn chekalo.app:app --workers 1 --port 8000
```

La página queda en http://127.0.0.1:8000. Con `PEY_MODO=falso` (el valor del ejemplo) nada sale a la red. Para ver
las pruebas automáticas, incluidas las de cobros simultáneos y avisos repetidos:

```bash
pytest -q
```
