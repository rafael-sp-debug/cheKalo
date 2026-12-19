<p align="center">
  <img src="docs/img/portada.gif" alt="Portada de cheKalo: Se cobra lo que llegó. Ticket de ejemplo: llegaron 8 de 10 refrescos y 3 de 4 galletas; el cobro baja de $2,730 a $2,250." width="100%">
</p>

<h1 align="center">cheKalo</h1>

<p align="center"><b>Se cobra lo que llegó, y si algo faltó, queda la evidencia.</b></p>

<p align="center">
  <a href="https://chekalo.duckdns.org"><b>Ver la página</b></a> ·
  <a href="https://youtu.be/nTsfB3mg9E8"><b>Ver el video</b></a> ·
  <a href="#así-se-cobra-lo-que-llegó">Cómo funciona</a> ·
  <a href="#pruébalo-tú">Pruébalo</a> ·
  <a href="#correr-en-local">Correr en local</a> ·
  <a href="docs/arquitectura.md">Arquitectura</a>
</p>

Proyecto para [Hackatón México 2026](https://hackatonmexico.com/). Cobra con CoDi a través de la API de Pey.

El proveedor surte y la nota no cuadra con lo que llegó: faltan piezas o algo viene dañado, y la cuenta se corrige a
mano. **cheKalo ajusta el total a la entrega y manda el cobro por ese monto**, con el desglose de cada artículo.

## El video

<p align="center">
  <a href="https://youtu.be/nTsfB3mg9E8"><img src="docs/img/video.png" alt="Ver el video de cheKalo: 2 minutos y 20 segundos, con un cobro CoDi real" width="100%"></a>
</p>

## Cobros reales

Dos cobros de $0.16 hechos con el bot publicado y pagados desde un banco. Los datos de las cuentas están tapados.

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/img/pago-aviso.gif" alt="La tienda acepta, aprueba el cobro CoDi en su banco y el bot avisa que quedó pagado" width="320"></td>
    <td width="50%" align="center"><img src="docs/img/pago-qr.gif" alt="La tienda pide un código QR, se paga desde el banco y el bot avisa que quedó pagado" width="320"></td>
  </tr>
  <tr>
    <td><b>Con aviso al banco.</b> La tienda acepta, la solicitud llega a la app de su banco y ella la aprueba.</td>
    <td><b>Con código QR.</b> La tienda lo pide en el mismo chat y se escanea con la app del banco.</td>
  </tr>
</table>

## Así se cobra lo que llegó

Un pedido de ejemplo, paso a paso, tal como lo cuenta la página. En la demo cada pieza cuesta un centavo.

<table>
  <tr>
    <td width="50%"><img src="docs/img/paso-1.png" alt="Paso 1: el bot muestra el pedido de ejemplo"></td>
    <td width="50%"><img src="docs/img/paso-2.png" alt="Paso 2: el repartidor marca lo que faltó y el bot arma el desglose"></td>
  </tr>
  <tr>
    <td><b>1. Llega.</b> El bot muestra lo que el proveedor mandó en la nota; el repartidor elige entre entrega completa o un problema.</td>
    <td><b>2. Faltante.</b> El repartidor toca un botón por cada pieza que faltó o llegó dañada. El bot arma el desglose por artículo y pide confirmar.</td>
  </tr>
  <tr>
    <td><img src="docs/img/paso-3.png" alt="Paso 3: caja con evidencia"></td>
    <td><img src="docs/img/paso-4.png" alt="Paso 4: tabla de pedido contra entrega y total ajustado"></td>
  </tr>
  <tr>
    <td><b>3. Evidencia.</b> Si hubo un problema, el bot pide una foto. La tienda la ve junto al desglose; no cambia el total.</td>
    <td><b>4. Ajuste.</b> El código recalcula con lo entregado: de $0.19 a $0.16. Una persona confirma el total.</td>
  </tr>
  <tr>
    <td><img src="docs/img/paso-5.png" alt="Paso 5: solicitud de cobro CoDi en una pantalla genérica de banco"></td>
    <td><img src="docs/img/paso-6.png" alt="Paso 6: pedido pagado y avisos a la tienda y al repartidor"></td>
  </tr>
  <tr>
    <td><b>5. Cobro.</b> La tienda acepta y le llega un cobro CoDi por el total ajustado. Ella lo aprueba en su banco.</td>
    <td><b>6. Pagado.</b> Al confirmarse el pago, el pedido queda pagado y se avisa a las dos partes.</td>
  </tr>
</table>

Con precios reales el mismo pedido se ve así:

| Artículo | Pedido | Llegó | Precio | Total |
|---|---:|---:|---:|---:|
| Refrescos | 10 | 8 | $180 | $1,440 |
| Aguas | 5 | 5 | $90 | $450 |
| Galletas | 4 | 3 | $120 | $360 |
| **A cobrar** | | | **antes $2,730** | **$2,250** |

## Cómo viaja el cobro

<p align="center">
  <img src="docs/img/dinero.gif" alt="Recorrido del dinero: la tienda aprueba el cobro y el dinero va directo al proveedor" width="100%">
</p>

1. **Bot:** el repartidor confirma el total y la tienda acepta. El bot lleva los mensajes; los montos no salen de él.
2. **cheKalo** pide el cobro por la API de Pey, por el monto que calculó.
3. **Pey** presenta la solicitud como un cobro **CoDi**, que llega al banco de la tienda ligado a su número.
4. Con el pago aprobado, el dinero pasa **directo al proveedor** y Pey avisa a cheKalo.
5. cheKalo comprueba que el monto coincida y marca el pedido como **pagado**. Si un aviso se pierde, el conciliador
   lo recupera consultando a Pey.

## Reglas del producto

- El dinero va directo de la tienda a la cuenta del proveedor; cheKalo nunca lo guarda.
- Cada pago lo aprueba la tienda en su banco. CoDi no hace cargos automáticos.
- El total lo calcula el código y lo confirma una persona.
- La foto es evidencia; no cambia el total por sí sola.
- Solo se envían cobros a tiendas que aceptaron recibirlos. El bot toma el número del contacto que la persona
  comparte; nunca se escribe a mano.

## Pruébalo tú

Sin Telegram ni banco, [la página](https://chekalo.duckdns.org) trae una simulación con los dos teléfonos:

<p align="center">
  <img src="docs/img/demo.gif" alt="Simulación de la página: el repartidor marca lo que faltó y la tienda recibe el total ajustado" width="620">
</p>

La demo corre en Telegram: tú haces de repartidor y de tienda, y el cobro de $0.16 llega a una cuenta de pruebas de Pey y no se devuelve.
Necesitas Telegram y un banco con CoDi activo en el mismo número. Entra a [@chekalo_mx_bot](https://t.me/chekalo_mx_bot) y escribe `/demo`. Puedes pagar con el cobro que llega a tu banco o con un código QR, y al
pagar recibes un enlace al comprobante. Cada persona puede hacer hasta 3 cobros de demo cada 24 horas.

| Comando | Quién | Para qué |
|---|---|---|
| `/demo` | Cualquiera | Crear un pedido de ejemplo |
| `/pedidos` | Tienda | Revisar, aceptar o pagar; pedir otro cobro si el anterior venció |
| `/entregas` | Repartidor | Abrir las entregas pendientes |
| `/invitar` | Proveedor | Crear un enlace para un repartidor |
| `/cancelar` | Proveedor | Cancelar un pedido que todavía no se acepta |
| `/resumen` | Proveedor; también tras `/demo` | Ver lo cobrado hoy, lo que falta por cobrar y lo que más faltó |
| `/ayuda` | Cualquiera | Ver qué puede hacer el bot |

<img src="docs/img/pedidos.png" alt="Últimos pedidos de la demo, sin nombres ni teléfonos" width="100%">

La página lista los diez pedidos de demo más recientes, sin nombres ni teléfonos.

Con el pedido pagado, la tienda puede pedir de nuevo lo que faltó o llegó dañado, y tienda y proveedor se califican en privado.
La tienda ve en `/pedidos` lo que recibió y lo que faltó en 30 días, y el proveedor ve en `/resumen` lo que más pide cada tienda y puede preguntarle si quiere lo mismo.

## Estado

| Parte | Estado |
|---|---|
| Cliente de Pey, cobros, aviso de pago y conciliador | Hecho; probado con dobles y con cobros reales por push y por código QR |
| Pedidos desde Excel, accesos de tienda y repartidor | Hecho |
| Bot de Telegram con ajuste, foto y cobro | Hecho; probado con el bot real, del pedido al comprobante |
| Demo para el jurado | Hecha |
| Página pública y panel interno | Hechos |
| Despliegue | Hecho: [chekalo.duckdns.org](https://chekalo.duckdns.org) |
| Primer cobro CoDi pagado desde un banco ($0.14) | Hecho |
| Cobro real con código QR ($0.16) | Hecho |
| Pruebas con tiendas y repartidores reales | Pendiente |

## Lo que sigue

Hoy funciona en Telegram, con botones o con palabras, y cobra por CoDi. Esto es lo que queremos agregar:

- **WhatsApp:** el mismo recorrido, en la app que las tiendas ya usan.
- **Alta de proveedores en línea:** que cada proveedor se registre y conecte su cuenta sin ayuda del equipo.
- **Inventario de la tienda:** hoy el bot muestra lo que recibió; falta saber cuánto le queda, para avisar antes de que
  se acabe.
- **Reporte de faltantes:** qué productos faltan o se dañan más, por ruta y por semana.
- **Factura correcta a la primera:** al confirmarse el pago, emitir la factura por lo que de verdad llegó, sin notas de
  crédito por faltantes.

## Página pública

Una sola página que se recorre deslizando, con la paleta del proyecto: verde `#134A31`, crema `#F3EAD6` y kraft
`#E7D6B2`. Está hecha con React, TypeScript y Vite, con animaciones de [motion](https://motion.dev) que respetan la
opción de reducir movimiento del sistema. FastAPI la sirve desde `frontend/dist`, así que en el servidor no hay un
segundo proceso. Detalles en [frontend/README.md](frontend/README.md).

## Estructura

| Carpeta | Qué hay |
|---|---|
| `chekalo/` | Servidor en Python: FastAPI, base de datos SQLite y arranque (`app.py`) |
| `chekalo/pedidos/` | Pedidos, accesos, carga de Excel y demo |
| `chekalo/bot/` | Bot de Telegram |
| `chekalo/cobros/` | Cliente de Pey, servicio de cobros, webhook de pagos y conciliador |
| `chekalo/web/` | Página pública, `/salud`, `/api/publico/*` y panel interno |
| `frontend/` | Página pública en React |
| `despliegue/` | Caddy, systemd, respaldo y la guía para desplegar en Ubuntu |
| `tests/` | Pruebas con `pytest` |
| `docs/` | Arquitectura, plan de trabajo, procesos e imágenes del README |

## Correr en local

Requisitos: Python 3.10 o más y Node 26.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # PEY_MODO=falso: nada sale a la red
cd frontend && npm ci && npm run build && cd ..
uvicorn chekalo.app:app --workers 1 --port 8000
```

La página queda en http://127.0.0.1:8000 y la API en `/api/publico/config` y `/api/publico/pedidos-demo`. Para trabajar solo en la página con recarga automática, deja corriendo `uvicorn` y en otra terminal ejecuta `npm run dev` dentro de `frontend/`; Vite manda `/api` al puerto 8000. Si `uvicorn` no está corriendo, la sección de pedidos muestra un error.

Pruebas:

```bash
pytest -q
cd frontend && npm run lint && npx vitest run
```

Para desplegar en un servidor, sigue [despliegue/README.md](despliegue/README.md).

## Documentos

- [Arquitectura](docs/arquitectura.md)
- [Plan de trabajo](docs/plan-de-trabajo.md)
- [Procesos del equipo](docs/procesos.md): instalar, probar, cobro de prueba y ramas
- [Despliegue](despliegue/README.md)
- [Página pública](frontend/README.md)
- Entrega: [descripción](docs/descripcion.md), [instrucciones de prueba](docs/instrucciones-de-prueba.md), [guion del video](docs/guion-video.md) y [lista de revisión](docs/lista-de-entrega.md)

## Llaves y datos privados

Las llaves de pey, los tokens del bot y los datos de clientes no se suben al repositorio.

## Licencia

Copyright (C) 2026 Rafael Soto Padilla y Leyberth Jaaziel Castillo Guerra.

cheKalo es software libre bajo la [GNU Affero General Public License v3.0](LICENSE). Puedes usarlo, estudiarlo y
modificarlo, pero si lo distribuyes o lo ofreces como servicio en red, debes publicar tu código fuente bajo la misma
licencia. Para otros términos de uso, contacta al equipo.
