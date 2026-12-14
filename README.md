# cheKalo

**Se cobra lo que llegó, y si algo faltó, queda la evidencia.**

> Borrador inicial de la idea. Va a cambiar conforme la construyamos y la probemos con usuarios reales.

Proyecto para [Hackatón México 2026](https://hackatonmexico.com/). Usa CoDi a través de la API de pey.

## El problema

Un proveedor surte a una tiendita y no siempre llega lo que dice la nota: faltan cajas o algo viene dañado. La cuenta se corrige a mano y después hay que cuadrar el pago con el pedido.

Es nuestra hipótesis de partida y falta validarla con proveedores y tiendas.

## La idea

Un bot de chat que ajusta la cuenta a lo que de verdad se entregó y manda el cobro en ese momento, con el desglose de cada artículo.

## Cómo funcionaría

1. **Alta:** el proveedor sube un Excel con folio del pedido, tienda, teléfono, artículo, cantidad y precio.
2. **Verificación:** la tienda acepta en el chat y paga un cobro de prueba de $0.01.
3. **Entrega:** el repartidor abre el pedido y marca "Entrega completa" o escribe qué faltó o llegó dañado.
4. **Evidencia:** si hubo un problema, el bot pide una foto de lo dañado o de lo que sí se entregó.
5. **Ajuste:** el bot recalcula el total y el repartidor lo confirma.
6. **Cobro:** la tienda revisa el desglose y la foto, y acepta u objeta. Si acepta, aprueba el pago en la app de su banco.
7. **Cierre:** al confirmarse el pago, el pedido queda pagado y se avisa a ambas partes.

### Ejemplo

| Artículo | Pedido | Entregado | Precio | Total |
|---|---:|---:|---:|---:|
| Refresco | 10 | 8 | $180 | $1,440 |
| Agua | 5 | 5 | $90 | $450 |
| Galletas | 4 | 3 | $120 | $360 |
| **Total** | **$2,730** | | | **$2,250** |

## Reglas del producto

- El dinero va directo de la tienda a la cuenta del proveedor; cheKalo nunca lo guarda.
- Cada pago lo aprueba la tienda en su banco. CoDi no hace cargos automáticos.
- La IA interpreta mensajes, pero no decide montos: el total lo calcula el código y lo confirma una persona.
- La foto es evidencia; no cambia el total por sí sola.
- Solo se envían cobros a tiendas que aceptaron recibirlos.

## Alcance

**Primera versión**

- [ ] Cobro real de $0.01 con CoDi y aviso de pago
- [ ] Carga de pedidos desde Excel con formato fijo
- [ ] Bot de Telegram para repartidor y tienda
- [ ] Ajuste de la entrega y desglose por artículo
- [ ] Foto como evidencia
- [ ] Panel sencillo y demo pública

**Si alcanza el tiempo**

- [ ] QR por pedido
- [ ] Notas de voz
- [ ] WhatsApp
- [ ] Ventas a consignación

**Después:** códigos por caja, facturación, crédito, inventario y rutas.

## Página pública

Es la página que ve el jurado: una sola página que se recorre deslizando hacia abajo. Explica el problema, cuenta el recorrido de un pedido en 6 pasos (llega, faltante, evidencia, ajuste, cobro y pagado), muestra cómo viaja el cobro entre el bot, cheKalo, Pey y el banco, enlaza a la demo en Telegram y lista los últimos pedidos de la demo sin nombres ni teléfonos.

Está hecha con React, TypeScript y Vite, con animaciones de [motion](https://motion.dev) que respetan la opción de reducir movimiento del sistema. FastAPI la sirve desde `frontend/dist`, así que en el servidor no hay un segundo proceso. Detalles en [frontend/README.md](frontend/README.md).

## Estructura

| Carpeta | Qué hay |
|---|---|
| `chekalo/` | Servidor en Python: FastAPI, base de datos SQLite y arranque (`app.py`) |
| `chekalo/cobros/` | Cliente de Pey, servicio de cobros, webhook de pagos y conciliador |
| `chekalo/web/` | Página pública, `/salud`, `/api/publico/*` y panel interno |
| `frontend/` | Página pública en React |
| `despliegue/` | Caddy, systemd, respaldo y la guía para desplegar en Ubuntu |
| `tests/` | Pruebas con `pytest` |
| `docs/` | Arquitectura y plan de trabajo |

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

## Llaves y datos privados

Las llaves de pey, los tokens del bot y los datos de clientes no se suben al repositorio.
