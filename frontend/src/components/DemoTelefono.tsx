import { m, useReducedMotion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { dinero } from "../lib/dinero";
import { ejemplo, type Linea } from "../lib/ejemplo";
import { curva, distancia, duracion } from "../lib/movimiento";
import { CajaDanada } from "./Evidencia";
import { CabeceraChat, Telefono } from "./Telefono";

// Simulación del recorrido del bot en el navegador: no llama al servidor ni manda cobros.
// Cada persona tiene su propio teléfono, para que se vea quién hace qué.

type Rol = "repartidor" | "tienda";
interface Mensaje { id: number; en: Rol; de: "bot" | "yo"; lineas: string[]; ticket?: Linea[]; foto?: boolean }
interface Boton { texto: string; accion: () => void; principal?: boolean; etiqueta?: string }
type Etapa = "inicio" | "ajuste" | "foto" | "confirmar" | "tienda" | "banco" | "pagado" | "calificar" | "devuelta" | "fin";
interface Respuesta { bot: Omit<Mensaje, "id">[]; despues: Etapa }

const ROLES = ["repartidor", "tienda"] as const;
const TITULO: Record<Rol, string> = { repartidor: "Teléfono del repartidor", tienda: "Teléfono de la tienda" };
const CORTO: Record<Rol, string> = { repartidor: "Repartidor", tienda: "Tienda" };
const ESPERA: Record<Rol, string> = {
  repartidor: "Esperando respuesta de la tienda.",
  tienda: "Aquí le llegará a la tienda lo que el repartidor confirme.",
};
const TURNO: Record<Etapa, [string, string]> = {
  inicio: ["Eres el repartidor", "Llegaste a la tienda. ¿Llegó completo el pedido?"],
  ajuste: ["Eres el repartidor", "Marca lo que faltó o llegó dañado y mira cómo baja el cobro."],
  foto: ["Eres el repartidor", "Manda una foto como prueba: la tienda la verá junto al desglose."],
  confirmar: ["Eres el repartidor", "Confirma, y el desglose le llega a la tienda."],
  tienda: ["Ahora eres la tienda", "Revisa lo que llegó y decide si pagas."],
  banco: ["Ahora eres la tienda", "Apruebas el cobro en la app de tu banco."],
  pagado: ["Pagado", "La tienda ya tiene su comprobante. Puede pedir lo que faltó o calificar."],
  calificar: ["Ahora eres la tienda", "Califica la entrega. Solo la ve tu proveedor."],
  devuelta: ["Eres el repartidor", "Ahora te toca calificar a la tienda."],
  fin: ["Listo", "Cada quien recibió el aviso en su propio teléfono."],
};
const DE_TIENDA: Etapa[] = ["tienda", "banco", "pagado", "calificar"];
const rolDe = (e: Etapa): Rol => (DE_TIENDA.includes(e) ? "tienda" : "repartidor");
const estrellas = (n: number) => "★".repeat(n) + "☆".repeat(5 - n);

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

const faltantes = (ls: Linea[]) => ls.filter((l) => l.entregado < l.pedido).map((l) => `${l.nombre}: ${l.pedido - l.entregado}`);

const inicial = (): Mensaje[] => [
  { id: 0, en: "repartidor", de: "bot", lineas: ["Pedido de hoy", resumen(BASE), `Total: ${dinero(TOTAL_PEDIDO)}`] },
];

const agregar = (ms: Mensaje[], nuevos: Omit<Mensaje, "id">[]) => {
  const desde = Math.max(-1, ...ms.map((x) => x.id)) + 1;
  return [...ms, ...nuevos.map((n, i) => ({ ...n, id: desde + i }))];
};

function MiniTicket({ lineas }: { lineas: Linea[] }) {
  return (
    <div className="mini-ticket num" role="group" aria-label="Comprobante de pago (ejemplo)">
      <p className="mini-titulo">Comprobante de pago</p>
      <p className="mini-fila mini-enc"><span>Artículo</span><span>Pedido</span><span>Llegó</span></p>
      {lineas.map((l) => (
        <p key={l.clave} className="mini-fila">
          <span>{l.nombre}</span><span>{l.pedido}</span><span className={l.entregado < l.pedido ? "ticket-falta" : undefined}>{l.entregado}</span>
        </p>
      ))}
      <p className="mini-total"><span>Pagado</span><span>{dinero(totalDe(lineas))}</span></p>
    </div>
  );
}

function Burbuja({ msg }: { msg: Mensaje }) {
  const reducido = useReducedMotion();
  return (
    <m.li
      className={`burbuja ${msg.de === "bot" ? "bot" : "repartidor"}`}
      initial={reducido ? { opacity: 0 } : { opacity: 0, y: distancia.corta }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave }}
    >
      {msg.foto && <div className="foto-chat"><CajaDanada /></div>}
      {msg.lineas.map((l, i) => <span key={i} className="linea">{l}</span>)}
      {msg.ticket && <MiniTicket lineas={msg.ticket} />}
    </m.li>
  );
}

export function DemoTelefono({ pausa = 650 }: { pausa?: number }) {
  const [mensajes, setMensajes] = useState<Mensaje[]>(inicial);
  const [lineas, setLineas] = useState<Linea[]>(BASE);
  const [etapa, setEtapa] = useState<Etapa>("inicio");
  // Lo que el bot está por contestar; mientras exista, "escribe".
  const [pendiente, setPendiente] = useState<Respuesta | null>(null);
  const [conFoto, setConFoto] = useState(false);
  const [pidio, setPidio] = useState(false);
  const [interactuo, setInteractuo] = useState(false);
  // En celular se ve un teléfono a la vez: el de quien tiene el turno, salvo que se elija el otro.
  const [mirando, setMirando] = useState<Rol>("repartidor");
  const caja = useRef<HTMLDivElement>(null);

  const total = totalDe(lineas);
  const turno = rolDe(etapa);
  const escribiendo = pendiente !== null;

  const entregar = useCallback(({ bot, despues }: Respuesta) => {
    setMensajes((ms) => agregar(ms, bot));
    setEtapa(despues);
    setPendiente(null);
    // Al terminar se queda donde la persona estaba: ahí ve el aviso de pago.
    if (despues !== "fin") setMirando(rolDe(despues));
  }, []);

  // El bot "escribe" un momento antes de contestar; luego cambia la etapa (y con ella los botones).
  const responder = (yo: string | null, bot: Omit<Mensaje, "id">[], despues: Etapa, foto = false) => {
    setInteractuo(true);
    // Cada teléfono guarda solo su último intercambio: no hay que deslizar.
    setMensajes((ms) => {
      const ultimo = ms.filter((x) => x.en === turno && x.de === "bot").slice(-1).map((x) => ({ ...x, ticket: undefined, foto: false }));
      const otro = ms.filter((x) => x.en !== turno).slice(-2);
      // Sin mensaje propio (el banco), lo anterior ya no hace falta y el comprobante cabe entero.
      return yo ? agregar([...otro, ...ultimo], [{ en: turno, de: "yo", lineas: [yo], foto }]) : otro;
    });
    if (pausa === 0) entregar({ bot, despues });
    else setPendiente({ bot, despues });
  };

  useEffect(() => {
    if (!pendiente) return;
    const t = window.setTimeout(() => entregar(pendiente), pausa);
    return () => window.clearTimeout(t);
  }, [pendiente, pausa, entregar]);

  const empezar = () => {
    setPendiente(null);
    setLineas(BASE);
    setPidio(false);
    setConFoto(false);
    setMensajes(inicial());
    setEtapa("inicio");
    setMirando("repartidor");
  };

  // Baja cada chat al último mensaje sin mover la página.
  useEffect(() => {
    const cuadro = requestAnimationFrame(() => {
      caja.current?.querySelectorAll(".demo-mensajes").forEach((el) => { el.scrollTop = el.scrollHeight; });
    });
    return () => cancelAnimationFrame(cuadro);
  }, [mensajes, escribiendo, etapa]);

  // Al cambiar los botones, el foco pasa al primero para no quedar en body.
  useEffect(() => {
    if (!interactuo || escribiendo) return;
    const zona = etapa === "banco" ? ".aviso-banco button" : etapa === "fin" ? ".demo-otra" : ".demo-teclado button";
    caja.current?.querySelector<HTMLButtonElement>(zona)?.focus({ preventScroll: true });
  }, [etapa, escribiendo, interactuo]);

  const marcar = (clave: string) => {
    setInteractuo(true);
    setLineas((ls) => ls.map((l) => (l.clave === clave && l.entregado > 0 ? { ...l, entregado: l.entregado - 1 } : l)));
  };

  const alRepartidor = (...ls: string[]): Omit<Mensaje, "id"> => ({ en: "repartidor", de: "bot", lineas: ls });
  const aLaTienda = (...ls: string[]): Omit<Mensaje, "id"> => ({ en: "tienda", de: "bot", lineas: ls });

  const pedirConfirmacion = (yo: string, foto = false) => {
    setConFoto(foto);
    responder(yo, [alRepartidor(...desglose(lineas), `A cobrar: ${dinero(total)}`, "¿Lo confirmas?")], "confirmar", foto);
  };

  const faltan = faltantes(lineas);
  const pedirFaltantes = () => {
    setPidio(true);
    responder("Pedir lo que faltó", [
      aLaTienda("Listo. Se lo pedí a tu proveedor:", ...faltan, "Se cobra aparte, y solo lo que llegue."),
      alRepartidor("La tienda pide lo que faltó:", ...faltan, "Ya es un pedido nuevo."),
    ], "pagado");
  };
  const calificar = (n: number) => etapa === "calificar"
    ? responder(estrellas(n), [
      aLaTienda("Gracias. Le avisé a tu proveedor."),
      alRepartidor(`La tienda calificó la entrega: ${estrellas(n)}`, "¿Cómo te fue con la tienda?"),
    ], "devuelta")
    : responder(estrellas(n), [
      alRepartidor("Gracias. Le avisé a la tienda."),
      aLaTienda(`Tu proveedor te calificó: ${estrellas(n)}`),
    ], "fin");

  const botones: Boton[] = (() => {
    switch (etapa) {
      case "inicio":
        return [
          { texto: "Entrega completa", accion: () => pedirConfirmacion("Entrega completa") },
          { texto: "Hubo un problema", principal: true, accion: () => responder("Hubo un problema", [alRepartidor("Marca lo que faltó o llegó dañado.")], "ajuste") },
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
              ? responder("Listo", [alRepartidor("No se entregó nada, así que el pedido quedó cancelado."), aLaTienda("Tu pedido se canceló: no llegó nada. No se te cobra.")], "fin")
              : total === TOTAL_PEDIDO
                ? pedirConfirmacion("Listo")
                : responder("Listo", [alRepartidor("Mándame una foto de lo dañado.")], "foto"),
          },
        ];
      case "foto":
        return [
          { texto: "Mandar foto", principal: true, accion: () => pedirConfirmacion("Así llegó la caja", true) },
          { texto: "Seguir sin foto", accion: () => pedirConfirmacion("Seguir sin foto") },
        ];
      case "confirmar":
        return [{
          texto: `Confirmar ${dinero(total)}`, principal: true,
          accion: () => responder(`Confirmar ${dinero(total)}`, [
            alRepartidor("Le mandé el desglose a la tienda."),
            { ...aLaTienda("Llegó tu pedido:", resumen(lineas), `A pagar: ${dinero(total)}`), foto: conFoto },
          ], "tienda"),
        }];
      case "tienda":
        return [
          { texto: `Aceptar y pagar ${dinero(total)}`, principal: true, accion: () => responder(`Aceptar y pagar ${dinero(total)}`, [aLaTienda("Te llegó el cobro CoDi a tu banco.")], "banco") },
          { texto: "Objetar", accion: () => responder("Objetar: faltó una caja completa", [aLaTienda("Listo. Le avisé al repartidor."), alRepartidor("La tienda no está de acuerdo: faltó una caja completa.", "No se cobró nada.")], "fin") },
        ];
      case "pagado":
        return [
          ...(faltan.length > 0 && !pidio ? [{ texto: "Pedir lo que faltó", principal: true, accion: pedirFaltantes }] : []),
          { texto: "Calificar la entrega", principal: pidio || faltan.length === 0, accion: () => responder("Calificar la entrega", [aLaTienda("¿Cómo estuvo la entrega?", "1 es mal y 5 es excelente.")], "calificar") },
        ];
      case "calificar":
      case "devuelta":
        return [1, 2, 3, 4, 5].map((n) => ({ texto: `${n} ★`, etiqueta: `${n} de 5 estrellas`, accion: () => calificar(n) }));
      default:
        return [];
    }
  })();

  const aprobar = () => responder(null, [
    { ...aLaTienda(`Pagado: ${dinero(total)} ✓`, "Solo pagaste lo que llegó."), ticket: lineas },
    alRepartidor(`La tienda pagó ${dinero(total)} ✓`, "Entrega cerrada."),
  ], "pagado");
  const rechazar = () => responder(null, [
    aLaTienda("El cobro no se aprobó. Puedes pedir otro desde /pedidos."),
    alRepartidor("La tienda todavía no paga."),
  ], "fin");

  const [quien, que] = TURNO[etapa];

  return (
    <div className="demo-tel" ref={caja}>
      <div className="demo-turno" aria-live="polite">
        <p><strong>{quien}.</strong> {que}</p>
        {etapa === "fin" && !escribiendo && <button type="button" className="boton primario demo-otra" onClick={empezar}>Empezar de nuevo</button>}
      </div>

      <div className="demo-pestanas" role="group" aria-label="Qué teléfono ver">
        {ROLES.map((r) => (
          <button key={r} type="button" aria-pressed={mirando === r} onClick={() => setMirando(r)}>{CORTO[r]}</button>
        ))}
      </div>

      <div className="demo-par">
        {ROLES.map((rol) => {
          const activo = etapa !== "fin" && turno === rol;
          const suyos = mensajes.filter((x) => x.en === rol);
          const espera = etapa === "devuelta" ? "Esperando la calificación del repartidor." : ESPERA[rol];
          const escribe = pendiente?.bot.some((b) => b.en === rol) ?? false;
          return (
            <div key={rol} className="demo-lado" data-rol={rol} data-activo={activo || undefined} data-oculto={mirando !== rol || undefined}>
              <p className="demo-duenio">{TITULO[rol]} {activo && <span>Te toca</span>}</p>
              <Telefono etiqueta={TITULO[rol]} cabecera={<CabeceraChat nombre="Bot de cheKalo" detalle={escribe ? "escribiendo…" : "simulación"} />}>
                <div className="demo-mensajes">
                  <ul className="chat-lista" role="log" aria-label={`Mensajes: ${CORTO[rol].toLowerCase()}`} aria-live="polite">
                    {suyos.map((msg) => <Burbuja key={msg.id} msg={msg} />)}
                  </ul>
                  {escribe && <p className="escribiendo" aria-hidden="true"><span /><span /><span /></p>}
                  {!activo && !escribe && etapa !== "fin" && <p className="demo-espera">{espera}</p>}
                </div>

                {activo && !escribiendo && botones.length > 0 && (
                  <div className="demo-teclado">
                    {etapa === "ajuste" && (
                      <p className="demo-total num" aria-live="polite">A cobrar: {dinero(total)}{total !== TOTAL_PEDIDO && <> <s>{dinero(TOTAL_PEDIDO)}</s></>}</p>
                    )}
                    <div className={`teclas${etapa === "ajuste" ? " dos" : etapa === "calificar" || etapa === "devuelta" ? " cinco" : ""}`}>
                      {botones.map((b, i) => (
                        <button key={`${etapa}-${i}`} type="button" aria-label={b.etiqueta} className={`tecla${b.principal ? " principal" : ""}`} onClick={b.accion}>{b.texto}</button>
                      ))}
                    </div>
                  </div>
                )}

                {rol === "tienda" && etapa === "banco" && !escribiendo && (
                  <m.div
                    className="aviso-banco" role="dialog" aria-label="Cobro CoDi en la app del banco (maqueta)"
                    initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: duracion.normal, ease: curva.suave }}
                  >
                    <p className="celular-barra">Mi banco <span>(maqueta)</span></p>
                    <p className="celular-aviso">Solicitud de cobro CoDi</p>
                    <p className="celular-monto num">{dinero(total)}</p>
                    <p className="aviso-para">Para: cuenta del proveedor (en la demo, una de pruebas de Pey)</p>
                    <div className="teclas">
                      <button type="button" className="tecla principal" onClick={aprobar}>Aprobar</button>
                      <button type="button" className="tecla" onClick={rechazar}>Rechazar</button>
                    </div>
                  </m.div>
                )}
              </Telefono>
            </div>
          );
        })}
      </div>
      <p className="nota-chat">Simulación en tu navegador: no se manda ningún cobro ni se guarda nada.</p>
    </div>
  );
}
