import { useState } from "react";
import { flushSync } from "react-dom";
import { useMedia } from "../lib/useMedia";
import { Burbuja } from "./Chat";
import { CabeceraChat, Telefono } from "./Telefono";

interface Respuesta { titulo?: string; lineas: string[]; total?: string; botones?: string[]; tocado?: string }
interface Comando { comando: string; texto: string; respuestas: Respuesta[] }

// Los mismos que textos.COMANDOS del bot, con sus respuestas reales resumidas a un caso de ejemplo;
// una prueba de Python compara la lista y los textos fijos.
const GRUPOS: { para: string; comandos: Comando[] }[] = [
  {
    para: "Para la demo",
    comandos: [
      {
        comando: "/demo", texto: "Crea un pedido de ejemplo y empieza el recorrido.",
        respuestas: [
          { titulo: "Como repartidor", lineas: ["Vas a hacer todo el recorrido tú solo. Primero, como repartidor, marca qué llegó y confirma; luego, como tienda, acepta y paga unos centavos desde la app de tu banco."] },
          {
            titulo: "Como repartidor", total: "Total: $0.19", botones: ["Entrega completa", "Hubo un problema"],
            lineas: ["Pedido DEMO-1 · Tienda demo", "• Refresco: llegaron 10 de 10 · $0.10", "• Agua: llegaron 5 de 5 · $0.05", "• Galletas: llegaron 4 de 4 · $0.04"],
          },
        ],
      },
      {
        comando: "/pedidos", texto: "Como tienda: revisa, acepta o paga tus pedidos. También pide otro cobro si el anterior venció.",
        respuestas: [{
          titulo: "Como tienda", total: "Total: $0.16", botones: ["Aceptar y pagar $0.16", "Aceptar y pagar con código QR", "Objetar"],
          lineas: ["El repartidor registró esta entrega:", "Pedido DEMO-1 · Tienda demo", "• Refresco: llegaron 8 de 10 (faltaron 2) · $0.08", "• Agua: llegaron 5 de 5 · $0.05", "• Galletas: llegaron 3 de 4 (1 dañada) · $0.03"],
        }],
      },
      {
        comando: "/entregas", texto: "Como repartidor: abre tus entregas pendientes.",
        respuestas: [{
          titulo: "Como repartidor", lineas: ["Tus entregas:"],
          botones: ["DEMO-1 · Tienda demo · en entrega", "DEMO-2 · Tienda demo · con objeción"],
        }],
      },
      {
        comando: "/resumen", texto: "Como proveedor: ve lo cobrado hoy, lo que falta por cobrar y lo que más faltó. También puedes probarlo después de /demo, con tus pedidos de ejemplo.",
        respuestas: [{
          titulo: "Como proveedor", botones: ["Lo que piden mis tiendas"],
          lineas: ["Tu resumen de hoy", "Cobrado hoy: $0.16 (1 pedido)", "Por cobrar, de hoy y de antes: $0.19 (1 pedido)", "Tus entregas: 5.0 de 5 (1 calificación)", "Lo que más faltó o llegó dañado en los pedidos con movimiento hoy:", "• Refresco: faltaron 2", "• Galletas: 1 dañada", "Son solo tus pedidos de ejemplo."],
        }],
      },
      {
        comando: "/ayuda", texto: "Explica qué puede hacer el bot.",
        respuestas: [{
          lineas: [
            "Hola. Con este bot se cobra lo que de verdad llegó.",
            "• Proveedor: mándame tu Excel de pedidos. /invitar crea un enlace para tus repartidores y /resumen muestra cómo va tu día.",
            "• Repartidor: /entregas muestra tus pedidos.",
            "• Tienda: /pedidos muestra lo que tienes por revisar o pagar.",
            "• ¿Quieres probarlo? /demo crea un pedido de ejemplo y te cobra unos centavos.",
          ],
        }],
      },
    ],
  },
  {
    para: "Solo para proveedores",
    comandos: [
      {
        comando: "/invitar", texto: "Crea un enlace para sumar a un repartidor.",
        respuestas: [{ lineas: ["Manda este enlace a tu repartidor. Sirve una vez y dura 48 horas:", "t.me/chekalo_mx_bot?start=r_•••"] }],
      },
      {
        comando: "/cancelar", texto: "Cancela un pedido que todavía no se acepta.",
        respuestas: [
          { lineas: ["¿Cuál pedido cancelo?"], botones: ["Cancelar P-101", "Cancelar P-102"], tocado: "Cancelar P-102" },
          { lineas: ["Pedido cancelado."] },
        ],
      },
    ],
  },
];

const TODOS = GRUPOS.flatMap((g) => g.comandos);
const ID_EJEMPLO = "ejemplo-comando";

function Ejemplo({ elegido }: { elegido: Comando | undefined }) {
  return (
    <div id={ID_EJEMPLO} className="comandos-ejemplo" aria-live="polite">
      <Telefono etiqueta="Ejemplo de la respuesta del bot" cabecera={<CabeceraChat nombre="Bot de cheKalo" detalle="bot · ejemplo" />}>
        {/* La clave reinicia la conversación, y su entrada, con cada comando. */}
        <ul key={elegido?.comando ?? "inicio"} className="chat-lista">
          {!elegido && <Burbuja orden={0} className="burbuja bot">Toca un comando y aquí te muestro qué contesto.</Burbuja>}
          {elegido && <Burbuja orden={0} className="burbuja repartidor"><span className="sr-only">Tú: </span><span className="num">{elegido.comando}</span></Burbuja>}
          {elegido?.respuestas.map((r, i) => (
            <Burbuja key={i} orden={2 * i + 2} className="burbuja bot">
              {r.titulo && <strong className="linea">{r.titulo}</strong>}
              {r.lineas.map((l) => <span key={l} className="linea">{l}</span>)}
              {r.total && <strong className="linea linea-total num">{r.total}</strong>}
              {r.botones && (
                <span className="chips"><span className="sr-only">Botones: </span>
                  {r.botones.map((b) => (
                    <span key={b} className={`chip${b === r.tocado ? " tocado" : ""}`}>{b}{b === r.tocado && <span className="sr-only"> (tocado)</span>}</span>
                  ))}
                </span>
              )}
            </Burbuja>
          ))}
        </ul>
      </Telefono>
    </div>
  );
}

/** En pantallas anchas el teléfono va al lado; en las demás se despliega debajo del comando elegido. */
export function Comandos() {
  const [abierto, setAbierto] = useState<string | null>(null);
  const alLado = useMedia("(min-width: 56rem)");

  function elegir(boton: HTMLElement, comando: string) {
    const antes = boton.getBoundingClientRect().top;
    flushSync(() => setAbierto((a) => (a === comando ? null : comando)));
    // Al cerrarse un ejemplo de más arriba, el comando tocado se quedaría fuera de la vista.
    const salto = boton.getBoundingClientRect().top - antes;
    if (salto) window.scrollBy({ top: salto, behavior: "instant" });
  }

  return (
    <div className="comandos">
      <h3>Comandos del bot</h3>
      <p className="intro">Toca uno para ver qué contesta. En Telegram los escribes en el chat o los eliges en el menú, junto al cuadro de texto.</p>
      <div className="comandos-cuerpo">
        <div>
          {GRUPOS.map((g) => (
            <div key={g.para} className="comandos-grupo">
              <h4>{g.para}</h4>
              <ul>
                {g.comandos.map((c) => {
                  const activo = abierto === c.comando;
                  return (
                    <li key={c.comando}>
                      <button
                        type="button" className="comando" aria-expanded={activo}
                        aria-controls={alLado || activo ? ID_EJEMPLO : undefined}
                        onClick={(e) => elegir(e.currentTarget, c.comando)}
                      >
                        <strong className="num">{c.comando}</strong>
                        <span>{c.texto}</span>
                        <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M4 2l4 4-4 4" /></svg>
                      </button>
                      {!alLado && activo && <Ejemplo elegido={c} />}
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
        {alLado && <Ejemplo elegido={TODOS.find((c) => c.comando === abierto)} />}
      </div>
    </div>
  );
}
