import { m, useReducedMotion } from "motion/react";
import { useId, type ReactNode } from "react";
import { curva, duracion } from "../lib/movimiento";

/** Sello que se estampa al verse: escala 1.15 → 1, sin rebote. El giro va en CSS (`rotate`). */
export function Sello({ className, retraso, children, ...resto }: { className: string; retraso: number; children: ReactNode; "aria-hidden"?: true }) {
  const reducido = useReducedMotion();
  return (
    <m.span
      className={className}
      initial={reducido ? { opacity: 0 } : { opacity: 0, scale: 1.15 }}
      whileInView={reducido ? { opacity: 1 } : { opacity: 1, scale: 1 }}
      viewport={{ once: true, amount: 0.5 }}
      transition={{ duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave, delay: reducido ? 0 : retraso }}
      {...resto}
    >
      {children}
    </m.span>
  );
}

/** Ilustración de la foto de evidencia. Ids propios: se dibuja varias veces en la página. */
export function CajaDanada() {
  const id = useId();
  return (
    <svg viewBox="0 0 320 240" role="img" aria-label="Ilustración de una caja de cartón abierta con una esquina aplastada, botellas de refresco que asoman, una etiqueta de envío y cinta adhesiva">
      <defs>
        <pattern id={`${id}-carton`} width="5" height="6" patternUnits="userSpaceOnUse"><path d="M1 0V6" className="c-flauta" /></pattern>
        <g id={`${id}-botella`}>
          <path className="c-vidrio" d="M-3.5 62h7v12q0 4 5 8q3 3 3 8v60h-23v-60q0-5 3-8q5-4 5-8z" />
          <rect className="c-tapon" x="-4.5" y="57" width="9" height="6" />
          <rect className="c-papel" x="-11.5" y="104" width="23" height="18" />
          <rect className="c-brillo" x="-8" y="88" width="3" height="52" />
        </g>
      </defs>
      <ellipse className="c-sombra" cx="158" cy="214" rx="124" ry="11" />
      <path className="c-tapa-int" d="M60 100L150 70L144 34L48 66ZM150 70L250 100L262 68L156 34Z" />
      <path className="c-interior" d="M60 100L150 70L250 100L150 134Z" />
      <use href={`#${id}-botella`} x="112" />
      <use href={`#${id}-botella`} x="150" y="-4" />
      <use href={`#${id}-botella`} transform="translate(192 132) rotate(22) translate(0 -132)" />
      <path className="c-lado-i" d="M60 100L150 134V214L60 180Z" />
      <path className="c-lado-d" d="M150 134L250 100L252 150L238 160L246 176L228 184L212 195L150 214Z" />
      <path fill={`url(#${id}-carton)`} d="M60 100L150 134V214L60 180ZM150 134L250 100L252 150L238 160L246 176L228 184L212 195L150 214Z" />
      <path className="c-tapa-ext" d="M60 100L150 134V152L56 118ZM150 134L250 100L258 120L154 154Z" />
      <path className="c-pliegue" d="M60 100L150 134L250 100" />
      <path className="c-abolladura" d="M212 195L228 184L246 176L238 160L252 150L226 158L216 174Z" />
      <path className="c-pliegue" d="M216 174L226 158M228 184L216 174" />
      <path className="c-cinta" d="M188 120L206 114V150L202 154L198 149L193 155L188 150Z" />
      <path className="c-papel" d="M78 128L122 145V172L78 155Z" />
      <path className="c-tinta-et" d="M84 137L116 149M84 144L104 152M84 151L112 162" />
      <path className="c-sello-et" d="M106 156L118 160V168L106 164Z" />
    </svg>
  );
}

export function Evidencia() {
  return (
    <figure className="evidencia">
      <div className="foto">
        <CajaDanada />
        <Sello className="sello-evidencia" retraso={0.2}>Evidencia</Sello>
      </div>
      <figcaption>
        Ilustración de ejemplo, no una foto real. En el chat, el repartidor manda la foto de lo dañado o de lo que sí entregó.
        La foto es evidencia: no cambia el total por sí sola.
      </figcaption>
    </figure>
  );
}
