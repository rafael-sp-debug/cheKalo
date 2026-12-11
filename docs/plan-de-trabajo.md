# Plan de trabajo para dos personas

Entrega interna: **lunes 14 de diciembre**. Cierre oficial: **martes 15, 23:59, hora de la Ciudad de México**.

El diseño completo está en [arquitectura.md](arquitectura.md). Cada tarea tiene su issue, con criterios para darla por terminada.

## Quién lleva qué

- **Persona A, Rafael (`rafael-sp-debug`): dinero y servidor.** API de Pey, cobros, avisos de pago, página web y despliegue.
- **Persona B, Jaaziel (`Jaaziel21`): conversación y pedido.** Excel, cálculo, estados del pedido, bot de Telegram e interpretación de mensajes.

**La única espera obligada al inicio es la tarea 001:** A la termina el viernes antes de mediodía y B la necesita para empezar la 006. Mientras tanto, B hace la 002, que no depende de nada.

Después avanzan en paralelo hasta la integración del domingo. B prueba el bot con `CobrosFalsos`, un servicio de cobros simulado. A prueba los cobros con pedidos de ejemplo. Las dos mitades solo comparten `contrato.py`, `dobles.py` y `esquema.sql`.

## Calendario

| Día | A | B |
|---|---|---|
| Vie 11 | 001 cimientos, 003 cliente de Pey y primer $0.01 | 002 Excel y cálculo, 006 pedidos |
| Sáb 12 | 004 cobros, 005 webhook y conciliador | 007 bot completo con `CobrosFalsos` |
| Dom 13 | 009 web y despliegue | 010 demo del jurado, 008 interpretación |
| Dom 13 tarde | 011 integración, pago real y prueba con personas | 011 |
| Lun 14 | 012 video, textos y entrega | 012 |
| Mar 15 | Reserva. Solo arreglos, nada nuevo | Reserva |

**Domingo a las 21:00 se congelan las funciones.** Lo que no esté fusionado no entra.

Orden de recorte, de lo primero a lo último:

1. Panel del proveedor (`/panel`). La página pública se queda.
2. Interpretación con IA (008). Los botones hacen lo mismo.
3. Invitación de repartidores: el proveedor hace de repartidor.
4. Cobro de verificación de $0.01, quedando el consentimiento y el teléfono verificado.
5. Reapertura tras objeción: el proveedor cancela y sube otro pedido.

**No se recorta nunca:** el candado del cobro, el estado `INCIERTO`, la firma del webhook, el conciliador, los límites de la demo y el video con pago real.

## Lo que solo puede hacer una persona

| Id | Acción | Quién | Antes de |
|---|---|---|---|
| H1 | Perfil en portal.pey.mx, cuenta receptora y llave de producción. Registrar la cuenta propia ya: tarda hasta 5 días hábiles; mientras, la cuenta de pruebas de Pey, cuyos pagos no se devuelven | A | Vie mediodía |
| H2 | Segunda llave para desarrollo, porque cada llave admite un webhook | A | Sáb |
| H3 | Tres bots en BotFather: A, B y producción. El proyecto no puede llamarse como algo oficial de Pey | B | Vie |
| H4 | Contratar el servidor y apuntar un dominio o subdominio | A | Sáb |
| H5 | Crear el webhook en el portal y guardar el secreto en el servidor | A | Dom mañana |
| H6 | Un teléfono con CoDi activo, con el mismo número en Telegram, para aprobar pagos reales | Ambos | Vie tarde |
| H7 | Conseguir un proveedor o repartidor y una tienda para probar y opinar | Ambos | Dom |
| H8 | Elegir proveedor de IA y crear la llave, o decidir ir sin IA | B | Sáb noche |
| H9 | Verificar que ambos estén registrados en pey.build y vinculados al mismo proyecto | Ambos | Vie |
| H10 | Grabar el video y enviar la entrega | Ambos | Lun |

Las llaves y los tokens van en el archivo `.env` de cada quien. Nunca en GitHub, issues ni chats.

## Cómo trabajamos en GitHub

1. Toma el siguiente issue asignado a ti, en el orden del calendario.
2. Crea una rama desde `main` con el número de la tarea, por ejemplo `004-cobros`.
3. Abre un pull request pequeño que diga `Closes #N`, con el número del issue.
4. La otra persona lo revisa. Si es `critico`, lee el cambio completo antes de fusionar.
5. Antes de fusionar, `pytest -q` debe pasar.

Para no estorbarse:

- Cada quien edita solo sus archivos (arquitectura, sección 1). Si necesitas un cambio en los del otro, pídelo.
- `contrato.py`, `dobles.py` y `esquema.sql` se congelan al terminar la tarea 001. Cambiarlos requiere un pull request aparte, aprobado por los dos.
- Dos cortes de 10 minutos al día: en la mañana, qué sigue; en la noche, qué se fusionó y qué se recorta.
