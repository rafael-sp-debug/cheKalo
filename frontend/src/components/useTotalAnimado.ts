import { useEffect, useState } from "react";
import { movimientoReducido } from "../lib/movimiento";

const DURACION_MS = 1200;

// Se monta con `key` por ejemplo: desde, hasta y paso no cambian durante la vida del componente.
// Mientras `activo` es false devuelve `desde` y no pide cuadros: la animación arranca cuando el paso es visible.
export function useTotalAnimado(desde: number, hasta: number, paso: number, activo = true): number {
  const [valor, setValor] = useState(() => (movimientoReducido() ? hasta : desde));

  useEffect(() => {
    if (!activo || movimientoReducido()) return;
    const inicio = performance.now();
    let id = 0;
    const cuadro = (ahora: number) => {
      const avance = Math.min(1, (ahora - inicio) / DURACION_MS);
      const suave = 1 - (1 - avance) ** 3;
      setValor(avance === 1 ? hasta : Math.round((desde + (hasta - desde) * suave) / paso) * paso);
      if (avance < 1) id = requestAnimationFrame(cuadro);
    };
    id = requestAnimationFrame(cuadro);
    return () => cancelAnimationFrame(id);
  }, [desde, hasta, paso, activo]);

  return activo ? valor : desde;
}
