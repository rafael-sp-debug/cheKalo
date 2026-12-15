import { m, useReducedMotion, type Variants } from "motion/react";
import { curva, distancia, duracion } from "../lib/movimiento";
import { CajaAMedias, Factura, Mensajes, PuestoNuevo, Reporte } from "./Objetos";
import { Escalonar, Revelar } from "./Revelar";

// Solo lo que todavía NO existe: al terminar algo, se quita de aquí y se cuenta en el recorrido.
const PENDIENTES = [
  { Dibujo: Mensajes, titulo: "WhatsApp", texto: "El mismo recorrido, en la app que las tiendas ya usan." },
  { Dibujo: PuestoNuevo, titulo: "Alta de proveedores en línea", texto: "Que cada proveedor se registre y conecte su cuenta sin ayuda del equipo." },
  { Dibujo: CajaAMedias, titulo: "Inventario de la tienda", texto: "Hoy el bot muestra lo que recibió. Falta saber cuánto le queda, para avisar antes de que se acabe." },
  { Dibujo: Reporte, titulo: "Reporte de faltantes", texto: "Qué productos faltan o se dañan más, por ruta y por semana." },
  { Dibujo: Factura, titulo: "Factura correcta a la primera", texto: "Al confirmarse el pago, emitir la factura por lo que de verdad llegó, sin notas de crédito por faltantes." },
] as const;

/** Repisa de tiendita: cada idea es un objeto que se acomoda sobre la tabla, con su etiqueta de precio. */
export function Sigue() {
  const reducido = useReducedMotion();
  const acomodar: Variants = {
    oculto: reducido ? { opacity: 0 } : { opacity: 0, y: -distancia.media },
    visible: { opacity: 1, ...(reducido ? {} : { y: 0 }), transition: { duration: reducido ? duracion.rapida : duracion.normal, ease: curva.suave } },
  };
  return (
    <Revelar as="section" id="lo-que-sigue" className="seccion" aria-labelledby="t-sigue">
      <h2 id="t-sigue">Lo que sigue</h2>
      <p className="intro">Hoy funciona en Telegram, con botones o con palabras, y cobra por CoDi. Esto es lo que queremos poner en la repisa.</p>
      <Escalonar as="ul" className="repisa">
        {PENDIENTES.map(({ Dibujo, titulo, texto }) => (
          <li key={titulo}>
            <m.div className="repisa-objeto" variants={acomodar}><Dibujo /></m.div>
            <div className="repisa-texto">
              <h3>{titulo}</h3>
              <p>{texto}</p>
            </div>
          </li>
        ))}
      </Escalonar>
    </Revelar>
  );
}
