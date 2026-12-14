# Lista de revisión antes de enviar

La hace **la persona que no escribió los textos**, en orden, antes de tocar "Enviar" en el portal. Cierre oficial:
**martes 15 de diciembre, 23:59, hora de la Ciudad de México**. Conviene enviar antes de las 20:00.

## 1. Revisión automática

Desde la raíz del repositorio, con el entorno virtual activo:

```bash
despliegue/revisar-entrega.sh <dominio>
```

Debe terminar en "Todo bien". Revisa textos (límite de palabras, comentarios de borrador y marcas sin llenar),
llaves en el historial, las pruebas y el servidor desplegado.

## 2. Servidor

- [ ] Monitor externo sobre `https://<dominio>/salud` activo y en verde (paso 11 de `despliegue/README.md`).
- [ ] Copia de la base hecha hoy: `ls -l /opt/chekalo/respaldos` muestra el archivo de la fecha.
- [ ] `.env` con `COBROS_ACTIVOS=1`, `MONTO_MAXIMO_CENTAVOS=100` y `PEY_MODO=real`.
- [ ] `/salud` responde `{"estado":"ok"}`: el bot y el conciliador están vivos.

## 3. Desde un dispositivo que nunca abrió nada

Un teléfono o una ventana privada, sin sesión en GitHub, Telegram web ni Pey:

- [ ] La página abre por HTTPS, sin avisos del navegador, y "Probar la demo" lleva al bot.
- [ ] El video abre y se reproduce sin iniciar sesión. Dura 3:00 o menos.
- [ ] El repositorio, o el acceso que pida el portal, abre para alguien de fuera. Si el repositorio es privado,
      el jurado debe tener acceso antes del cierre.
- [ ] Ningún enlace pide permiso ni lleva a una página de inicio de sesión.

## 4. La demo, completa

- [ ] Alguien ajeno al equipo sigue `docs/instrucciones-de-prueba.md` sin ayuda y llega a "Pagado".
- [ ] Anotar qué no entendió y corregir el texto antes de enviar.
- [ ] El pedido aparece como pagado en la lista de la página.

## 5. Textos que van al portal

- [ ] La descripción y las instrucciones se pegan **sin** el comentario de borrador del inicio.
- [ ] Solo se afirma lo comprobado: si algo no se probó con dinero real, la frase se quita.
- [ ] Las opiniones de quienes lo probaron se citan con su permiso.
- [ ] `docs/componentes.md` dice qué proveedor de IA se usa o que se va sin IA, y qué servidor.
- [ ] No hay teléfonos, saldos, CLABE ni nombres de clientes en el video, las capturas ni los textos.
- [ ] Nada sugiere respaldo de Pey ni de Banco de México.

## 6. Después de enviar

- [ ] Captura del portal con la entrega registrada y su hora.
- [ ] Dejar el servidor encendido y el monitor activo hasta que termine la evaluación.
- [ ] Si se cambia algo después del envío, anotarlo en el issue #12 con la hora.
