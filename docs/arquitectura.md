# Arquitectura de cheKalo

Fecha: 10 de diciembre de 2026. Entrega interna: lunes 14. Cierre oficial: martes 15, 23:59 CDMX.

Marcas: **[SPEC]** comprobado en la [especificación de la API de Pey](https://docs.pey.mx/openapi.json); **[DOC]** leído en docs.pey.mx; **SUPUESTO** sin comprobar.

El reparto de tareas y las fechas están en [plan-de-trabajo.md](plan-de-trabajo.md).

## Objetivo

Un proveedor surte a una tiendita, el repartidor registra lo que de verdad llegó y la tienda recibe un cobro CoDi por ese total exacto, en el mismo chat y con el desglose a la vista.

## Alcance

- Carga de pedidos desde un Excel de formato fijo.
- Bot de Telegram para proveedor, repartidor y tienda.
- Ajuste por artículo (faltante o dañado), con texto libre o con botones, y foto como evidencia.
- Cobro CoDi por notificación push o por código QR, con aviso de pago, vencimiento y reintento seguro.
- Verificación de la tienda con un cobro de $0.01.
- Página pública y modo demo para el jurado.

## Fuera de alcance

Códigos por caja, facturas, crédito, inventario, rutas, pagos parciales, devoluciones, cantidades con decimales (kilos), notas de voz, WhatsApp, consignación y mostrar el QR en la página. No hay devolución automática: si alguien paga dos veces, el sistema lo detecta y avisa, y el proveedor devuelve por su banco.

## Estado actual

El repo solo tiene `README.md` y `.gitignore`. Este último ya ignora `.env`, `/data/`, `*.db` y `*.xlsx`, salvo los de `ejemplos/`. No hay código que respetar ni pruebas previas.

Lo que impone la API de Pey:

| Hecho | Consecuencia |
|---|---|
| `POST /codi/pn` no ofrece clave de idempotencia **[SPEC]** | Nunca se repite un POST automáticamente |
| No existe un endpoint para cancelar un cobro **[SPEC]** | Solo hay un intento vivo a la vez; se espera a que venza |
| `GET /transaction/{id}` devuelve `PENDING` o `PAID` **[SPEC]** | Se puede reparar un webhook perdido |
| Un QR se puede pagar más de una vez hasta que vence **[SPEC]** | Se sigue revisando después de pagado; otro pago emite `PAGO_DUPLICADO` |
| `GET /transaction/codi/qr/{id}` lista los pagos de un QR, 20 por página **[SPEC]** | Los pagos de un QR se buscan por su id; si responde 404, con cualquier tipo, se leen todos los de su clave |
| `GET /transaction/api-key` lista 80 por página, de la más nueva a la más vieja **[SPEC]** | Se puede buscar un cobro del que no tenemos id |
| `expiration` mínimo 360 s; `amount` en pesos, no centavos **[SPEC]** | La conversión vive en un solo lugar: `cobros/pey.py` |
| `externalMetadata` regresa siempre como cadenas **[DOC]** | Se concilia con una clave de texto propia |
| Cada llave admite un solo webhook **[DOC]** | Desarrollo y producción usan llaves distintas, o desarrollo vive del sondeo |
| `datePaid` viene en segundos Unix **[DOC]** | Todas las fechas se guardan como enteros Unix en UTC |

## Decisión

**Un solo proceso de Python 3.10: FastAPI, el bot por sondeo (`getUpdates`) y un bucle de conciliación, con un archivo SQLite.** Corre en un servidor con Caddy para HTTPS y systemd para reiniciarlo.

- Por qué sondeo en Telegram y no webhook: funciona igual en la laptop y en el servidor. Cada persona usa su propio bot de pruebas, porque dos procesos con el mismo token chocan.
- Descartado, dos servicios (bot y API): duplica el despliegue y pone una red entre las dos mitades sin ganar nada.
- Descartado, funciones serverless: el bucle de conciliación y SQLite necesitan un proceso y un disco permanentes.

**Siempre un solo worker de uvicorn.** Con dos habría dos bots y dos conciliadores.

Versiones que todavía aceptan Python 3.10, consultadas en PyPI el 10 de diciembre: `fastapi==0.162.5` (las más nuevas piden 3.11), `uvicorn==0.54.0`, `httpx==0.28.1` (python-telegram-bot exige `<0.29`), `python-telegram-bot==22.8`, `openpyxl==3.1.5`, `standardwebhooks==1.4.2`, `jinja2==3.1.6`, `pytest==9.2.0`, `pytest-asyncio==1.5.0`. La instalación conjunta se comprueba en la tarea 001.

---

## 1. Módulos y dueños

**A lleva el dinero y el servidor. B lleva la conversación y el pedido.** Nadie edita archivos del otro: si hace falta un cambio, se pide en el PR.

```
chekalo/
  contrato.py            COMPARTIDO  tipos, errores y protocolos (sección 5)
  dobles.py              COMPARTIDO  CobrosFalsos
  esquema.sql            A  DDL (sección 2)
  db.py                  A  conexión, transacciones, arranque del esquema
  eventos.py             A  bandeja de avisos
  config.py              A  variables de entorno validadas al arrancar
  app.py                 A  compone todo; es el punto de entrada
  cobros/
    pey.py               A  cliente HTTP; único lugar que habla con Pey
    servicio.py          A  implementa ServicioCobros
    webhook.py           A  firma, duplicados y registro del pago
    conciliador.py       A  vencimientos, inciertos y webhooks perdidos
  web/
    paginas.py           A  página pública y panel
    plantillas/          A
  pedidos/
    calculo.py           B  funciones puras de centavos y cantidades
    excel.py             B  lectura y validación del archivo
    servicio.py          B  máquina de estados del pedido
    demo.py              B  crea el pedido de ejemplo del jurado
  interprete/
    reglas.py            B  entiende el mensaje con reglas, sin red (lo que se usa hoy)
    base.py              B  esquema, validación y punto de entrada
    ia.py                B  llamada al proveedor de IA elegido
  bot/                   B  manejadores, teclados, textos y avisos
  admin.py               B  alta de proveedor por consola
ejemplos/                B  pedidos.xlsx con datos inventados
despliegue/              A  Caddyfile, servicio de systemd, instrucciones
docs/                    AMBOS  textos de la entrega
tests/compartido/        A crea; cambia con el contrato
tests/cobros/ tests/web/ A
tests/pedidos/ tests/interprete/ tests/bot/   B
```

Reglas de dependencia:

- `bot/` y `pedidos/` nunca importan `cobros/`; solo conocen `contrato.ServicioCobros`.
- `cobros/` y `web/` nunca importan `bot/` ni `pedidos/`. La excepción es `app.py`, que los une.
- Las tablas se escriben solo desde su dueño (sección 2). Leer, cualquiera.

---

## 2. Modelo de datos

Convenciones: dinero en centavos enteros, fechas en segundos Unix UTC, teléfonos de 10 dígitos como texto. `STRICT` pide SQLite 3.37 o superior; `db.py` lo comprueba al arrancar.

Al abrir cada conexión: `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`. Toda escritura usa `BEGIN IMMEDIATE`. **Nunca se hace una llamada de red con una transacción abierta.**

```sql
CREATE TABLE IF NOT EXISTS proveedores (
  id                   INTEGER PRIMARY KEY,
  nombre               TEXT NOT NULL,
  es_demo              INTEGER NOT NULL DEFAULT 0 CHECK (es_demo IN (0, 1)),
  -- A dónde llega el dinero. Ninguna de las dos: todavía no puede cobrar.
  usa_cuenta_de_llave  INTEGER NOT NULL DEFAULT 0 CHECK (usa_cuenta_de_llave IN (0, 1)),
  pey_bank_account_id  TEXT,
  creado_en            INTEGER NOT NULL,
  CHECK (NOT (usa_cuenta_de_llave = 1 AND pey_bank_account_id IS NOT NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS usuarios (
  telegram_user_id     INTEGER PRIMARY KEY,
  chat_id              INTEGER NOT NULL,
  nombre               TEXT NOT NULL,
  -- Solo se llena con un contacto propio compartido en Telegram.
  telefono             TEXT UNIQUE
                       CHECK (telefono IS NULL OR (length(telefono) = 10 AND telefono NOT GLOB '*[^0-9]*')),
  contexto_pedido_id   INTEGER REFERENCES pedidos(id),
  contexto_paso        TEXT,
  actualizado_en       INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS miembros (
  proveedor_id         INTEGER NOT NULL REFERENCES proveedores(id),
  telegram_user_id     INTEGER NOT NULL REFERENCES usuarios(telegram_user_id),
  rol                  TEXT NOT NULL CHECK (rol IN ('PROVEEDOR', 'REPARTIDOR')),
  PRIMARY KEY (proveedor_id, telegram_user_id, rol)
) STRICT;

CREATE TABLE IF NOT EXISTS invitaciones (
  token_hash           TEXT PRIMARY KEY,
  proveedor_id         INTEGER NOT NULL REFERENCES proveedores(id),
  rol                  TEXT NOT NULL CHECK (rol IN ('PROVEEDOR', 'REPARTIDOR')),
  expira_en            INTEGER NOT NULL,
  usada_por            INTEGER REFERENCES usuarios(telegram_user_id)
) STRICT;

CREATE TABLE IF NOT EXISTS tiendas (
  id                   INTEGER PRIMARY KEY,
  proveedor_id         INTEGER NOT NULL REFERENCES proveedores(id),
  nombre               TEXT NOT NULL,
  telefono             TEXT NOT NULL
                       CHECK (length(telefono) = 10 AND telefono NOT GLOB '*[^0-9]*'),
  acepto_cobros_en     INTEGER,
  verificada_en        INTEGER,
  UNIQUE (proveedor_id, telefono),
  UNIQUE (id, proveedor_id)
) STRICT;
CREATE INDEX IF NOT EXISTS ix_tiendas_telefono ON tiendas(telefono);

CREATE TABLE IF NOT EXISTS pedidos (
  id                   INTEGER PRIMARY KEY,
  proveedor_id         INTEGER NOT NULL REFERENCES proveedores(id),
  tienda_id            INTEGER NOT NULL,
  folio                TEXT NOT NULL,
  estado               TEXT NOT NULL DEFAULT 'PENDIENTE' CHECK (estado IN
                       ('PENDIENTE', 'EN_AJUSTE', 'POR_ACEPTAR', 'OBJETADO',
                        'ACEPTADO', 'PAGADO', 'CANCELADO')),
  -- Sube con cada cambio de líneas o reapertura; invalida botones viejos.
  version              INTEGER NOT NULL DEFAULT 1,
  -- NULL: cualquier repartidor del proveedor. Con valor: solo esa persona.
  repartidor_id        INTEGER REFERENCES usuarios(telegram_user_id),
  total_centavos       INTEGER,
  objecion             TEXT,
  creado_en            INTEGER NOT NULL,
  actualizado_en       INTEGER NOT NULL,
  FOREIGN KEY (tienda_id, proveedor_id) REFERENCES tiendas(id, proveedor_id),
  CHECK (estado NOT IN ('POR_ACEPTAR', 'ACEPTADO', 'PAGADO')
         OR (total_centavos IS NOT NULL AND total_centavos > 0))
) STRICT;
-- Un pedido cancelado libera su folio, para subirlo corregido.
CREATE UNIQUE INDEX IF NOT EXISTS ux_pedido_folio ON pedidos(proveedor_id, folio)
  WHERE estado <> 'CANCELADO';
CREATE INDEX IF NOT EXISTS ix_pedidos_estado ON pedidos(proveedor_id, estado);
CREATE INDEX IF NOT EXISTS ix_pedidos_tienda ON pedidos(tienda_id, estado);

CREATE TABLE IF NOT EXISTS pedido_lineas (
  id                   INTEGER PRIMARY KEY,
  pedido_id            INTEGER NOT NULL REFERENCES pedidos(id),
  articulo             TEXT NOT NULL,
  cantidad             INTEGER NOT NULL CHECK (cantidad > 0),
  precio_centavos      INTEGER NOT NULL CHECK (precio_centavos > 0),
  faltante             INTEGER NOT NULL DEFAULT 0 CHECK (faltante >= 0),
  danada               INTEGER NOT NULL DEFAULT 0 CHECK (danada >= 0),
  CHECK (faltante + danada <= cantidad)
) STRICT;
CREATE INDEX IF NOT EXISTS ix_lineas_pedido ON pedido_lineas(pedido_id);

CREATE TABLE IF NOT EXISTS evidencias (
  id                   INTEGER PRIMARY KEY,
  pedido_id            INTEGER NOT NULL REFERENCES pedidos(id),
  telegram_file_id     TEXT NOT NULL,
  subida_por           INTEGER NOT NULL REFERENCES usuarios(telegram_user_id),
  creado_en            INTEGER NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS ix_evidencias_pedido ON evidencias(pedido_id);

CREATE TABLE IF NOT EXISTS cobros (
  id                   INTEGER PRIMARY KEY,
  -- UUID propio; viaja en metadata como cobroClave y sirve para conciliar.
  clave                TEXT NOT NULL UNIQUE,
  tipo                 TEXT NOT NULL CHECK (tipo IN ('PEDIDO', 'VERIFICACION')),
  tienda_id            INTEGER NOT NULL REFERENCES tiendas(id),
  pedido_id            INTEGER REFERENCES pedidos(id),
  solicitado_por       INTEGER NOT NULL REFERENCES usuarios(telegram_user_id),
  intento              INTEGER NOT NULL CHECK (intento >= 1),
  monto_centavos       INTEGER NOT NULL CHECK (monto_centavos BETWEEN 1 AND 100000000),
  num_ref              TEXT NOT NULL CHECK (length(num_ref) = 7 AND num_ref NOT GLOB '*[^0-9]*'),
  estado               TEXT NOT NULL DEFAULT 'CREADO' CHECK (estado IN
                       ('CREADO', 'ENVIADO', 'INCIERTO', 'FALLIDO', 'VENCIDO', 'PAGADO')),
  pey_transaction_id   TEXT UNIQUE,
  pey_codi_id          TEXT,
  vence_en             INTEGER NOT NULL,
  pagado_en            INTEGER,
  error_codigo         TEXT,
  revisado_en          INTEGER,
  creado_en            INTEGER NOT NULL,
  actualizado_en       INTEGER NOT NULL,
  CHECK ((tipo = 'PEDIDO') = (pedido_id IS NOT NULL)),
  CHECK ((estado = 'PAGADO') = (pagado_en IS NOT NULL)),
  CHECK (estado <> 'ENVIADO' OR pey_transaction_id IS NOT NULL)
) STRICT;

-- El candado contra el doble cobro: un solo intento vivo.
CREATE UNIQUE INDEX IF NOT EXISTS ux_cobro_vivo_pedido ON cobros(pedido_id)
  WHERE tipo = 'PEDIDO' AND estado IN ('CREADO', 'ENVIADO', 'INCIERTO');
CREATE UNIQUE INDEX IF NOT EXISTS ux_cobro_vivo_verificacion ON cobros(tienda_id)
  WHERE tipo = 'VERIFICACION' AND estado IN ('CREADO', 'ENVIADO', 'INCIERTO');
CREATE UNIQUE INDEX IF NOT EXISTS ux_cobro_intento_pedido ON cobros(pedido_id, intento)
  WHERE tipo = 'PEDIDO';
CREATE INDEX IF NOT EXISTS ix_cobros_estado ON cobros(estado, vence_en);
CREATE INDEX IF NOT EXISTS ix_cobros_solicitante ON cobros(solicitado_por, creado_en);

CREATE TABLE IF NOT EXISTS webhooks_recibidos (
  webhook_id           TEXT PRIMARY KEY,
  tipo                 TEXT NOT NULL,
  pey_transaction_id   TEXT,
  resultado            TEXT NOT NULL CHECK (resultado IN
                       ('APLICADO', 'REPETIDO', 'DESCONOCIDO', 'IGNORADO', 'REVISION')),
  recibido_en          INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS eventos (
  id                   INTEGER PRIMARY KEY,
  tipo                 TEXT NOT NULL,
  pedido_id            INTEGER REFERENCES pedidos(id),
  tienda_id            INTEGER REFERENCES tiendas(id),
  cobro_id             INTEGER REFERENCES cobros(id),
  datos                TEXT NOT NULL DEFAULT '{}',
  creado_en            INTEGER NOT NULL,
  entregado_en         INTEGER,
  intentos             INTEGER NOT NULL DEFAULT 0,
  proximo_intento_en   INTEGER NOT NULL,
  ultimo_error         TEXT
) STRICT;
CREATE INDEX IF NOT EXISTS ix_eventos_pendientes ON eventos(proximo_intento_en)
  WHERE entregado_en IS NULL;

-- Lo que la tienda ve es lo que se cobra: sin cambios de líneas tras confirmar.
CREATE TRIGGER IF NOT EXISTS tr_lineas_congeladas_update BEFORE UPDATE ON pedido_lineas
WHEN (SELECT estado FROM pedidos WHERE id = OLD.pedido_id) NOT IN ('PENDIENTE', 'EN_AJUSTE')
BEGIN SELECT RAISE(ABORT, 'lineas congeladas'); END;
CREATE TRIGGER IF NOT EXISTS tr_lineas_congeladas_delete BEFORE DELETE ON pedido_lineas
WHEN (SELECT estado FROM pedidos WHERE id = OLD.pedido_id) NOT IN ('PENDIENTE', 'EN_AJUSTE')
BEGIN SELECT RAISE(ABORT, 'lineas congeladas'); END;
CREATE TRIGGER IF NOT EXISTS tr_lineas_congeladas_insert BEFORE INSERT ON pedido_lineas
WHEN (SELECT estado FROM pedidos WHERE id = NEW.pedido_id) <> 'PENDIENTE'
BEGIN SELECT RAISE(ABORT, 'lineas congeladas'); END;

-- Un pedido solo queda pagado si hay un cobro pagado, y ya no sale de ahí.
CREATE TRIGGER IF NOT EXISTS tr_pedido_pagado_con_cobro BEFORE UPDATE OF estado ON pedidos
WHEN NEW.estado = 'PAGADO' AND NOT EXISTS
     (SELECT 1 FROM cobros WHERE pedido_id = NEW.id AND estado = 'PAGADO')
BEGIN SELECT RAISE(ABORT, 'pedido sin cobro pagado'); END;
CREATE TRIGGER IF NOT EXISTS tr_pedido_pagado_final BEFORE UPDATE OF estado ON pedidos
WHEN OLD.estado = 'PAGADO' AND NEW.estado <> 'PAGADO'
BEGIN SELECT RAISE(ABORT, 'pedido ya pagado'); END;
CREATE TRIGGER IF NOT EXISTS tr_cobro_pagado_final BEFORE UPDATE OF estado ON cobros
WHEN OLD.estado = 'PAGADO' AND NEW.estado <> 'PAGADO'
BEGIN SELECT RAISE(ABORT, 'cobro ya pagado'); END;

-- Lo que la tienda volvió a pedir. La llave primaria permite una sola vez por pedido.
CREATE TABLE IF NOT EXISTS pedidos_faltantes (
  pedido_id            INTEGER PRIMARY KEY REFERENCES pedidos(id),
  pedido_nuevo_id      INTEGER NOT NULL UNIQUE REFERENCES pedidos(id),
  creado_en            INTEGER NOT NULL
) STRICT;

-- Privadas: no salen en la página. `lado` es quien califica.
CREATE TABLE IF NOT EXISTS calificaciones (
  pedido_id            INTEGER NOT NULL REFERENCES pedidos(id),
  lado                 TEXT NOT NULL CHECK (lado IN ('TIENDA', 'PROVEEDOR')),
  estrellas            INTEGER NOT NULL CHECK (estrellas BETWEEN 1 AND 5),
  comentario           TEXT CHECK (comentario IS NULL OR length(comentario) BETWEEN 1 AND 300),
  usuario_id           INTEGER NOT NULL REFERENCES usuarios(telegram_user_id),
  creado_en            INTEGER NOT NULL,
  PRIMARY KEY (pedido_id, lado)
) STRICT;

-- Preguntas del proveedor a su tienda. `lineas`: ids de pedido_lineas en JSON; de ahí salen piezas y precio.
CREATE TABLE IF NOT EXISTS recordatorios (
  id                   INTEGER PRIMARY KEY,
  tienda_id            INTEGER NOT NULL REFERENCES tiendas(id),
  enviado_por          INTEGER NOT NULL REFERENCES usuarios(telegram_user_id),
  lineas               TEXT NOT NULL,
  respuesta            TEXT CHECK (respuesta IS NULL OR respuesta IN ('SI', 'NO')),
  pedido_nuevo_id      INTEGER UNIQUE REFERENCES pedidos(id),
  creado_en            INTEGER NOT NULL,
  CHECK ((respuesta IS 'SI') = (pedido_nuevo_id IS NOT NULL))
) STRICT;
CREATE INDEX IF NOT EXISTS ix_recordatorios_tienda ON recordatorios(tienda_id, creado_en);
```

Quién escribe cada tabla:

| Tabla | Escribe |
|---|---|
| `usuarios`, `miembros`, `invitaciones`, `proveedores`, `pedido_lineas`, `evidencias` | B |
| `tiendas` | B, menos `verificada_en`, que es de A |
| `pedidos` | B, menos la transición `ACEPTADO` a `PAGADO`, que es de A |
| `cobros`, `webhooks_recibidos` | A |
| `eventos` | Ambos, solo con `eventos.emitir` |
| `pedidos_faltantes`, `calificaciones` | B, solo desde `pedidos/servicio.py` (pedir lo que faltó y calificarse después del pago) |
| `recordatorios` | B, solo desde `pedidos/servicio.py` (`preguntar` y `contestar`) |

Después del pago, la tienda puede pedir de nuevo lo que faltó o llegó dañado (un pedido nuevo en `PENDIENTE`, folio `<original>-F`, una vez por pedido), y tienda y proveedor se califican de 1 a 5 estrellas con un comentario opcional. Las calificaciones son privadas: no salen en la página ni en `eventos`.

El proveedor ve lo que más pide cada tienda en 30 días (`pedidos/historial.py`, solo lectura) y puede preguntarle si quiere lo mismo: una pregunta por tienda cada 7 días. Si dice que sí, se crea un pedido `PENDIENTE` con folio `R-<id>` y las piezas y precios que vio, tomados de `pedido_lineas`.

**Compromiso (B-07):** los cinco avisos de esto (`FALTANTES`, `CALIFICACION`, `COMENTARIO`, `RECORDATORIO` y `OTRO_PEDIDO`) se emiten como `PEDIDO_OBJETADO` con `datos = {"aviso": ..., "version": n}`, porque el contrato congelado no tiene tipos propios y un tipo desconocido se aparta como ilegible. `avisos.py` los separa por la clave `aviso`; una versión anterior del bot los descarta sin mensaje porque el pedido no está `OBJETADO`. El comentario nunca viaja en `datos`: el aviso lo lee de `calificaciones`. `RECORDATORIO` lleva además `recordatorio` (el id de la pregunta) y solo llega si sigue sin respuesta y vigente; `OTRO_PEDIDO` solo si el pedido sigue `PENDIENTE`. Tras el hackatón conviene agregar tipos propios al contrato.

Notas: no hay índice único sobre cobros pagados, a propósito. Si el dinero entró dos veces, la base debe poder registrarlo. La foto se guarda como `file_id` de Telegram, sin descargarla. Del webhook no se guarda el cuerpo, porque trae la CLABE de quien pagó.

---

## 3. Máquinas de estados

### Pedido

| De | A | Quién | Condición |
|---|---|---|---|
| (nuevo) | `PENDIENTE` | Proveedor confirma la carga del Excel | Archivo completo válido |
| `PENDIENTE` | `EN_AJUSTE` | Repartidor abre la entrega | Puede repartir ese pedido |
| `EN_AJUSTE` | `EN_AJUSTE` | Repartidor cambia cantidades | `version` vigente; sube en 1 |
| `EN_AJUSTE` | `POR_ACEPTAR` | Repartidor confirma el total que vio | `version` vigente, total mayor que 0 y no mayor que `MONTO_MAXIMO_CENTAVOS` |
| `EN_AJUSTE` | `CANCELADO` | Repartidor confirma que no se entregó nada | Total igual a 0 |
| `POR_ACEPTAR` | `ACEPTADO` | Tienda acepta | Teléfono verificado igual al del pedido |
| `POR_ACEPTAR` | `OBJETADO` | Tienda objeta y escribe por qué | Igual |
| `OBJETADO` | `EN_AJUSTE` | Repartidor reabre | `version` sube en 1; se conserva la objeción |
| `PENDIENTE`, `EN_AJUSTE`, `POR_ACEPTAR`, `OBJETADO` | `CANCELADO` | Proveedor cancela | Ninguna: todavía no existe un cobro |
| `ACEPTADO` | `PAGADO` | Sistema (A), al registrar el pago | Existe un cobro `PAGADO` |

`PAGADO` y `CANCELADO` son finales. **Un pedido `ACEPTADO` ya no se objeta, edita ni cancela**, porque puede haber un cobro vivo que la API no deja cancelar. Si la tienda no paga, se queda en `ACEPTADO` y puede pedir otro cobro. Por eso el monto máximo se revisa al confirmar: si el total lo pasa, `confirmar` lanza `MontoNoPermitido`, el pedido sigue en `EN_AJUSTE` y el proveedor puede cancelarlo y dividirlo.

Cada transición es `UPDATE ... WHERE id=? AND estado=? AND version=?`; si afecta 0 filas, es un error con nombre y no un silencio.

### Cobro

```
CREADO ──200 con transactionId──> ENVIADO ──pago──> PAGADO
   │                                 │
   ├─rechazo claro──> FALLIDO        └─venció y Pey dice PENDING──> VENCIDO ──pago tardío──> PAGADO
   │
   └─sin respuesta clara──> INCIERTO ──se encuentra por clave──> ENVIADO o PAGADO
                               └─venció y no aparece──> VENCIDO
```

Por QR, la transacción no existe hasta que alguien paga. Un QR vigente es `INCIERTO` más una fila en `cobros_qr`, y nunca pasa por `ENVIADO`:

```
CREADO ──201 con imagen válida──> INCIERTO + cobros_qr ──pago──> PAGADO
   │                                 └─venció y no hay pagos──> VENCIDO ──pago tardío──> PAGADO
   └─cualquier error──> FALLIDO
```

| De | A | Quién | Cuándo |
|---|---|---|---|
| (nuevo) | `CREADO` | `servicio` | Se guarda **antes** de llamar a Pey |
| `CREADO` | `ENVIADO` | `servicio` | 200 con `transactionId` |
| `CREADO` | `FALLIDO` | `servicio` | Push: 4xx con un tipo conocido, incluido 429, o no se pudo abrir la conexión: el cobro no salió |
| `CREADO` | `FALLIDO` | `servicio` | QR: cualquier error, incluso un timeout o una imagen inválida. Un código que nadie vio no se puede pagar |
| `CREADO` | `INCIERTO` | `servicio` | QR: 201 con imagen válida. Se guarda la fila en `cobros_qr` en la misma transacción |
| `CREADO` | `INCIERTO` | `servicio` | Push: timeout, conexión cortada, cualquier 5xx o 200 ilegible |
| `CREADO` | `INCIERTO` | `conciliador` | Al arrancar, y si lleva más de 120 s: el proceso murió a medias |
| `CREADO`, `INCIERTO` | `ENVIADO` | `conciliador` | Aparece `PENDING` en la lista con nuestra `cobroClave`. No aplica a un QR |
| `ENVIADO`, `INCIERTO` | `VENCIDO` | `conciliador` | `ahora > vence_en + 120` **y** una consulta exitosa a Pey no muestra pago |
| cualquiera menos `PAGADO` | `PAGADO` | `webhook` o `conciliador` | Pago confirmado por Pey con el mismo monto |

Tiempos: `expiration=360`. `vence_en` se crea como ahora + 30 + 360 (30 s es el timeout HTTP) y se recalcula como ahora + 360 al recibir el 200 o el 201. **Si la consulta a Pey falla, el cobro sigue vivo.** Es preferible hacer esperar que abrir un segundo cobro.

### Casos especiales

| Caso | Qué pasa |
|---|---|
| **Objeción** | Solo existe antes de aceptar, así que nunca hay cobro vivo. El pedido vuelve al repartidor y a una nueva aceptación |
| **Vencimiento o rechazo en el banco** | Se tratan igual, porque Pey no avisa de ninguno (reportado por otro equipo). Al vencer se emite `COBRO_VENCIDO` y la tienda ve "Enviar cobro de nuevo" |
| **Nuevo intento** | Lo pide siempre la tienda, nunca el sistema. Antes de crearlo se vuelven a consultar en Pey los intentos anteriores; si alguno aparece pagado, se registra y no se crea otro |
| **Webhook duplicado** | `webhook_id` ya existe: responde 200 sin efectos. Si llega con otro id para un cobro ya pagado y con la misma transacción, es `REPETIDO` |
| **Webhook perdido** | El conciliador revisa cada 60 s los cobros vivos y llega al mismo `registrar_pago` |
| **Webhook antes que la respuesta del POST** | Se localiza por `cobroClave` y pasa a `PAGADO`. Al llegar el 200 solo se completan los ids; el `UPDATE` de estado exige `CREADO` o `INCIERTO` |
| **Pago tardío de un intento vencido** | `VENCIDO` pasa a `PAGADO` y el pedido se cierra. Si ya hay otro intento vivo, el aviso lleva `no_aprobar_otro` y el bot pide ignorarlo |
| **Se pagan dos intentos** | El segundo se guarda como `PAGADO` y emite `PAGO_DUPLICADO` al proveedor para que devuelva |
| **Un QR se paga dos veces** | El pago más viejo cierra el pedido. Cada transacción distinta emite un `PAGO_DUPLICADO`, una sola vez. Lo ven el webhook, el conciliador cada 60 s hasta `vence_en + 120`, y luego cada hora durante 24 h |
| **`400 CREATE_CODI_PN_ERROR`** | `FALLIDO`, aunque no está documentado. Antes de abrir otro cobro se busca por clave: si aparece pagado, se registra; si aparece `PENDING` y aún puede pagarse, no se abre otro. Como el push pudo salir, el conciliador también lo busca: cada 60 s hasta `vence_en + 120` y luego cada hora durante 24 h. El bot dice que no pudo confirmarlo y pide aprobarlo si llegó |
| **Monto distinto** | No se marca pagado. Emite `REVISION_MANUAL` y queda en el registro |
| **Transacción desconocida** | Se registra como `DESCONOCIDO` y responde 200 |

Los cobros vencidos se vuelven a consultar cada hora durante 24 horas, para atrapar el pago tardío cuyo webhook se perdió. Si no se conoce su transacción, se buscan por clave.

---

## 4. Cómo se evita cobrar dos veces

1. **Se guarda la intención antes de llamar.** El cobro `CREADO` se confirma en la base y luego sale el POST. Si el proceso muere, queda rastro.
2. **El índice `ux_cobro_vivo_pedido` es el candado.** Dos toques simultáneos producen un solo cobro: el segundo choca y recibe el cobro vivo.
3. **Nunca se repite un POST automáticamente.** Ni con timeout ni con 5xx. No se usa ninguna opción de reintentos en ese cliente HTTP.
4. **Con timeout en un push, el cobro queda `INCIERTO` y sigue ocupando el candado.** El bot dice: "Estamos confirmando si el cobro salió. Si te llegó, puedes aprobarlo; no te enviaremos otro por ahora."
5. **Se resuelve buscando, no adivinando.** El conciliador recorre `GET /transaction/api-key` por `metadata.externalMetadata.cobroClave`, hasta encontrarla o llegar a transacciones creadas 5 minutos antes del cobro. Máximo 5 páginas; si se agotan sin llegar a esa fecha, el cobro sigue `INCIERTO` y se registra un error.
6. **El candado se suelta solo con tiempo vencido y una consulta exitosa.** SUPUESTO: la lista incluye las `PENDING` con su `externalMetadata`. Si no las incluye, el cobro incierto simplemente espera a vencer; sigue siendo seguro.
7. **Un pago se aplica en una sola transacción de SQLite:** cobro, pedido, aviso y `webhook_id` juntos.

Riesgo que queda: el banco podría aceptar un cobro después de su vencimiento más 120 s y después de que la tienda pidió otro. No se puede impedir desde aquí; se detecta y se avisa.

Conversión de dinero, solo en `cobros/pey.py`: al enviar, `float(Decimal(centavos) / 100)`; al recibir, JSON leído con `parse_float=Decimal` y rechazo si no es un número exacto de centavos.

---

## 5. Contrato entre las dos mitades

Al cerrar la tarea 001, la fuente de verdad es `chekalo/contrato.py` del repo, no este documento.

Los métodos que usan la red son `async`; SQLite se usa de forma síncrona porque cada consulta tarda milisegundos. Las conexiones son cortas y no se guardan entre `await`.

```python
"""Contrato entre pedidos/bot (B) y cobros/web (A). Cambia solo con acuerdo de ambos."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Protocol, Union


class EstadoPedido(str, Enum):
    PENDIENTE = "PENDIENTE"
    EN_AJUSTE = "EN_AJUSTE"
    POR_ACEPTAR = "POR_ACEPTAR"
    OBJETADO = "OBJETADO"
    ACEPTADO = "ACEPTADO"
    PAGADO = "PAGADO"
    CANCELADO = "CANCELADO"


class EstadoCobro(str, Enum):
    CREADO = "CREADO"
    ENVIADO = "ENVIADO"
    INCIERTO = "INCIERTO"
    FALLIDO = "FALLIDO"
    VENCIDO = "VENCIDO"
    PAGADO = "PAGADO"


class TipoCobro(str, Enum):
    PEDIDO = "PEDIDO"
    VERIFICACION = "VERIFICACION"


class TipoEvento(str, Enum):
    # Los emite A
    COBRO_PAGADO = "COBRO_PAGADO"                # datos: tardio, no_aprobar_otro (bool)
    COBRO_VENCIDO = "COBRO_VENCIDO"              # datos: {}
    VERIFICACION_PAGADA = "VERIFICACION_PAGADA"  # datos: {}
    VERIFICACION_VENCIDA = "VERIFICACION_VENCIDA"  # datos: {}
    PAGO_DUPLICADO = "PAGO_DUPLICADO"            # datos: monto_centavos (int)
    REVISION_MANUAL = "REVISION_MANUAL"          # datos: motivo (str)
    # Los emite B
    PEDIDO_POR_ACEPTAR = "PEDIDO_POR_ACEPTAR"    # datos: version (int)
    PEDIDO_OBJETADO = "PEDIDO_OBJETADO"          # datos: version (int)


@dataclass(frozen=True)
class Cobro:
    id: int
    tipo: TipoCobro
    tienda_id: int
    pedido_id: Optional[int]      # None solo en VERIFICACION
    intento: int
    monto_centavos: int
    estado: EstadoCobro
    vence_en: int                 # segundos Unix, UTC
    pagado_en: Optional[int]      # None salvo en PAGADO
    error_codigo: Optional[str]   # para el registro, no para mostrar


ValorDato = Union[str, int, bool, None]


@dataclass(frozen=True)
class Evento:
    id: int
    tipo: TipoEvento
    pedido_id: Optional[int]
    tienda_id: Optional[int]
    cobro_id: Optional[int]
    creado_en: int
    datos: dict[str, ValorDato] = field(default_factory=dict)


class ErrorCheKalo(Exception):
    """Base. `codigo` es estable; `str(error)` es para el registro."""
    codigo = "ERROR"


class SinPermiso(ErrorCheKalo):
    codigo = "SIN_PERMISO"


class PedidoNoCobrable(ErrorCheKalo):
    """No existe, no está ACEPTADO o su total no cuadra con sus líneas."""
    codigo = "PEDIDO_NO_COBRABLE"


class PedidoYaPagado(ErrorCheKalo):
    codigo = "PEDIDO_YA_PAGADO"


class TiendaSinConsentimiento(ErrorCheKalo):
    codigo = "TIENDA_SIN_CONSENTIMIENTO"


class TiendaSinVerificar(ErrorCheKalo):
    codigo = "TIENDA_SIN_VERIFICAR"


class TiendaYaVerificada(ErrorCheKalo):
    codigo = "TIENDA_YA_VERIFICADA"


class CuentaNoLista(ErrorCheKalo):
    """El proveedor no tiene una cuenta receptora configurada."""
    codigo = "CUENTA_NO_LISTA"


class MontoNoPermitido(ErrorCheKalo):
    codigo = "MONTO_NO_PERMITIDO"


class CobrosDesactivados(ErrorCheKalo):
    codigo = "COBROS_DESACTIVADOS"


class PeyNoDisponible(ErrorCheKalo):
    """No se pudo revisar el intento anterior, así que no se creó otro."""
    codigo = "PEY_NO_DISPONIBLE"


class LimiteExcedido(ErrorCheKalo):
    codigo = "LIMITE_EXCEDIDO"

    def __init__(self, mensaje: str, reintentar_en: int) -> None:
        super().__init__(mensaje)
        self.reintentar_en = reintentar_en  # segundos


class ServicioCobros(Protocol):
    """Lo implementa A. Lo consume B.

    Regla: una excepción significa que NO se creó ningún cobro. Si se creó,
    siempre se devuelve un Cobro, aunque haya terminado FALLIDO o INCIERTO.
    Si ya había uno vivo, se devuelve ese y no se envía nada.
    """

    async def cobrar_pedido(self, pedido_id: int, solicitado_por: int) -> Cobro:
        """`solicitado_por` es el telegram_user_id de la tienda. El push va solo
        al teléfono verificado de esa persona, que debe ser el de la tienda."""
        ...

    async def verificar_tienda(self, tienda_id: int, solicitado_por: int) -> Cobro:
        """Cobro de 1 centavo. Exige consentimiento previo."""
        ...

    def ultimo_cobro(self, pedido_id: int) -> Optional[Cobro]:
        """El intento más reciente, o None."""
        ...


class Bot(Protocol):
    """Lo implementa B. Lo arranca y detiene app.py."""

    async def iniciar(self) -> None: ...
    async def detener(self) -> None: ...
```

Qué excepciones lanza cada método:

| Método | Excepciones |
|---|---|
| `cobrar_pedido` | `PedidoNoCobrable`, `PedidoYaPagado`, `SinPermiso`, `TiendaSinConsentimiento`, `TiendaSinVerificar` (no aplica en demo), `CuentaNoLista`, `MontoNoPermitido`, `CobrosDesactivados`, `LimiteExcedido`, `PeyNoDisponible` |
| `verificar_tienda` | `SinPermiso`, `TiendaSinConsentimiento`, `TiendaYaVerificada`, `CuentaNoLista`, `CobrosDesactivados`, `LimiteExcedido`, `PeyNoDisponible` |

Qué hace el bot según el estado devuelto: `ENVIADO`, "Aprueba el cobro en tu banco, tienes 6 minutos"; `CREADO` o `INCIERTO`, el texto de la sección 4; `FALLIDO`, "No se pudo enviar" con botón de reintento, o "No pudimos confirmar si el cobro salió" si fue `CREATE_CODI_PN_ERROR`; `PAGADO`, "Ya quedó pagado".

**Aviso para B:** `cobrar_pedido` puede tardar hasta 30 s. Su manejador se registra con `block=False`; si no, un cobro lento congela el bot para todos.

### Firmas de apoyo

```python
# chekalo/db.py (A)
def conectar(ruta: str) -> sqlite3.Connection: ...          # filas sqlite3.Row y PRAGMAs puestos
def preparar(ruta: str) -> None: ...                        # comprueba la versión y aplica esquema.sql
def transaccion(con) -> ContextManager[sqlite3.Connection]: ...  # BEGIN IMMEDIATE, COMMIT o ROLLBACK

# chekalo/eventos.py (A)
def emitir(con, tipo: TipoEvento, *, pedido_id: int | None = None, tienda_id: int | None = None,
           cobro_id: int | None = None, datos: dict[str, ValorDato] | None = None) -> int: ...
           # dentro de la transacción de quien llama
def pendientes(con, limite: int = 20) -> list[Evento]: ...
def marcar_entregado(con, evento_id: int) -> None: ...
def marcar_fallo(con, evento_id: int, error: str) -> None: ...  # reintenta a los 10 s, 1 min, 5 min; luego deja de hacerlo

# chekalo/bot/__init__.py (B)
def crear_bot(config: Config, cobros: ServicioCobros) -> Bot: ...

# chekalo/pedidos/servicio.py (B). Errores propios: TransicionInvalida, VersionObsoleta, CapturaInvalida
def importar(con, proveedor_id: int, pedidos: list[PedidoExcel]) -> list[int]: ...
def abrir_entrega(con, pedido_id: int, usuario_id: int) -> int: ...            # devuelve version
def ajustar(con, pedido_id: int, usuario_id: int, version: int, ajustes: list[Ajuste]) -> int: ...
def agregar_evidencia(con, pedido_id: int, usuario_id: int, file_id: str) -> None: ...
def confirmar(con, pedido_id: int, usuario_id: int, version: int, maximo_centavos: int) -> EstadoPedido: ...  # MontoNoPermitido si lo pasa
def aceptar(con, pedido_id: int, usuario_id: int, version: int) -> None: ...   # guarda también el consentimiento
def objetar(con, pedido_id: int, usuario_id: int, version: int, motivo: str) -> None: ...
def reabrir(con, pedido_id: int, usuario_id: int) -> int: ...
def cancelar(con, pedido_id: int, usuario_id: int) -> None: ...
```

### Avisos entre mitades

Los avisos son filas en `eventos`, escritas en la misma transacción que el cambio. El bot lee pendientes cada 2 s, manda el mensaje y marca la entrega. Así, un reinicio no pierde el "ya pagó". La entrega es **al menos una vez**: puede repetirse un mensaje, nunca un cobro.

### Doble de prueba

`CobrosFalsos` permite a B terminar el bot sin Pey. Escribe filas reales, para que los disparadores y los avisos se comporten como en producción. A no necesita a B: siembra un pedido `ACEPTADO` con `tests/compartido/semillas.py`, con la tienda verificada y la cuenta del proveedor lista.

```python
"""Doble de ServicioCobros. Solo para pruebas y desarrollo local; nunca llama a Pey."""
from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from chekalo import contrato as c
from chekalo import eventos
from chekalo.db import conectar, transaccion

VIVOS = ("CREADO", "ENVIADO", "INCIERTO")


class CobrosFalsos:
    def __init__(self, ruta_bd: str, *, resultado: c.EstadoCobro = c.EstadoCobro.ENVIADO,
                 error: Optional[c.ErrorCheKalo] = None,
                 reloj: Callable[[], int] = lambda: int(time.time())) -> None:
        self.ruta_bd, self.resultado, self.error, self.reloj = ruta_bd, resultado, error, reloj
        self.envios = 0  # cuántos cobros habrían salido

    async def cobrar_pedido(self, pedido_id: int, solicitado_por: int) -> c.Cobro:
        con = conectar(self.ruta_bd)
        try:
            p = con.execute("SELECT * FROM pedidos WHERE id=?", (pedido_id,)).fetchone()
            if p is not None and p["estado"] == "PAGADO":
                raise c.PedidoYaPagado(str(pedido_id))
            if p is None or p["estado"] != "ACEPTADO":
                raise c.PedidoNoCobrable(str(pedido_id))
            t = self._tienda_cobrable(con, p["tienda_id"], solicitado_por)
            if t["verificada_en"] is None and not t["es_demo"]:
                raise c.TiendaSinVerificar(str(p["tienda_id"]))
            return self._crear(con, "PEDIDO", p["tienda_id"], pedido_id,
                               p["total_centavos"], solicitado_por)
        finally:
            con.close()

    async def verificar_tienda(self, tienda_id: int, solicitado_por: int) -> c.Cobro:
        con = conectar(self.ruta_bd)
        try:
            t = self._tienda_cobrable(con, tienda_id, solicitado_por)
            if t["verificada_en"] is not None:
                raise c.TiendaYaVerificada(str(tienda_id))
            return self._crear(con, "VERIFICACION", tienda_id, None, 1, solicitado_por)
        finally:
            con.close()

    def ultimo_cobro(self, pedido_id: int) -> Optional[c.Cobro]:
        con = conectar(self.ruta_bd)
        try:
            f = con.execute("SELECT * FROM cobros WHERE pedido_id=? ORDER BY intento DESC LIMIT 1",
                            (pedido_id,)).fetchone()
            return a_cobro(f) if f else None
        finally:
            con.close()

    def simular_pago(self, cobro_id: int) -> None:
        con, ahora = conectar(self.ruta_bd), self.reloj()
        try:
            with transaccion(con):
                f = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
                if f["estado"] == "PAGADO":
                    return  # aviso repetido: sin efectos
                con.execute("UPDATE cobros SET estado='PAGADO', pagado_en=?, actualizado_en=? WHERE id=?",
                            (ahora, ahora, cobro_id))
                if f["tipo"] == "VERIFICACION":
                    con.execute("UPDATE tiendas SET verificada_en=? WHERE id=?", (ahora, f["tienda_id"]))
                    eventos.emitir(con, c.TipoEvento.VERIFICACION_PAGADA,
                                   tienda_id=f["tienda_id"], cobro_id=cobro_id)
                    return
                p = con.execute("SELECT estado FROM pedidos WHERE id=?", (f["pedido_id"],)).fetchone()
                if p["estado"] == "PAGADO":
                    eventos.emitir(con, c.TipoEvento.PAGO_DUPLICADO, pedido_id=f["pedido_id"],
                                   tienda_id=f["tienda_id"], cobro_id=cobro_id,
                                   datos={"monto_centavos": f["monto_centavos"]})
                    return
                con.execute("UPDATE pedidos SET estado='PAGADO', actualizado_en=? WHERE id=?",
                            (ahora, f["pedido_id"]))
                eventos.emitir(con, c.TipoEvento.COBRO_PAGADO, pedido_id=f["pedido_id"],
                               tienda_id=f["tienda_id"], cobro_id=cobro_id,
                               datos={"tardio": f["estado"] == "VENCIDO", "no_aprobar_otro": False})
        finally:
            con.close()

    def simular_vencimiento(self, cobro_id: int) -> None:
        con, ahora = conectar(self.ruta_bd), self.reloj()
        try:
            with transaccion(con):
                f = con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone()
                con.execute("UPDATE cobros SET estado='VENCIDO', actualizado_en=? WHERE id=?",
                            (ahora, cobro_id))
                tipo = (c.TipoEvento.COBRO_VENCIDO if f["tipo"] == "PEDIDO"
                        else c.TipoEvento.VERIFICACION_VENCIDA)
                eventos.emitir(con, tipo, pedido_id=f["pedido_id"],
                               tienda_id=f["tienda_id"], cobro_id=cobro_id)
        finally:
            con.close()

    def _tienda_cobrable(self, con, tienda_id: int, solicitado_por: int):
        t = con.execute(
            "SELECT t.*, p.es_demo, p.usa_cuenta_de_llave, p.pey_bank_account_id"
            " FROM tiendas t JOIN proveedores p ON p.id = t.proveedor_id"
            " JOIN usuarios u ON u.telefono = t.telefono"
            " WHERE t.id=? AND u.telegram_user_id=?", (tienda_id, solicitado_por)).fetchone()
        if t is None:
            raise c.SinPermiso(str(tienda_id))
        if t["acepto_cobros_en"] is None:
            raise c.TiendaSinConsentimiento(str(tienda_id))
        if not t["usa_cuenta_de_llave"] and t["pey_bank_account_id"] is None:
            raise c.CuentaNoLista(str(tienda_id))
        return t

    def _crear(self, con, tipo: str, tienda_id: int, pedido_id: Optional[int],
               monto: int, solicitado_por: int) -> c.Cobro:
        if self.error is not None:
            raise self.error
        ahora = self.reloj()
        with transaccion(con):
            previos = con.execute(
                "SELECT * FROM cobros WHERE tipo=? AND tienda_id=? AND pedido_id IS ? ORDER BY id",
                (tipo, tienda_id, pedido_id)).fetchall()
            for f in previos:
                if f["estado"] in VIVOS:
                    return a_cobro(f)
            cobro_id = con.execute(
                "INSERT INTO cobros (clave, tipo, tienda_id, pedido_id, solicitado_por, intento,"
                " monto_centavos, num_ref, estado, pey_transaction_id, vence_en, creado_en,"
                " actualizado_en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (str(uuid.uuid4()), tipo, tienda_id, pedido_id, solicitado_por, len(previos) + 1,
                 monto, "1000001", self.resultado.value,
                 f"FALSO-{uuid.uuid4()}" if self.resultado is c.EstadoCobro.ENVIADO else None,
                 ahora + 360, ahora, ahora)).lastrowid
            if self.resultado is not c.EstadoCobro.FALLIDO:
                self.envios += 1
            return a_cobro(con.execute("SELECT * FROM cobros WHERE id=?", (cobro_id,)).fetchone())


def a_cobro(f) -> c.Cobro:
    return c.Cobro(id=f["id"], tipo=c.TipoCobro(f["tipo"]), tienda_id=f["tienda_id"],
                   pedido_id=f["pedido_id"], intento=f["intento"],
                   monto_centavos=f["monto_centavos"], estado=c.EstadoCobro(f["estado"]),
                   vence_en=f["vence_en"], pagado_en=f["pagado_en"],
                   error_codigo=f["error_codigo"])
```

`tests/compartido/test_contrato_cobros.py` corre las mismas pruebas contra `CobrosFalsos` y contra el servicio real con un Pey falso. Cubren quién puede cobrar, consentimiento, verificación, cuenta receptora, aviso repetido y pago duplicado. Eso impide que el doble y el real se separen.

---

## 6. Flujo de Telegram

### Quién es quién

| Rol | Cómo entra | Qué prueba su identidad |
|---|---|---|
| Proveedor | Enlace `?start=p_<token>` que genera `python -m chekalo.admin` | Token de un uso, 48 h, guardado como hash |
| Repartidor | Enlace `?start=r_<token>` que el proveedor pide al bot | Igual |
| Tienda | Enlace fijo `?start=tienda` que el proveedor le manda por donde ya se hablan | Comparte su propio contacto y coincide con el teléfono del Excel |

### Cómo se une el teléfono del Excel con el chat

1. Después de cargar el Excel, el bot le da al proveedor el enlace de tienda y la lista de tiendas que aún no entran.
2. La tienda abre el enlace y toca "Compartir mi teléfono" (`request_contact`).
3. El bot acepta el contacto **solo si `contact.user_id == from_user.id`**. Un contacto ajeno o reenviado se rechaza.
4. Se normaliza a 10 dígitos: se quitan signos, y luego `52` o `521` si sobran dígitos. Si no es un número mexicano, se explica que no puede recibir CoDi.
5. Se guarda en `usuarios.telefono`. Si ese número estaba en otra cuenta, la anterior lo pierde.
6. La tienda ve todos los pedidos cuyo teléfono coincide. No se necesita un token por tienda.
7. Si aún no tiene pedidos, lo dice y avisa cuando llegue uno.

Limitación declarada: el número de Telegram debe ser el mismo que el de CoDi y el del Excel.

### Recorrido

1. **Proveedor** manda el `.xlsx`. El bot valida, muestra cuántos pedidos y el total, y guarda al confirmar.
2. **Tienda** acepta recibir cobros de ese proveedor y paga la verificación de $0.01.
3. **Repartidor** usa `/entregas`, abre un pedido y elige "Entrega completa" o "Hubo un problema".
4. Con problema: escribe qué pasó o usa botones por artículo. Luego se pide foto. Puede seguir sin ella, y la tienda verá "Sin foto".
5. El bot muestra pedido, faltante, dañado, precio y total. El repartidor confirma.
6. **Tienda** recibe el desglose y la foto: "Aceptar y pagar $X" u "Objetar".
7. Al aceptar sale el cobro. Al pagarse, avisa a tienda, repartidor y proveedor.

Si el proceso se cae entre aceptar y cobrar, `/pedidos` muestra a la tienda el pedido aceptado con "Enviar cobro".

Detalles que evitan errores: cada botón lleva `accion:pedido:version` (cabe en 64 bytes), y uno viejo responde "Esto ya cambió" con la versión actual. Los permisos se revisan en el servicio, no en el teclado. El paso de la conversación vive en `usuarios`, no en memoria. Todo texto externo se escapa antes de ir como HTML.

### Excel

Primera hoja, primera fila con exactamente: `pedido`, `tienda`, `telefono`, `articulo`, `cantidad`, `precio`. Una fila por artículo.

**La columna `pedido` (el folio del proveedor) es nueva respecto al README.** Sin ella no se sabe qué filas forman un pedido, ni se detecta que subieron dos veces el mismo archivo.

Reglas: todo o nada, con la lista de errores por fila. Cantidad entera positiva. Precio con máximo dos decimales, leído con `Decimal(str(valor))`. Teléfono de 10 dígitos, aunque Excel lo entregue como número. Mismo folio implica misma tienda y teléfono. Un folio que ese proveedor ya tiene en un pedido sin cancelar rechaza el archivo. Máximo 1 MB y 500 filas. Fórmulas sin valor guardado son error.

---

## 7. Demo para el jurado

**El jurado solo puede cobrarse a sí mismo.** El teléfono del cobro sale siempre del contacto verificado de quien toca el botón. En ninguna pantalla se escribe un número.

Recorrido: la página pública enlaza a `t.me/<bot>?start=demo`. La persona comparte su contacto y el bot crea un pedido de ejemplo donde ella es repartidor y tienda, con cada mensaje rotulado "Como repartidor" o "Como tienda".

El pedido usa el ejemplo del README (10 refrescos, 5 aguas, 4 galletas) con precio de **1 centavo por pieza**: $0.19 pedido, $0.16 si entrega 8, 5 y 3. Es el mismo cálculo y el mismo cobro que un pedido real, no un atajo.

Límites, aplicados en `cobros/servicio.py` y no en el bot:

| Límite | Valor |
|---|---|
| Monto por cobro en demo | 100 centavos |
| Cobros por persona en 24 h (demo), sin contar los que Pey rechazó (`FALLIDO`) | 3 |
| Intentos demo por persona en 24 h, contando `FALLIDO` | 10 |
| Cobros demo en total en 24 h, sin contar `FALLIDO` | 100 |
| Intentos por pedido real en 24 h, sin contar `FALLIDO` | 5 |
| Intentos totales por pedido real en 24 h, contando `FALLIDO` | 10 |
| Verificaciones por tienda en 24 h, sin contar `FALLIDO` | 3 |
| Verificaciones totales por tienda en 24 h, contando `FALLIDO` | 10 |
| Monto máximo global | `MONTO_MAXIMO_CENTAVOS`, por omisión 100 |
| Interruptor general | `COBROS_ACTIVOS`, por omisión 0 |

La demo no exige la verificación de $0.01, porque el propio pedido cuesta centavos; sí exige aceptar el cobro. Los pedidos demo llevan `repartidor_id`, así que nadie ve los de otra persona.

Los centavos llegan a la cuenta ligada a la llave, que es la del equipo como vendedor de su propia demo. No se concentra dinero de terceros. Un proveedor real necesita su propia cuenta (`pey_bank_account_id`); sin ella, `CuentaNoLista`.

Quien no tenga Telegram o CoDi puede abrir la página pública: explica el recorrido, muestra el video y lista los últimos pedidos demo con estado y monto, **sin nombres ni teléfonos**. La página debe decir que hace falta un banco con CoDi activo en el mismo número.

SUPUESTO: Telegram fija `contact.user_id` y un cliente modificado no puede falsificarlo. Si fallara, el daño máximo son 3 avisos de centavos por cuenta al día.

La demo sigue encendida al menos hasta el 19 de diciembre; las reglas recomiendan el 31 de enero de 2027.

---

## 8. Interpretación del mensaje

```python
@dataclass(frozen=True)
class LineaPedida:
    linea_id: int
    articulo: str
    cantidad: int

@dataclass(frozen=True)
class Ajuste:
    linea_id: int
    faltante: int
    danada: int

class MensajeNoInterpretado(Exception): ...   # el bot muestra los botones

async def interpretar(texto: str, lineas: list[LineaPedida]) -> list[Ajuste]: ...
```

El modelo recibe el texto y, por línea, id, artículo y cantidad. **Nunca recibe ni devuelve precios ni totales.** Debe responder:

```json
{"ajustes": [{"linea_id": 12, "faltante": 2, "danada": 0}], "ambiguo": false}
```

Validación en código, sin corregir nada: sin claves de más; `linea_id` de ese pedido y sin repetir; enteros de verdad (no booleanos) mayores o iguales a 0; suma no mayor que la cantidad; al menos un ajuste. Si `ambiguo` es verdadero, falla la validación, hay error o pasan 8 s: `MensajeNoInterpretado`.

Siempre se muestra "Entendí esto" con el desglose antes de confirmar. El texto es de un tercero: lo peor que puede lograr son cantidades válidas, que revisan el repartidor y la tienda. Máximo 500 caracteres.

**Los botones son el camino principal y se construyen primero:** por artículo, "Faltó 1", "Dañado 1" y "Reiniciar". Con `IA_ACTIVA=0` todo funciona. El proveedor de IA queda como decisión abierta, encerrado en `interprete/ia.py`.

**Lo que se usa hoy:** `interprete/reglas.py`, sin IA ni red. Una palabra desconocida basta para no adivinar y mostrar los botones. `base.py` e `ia.py` no se construyeron.

---

## 9. Seguridad, configuración y despliegue

- `.env` solo en cada máquina y en el servidor, con permisos 600. En el repo va `.env.example` sin valores.
- El registro nunca incluye llaves, cabeceras de autorización, cuerpos de webhook ni teléfonos completos (solo los últimos 4 dígitos). `httpx` registra las URLs de Telegram, que llevan el token: se sube su nivel a WARNING.
- Webhook: firma sobre el cuerpo crudo con `standardwebhooks`, máximo 64 KB, firma inválida responde 400. La biblioteca rechaza diferencias de reloj mayores a 5 minutos, así que el servidor necesita NTP.
- Un fallo al guardar responde 500, nunca 200. SUPUESTO: Pey reintenta; si no, lo repara el conciliador.
- La página pública no tiene formularios. `/panel` usa usuario y contraseña con comparación de tiempo constante, y es solo lectura.
- Texto con escape automático de Jinja2. SQL siempre con parámetros.

| Variable | Uso |
|---|---|
| `PEY_MODO` | `falso` (omisión) o `real`. Con `real` se exigen las dos siguientes |
| `PEY_API_KEY` | Llave Bearer |
| `PEY_WEBHOOK_SECRET` | Secreto de firma |
| `COBROS_ACTIVOS` | `0` por omisión |
| `MONTO_MAXIMO_CENTAVOS` | `100` por omisión. Nunca mayor que el tope de CoDi por operación: cerca de $12,500, cambia cada año; confirmar la cifra con el banco |
| `TELEGRAM_BOT_TOKEN` | Vacío: la app arranca sin bot |
| `TELEGRAM_BOT_USUARIO` | Para armar los enlaces |
| `URL_PUBLICA` | Para la página y los enlaces |
| `RUTA_BD` | `data/chekalo.db` |
| `PANEL_USUARIO`, `PANEL_CLAVE` | Vacíos: `/panel` responde 404 |
| `IA_ACTIVA`, `IA_API_KEY` | `0` por omisión |

`config.py` falla al arrancar si la combinación es inválida. También se niega a arrancar con `PEY_MODO=falso` si `URL_PUBLICA` empieza con `https://`, para que nunca se publique una demo simulada.

Rutas: `GET /`, `GET /salud`, `GET /panel`, `POST /webhooks/pey`.

Despliegue: un VPS pequeño con Ubuntu 22.04 (trae Python 3.10 y SQLite 3.37), Caddy delante, systemd con `Restart=always` y uvicorn en `127.0.0.1:8000` con un worker. Sin Docker. Actualizar es `git pull`, instalar dependencias, copiar la base con `sqlite3 ... ".backup"` y reiniciar. Copia diaria por cron.

## Riesgos

- El cobro real falla por algo que la documentación no dice. Mitigación: pago de $0.01 el viernes, antes de construir encima.
- La cuenta propia no queda activa a tiempo. Mitigación: cuenta de pruebas de Pey, con montos de centavos.
- El jurado no tiene CoDi en su número de Telegram. Mitigación: página pública y video; el resto del recorrido sí funciona.
- 429 por sondeo. Mitigación: revisión cada 60 s, respetar el 429 con espera creciente y sondear solo cobros recientes.
- El bot se detiene durante la evaluación. Mitigación: systemd y un monitor externo gratuito sobre `/salud`.
- Integrar tarde. Mitigación: contrato congelado el viernes y pruebas compartidas.

## Supuestos sin verificar

| Supuesto | Fuente | Cómo se comprueba |
|---|---|---|
| Sin `numRef` el banco rechaza. El doc dice que es opcional | Otro equipo | No hace falta: siempre se envía uno de 7 dígitos |
| Un cobro rechazado o vencido no manda evento | Otro equipo; la doc solo lista pago recibido | Dejar vencer uno el viernes |
| El concepto se sanea | Otro equipo | Se envía solo con letras, números y espacios |
| El `id` de `POST /codi/qr` es el de `GET /transaction/codi/qr/{id}` y el `codiQrId` del webhook | **[SPEC]** describe los dos primeros como el IDC; `codiQrId` no sale en el OpenAPI | Pagar un QR real. Si no coinciden, se busca por `cobroClave` |
| El banco respeta el vencimiento del QR | Ninguna | Si no, cae en pago tardío o duplicado, y se avisa |
| `400 CREATE_CODI_PN_ERROR` significa que el push no salió | Observado en producción | Se busca por clave antes de abrir otro y en el conciliador |
| La lista incluye `PENDING` con `externalMetadata` | Ninguna | Consultar la lista con un cobro sin pagar, el viernes |
| `GET /transaction/{id}` funciona con el id de un push aún sin pagar | El estado `PENDING` lo sugiere | Igual |
| Pey reintenta los webhooks fallidos | Ninguna; no está documentado | No se depende de ello |
| El banco no acepta un cobro ya vencido | Ninguna | Se trata como posible |
| Límite de llamadas por periodo: existe, sin cifra | **[SPEC]** solo el 429 | Preguntar a Pey |
| `contact.user_id` no se puede falsificar | Comportamiento esperado de Telegram | Intentar enviar un contacto ajeno |

Ya confirmado, no es supuesto: la CLABE en metadata es la de quien paga **[DOC]**.

## Preguntas abiertas

1. **¿A qué cuenta llega el dinero en la demo: a una propia o a la de pruebas de Pey?** Define si el video muestra el dinero llegando al proveedor.
2. **¿Se muestra un QR en la página pública?** Le daría al jurado un pago sin Telegram y sin teléfono. Hoy el QR solo sale en el chat. Cuidado: un QR puede pagarse más de una vez **[SPEC]**.
3. **¿Qué proveedor de IA?** No bloquea hasta el domingo.
