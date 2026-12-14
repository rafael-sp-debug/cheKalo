import { m, useReducedMotion, type HTMLMotionProps, type Variants } from "motion/react";
import { curva, distancia, duracion, escalonado } from "../lib/movimiento";

type Etiqueta = "div" | "section" | "footer" | "ul" | "li";
// shortcut: los props se tipan como los de div; no se pasan manejadores de eventos propios de ul/li. Mejorar si hace falta.
const ETIQUETAS = { div: m.div, section: m.section, footer: m.footer, ul: m.ul, li: m.li } as unknown as Record<Etiqueta, typeof m.div>;
type Props = Omit<HTMLMotionProps<"div">, "initial" | "whileInView" | "viewport" | "variants"> & { as?: Etiqueta };

// Con movimiento reducido solo hay opacidad: un `y` inicial quedaría en línea y daría un salto.
function useVariantes(): Variants {
  const reducido = useReducedMotion();
  return {
    oculto: reducido ? { opacity: 0 } : { opacity: 0, y: distancia.media },
    visible: {
      opacity: 1,
      ...(reducido ? {} : { y: 0 }),
      transition: { duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave },
    },
  };
}

/** Revela el bloque una vez al entrar ~20 % en pantalla; el contenido existe en el DOM desde el inicio. */
export function Revelar({ as = "div", ...resto }: Props) {
  const Marco = ETIQUETAS[as];
  return <Marco variants={useVariantes()} initial="oculto" whileInView="visible" viewport={{ once: true, amount: 0.2 }} {...resto} />;
}

/** Contenedor que solo orquesta: sus `Hijo` entran escalonados al entrar en pantalla. */
export function Escalonar({ as = "div", ...resto }: Props) {
  const Marco = ETIQUETAS[as];
  const orquesta: Variants = { oculto: {}, visible: { transition: { staggerChildren: escalonado } } };
  return <Marco variants={orquesta} initial="oculto" whileInView="visible" viewport={{ once: true, amount: 0.2 }} {...resto} />;
}

export function Hijo({ as = "div", ...resto }: Props) {
  const Marco = ETIQUETAS[as];
  return <Marco variants={useVariantes()} {...resto} />;
}
