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

-- Un cobro por QR: mientras se puede pagar está INCIERTO, porque su transacción nace al pagarse.
CREATE TABLE IF NOT EXISTS cobros_qr (
  cobro_id             INTEGER PRIMARY KEY REFERENCES cobros(id),
  qr_id                TEXT NOT NULL UNIQUE CHECK (length(qr_id) > 0),
  imagen               BLOB NOT NULL
) STRICT;

-- Clave de rastreo del pago, si Pey la dio. Sale en el comprobante.
CREATE TABLE IF NOT EXISTS cobros_rastreo (
  cobro_id             INTEGER PRIMARY KEY REFERENCES cobros(id),
  clave_rastreo        TEXT NOT NULL CHECK (length(clave_rastreo) > 0)
) STRICT;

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
