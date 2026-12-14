import { useCallback, useEffect, useState } from "react";
import { pedirJson } from "./api";

export type Remoto<T> =
  | { estado: "cargando" }
  | { estado: "error"; mensaje: string }
  | { estado: "listo"; datos: T; recibidoEn: number };

export function useRemoto<T>(url: string, leer: (json: unknown) => T): { remoto: Remoto<T>; recargar: () => void } {
  const [remoto, setRemoto] = useState<Remoto<T>>({ estado: "cargando" });
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    const control = new AbortController();
    pedirJson(url, leer, control.signal).then(
      (datos) => setRemoto({ estado: "listo", datos, recibidoEn: Date.now() }),
      (e: unknown) => {
        if (control.signal.aborted) return;
        setRemoto({ estado: "error", mensaje: e instanceof Error ? e.message : String(e) });
      },
    );
    return () => control.abort();
  }, [url, leer, intento]);

  const recargar = useCallback(() => {
    setRemoto({ estado: "cargando" });
    setIntento((n) => n + 1);
  }, []);
  return { remoto, recargar };
}
