import { useEffect, useRef, useState } from "react";
import { animate, AnimatePresence, m, useInView, useMotionValue, useReducedMotion, useTransform } from "motion/react";
import { curva, duracion } from "../lib/movimiento";

type Punto = readonly [number, number];
/** Curva de un punto a otro, jalada hacia el del centro. */
type Ruta = readonly [Punto, Punto, Punto];
interface Paso {
  nombre: string;
  texto: string;
  dinero: string;
  /** Por dónde viaja algo en este paso; solo se dibuja el camino que se está usando. */
  rutas?: readonly Ruta[];
  lleva?: "nota" | "aviso";
}

const TEL_TIENDA: Punto = [148, 178];
const TEL_PROVEEDOR: Punto = [252, 178];
const CHEKALO: Punto = [95, 84];
const PEY: Punto = [305, 84];
const EN_TIENDA = "En la cuenta de la tienda";
const EN_PROVEEDOR = "En la cuenta del proveedor";

const PASOS: Paso[] = [
  { nombre: "La tienda acepta", lleva: "nota", rutas: [[TEL_TIENDA, TEL_TIENDA, TEL_TIENDA]], dinero: EN_TIENDA,
    texto: "El repartidor confirma lo que llegó y la tienda acepta el total en el chat del bot." },
  { nombre: "cheKalo calcula", lleva: "nota", rutas: [[TEL_TIENDA, [125, 110], CHEKALO]], dinero: EN_TIENDA,
    texto: "Calcula el total con código y guarda el cobro antes de pedirlo. No abre otro del mismo pedido mientras haya uno vivo." },
  { nombre: "Pey crea el cobro", lleva: "nota", rutas: [[CHEKALO, [200, 140], PEY]], dinero: EN_TIENDA,
    texto: "cheKalo se lo pide por la API de Pey, y la solicitud viaja por CoDi, la red del Banco de México." },
  { nombre: "Llega al banco de la tienda", lleva: "nota", rutas: [[PEY, [170, 90], TEL_TIENDA]], dinero: EN_TIENDA,
    texto: "La tienda ve el cobro en la app de su banco. Nada se mueve hasta que ella lo aprueba." },
  { nombre: "El dinero viaja", dinero: "En camino, directo al proveedor",
    texto: "Pasa directo de la cuenta de la tienda a la del proveedor. cheKalo nunca lo guarda." },
  { nombre: "Aviso de pago", lleva: "aviso", rutas: [[PEY, [200, 140], CHEKALO]], dinero: EN_PROVEEDOR,
    texto: "Pey le avisa a cheKalo. Si el aviso se pierde, cheKalo consulta a Pey cada minuto y llega al mismo resultado." },
  { nombre: "Pedido pagado", lleva: "aviso", rutas: [[CHEKALO, [125, 110], TEL_TIENDA], [CHEKALO, [240, 90], TEL_PROVEEDOR]], dinero: EN_PROVEEDOR,
    texto: "Si el monto coincide, el pedido se cierra y el bot avisa a todos. Si no coincide, queda para revisión." },
];
const ULTIMO = PASOS.length - 1;
const MS_POR_PASO = 6500;
const VELOCIDADES = [1, 1.5, 2] as const;
const PASO_DINERO = 4;

// Segundos de la escena del dinero: las monedas salen una tras otra y la bodega responde a cada llegada.
const MONEDAS = 9;
const ENTRE_MONEDAS = 0.32;
const VUELO = 1.3;
const TERMINA = VUELO + ENTRE_MONEDAS * (MONEDAS - 1);
const ARCO: Ruta = [[63, 215], [200, -5], [337, 215]];
const DESTELLOS: readonly (readonly [number, number, number])[] = [
  [284, 166, 8], [310, 148, 6], [366, 150, 8], [391, 170, 6], [388, 204, 5], [276, 190, 5],
];

const suavizar = (t: number) => t * t * (3 - 2 * t);
const igual = (t: number) => t;

/** La curva en puntos sueltos, que es lo que se puede animar. */
function puntos([a, c, b]: Ruta, ritmo: (t: number) => number) {
  const ts = Array.from({ length: 25 }, (_, i) => ritmo(i / 24));
  const eje = (k: 0 | 1) => ts.map((t) => (1 - t) ** 2 * a[k] + 2 * t * (1 - t) * c[k] + t * t * b[k]);
  return { x: eje(0), y: eje(1) };
}
/** Qué parte del camino lleva recorrida en cada uno de esos puntos, para que el rastro vaya justo detrás. */
function recorrido({ x, y }: { x: number[]; y: number[] }) {
  const suma = [0];
  for (let i = 1; i < x.length; i++) suma.push(suma[i - 1] + Math.hypot(x[i] - x[i - 1], y[i] - y[i - 1]));
  const total = suma[suma.length - 1];
  return suma.map((s) => (total ? s / total : 1));
}
const trazo = ([a, c, b]: Ruta) => `M${a}Q${c} ${b}`;

function Moneda({ r = 13 }: { r?: number }) {
  return (
    <>
      <circle r={r} className="v-moneda" />
      <circle r={r - 3.5} className="v-moneda-aro" />
      <text y={r * 0.38} className="v-peso" style={{ fontSize: r * 1.1 }}>$</text>
    </>
  );
}

function Telefono({ x, children }: { x: number; children?: React.ReactNode }) {
  return (
    <g transform={`translate(${x} 196)`}>
      <rect width="44" height="80" rx="8" className="v-marco" />
      <rect x="4" y="8" width="36" height="64" rx="3" className="v-pantalla" />
      {children}
    </g>
  );
}

const Palomita = () => (
  <g>
    <circle cx="22" cy="40" r="13" className="v-verde" />
    <path d="M16 40l4.5 5 8-9.5" className="v-trazo-claro" />
  </g>
);

function Escena({ paso, velocidad }: { paso: number; velocidad: number }) {
  const reducido = useReducedMotion();
  const entre = ENTRE_MONEDAS / velocidad;
  const vuelo = VUELO / velocidad;
  const termina = TERMINA / velocidad;
  // La nota y su rastro comparten reloj.
  const reloj = { duration: 2.6 / velocidad, ease: "linear", delay: 0.3 / velocidad } as const;
  const { rutas = [], lleva } = PASOS[paso];
  const pagado = paso === ULTIMO;
  const viajando = paso === PASO_DINERO && !reducido;
  return (
    <svg className="viaje-escena" viewBox="0 16 400 266" aria-hidden="true">
      {/* La máscara descubre los puntos uno a uno, detrás de lo que se mueve */}
      <AnimatePresence>
        {rutas.map((ruta, i) => {
          const id = `camino-${paso}-${i}`;
          return (
            <m.g key={id} exit={{ opacity: 0 }} transition={{ duration: duracion.normal }}>
              <mask id={id} maskUnits="userSpaceOnUse" x="0" y="0" width="400" height="290">
                <m.path d={trazo(ruta)} fill="none" stroke="#fff" strokeWidth="10"
                  initial={{ pathLength: reducido ? 1 : 0 }}
                  animate={{ pathLength: reducido ? 1 : recorrido(puntos(ruta, suavizar)) }} transition={reloj} />
              </mask>
              <path d={trazo(ruta)} className="v-camino" mask={`url(#${id})`} />
            </m.g>
          );
        })}
      </AnimatePresence>

      {([["cheKalo", 95, paso === 1 || paso === 5], ["Pey · CoDi", 305, paso === 2]] as const).map(([nombre, x, activo]) => (
        <g key={nombre}>
          <rect x={x - 62} y="20" width="124" height="44" rx="10" className={activo ? "v-caja v-activa" : "v-caja"} />
          <text x={x} y="48" className="v-nombre">{nombre}</text>
        </g>
      ))}

      <path d="M4 277H396" className="v-piso" />

      {/* Van antes que los edificios: salen de detrás de la tienda y caen detrás del techo de la bodega */}
      {viajando && Array.from({ length: MONEDAS }, (_, i) => (
        <m.g key={i} initial={{ x: ARCO[0][0], y: ARCO[0][1] }} animate={puntos(ARCO, igual)}
          transition={{ duration: vuelo, ease: "linear", delay: i * entre }}>
          <m.g animate={{ scaleX: [1, 0.15, 1, 0.15, 1] }} transition={{ duration: vuelo, ease: "linear", delay: i * entre }}>
            <Moneda />
          </m.g>
        </m.g>
      ))}

      {/* Tiendita */}
      <rect x="14" y="196" width="98" height="80" className="v-muro-tienda" />
      <rect x="24" y="232" width="42" height="28" rx="2" className="v-vidrio" />
      <rect x="76" y="230" width="26" height="46" className="v-puerta" />
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <path key={i} d={`M${9 + i * 18} 196h18v15a9 9 0 0 1-18 0z`} className={i % 2 ? "v-toldo-b" : "v-toldo-a"} />
      ))}
      <rect x="20" y="170" width="86" height="26" rx="4" className="v-letrero" />
      <text x="63" y="188" className="v-rotulo">Tienda</text>

      {/* Bodega del proveedor: da un saltito con cada moneda que recibe */}
      <m.g key={viajando ? "recibe" : "quieta"} style={{ originX: 0.5, originY: 1 }}
        animate={viajando ? { scaleY: [1, 1.035, 1], scaleX: [1, 0.99, 1] } : {}}
        transition={{ duration: entre, delay: vuelo - 0.1, repeat: MONEDAS - 1 }}>
      <path d="M284 206l53-34 53 34v70H284z" className="v-muro-bodega" />
      <path d="M278 208l59-38 59 38" className="v-techo" />
      <rect x="306" y="238" width="62" height="38" className="v-cortina" />
      <path d="M306 247h62M306 256h62M306 265h62" className="v-raya" />
      <text x="337" y="227" className="v-rotulo v-rotulo-claro">Proveedor</text>
      </m.g>
      {viajando && DESTELLOS.map(([x, y, r], i) => (
        <g key={i} transform={`translate(${x} ${y})`}>
          <m.path d={`M0 ${-r}Q0 0 ${r} 0Q0 0 0 ${r}Q0 0 ${-r} 0Q0 0 0 ${-r}Z`} className="v-destello"
            initial={{ scale: 0, opacity: 0 }} animate={{ scale: [0, 1.3, 0], opacity: [0, 1, 0], rotate: [0, 45, 90] }}
            transition={{ duration: 0.65 / velocidad, delay: (VUELO - 0.1 + i * 0.13) / velocidad, repeat: 3, repeatDelay: 0.15 / velocidad }} />
        </g>
      ))}

      <Telefono x={126}>
        {pagado ? <Palomita /> : paso >= 3 ? (
          <g>
            <text x="22" y="34" className="v-cobro">$2,250</text>
            <rect x="8" y="46" width="28" height="13" rx="3" className={paso > 3 ? "v-verde" : "v-boton"} />
            {paso > 3 && <path d="M17 52.5l3.5 3.5 6-7" className="v-trazo-claro" />}
          </g>
        ) : (
          <g>
            <rect x="8" y="16" width="22" height="10" rx="3" className="v-globo" />
            <rect x="14" y="30" width="22" height="10" rx="3" className="v-verde" />
          </g>
        )}
      </Telefono>
      <Telefono x={230}>{pagado ? <Palomita /> : <rect x="8" y="16" width="22" height="10" rx="3" className="v-globo" />}</Telefono>

      {/* Lo que viaja: la nota del cobro o el aviso de pago */}
      <AnimatePresence>
      {rutas.map((ruta, i) => {
        const fin = { x: ruta[2][0], y: ruta[2][1] };
        return (
          <m.g key={`${paso}-${i}`} initial={reducido ? fin : { x: ruta[0][0], y: ruta[0][1] }}
            animate={reducido ? fin : puntos(ruta, suavizar)} transition={reloj}
            exit={{ opacity: 0, transition: { duration: duracion.normal } }}>
            <m.g initial={{ scale: reducido ? 1 : 0 }} animate={{ scale: 1 }} transition={{ duration: duracion.normal, ease: curva.suave }}>
            {lleva === "nota" ? (
              <>
                <path d="M-12-15h24v30l-4-3-4 3-4-3-4 3-4-3-4 3z" className="v-nota" />
                <path d="M-7-8H7M-7-2H7M-7 4H2" className="v-nota-raya" />
              </>
            ) : (
              <>
                <rect x="-15" y="-11" width="30" height="22" rx="3" className="v-nota" />
                <path d="M-14-9L0 3 14-9" className="v-nota-raya" />
              </>
            )}
            </m.g>
          </m.g>
        );
      })}
      </AnimatePresence>

      {/* Esta moneda marca de quién es el dinero; aparece con el proveedor cuando cae la última */}
      <g transform={`translate(${paso >= PASO_DINERO ? 337 : 63} 148)`}>
        <m.g key={paso >= PASO_DINERO ? "proveedor" : "tienda"} initial={{ scale: reducido ? 1 : 0 }}
          animate={{ scale: viajando ? [0, 0, 1.25, 1] : 1 }}
          transition={viajando ? { duration: termina + 0.4, times: [0, termina / (termina + 0.4), 0.95, 1] } : { duration: duracion.normal }}>
          <Moneda r={15} />
        </m.g>
      </g>
    </svg>
  );
}

export function Viaje() {
  const caja = useRef<HTMLDivElement>(null);
  const visible = useInView(caja, { amount: 0.5 });
  const reducido = useReducedMotion();
  const [paso, setPaso] = useState(0);
  const [andando, setAndando] = useState(!reducido);
  const [marcha, setMarcha] = useState(VELOCIDADES.length - 1); // arranca en 2×
  const velocidad = VELOCIDADES[marcha];
  // Dónde va la barra, en pasos: 2.5 es a medio camino entre el 3 y el 4. Al pausar se queda ahí.
  const avance = useMotionValue(0);
  const lleno = useTransform(avance, (v) => v / ULTIMO);
  const punta = useTransform(avance, (v) => `${(v / ULTIMO) * 100}%`);

  useEffect(() => {
    if (!andando || !visible) return;
    const falta = ((paso + 1 - avance.get()) * MS_POR_PASO) / velocidad;
    const barra = reducido ? null : animate(avance, paso + 1, { duration: falta / 1000, ease: "linear" });
    const t = setTimeout(() => {
      avance.set(paso + 1);
      setPaso(paso + 1);
      if (paso + 1 === ULTIMO) setAndando(false);
    }, falta);
    return () => { clearTimeout(t); barra?.stop(); };
  }, [andando, visible, paso, velocidad, avance, reducido]);

  // Elegir un paso a mano detiene el avance: quien lee lleva el ritmo.
  const ir = (n: number) => {
    setAndando(false);
    setPaso(n);
    if (reducido) avance.set(n);
    else animate(avance, n, { duration: duracion.lenta, ease: "easeInOut" });
  };
  const alternar = () => {
    if (!andando && paso === ULTIMO) { avance.set(0); setPaso(0); }
    setAndando(!andando);
  };
  const { nombre, texto, dinero } = PASOS[paso];

  return (
    <div className="viaje" ref={caja}>
      <Escena paso={paso} velocidad={velocidad} />
      <div className="viaje-lado">
        <div className="explica" aria-live={andando ? "off" : "polite"}>
          <p className="explica-rol">Paso {paso + 1} de {PASOS.length}</p>
          <h3>{nombre}</h3>
          <p>{texto}</p>
          <p className="viaje-dinero"><span>¿Dónde está el dinero?</span> <strong>{dinero}</strong></p>
        </div>
        <div className="viaje-linea">
        <div className="viaje-riel" aria-hidden="true">
          <m.span className="viaje-lleno" style={{ scaleX: lleno }} />
          <m.span className="viaje-punta" style={{ x: punta }} />
        </div>
        <ol className="viaje-pasos" aria-label="Pasos del cobro">
          {PASOS.map((p, i) => (
            <li key={p.nombre} data-hecho={i < paso || undefined}>
              <button type="button" aria-label={`Paso ${i + 1}: ${p.nombre}`} aria-current={i === paso ? "step" : undefined} onClick={() => ir(i)}>
                <span>{i + 1}</span>
              </button>
            </li>
          ))}
        </ol>
        </div>
        <div className="viaje-controles">
          <button type="button" className="boton" disabled={paso === 0} onClick={() => ir(paso - 1)}>Anterior</button>
          <button type="button" className="boton" onClick={alternar}>
            {andando ? "Pausar" : paso === ULTIMO ? "Ver otra vez" : "Reproducir"}
          </button>
          <button type="button" className="boton" disabled={paso === ULTIMO} onClick={() => ir(paso + 1)}>Siguiente</button>
          <button type="button" className="boton viaje-velocidad"
            onClick={() => setMarcha((marcha + 1) % VELOCIDADES.length)}>
            Velocidad {velocidad}×
          </button>
        </div>
      </div>
    </div>
  );
}
