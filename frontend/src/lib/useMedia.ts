import { useCallback, useSyncExternalStore } from "react";

const hayMatchMedia = () => typeof window.matchMedia === "function";

/** `false` si el entorno no tiene `matchMedia` (jsdom, navegadores sin soporte). */
export function useMedia(consulta: string): boolean {
  const suscribir = useCallback(
    (aviso: () => void) => {
      if (!hayMatchMedia()) return () => {};
      const lista = window.matchMedia(consulta);
      lista.addEventListener("change", aviso);
      return () => lista.removeEventListener("change", aviso);
    },
    [consulta],
  );
  return useSyncExternalStore(suscribir, () => hayMatchMedia() && window.matchMedia(consulta).matches, () => false);
}
