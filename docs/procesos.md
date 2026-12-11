# Procesos del equipo

Cómo instalar, probar, ver la página, hacer el cobro de prueba y trabajar con ramas.
El montaje del servidor está en [`despliegue/README.md`](../despliegue/README.md).

## 1. Instalar en tu computadora

Requisitos: Python 3.10 y, para la página, Node 26.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
cp .env.example .env && chmod 600 .env
```

`.env` nunca se sube. Con `PEY_MODO=falso` (lo normal en desarrollo) no hace falta ninguna llave y ningún cobro sale de verdad.

## 2. Correr las pruebas

```bash
.venv/bin/pytest -q
```

Página:

```bash
cd frontend
npm ci
npm run lint && npx vitest run && npm run build
```

Antes de abrir un PR, todo debe pasar.

## 3. Ver la página y el programa en tu computadora

```bash
cd frontend && npm ci && npm run build && cd ..
PEY_MODO=falso RUTA_BD=/tmp/chekalo-demo.db .venv/bin/uvicorn chekalo.app:app --host 127.0.0.1 --port 8767
```

- Página: <http://127.0.0.1:8767/>
- Estado: <http://127.0.0.1:8767/salud>
- Panel: <http://127.0.0.1:8767/panel>, solo si pones `PANEL_USUARIO` y `PANEL_CLAVE`.

Se detiene con `Ctrl+C`. Si cambias la página, vuelve a correr `npm run build` y recarga.

Para editar la página con recarga automática: deja el programa corriendo en el puerto 8000 y, en otra terminal, `cd frontend && npm run dev` (abre <http://localhost:5173>).

## 4. Cobro real de prueba ($0.01)

Lo hace solo quien tenga la llave de pey, desde su computadora y con su celular en la mano.

1. La llave debe tener CoDi habilitado y una cuenta bancaria registrada en el portal de pey.
2. En `.env`: `PEY_MODO=real`, `PEY_API_KEY=` con la llave y `PEY_WEBHOOK_SECRET=` con el secreto del webhook (o `pendiente` mientras no exista).
3. Corre:

   ```bash
   .venv/bin/python -m chekalo.cobros.probar
   ```

4. Escribe tu teléfono de 10 dígitos (no se ve), confirma con `s` y aprueba el cobro en la app de tu banco antes de 6 minutos.

Qué significa el resultado:

| Mensaje | Qué hacer |
|---|---|
| Pagado | Listo. Anota base y comisión en el issue de la tarea 003. |
| `INVALID_STATE` "CoDi not enabled" | No salió nada. Falta habilitar CoDi en la llave. Se puede repetir después. |
| `PEY_CONSISTENCY_ERROR` | No salió nada. Falta registrar la cuenta bancaria de la llave. |
| "No se sabe si el cobro salió" | **No lo repitas.** Revisa tu banco y la lista de transacciones en pey. |

La llave nunca va en el chat, en GitHub ni en issues.

## 5. Ramas y pull requests

- Una rama y un PR por cada cosa. Nombre corto: `005-webhook-conciliador`, `docs-procesos`.
- Nadie fusiona sin que el equipo lo acuerde. Lo que mueve dinero lo revisa la otra persona.
- Antes de empezar, `git fetch` y revisar qué cambió el otro.
- Commits a nombre de quien los hace, en español y en infinitivo: "Agregar…", "Corregir…".

Hoy hay una cadena de PR que se apoyan uno en otro. Si se fusionan, va en este orden:

| PR | Rama | Qué es |
|---|---|---|
| #17 | `001-cimientos` | Base del proyecto, contrato y base de datos |
| #18 | `003-cliente-pey` | Cliente de pey y script del cobro de prueba |
| #19 | `004-servicio-cobros` | Cobros sin duplicados y límites de la demo |
| #20 | `005-webhook-conciliador` | Aviso de pago y revisión de cobros pendientes |
| #21 | `009-web-despliegue` | Arranque, panel, datos públicos y guía del servidor |
| #22 | `pagina-interactiva` | Página pública en React |

El PR #16 (`002`, Excel y cálculo) es independiente de esa cadena.

## 6. Qué falta y de quién depende

| Pendiente | Quién |
|---|---|
| Habilitar CoDi en la llave de pey y hacer el cobro de $0.01 | Rafael |
| Servidor Ubuntu 22.04 y dominio, luego seguir `despliegue/README.md` | Rafael |
| Configurar el webhook en el portal de pey (necesita el dominio) | Rafael |
| Correcciones del PR #16 y bot de Telegram (tarea 007) | Jaaziel |
| Revisar los PR #17 a #22 | Jaaziel |
| Confirmar con un pago real quién paga la comisión y si pey reintenta avisos | Los dos, tras el primer cobro |
