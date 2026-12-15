import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { AnimatePresence, m, useInView, useReducedMotion, type Variants } from "motion/react";
import { dinero } from "../lib/dinero";
import { ejemplo as crearEjemplo, totalEntregado, totalPedido, type Ejemplo, type Modo } from "../lib/ejemplo";
import { curva, distancia, duracion } from "../lib/movimiento";
import { useMedia } from "../lib/useMedia";
import { Ajuste } from "./Ajuste";
import { Celular } from "./Celular";
import { Chat } from "./Chat";
import { Cierre } from "./Cierre";
import { Evidencia } from "./Evidencia";
import { Revelar } from "./Revelar";

const PASOS = [
  { corto: "Llega", titulo: "El repartidor llega con el pedido", texto: "El bot muestra lo que el proveedor mandó en la nota y el repartidor elige entre entrega completa o un problema." },
  { corto: "Faltante", titulo: "Marca lo que faltó", texto: "Con un toque por pieza, o escribiendo «faltaron 2 refrescos y una galleta rota». El bot arma el desglose por artículo y pide confirmar." },
  { corto: "Evidencia", titulo: "La foto queda como evidencia", texto: "Si hubo un problema, el bot pide una foto. La tienda la verá junto al desglose." },
  { corto: "Ajuste", titulo: "El total baja a lo que llegó", texto: "El código recalcula con las cantidades entregadas. La foto no cambia el monto: el total sale de esta tabla." },
  { corto: "Cobro", titulo: "La tienda acepta y aprueba en su banco", texto: "Al aceptar, le llega un cobro CoDi por el total ajustado. Ella decide si lo aprueba." },
  { corto: "Pagado", titulo: "El pedido queda pagado", texto: "Al confirmarse el pago, el pedido cambia a Pagado y se avisa a ambas partes." },
] as const;

const REAL = "Ver el ejemplo con precios reales";

function vista(paso: number, ejemplo: Ejemplo, modo: Modo, activo: boolean): ReactNode {
  switch (paso) {
    case 0: return <Chat etapa={1} ejemplo={ejemplo} />;
    case 1: return <Chat etapa={2} ejemplo={ejemplo} />;
    case 2: return <Evidencia />;
    case 3: return <Ajuste key={modo} ejemplo={ejemplo} activo={activo} />;
    case 4: return <Celular key={modo} ejemplo={ejemplo} />;
    default: return <Cierre key={modo} ejemplo={ejemplo} />;
  }
}

// Los pasos 1 y 2 comparten vista: en el 2 solo entran las burbujas nuevas.
const claveVista = (paso: number) => (paso < 2 ? "chat" : `paso-${paso}`);

// El bloque activo es el que cruza la línea media de la ventana.
function useLineaMedia(ref: RefObject<HTMLElement | null>, indice: number, alCruzar: (i: number) => void) {
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    // Sin observador (navegador viejo) el paso 1 queda activo y los demás se alcanzan por enlace.
    if (typeof IntersectionObserver === "undefined") return;
    const observador = new IntersectionObserver(
      (entradas) => { if (entradas.some((e) => e.isIntersecting)) alCruzar(indice); },
      { rootMargin: "-50% 0px -50% 0px" },
    );
    observador.observe(el);
    return () => observador.disconnect();
  }, [ref, indice, alCruzar]);
}

function useVariantesVista(): Variants {
  const reducido = useReducedMotion();
  return {
    oculto: reducido ? { opacity: 0 } : { opacity: 0, y: distancia.corta },
    visible: { opacity: 1, ...(reducido ? {} : { y: 0 }), transition: { duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave } },
    salida: { opacity: 0, transition: { duration: duracion.rapida, ease: curva.salida } },
  };
}

function ListaPasos({ activo, barra }: { activo: number; barra: boolean }) {
  const reducido = useReducedMotion();
  return (
    <div className="pasos-caja">
      <ol className="pasos" aria-label="Pasos del recorrido">
        {PASOS.map((p, i) => (
          <li key={p.corto}>
            <a
              href={`#paso-${i + 1}`}
              aria-current={i === activo ? "step" : undefined}
              aria-label={`Paso ${i + 1}: ${p.corto}`}
              onClick={() => document.getElementById(`t-paso-${i + 1}`)?.focus({ preventScroll: true })}
            >
              <span className="paso-num">{i + 1}</span>
              <span className="paso-corto">{p.corto}</span>
            </a>
          </li>
        ))}
      </ol>
      {barra && !reducido && (
        <div className="progreso" aria-hidden="true">
          <m.div
            className="progreso-barra"
            initial={false}
            animate={{ scaleX: (activo + 1) / PASOS.length }}
            transition={{ duration: duracion.normal, ease: curva.suave }}
          />
        </div>
      )}
    </div>
  );
}

function Bloque({ i, activo, alCruzar, children }: { i: number; activo: number; alCruzar: (i: number) => void; children?: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  useLineaMedia(ref, i, alCruzar);
  const p = PASOS[i];
  return (
    <article ref={ref} id={`paso-${i + 1}`} className="paso" data-activo={i === activo} aria-labelledby={`t-paso-${i + 1}`}>
      <p className="kicker">Paso {i + 1} de {PASOS.length}</p>
      <h3 id={`t-paso-${i + 1}`} tabIndex={-1}>{p.titulo}</h3>
      <p>{p.texto}</p>
      {children}
    </article>
  );
}

// En teléfono no hay escenario: la vista del paso se activa al entrar en pantalla.
function VistaApilada({ i, ejemplo, modo }: { i: number; ejemplo: Ejemplo; modo: Modo }) {
  const ref = useRef<HTMLDivElement>(null);
  const visible = useInView(ref, { once: true, amount: 0.4 });
  return (
    <div ref={ref} className="paso-vista">
      <Revelar>{vista(i, ejemplo, modo, visible)}</Revelar>
    </div>
  );
}

export function Recorrido() {
  const [activo, setActivo] = useState(0);
  const [modo, setModo] = useState<Modo>("demo");
  const escritorio = useMedia("(min-width: 56rem)");
  const variantes = useVariantesVista();
  const ejemplo = crearEjemplo(modo);
  const actual = PASOS[activo];

  const interruptor = (
    <div className="modo">
      <button
        type="button"
        role="switch"
        aria-checked={modo === "real"}
        className="interruptor"
        onClick={() => setModo(modo === "demo" ? "real" : "demo")}
      >
        <span className="interruptor-pista" aria-hidden="true"><span /></span>
        {REAL}
      </button>
      <p className="modo-nota">
        {modo === "demo"
          ? `Modo demo: un centavo por pieza, ${dinero(totalPedido(ejemplo))} → ${dinero(totalEntregado(ejemplo))}.`
          : `Ejemplo del README: ${dinero(totalPedido(ejemplo))} → ${dinero(totalEntregado(ejemplo))}. No es un cobro de la demo.`}
      </p>
    </div>
  );

  return (
    <section id="como-funciona" className="seccion recorrido" aria-labelledby="t-recorrido">
      <Revelar>
        <h2 id="t-recorrido">Así se cobra lo que llegó</h2>
        <p className="intro">Un pedido de ejemplo, paso a paso. Desliza para avanzar.</p>
      </Revelar>

      {escritorio ? (
        <div className="recorrido-escritorio">
          <div className="pasos-texto">
            {PASOS.map((p, i) => (
              <Bloque key={p.corto} i={i} activo={activo} alCruzar={setActivo}>{i === 3 && interruptor}</Bloque>
            ))}
          </div>
          <Revelar className="escenario">
            <ListaPasos activo={activo} barra />
            <div className="escenario-vista">
              <AnimatePresence initial={false}>
                <m.div key={claveVista(activo)} className="vista" variants={variantes} initial="oculto" animate="visible" exit="salida">
                  {vista(activo, ejemplo, modo, activo === 3)}
                </m.div>
              </AnimatePresence>
            </div>
          </Revelar>
        </div>
      ) : (
        <>
          <ListaPasos activo={-1} barra={false} />
          <div className="pasos-apilados">
            {PASOS.map((p, i) => (
              <Bloque key={p.corto} i={i} activo={activo} alCruzar={setActivo}>
                {i === 3 && interruptor}
                <VistaApilada i={i} ejemplo={ejemplo} modo={modo} />
              </Bloque>
            ))}
          </div>
        </>
      )}

      <p className="sr-only" role="status">Paso {activo + 1} de {PASOS.length}: {actual.titulo}</p>
    </section>
  );
}
