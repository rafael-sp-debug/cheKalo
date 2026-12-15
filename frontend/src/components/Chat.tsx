import { AnimatePresence, m, useReducedMotion, type Variants } from "motion/react";
import type { ReactNode } from "react";
import { dinero } from "../lib/dinero";
import { curva, distancia, duracion, escalonado } from "../lib/movimiento";
import { totalEntregado, totalPedido, type Ejemplo } from "../lib/ejemplo";
import { CabeceraChat, Telefono } from "./Telefono";

interface Mensaje {
  de: "bot" | "repartidor";
  etapa: 1 | 2;
  lineas: string[];
  total?: string;
  botones?: string[];
}

// Mensajes cortos: caben en la pantalla del teléfono sin deslizar.
function mensajes(e: Ejemplo): Mensaje[] {
  const cambios = e.lineas.filter((l) => l.pedido !== l.entregado);
  return [
    {
      de: "bot", etapa: 1,
      lineas: ["Pedido de hoy", e.lineas.map((l) => `${l.pedido} ${l.nombre.toLowerCase()}`).join(" · ")],
      total: `Total: ${dinero(totalPedido(e))}`,
      botones: ["Entrega completa", "Hubo un problema"],
    },
    { de: "repartidor", etapa: 2, lineas: ["faltaron 2 refrescos y 1 galleta llegó rota"] },
    {
      de: "bot", etapa: 2,
      lineas: ["Entendí:", ...cambios.map((l) => `${l.nombre} ${l.pedido} → ${l.entregado}`)],
      total: `A cobrar: ${dinero(totalEntregado(e))}`,
      botones: [`Confirmar ${dinero(totalEntregado(e))}`],
    },
  ];
}

// Pausa entre burbujas para que la conversación se lea de una en una.
const PAUSA = escalonado * 5;

/** Burbuja que entra al verse; `orden` es su turno entre las que entran juntas. */
export function Burbuja({ orden, className, children }: { orden: number; className: string; children: ReactNode }) {
  const reducido = useReducedMotion();
  const variantes: Variants = {
    oculto: reducido ? { opacity: 0 } : { opacity: 0, y: distancia.corta },
    visible: (k: number) => ({
      opacity: 1,
      ...(reducido ? {} : { y: 0 }),
      transition: { duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave, delay: reducido ? 0 : k * PAUSA },
    }),
    salida: { opacity: 0, transition: { duration: duracion.rapida, ease: curva.salida } },
  };
  return (
    <m.li
      className={className}
      custom={orden}
      variants={variantes}
      initial="oculto"
      whileInView="visible"
      exit="salida"
      viewport={{ once: true, amount: 0.3 }}
    >
      {children}
    </m.li>
  );
}

export function Chat({ etapa, ejemplo }: { etapa: 1 | 2; ejemplo: Ejemplo }) {
  const visibles = mensajes(ejemplo).filter((msg) => msg.etapa <= etapa);
  const primeraNueva = visibles.findIndex((v) => v.etapa === etapa);
  return (
    <figure className="chat">
      <figcaption className="sr-only">Chat de la entrega (maqueta)</figcaption>
      <Telefono etiqueta="Maqueta del chat con el bot" cabecera={<CabeceraChat nombre="Bot de cheKalo" detalle="bot · maqueta" />}>
        <ul className="chat-lista">
          <AnimatePresence>
            {visibles.map((msg, i) => (
              <Burbuja key={msg.etapa + msg.de + i} orden={Math.max(0, i - primeraNueva)} className={`burbuja ${msg.de}`}>
                {msg.de === "repartidor" && <span className="sr-only">Repartidor: </span>}
                {msg.lineas.map((l) => <span key={l} className="linea">{l}</span>)}
                {msg.total && <strong className="linea linea-total num">{msg.total}</strong>}
                {msg.botones && msg.etapa === etapa && (
                  <span className="chips"><span className="sr-only">Botones: </span>
                    {msg.botones.map((t) => <span key={t} className="chip">{t}</span>)}
                  </span>
                )}
              </Burbuja>
            ))}
          </AnimatePresence>
        </ul>
      </Telefono>
      {etapa === 2 && (
        <p className="nota-chat">
          La IA solo interpreta el mensaje. El total lo calcula el código y lo confirma una persona.
        </p>
      )}
    </figure>
  );
}
