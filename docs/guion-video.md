# Guion del video (máximo 3:00)

Las seis escenas suman 2:50 y dejan 10 segundos de margen. El video **debe** mostrar un cobro CoDi completo con
dinero real: creación, aprobación en el banco y aviso de pagado. La voz se puede leer tal cual.

## Antes de grabar

- Hacer primero una prueba completa sin grabar: el cobro tiene que llegar al banco y quedar en «Pagado».
- Un teléfono con Telegram y la app del banco con CoDi activo, en el mismo número. Con `/demo`, una persona hace de
  repartidor y de tienda.
- Tener lista en la galería una foto de una caja dañada, sin personas ni direcciones.
- Activar "no molestar". Grabar la pantalla del teléfono, y la página en la computadora a 1280 de ancho.
- Si la app del banco no deja grabar la pantalla, grabar esa parte con otro teléfono.
- **Nada de datos privados:** tapar teléfono, saldo, CLABE, nombres y notificaciones. Compartir el contacto antes de
  empezar a grabar.
- El cobro vence a los 6 minutos: aprobarlo en cuanto llegue.

## Escenas

### 1. El problema (0:00–0:20)

**En pantalla:** portada de la página; esperar a que el ticket tache $2,730 y muestre $2,250.

> Un proveedor surte una tienda. La nota dice diez refrescos, pero llegaron ocho. ¿Cuánto se paga? Hoy eso se
> corrige a mano, con pluma y discusiones. Con cheKalo, se cobra lo que llegó.

### 2. El repartidor marca lo que faltó (0:20–1:00)

**En pantalla:** bot de Telegram, `/demo`. Escribir «faltaron 2 refrescos y una galleta rota» y tocar
«Listo». Mandar la foto y tocar «Confirmar $0.16».

> Todo pasa en Telegram, sin instalar otra app. Este es un pedido de prueba, de diecinueve centavos. El repartidor
> lo escribe como lo diría: faltaron dos refrescos y una galleta rota. También puede usar botones. Manda una foto como evidencia.
> El total baja solo, de diecinueve a dieciséis centavos. Lo calcula el código, y una persona lo confirma.

### 3. La tienda acepta y paga (1:00–1:45)

**En pantalla:** mensaje «Como tienda» con el desglose; tocar «Aceptar y pagar $0.16». Cambiar a la app del banco,
abrir la solicitud CoDi y aprobarla.

> La tienda recibe el desglose: qué se pidió, qué llegó y cuánto se cobra. Si no está de acuerdo, puede objetar.
> Si acepta, cheKalo pide el cobro a Pey, y la solicitud CoDi llega a la app de su banco. Este cobro es real.
> Nadie le descuenta nada en automático: la tienda revisa el monto y lo aprueba.

### 4. Pagado (1:45–2:05)

**En pantalla:** regresar a Telegram con el aviso de pagado; abrir el enlace «Comprobante» y mostrar el botón «Pedir lo que faltó»; después, «Últimos pedidos de la demo» en la página,
tocar «Actualizar lista» y mostrar el pedido en «Pagado».

> Pey avisa, y el pedido queda pagado para los dos. El dinero va directo a la cuenta que cobra. cheKalo nunca lo
> guarda. La tienda recibe su comprobante y, con un toque, vuelve a pedir lo que faltó.

### 5. Qué pasa si algo falla (2:05–2:35)

**En pantalla:** sección «Cómo viaja el cobro»; dejar que avance hasta «El dinero viaja» y tocar el paso 6, «Aviso de pago».

> ¿Y si algo falla? Cada aviso de Pey se verifica con su firma. Si el aviso se pierde, cheKalo consulta cada minuto
> y cierra el pedido de todos modos. Si el cobro vence, se puede pedir otro, y los avisos repetidos no cuentan dos
> veces.

### 6. Cierre (2:35–2:50)

**En pantalla:** demo del teléfono en «Pruébalo tú»; terminar en la portada con la dirección `chekalo.duckdns.org`.

> cheKalo es para quienes surten tiendas de barrio, y para las tiendas que quieren pagar solo lo que recibieron.
> Hoy funciona en Telegram; el siguiente paso es WhatsApp. Pruébalo en chekalo punto duckdns punto org.

## Qué no decir

- Que una IA interpreta los mensajes: el bot los entiende con reglas, y si duda muestra los botones.
- Que el dinero llega a la cuenta del equipo, si se graba con la cuenta de pruebas de Pey.

## Después de grabar

- Revisar cuadro por cuadro que no se vea ningún dato privado.
- Subir como "no listado" o público, y abrir el enlace en una ventana privada sin sesión.
- Poner el enlace en `VIDEO_URL` del `.env` del servidor para que la página lo muestre, y reiniciar el servicio.
