# Componentes previos, de terceros y servicios externos

Todo lo que cheKalo usa y no escribimos nosotros. Las versiones son las fijadas en `requirements.txt` y `frontend/package.json`.

## Componentes previos

No hay. Todo el código, los textos y el diseño se hicieron para este hackatón: el repositorio empieza el 10 de diciembre de 2026.

## Servicios externos

| Servicio | Para qué | Qué datos recibe |
|---|---|---|
| API de Pey (`api.pey.mx`) | Enviar cobros CoDi, recibir el aviso de pago y consultar transacciones | Monto, teléfono de la tienda, referencia numérica y la clave interna del cobro |
| CoDi (vía Pey) y el banco de la tienda | La tienda aprueba el pago en la app de su banco | Lo que Pey le envía |
| Telegram Bot API | Conversación con repartidor y tienda, contacto verificado y fotos | Mensajes, contacto compartido y fotos de evidencia |
| Servidor en Amazon EC2 con Ubuntu 22.04 | Correr el programa y la base de datos | Todo lo anterior |

El producto no usa ningún servicio de IA: el bot entiende los mensajes del repartidor con reglas, y si duda muestra los botones.

## Programa (Python 3.10)

| Librería | Versión | Uso |
|---|---|---|
| FastAPI | 0.162.5 | Servidor web: webhook, panel, API de la página |
| uvicorn | 0.54.0 | Servidor ASGI |
| httpx | 0.28.1 | Llamadas a la API de Pey |
| standardwebhooks | 1.4.2 | Verificar la firma de los avisos de pago |
| python-telegram-bot | 22.8 | Bot de Telegram |
| openpyxl | 3.1.5 | Leer el Excel del proveedor |
| Jinja2 | 3.1.6 | HTML del panel interno |
| SQLite | la del sistema | Base de datos |
| pytest, pytest-asyncio | 9.2.0, 1.5.0 | Pruebas (solo desarrollo) |

## Página pública

| Librería | Versión | Uso |
|---|---|---|
| React, React DOM | 19.3.1 | Explicación interactiva del recorrido |
| Vite | 8.4.2 | Compilación (solo desarrollo) |
| TypeScript | 6.0.3 | Tipos (solo desarrollo) |
| Vitest, Testing Library, jsdom | 5.1.2, 16.3.3, 31.2.0 | Pruebas (solo desarrollo) |
| ESLint | 10.17.0 | Revisión de estilo (solo desarrollo) |

## Servidor

| Pieza | Uso |
|---|---|
| Caddy | HTTPS con certificado automático y proxy hacia el programa |
| systemd | Mantener el programa encendido y reiniciarlo si falla |
| cron + `sqlite3 .backup` | Copia diaria de la base |

Ninguna librería ni servicio guarda dinero: el pago va de la tienda a la cuenta del proveedor a través de Pey.
