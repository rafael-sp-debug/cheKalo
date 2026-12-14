import { m, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { dinero } from "../lib/dinero";
import { ejemplo, type Linea } from "../lib/ejemplo";
import { curva, distancia, duracion } from "../lib/movimiento";
import { CabeceraChat, Telefono } from "./Telefono";

// Simulación del recorrido del bot en el navegador: no llama al servidor ni manda cobros.

type Rol = "repartidor" | "tienda";
interface Mensaje { id: number; de: "bot" | "yo"; rol?: Rol; lineas: string[] }
interface Boton { texto: string; accion: () => void; principal?: boolean; etiqueta?: string }
type Etapa = "inicio" | "ajuste" | "foto" | "confirmar" | "tienda" | "banco" | "fin";

// Arranca con todo entregado; la persona marca lo que faltó.
const BASE: Linea[] = ejemplo("demo").lineas.map((l) => ({ ...l, entregado: l.pedido }));
const totalDe = (ls: Linea[]) => ls.reduce((s, l) => s + l.entregado * l.precioCentavos, 0);
const TOTAL_PEDIDO = totalDe(BASE);
const resumen = (ls: Linea[]) => ls.map((l) => `${l.entregado} ${l.nombre.toLowerCase()}`).join(" · ");
// Solo lo que cambió: así el mensaje cabe sin deslizar.
const desglose = (ls: Linea[]) => {
  const cambios = ls.filter((l) => l.pedido !== l.entregado);
  return cambios.length ? cambios.map((l) => `${l.nombre}: ${l.pedido} → ${l.entregado}`) : ["Llegó todo completo"];
};

function Burbuja({ msg, conRol }: { msg: Mensaje; conRol: boolean }) {
  const reducido = useReducedMotion();
  return (
    <m.li
      className={`burbuja ${msg.de === "bot" ? "bot" : "repartidor"}`}
      initial={reducido ? { opacity: 0 } : { opacity: 0, y: distancia.corta }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave }}
    >
      {msg.rol && <span className={conRol ? "quien" : "sr-only"}>Como {msg.rol}</span>}
      {msg.lineas.map((l, i) => <span key={i} className="linea">{l}</span>)}
    </m.li>
  );
}

export function DemoTelefono({ pausa = 650 }: { pausa?: number }) {
  const [mensajes, setMensajes] = useState<Mensaje[]>([]);
  const [lineas, setLineas] = useState<Linea[]>(BASE);
  const [etapa, setEtapa] = useState<Etapa>("inicio");
  const [escribiendo, setEscribiendo] = useState(false);
  const [bancoAbierto, setBancoAbierto] = useState(false);
  const lista = useRef<HTMLDivElement>(null);
  const teclado = useRef<HTMLDivElement>(null);
  const banco = useRef<HTMLDivElement>(null);
  const interactuo = useRef(false);
  const siguienteId = useRef(0);
  const temporizador = useRef<number | undefined>(undefined);

  const total = totalDe(lineas);

  const agregar = (...nuevos: Omit<Mensaje, "id">[]) =>
    setMensajes((ms) => [...ms, ...nuevos.map((n) => ({ ...n, id: siguienteId.current++ }))]);

  // El bot "escribe" un momento antes de contestar; luego cambia la etapa (y con ella los botones).
  const responder = (yo: string | null, bot: Omit<Mensaje, "id">[], despues: Etapa, alTerminar?: () => void) => {
    interactuo.current = true;
    // Cada fase muestra solo su intercambio (la última pregunta del bot, la respuesta y lo nuevo): no hay que deslizar.
    setMensajes((ms) => {
      const ultimoBot = [...ms].reverse().find((x) => x.de === "bot");
      return ultimoBot ? [ultimoBot] : [];
    });
    if (yo) agregar({ de: "yo", lineas: [yo] });
    setEscribiendo(true);
    window.clearTimeout(temporizador.current);
    const hecho = () => {
      setEscribiendo(false);
      agregar(...bot);
      setEtapa(despues);
      alTerminar?.();
    };
    if (pausa === 0) hecho();
    else temporizador.current = window.setTimeout(hecho, pausa);
  };

  const empezar = () => {
    window.clearTimeout(temporizador.current);
    setLineas(BASE);
    setBancoAbierto(false);
    setEscribiendo(false);
    setMensajes([]);
    siguienteId.current = 0;
    agregar({
      de: "bot", rol: "repartidor",
      lineas: ["Pedido de hoy", resumen(BASE), `Total: ${dinero(TOTAL_PEDIDO)}`],
    });
    setEtapa("inicio");
  };

  useEffect(() => {
    empezar();
    return () => window.clearTimeout(temporizador.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Baja el chat al último mensaje sin mover la página.
  useEffect(() => {
    const el = lista.current;
    if (!el) return;
    const cuadro = requestAnimationFrame(() => { el.scrollTop = el.scrollHeight; });
    return () => cancelAnimationFrame(cuadro);
  }, [mensajes, escribiendo, etapa]);

  // Al cambiar los botones, el foco pasa al primero para no quedar en body.
  useEffect(() => {
    if (!interactuo.current || escribiendo) return;
    const zona = bancoAbierto ? banco.current : teclado.current;
    zona?.querySelector("button")?.focus({ preventScroll: true });
  }, [etapa, escribiendo, bancoAbierto]);

  const marcar = (clave: string) => {
    interactuo.current = true;
    setLineas((ls) => ls.map((l) => (l.clave === clave && l.entregado > 0 ? { ...l, entregado: l.entregado - 1 } : l)));
  };

  const pedirConfirmacion = (yo: string | null) =>
    responder(yo, [{ de: "bot", rol: "repartidor", lineas: [...desglose(lineas), `A cobrar: ${dinero(total)}`, "¿Lo confirmas?"] }], "confirmar");

  const botones: Boton[] = (() => {
    switch (etapa) {
      case "inicio":
        return [
          { texto: "Entrega completa", accion: () => pedirConfirmacion("Entrega completa") },
          { texto: "Hubo un problema", principal: true, accion: () => responder("Hubo un problema", [{ de: "bot", rol: "repartidor", lineas: ["Marca lo que faltó o llegó dañado."] }], "ajuste") },
        ];
      case "ajuste":
        return [
          ...lineas.flatMap((l) => [
            { texto: `Faltó 1 ${l.nombre.toLowerCase().replace(/s$/, "")}`, accion: () => marcar(l.clave) },
            { texto: "Dañado 1", etiqueta: `Dañado 1 ${l.nombre.toLowerCase().replace(/s$/, "")}`, accion: () => marcar(l.clave) },
          ]),
          { texto: "Reiniciar", accion: () => setLineas(BASE) },
          {
            texto: "Listo", principal: true,
            accion: () => total === 0
              ? responder("Listo", [{ de: "bot", lineas: ["No se entregó nada, así que el pedido quedó cancelado."] }], "fin")
              : total === TOTAL_PEDIDO
                ? pedirConfirmacion("Listo")
                : responder("Listo", [{ de: "bot", rol: "repartidor", lineas: ["Mándame una foto de lo dañado."] }], "foto"),
          },
        ];
      case "foto":
        return [{ texto: "Seguir sin foto", principal: true, accion: () => pedirConfirmacion("Seguir sin foto") }];
      case "confirmar":
        return [{
          texto: `Confirmar ${dinero(total)}`, principal: true,
          accion: () => responder(`Confirmar ${dinero(total)}`, [
            { de: "bot", rol: "repartidor", lineas: ["Le mandé el desglose a la tienda."] },
            { de: "bot", rol: "tienda", lineas: ["Llegó tu pedido:", resumen(lineas), `A pagar: ${dinero(total)}`] },
          ], "tienda"),
        }];
      case "tienda":
        return [
          { texto: `Aceptar y pagar ${dinero(total)}`, principal: true, accion: () => responder(`Aceptar y pagar ${dinero(total)}`, [{ de: "bot", rol: "tienda", lineas: ["Te llegó el cobro CoDi a tu banco."] }], "banco", () => setBancoAbierto(true)) },
          { texto: "Objetar", accion: () => responder("Objetar: faltó una caja completa", [{ de: "bot", rol: "tienda", lineas: ["Listo. Le avisé al repartidor."] }], "fin") },
        ];
      default:
        return [];
    }
  })();

  const aprobar = () => {
    setBancoAbierto(false);
    responder(null, [{ de: "bot", lineas: [`Pagado: ${dinero(total)} ✓`] }], "fin");
  };

  return (
    <div className="demo-tel">
      <Telefono etiqueta="Demo simulada del bot de cheKalo" cabecera={<CabeceraChat nombre="Bot de cheKalo" detalle={escribiendo ? "escribiendo…" : "simulación"} />}>
        <div className="demo-mensajes" ref={lista}>
          <ul className="chat-lista" role="log" aria-label="Mensajes de la demo" aria-live="polite">
            {mensajes.map((msg, i) => {
              // La etiqueta de papel solo se ve cuando cambia; el lector de pantalla la oye siempre.
              const previo = mensajes.slice(0, i).reverse().find((x) => x.rol);
              return <Burbuja key={msg.id} msg={msg} conRol={!!msg.rol && previo?.rol !== msg.rol} />;
            })}
          </ul>
          {escribiendo && <p className="escribiendo" aria-hidden="true"><span /><span /><span /></p>}
        </div>

        <div className="demo-teclado" ref={teclado}>
          {!escribiendo && etapa === "ajuste" && (
            <p className="demo-total num" aria-live="polite">A cobrar: {dinero(total)}{total !== TOTAL_PEDIDO && <> <s>{dinero(TOTAL_PEDIDO)}</s></>}</p>
          )}
          {!escribiendo && !bancoAbierto && botones.length > 0 && (
            <div className={`teclas${etapa === "ajuste" ? " dos" : ""}`}>
              {botones.map((b, i) => (
                <button key={`${etapa}-${i}`} type="button" aria-label={b.etiqueta} className={`tecla${b.principal ? " principal" : ""}`} onClick={b.accion}>{b.texto}</button>
              ))}
            </div>
          )}
          {!escribiendo && etapa === "fin" && (
            <button type="button" className="tecla principal" onClick={empezar}>Empezar de nuevo</button>
          )}
        </div>

        {bancoAbierto && (
          <m.div
            ref={banco} className="aviso-banco" role="dialog" aria-label="Cobro CoDi en la app del banco (maqueta)"
            initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }}
            transition={{ duration: duracion.normal, ease: curva.suave }}
          >
            <p className="celular-barra">Mi banco <span>(maqueta)</span></p>
            <p className="celular-aviso">Solicitud de cobro CoDi</p>
            <p className="celular-monto num">{dinero(total)}</p>
            <p className="aviso-para">Para: cuenta del proveedor (en la demo, el equipo)</p>
            <div className="teclas">
              <button type="button" className="tecla principal" onClick={aprobar}>Aprobar</button>
              <button type="button" className="tecla" onClick={() => { setBancoAbierto(false); responder(null, [{ de: "bot", lineas: ["El cobro no se aprobó. Puedes pedir otro desde /pedidos."] }], "fin"); }}>Rechazar</button>
            </div>
          </m.div>
        )}
      </Telefono>
      <p className="nota-chat">Simulación en tu navegador: no se manda ningún cobro ni se guarda nada.</p>
    </div>
  );
}
