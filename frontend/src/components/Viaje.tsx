import { useEffect, useRef, useState } from "react";
import { m, useInView, useReducedMotion } from "motion/react";
import { curva } from "../lib/movimiento";

type Punto = readonly [number, number];
interface Paso {
  nombre: string;
  texto: string;
  dinero: string;
  /** Dónde está la nota de cobro; sin valor, ya no se ve. */
  nota?: Punto;
  aviso?: Punto;
}

const TELEFONO: Punto = [148, 178];
const CHEKALO: Punto = [95, 88];
const PEY: Punto = [305, 88];
const EN_TIENDA = "En la cuenta de la tienda";
const EN_PROVEEDOR = "En la cuenta del proveedor";

const PASOS: Paso[] = [
  { nombre: "La tienda acepta", nota: TELEFONO, dinero: EN_TIENDA,
    texto: "El repartidor confirma lo que llegó y la tienda acepta el total en el chat del bot." },
  { nombre: "cheKalo calcula", nota: CHEKALO, dinero: EN_TIENDA,
    texto: "Calcula el total con código y guarda el cobro antes de pedirlo. No abre otro del mismo pedido mientras haya uno vivo." },
  { nombre: "Pey crea el cobro", nota: PEY, dinero: EN_TIENDA,
    texto: "cheKalo se lo pide por la API de Pey, y la solicitud viaja por CoDi, la red del Banco de México." },
  { nombre: "Llega al banco de la tienda", nota: TELEFONO, dinero: EN_TIENDA,
    texto: "La tienda ve el cobro en la app de su banco. Nada se mueve hasta que ella lo aprueba." },
  { nombre: "El dinero viaja", dinero: "En camino, directo al proveedor",
    texto: "Pasa directo de la cuenta de la tienda a la del proveedor. cheKalo nunca lo guarda." },
  { nombre: "Aviso de pago", aviso: CHEKALO, dinero: EN_PROVEEDOR,
    texto: "Pey le avisa a cheKalo. Si el aviso se pierde, cheKalo consulta a Pey cada minuto y llega al mismo resultado." },
  { nombre: "Pedido pagado", dinero: EN_PROVEEDOR,
    texto: "Si el monto coincide, el pedido se cierra y el bot avisa a todos. Si no coincide, queda para revisión." },
];
const ULTIMO = PASOS.length - 1;
const MS_POR_PASO = 6500;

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

function Escena({ paso }: { paso: number }) {
  const reducido = useReducedMotion();
  const { nota, aviso } = PASOS[paso];
  const mover = { duration: reducido ? 0 : 1.1, ease: curva.suave };
  const viajar = { duration: reducido ? 0 : 2.4, ease: "easeInOut" as const };
  const [nx, ny] = nota ?? TELEFONO;
  const [ax, ay] = aviso ?? PEY;
  const pagado = paso === ULTIMO;
  return (
    <svg className="viaje-escena" viewBox="0 16 400 318" aria-hidden="true">
      {/* Caminos: arriba viaja la solicitud; abajo, el dinero */}
      <path d="M148 178L95 88H305L148 178" className="v-camino" />
      <path d="M63 314H337" className="v-camino v-camino-dinero" />

      {([["cheKalo", 95, paso === 1 || paso === 5], ["Pey · CoDi", 305, paso === 2]] as const).map(([nombre, x, activo]) => (
        <g key={nombre}>
          <rect x={x - 62} y="20" width="124" height="44" rx="10" className={activo ? "v-caja v-activa" : "v-caja"} />
          <text x={x} y="48" className="v-nombre">{nombre}</text>
        </g>
      ))}

      <path d="M4 277H396" className="v-piso" />

      {/* Tiendita */}
      <rect x="14" y="196" width="98" height="80" className="v-muro-tienda" />
      <rect x="24" y="232" width="42" height="28" rx="2" className="v-vidrio" />
      <rect x="76" y="230" width="26" height="46" className="v-puerta" />
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <path key={i} d={`M${9 + i * 18} 196h18v15a9 9 0 0 1-18 0z`} className={i % 2 ? "v-toldo-b" : "v-toldo-a"} />
      ))}
      <rect x="20" y="170" width="86" height="26" rx="4" className="v-letrero" />
      <text x="63" y="188" className="v-rotulo">Tienda</text>

      {/* Bodega del proveedor */}
      <path d="M284 206l53-34 53 34v70H284z" className="v-muro-bodega" />
      <path d="M278 208l59-38 59 38" className="v-techo" />
      <rect x="306" y="238" width="62" height="38" className="v-cortina" />
      <path d="M306 247h62M306 256h62M306 265h62" className="v-raya" />
      <text x="337" y="227" className="v-rotulo v-rotulo-claro">Proveedor</text>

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

      {/* Nota de cobro */}
      <m.g initial={false} animate={{ x: nx, y: ny, opacity: nota ? 1 : 0 }} transition={mover}>
        <path d="M-12-15h24v30l-4-3-4 3-4-3-4 3-4-3-4 3z" className="v-nota" />
        <path d="M-7-8H7M-7-2H7M-7 4H2" className="v-nota-raya" />
      </m.g>
      {/* Aviso de Pey */}
      <m.g initial={false} animate={{ x: ax, y: ay, opacity: aviso ? 1 : 0 }} transition={mover}>
        <rect x="-15" y="-11" width="30" height="22" rx="3" className="v-nota" />
        <path d="M-14-9L0 3 14-9" className="v-nota-raya" />
      </m.g>
      {/* El dinero siempre se ve: su lugar es lo que la escena explica */}
      <m.g initial={false} animate={{ x: paso >= 4 ? 337 : 63, y: 314 }} transition={viajar}>
        <circle r="17" className="v-moneda" />
        <circle r="13" className="v-moneda-aro" />
        <text y="6.5" className="v-peso">$</text>
      </m.g>
    </svg>
  );
}

export function Viaje() {
  const caja = useRef<HTMLDivElement>(null);
  const visible = useInView(caja, { amount: 0.5 });
  const reducido = useReducedMotion();
  const [paso, setPaso] = useState(0);
  const [andando, setAndando] = useState(!reducido);

  useEffect(() => {
    if (!andando || !visible) return;
    const t = setTimeout(() => {
      setPaso(paso + 1);
      if (paso + 1 === ULTIMO) setAndando(false);
    }, MS_POR_PASO);
    return () => clearTimeout(t);
  }, [andando, visible, paso]);

  // Elegir un paso a mano detiene el avance: quien lee lleva el ritmo.
  const ir = (n: number) => { setAndando(false); setPaso(n); };
  const alternar = () => {
    if (!andando && paso === ULTIMO) setPaso(0);
    setAndando(!andando);
  };
  const { nombre, texto, dinero } = PASOS[paso];

  return (
    <div className="viaje" ref={caja}>
      <Escena paso={paso} />
      <div className="viaje-lado">
        <div className="explica" aria-live={andando ? "off" : "polite"}>
          <p className="explica-rol">Paso {paso + 1} de {PASOS.length}</p>
          <h3>{nombre}</h3>
          <p>{texto}</p>
          <p className="viaje-dinero"><span>¿Dónde está el dinero?</span> <strong>{dinero}</strong></p>
        </div>
        <ol className="viaje-pasos" aria-label="Pasos del cobro">
          {PASOS.map((p, i) => (
            <li key={p.nombre}>
              <button type="button" aria-label={`Paso ${i + 1}: ${p.nombre}`} aria-current={i === paso ? "step" : undefined} onClick={() => ir(i)}>
                {i + 1}
              </button>
            </li>
          ))}
        </ol>
        <div className="viaje-controles">
          <button type="button" className="boton" disabled={paso === 0} onClick={() => ir(paso - 1)}>Anterior</button>
          <button type="button" className="boton" onClick={alternar}>
            {andando ? "Pausar" : paso === ULTIMO ? "Ver otra vez" : "Reproducir"}
          </button>
          <button type="button" className="boton" disabled={paso === ULTIMO} onClick={() => ir(paso + 1)}>Siguiente</button>
        </div>
      </div>
    </div>
  );
}
