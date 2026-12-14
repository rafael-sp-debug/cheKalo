import { useState } from "react";
import { Escalonar, Hijo } from "./Revelar";

interface Nodo {
  nombre: string;
  rol: string;
  detalle: string;
  flecha?: string;
}

const NODOS: Nodo[] = [
  {
    nombre: "Bot", rol: "chat del repartidor y de la tienda",
    detalle: "Aquí el repartidor confirma el total y la tienda acepta el cobro. El bot lleva los mensajes; los montos no salen de él.",
    flecha: "El bot le pasa a cheKalo el total confirmado y la aceptación de la tienda.",
  },
  {
    nombre: "cheKalo", rol: "calcula y registra",
    detalle: "Calcula el total con código, guarda el cobro antes de pedirlo a Pey y no deja abrir un segundo cobro del mismo pedido mientras haya uno vivo. cheKalo nunca guarda el dinero.",
    flecha: "cheKalo pide el cobro por la API de Pey, por el monto que calculó.",
  },
  {
    nombre: "Pey (API)", rol: "genera el cobro",
    detalle: "Servicio que crea el cobro CoDi. cheKalo le habla con su propia llave desde el servidor; la llave no está en esta página.",
    flecha: "Pey presenta la solicitud como un cobro CoDi.",
  },
  {
    nombre: "CoDi / Banxico", rol: "red de cobros",
    detalle: "La solicitud viaja por la red de CoDi, del Banco de México, hacia el número de la tienda.",
    flecha: "La solicitud llega al banco de la tienda, ligado al mismo número.",
  },
  {
    nombre: "Banco de la tienda", rol: "aprueba la tienda",
    detalle: "La tienda ve el cobro en la app de su banco y lo aprueba ella. El dinero va directo a la cuenta del proveedor: cheKalo nunca lo guarda.",
    flecha: "Con el pago aprobado, el dinero pasa directo al proveedor y Pey avisa a cheKalo.",
  },
  {
    nombre: "Aviso de pago", rol: "webhook de Pey",
    detalle: "Pey avisa a cheKalo cuando confirma el pago. Si el aviso no llega, cheKalo consulta a Pey cada minuto por los cobros pendientes y llega al mismo resultado.",
    flecha: "cheKalo comprueba que el monto coincida y cierra el pedido.",
  },
  {
    nombre: "Pedido: Pagado", rol: "estado final",
    detalle: "El pedido queda en Pagado y se avisa a la tienda y al repartidor. Si el monto pagado no coincide, no se marca pagado y queda para revisión.",
  },
];

export function Diagrama() {
  const [elegido, setElegido] = useState(0);
  const nodo = NODOS[elegido];
  return (
    <div className="diagrama">
      <div className="explica" role="status">
        <p className="explica-rol">{nodo.rol}</p>
        <h4>{nodo.nombre}</h4>
        <p>{nodo.detalle}</p>
      </div>
      <Escalonar>
        <ol className="flujo" aria-label="Recorrido del cobro, nodo por nodo">
          {NODOS.map((n, i) => (
            <Hijo as="li" key={n.nombre}>
              <button
                type="button"
                className="nodo"
                aria-pressed={i === elegido}
                onClick={() => setElegido(i)}
              >
                <span className="nodo-n" aria-hidden="true">{i + 1}</span>
                <span>{n.nombre}</span>
              </button>
              {n.flecha && <p className="flecha"><span aria-hidden="true">↓</span> {n.flecha}</p>}
            </Hijo>
          ))}
        </ol>
      </Escalonar>
    </div>
  );
}
