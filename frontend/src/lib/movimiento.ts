export function movimientoReducido(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

// Tokens de movimiento (spec D-5): ningún componente escribe duraciones ni curvas a mano.
export const duracion = { rapida: 0.18, normal: 0.4, lenta: 0.7 } as const; // segundos
export const curva = {
  suave: [0.22, 1, 0.36, 1] as [number, number, number, number],
  salida: [0.4, 0, 1, 1] as [number, number, number, number],
};
export const distancia = { corta: 8, media: 16 } as const; // px
export const escalonado = 0.06; // s entre hijos
