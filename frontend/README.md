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
## Cómo está armada

Una sola página que se recorre con el scroll, en este orden: portada (`Portada.tsx`), recorrido de 6 pasos (`Recorrido.tsx`), cómo viaja el cobro (`Conexion.tsx`), video, "Pruébalo", pedidos de la demo y pie.

- **Recorrido:** con 56rem de ancho o más, el texto de cada paso va a la izquierda y una vista fija a la derecha cambia con un fundido al pasar por cada paso. En pantallas angostas los pasos van apilados, cada uno con su vista. `useMedia` elige una sola de las dos versiones, así que el contenido nunca se duplica.
- **Aparición al deslizar:** `Revelar`, `Escalonar` e `Hijo` (`Revelar.tsx`) revelan cada bloque una sola vez al entrar en pantalla.
- **Movimiento:** las duraciones, curvas y distancias viven en `src/lib/movimiento.ts`; ningún componente las escribe a mano. Solo se animan `opacity` y `transform`. Con "reducir movimiento" activado en el sistema, todo se vuelve un fundido corto.
- **Peso:** `motion` se carga con `LazyMotion` y `domAnimation`, y los componentes usan `m.*` en vez de `motion.*`.

Si `uvicorn` no está corriendo en el puerto 8000, `npm run dev` y `vite preview` no pueden leer `/api` y la sección de pedidos muestra el error; el resto de la página funciona igual.

Los textos y números del recorrido (`src/lib/ejemplo.ts`) repiten el ejemplo de `README.md` y de `docs/arquitectura.md`, sección 7.
