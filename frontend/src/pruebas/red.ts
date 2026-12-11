import { vi } from "vitest";

type Respuesta = { estado?: number; json?: unknown } | Error;

// Simula solo la red: cada ruta de /api devuelve lo que la prueba indique.
export function simularRed(rutas: Record<string, Respuesta>) {
  const llamadas: string[] = [];
  vi.stubGlobal("fetch", (url: string) => {
    llamadas.push(url);
    const r = rutas[url];
    if (!r) return Promise.reject(new Error(`Ruta sin simular: ${url}`));
    if (r instanceof Error) return Promise.reject(r);
    const estado = r.estado ?? 200;
    return Promise.resolve({ ok: estado < 400, status: estado, json: () => Promise.resolve(r.json) });
  });
  return llamadas;
}
