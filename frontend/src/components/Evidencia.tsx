import { m, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";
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

export function Evidencia() {
  return (
    <figure className="evidencia">
      <div className="foto">
        <svg viewBox="0 0 320 240" role="img" aria-label="Ilustración de una caja de cartón con una esquina aplastada, la tapa rasgada y una galleta rota al lado">
          <ellipse cx="160" cy="214" rx="120" ry="12" fill="#1d1a16" opacity=".14" />
          <path d="M70 96 L160 70 L252 96 L252 192 L160 212 L70 192 Z" fill="#c99a5b" />
          <path d="M70 96 L160 120 L160 212 L70 192 Z" fill="#b5884b" />
          <path d="M160 120 L252 96 L252 192 L160 212 Z" fill="#c99a5b" />
          <path d="M70 96 L160 70 L252 96 L160 120 Z" fill="#dcb274" />
          <path d="M70 96 L40 70 L112 52 L160 70 Z" fill="#d3a766" stroke="#8a6431" strokeWidth="1.5" />
          <path d="M160 70 L230 50 L282 74 L252 96 Z" fill="#d3a766" stroke="#8a6431" strokeWidth="1.5" strokeDasharray="6 3" />
          <path d="M190 112 L252 96 L252 134 L222 122 L214 150 L190 140 Z" fill="#8a6431" opacity=".55" />
          <path d="M214 150 L238 160 L222 178 L240 188" fill="none" stroke="#5c3f19" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          <rect x="124" y="104" width="50" height="14" transform="rotate(14 149 111)" fill="#f2e6c9" opacity=".9" />
          <g transform="translate(262 196)">
            <path d="M0 0 A16 16 0 0 1 20 -14 L14 -2 L26 6 A16 16 0 0 1 0 0 Z" fill="#e0b56e" stroke="#8a5a1f" strokeWidth="1.5" strokeLinejoin="round" />
            <circle cx="12" cy="-4" r="1.6" fill="#6b4413" />
            <circle cx="18" cy="1" r="1.4" fill="#6b4413" />
            <circle cx="30" cy="12" r="1.6" fill="#e0b56e" />
            <circle cx="36" cy="8" r="1.2" fill="#e0b56e" />
          </g>
        </svg>
        <Sello className="sello-evidencia" retraso={0.2}>Evidencia</Sello>
      </div>
      <figcaption>
        Ilustración de ejemplo, no una foto real. En el chat, el repartidor manda la foto de lo dañado o de lo que sí entregó.
        La foto es evidencia: no cambia el total por sí sola.
      </figcaption>
    </figure>
  );
}
