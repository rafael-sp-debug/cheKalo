import { useSyncExternalStore, type ReactNode } from "react";
import { m, useReducedMotion } from "motion/react";
import { dinero } from "../lib/dinero";
import { ejemplo, totalEntregado, totalPedido } from "../lib/ejemplo";
import { curva, distancia, duracion } from "../lib/movimiento";

function suscribirScroll(aviso: () => void) {
  window.addEventListener("scroll", aviso, { passive: true });
  return () => window.removeEventListener("scroll", aviso);
}
const conScroll = () => window.scrollY > 4;

export function Cabecera() {
  const bajo = useSyncExternalStore(suscribirScroll, conScroll, () => false);
  return (
    <header className="cabecera" data-scroll={bajo}>
      <div className="cabecera-in">
        <p className="marca">cheKalo</p>
        <nav aria-label="Secciones">
          <a className="nav-extra" href="#como-funciona">Cómo funciona</a>
          <a href="#pruebalo">Pruébalo</a>
          <a className="nav-extra" href="#pedidos">Pedidos</a>
          <a className="nav-extra" href="#codigo">Código</a>
        </nav>
      </div>
    </header>
  );
}

// Retardos de la nota: cada paso espera a que termine el anterior.
const T = [0.2, 0.2 + duracion.lenta, 0.2 + 2 * duracion.lenta, 0.2 + 3 * duracion.lenta] as const;

function Linea({ t, className, children }: { t: number; className?: string; children: ReactNode }) {
  const reducido = useReducedMotion();
  return (
    <m.p
      className={className}
      initial={reducido ? { opacity: 0 } : { opacity: 0, y: distancia.corta }}
      animate={reducido ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave, delay: t }}
    >
      {children}
    </m.p>
  );
}

function Tacha({ t }: { t: number }) {
  const reducido = useReducedMotion();
  return (
    <m.span
      className="tacha"
      initial={reducido ? { opacity: 0 } : { scaleX: 0 }}
      animate={reducido ? { opacity: 1 } : { scaleX: 1 }}
      transition={{ duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave, delay: t }}
    />
  );
}

// Mismo ejemplo con precios reales que el recorrido: $2,730 → $2,250.
const TICKET = ejemplo("real");

function Nota() {
  const reducido = useReducedMotion();
  return (
    <m.div
      className="ticket-caja"
      aria-hidden="true"
      initial={reducido ? { opacity: 0 } : { opacity: 0, y: distancia.media }}
      animate={reducido ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave }}
    >
      <div className="ticket num">
        <p className="ticket-marca">cheKalo</p>
        <p className="ticket-sub">Nota de entrega · ejemplo</p>
        <div className="ticket-corte" />
        <p className="ticket-fila ticket-enc"><span>Artículo</span><span>Pedido</span><span>Llegó</span></p>
        {TICKET.lineas.map((l) => {
          const falta = l.pedido !== l.entregado;
          return (
            <Linea key={l.clave} t={T[0]} className="ticket-fila">
              <span>{l.nombre}</span>
              <span className="tachable">{l.pedido}{falta && <Tacha t={T[1]} />}</span>
              <span className={falta ? "ticket-falta" : undefined}>{l.entregado}</span>
            </Linea>
          );
        })}
        <div className="ticket-corte" />
        <Linea t={T[2]} className="ticket-monto">
          <span>Pedido</span>
          <span className="tachable">{dinero(totalPedido(TICKET))}<Tacha t={T[2] + duracion.normal} /></span>
        </Linea>
        <Linea t={T[3]} className="ticket-monto ticket-total">
          <span>Se cobra</span><span>{dinero(totalEntregado(TICKET))}</span>
        </Linea>
        <div className="ticket-corte" />
        <div className="ticket-barras" />
        <p className="ticket-sub">Se cobra lo que llegó</p>
      </div>
    </m.div>
  );
}

export function Portada() {
  return (
    <section className="portada" aria-labelledby="t-portada">
      <div className="portada-texto">
        <h1 id="t-portada">Se cobra lo que llegó</h1>
        <p className="problema">
          El proveedor surte y la nota no cuadra con lo que llegó: faltan piezas o algo viene dañado,
          y la cuenta se corrige a mano. cheKalo ajusta el total a la entrega y manda el cobro por ese monto.
        </p>
        <div className="acciones">
          <a className="boton primario" href="#pruebalo">Probar la demo</a>
          <a className="boton" href="#como-funciona">Ver cómo funciona</a>
        </div>
      </div>
      <Nota />
    </section>
  );
}
