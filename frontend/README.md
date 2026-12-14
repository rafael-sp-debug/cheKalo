# Página pública de cheKalo

Vite + React + TypeScript, sin librerías de UI; animaciones con motion 14.14.0, fuentes del sistema, sin analítica ni cookies.
La sirve FastAPI desde `frontend/dist` (con `index.html` como respaldo).

```bash
export PATH=$HOME/.local/node/bin:$PATH   # si Node no está en el PATH
npm ci
npm run dev      # http://localhost:5173, /api va a http://127.0.0.1:8000
npm run build    # tsc --noEmit + vite build -> dist/
npm run lint
npx vitest run
```

Lee dos endpoints públicos: `/api/publico/config` (`bot_usuario`, `video_url`) y `/api/publico/pedidos-demo`.
Sin `bot_usuario` muestra "La demo en Telegram se activa pronto"; sin `video_url` no hay sección de video.
Los textos y números del recorrido (`src/lib/ejemplo.ts`) repiten el ejemplo de `README.md` y de `docs/arquitectura.md`, sección 7.
