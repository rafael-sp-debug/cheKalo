import { dinero } from "../lib/dinero";
import { totalEntregado, totalPedido, type Ejemplo } from "../lib/ejemplo";

interface Mensaje {
  de: "bot" | "repartidor";
  etapa: 1 | 2;
  lineas: string[];
  opciones?: string;
}

function mensajes(e: Ejemplo): Mensaje[] {
  const [refresco, agua, galleta] = e.lineas;
  return [
    {
      de: "bot", etapa: 1,
      lineas: [
        "Pedido de ejemplo para la tienda:",
        `${refresco.pedido} refrescos, ${agua.pedido} aguas y ${galleta.pedido} galletas.`,
        `Total del pedido: ${dinero(totalPedido(e))}`,
      ],
      opciones: "Opciones: Entrega completa, Hubo un problema",
    },
    { de: "repartidor", etapa: 2, lineas: ["faltaron 2 refrescos y 1 galleta llegó rota"] },
    {
      de: "bot", etapa: 2,
      lineas: [
        "Esto es lo que entendí:",
        `Refrescos: ${refresco.pedido} → ${refresco.entregado}`,
        `Aguas: ${agua.pedido} → ${agua.entregado}`,
        `Galletas: ${galleta.pedido} → ${galleta.entregado}`,
        `Total a cobrar: ${dinero(totalEntregado(e))} (antes ${dinero(totalPedido(e))})`,
        "¿Lo confirmas?",
      ],
      opciones: "Opciones: Confirmar total, Corregir",
    },
  ];
}

export function Chat({ etapa, ejemplo }: { etapa: 1 | 2; ejemplo: Ejemplo }) {
  const visibles = mensajes(ejemplo).filter((m) => m.etapa <= etapa);
  return (
    <figure className="chat">
      <figcaption className="chat-titulo">Chat de la entrega <span>(maqueta)</span></figcaption>
      <ul className="chat-lista">
        {visibles.map((m, i) => (
          <li
            key={m.etapa + m.de + i}
            className={`burbuja ${m.de}${m.etapa === etapa ? " nueva" : ""}`}
            style={{ "--retraso": `${(i - visibles.findIndex((v) => v.etapa === etapa)) * 700}ms` } as React.CSSProperties}
          >
            <span className="quien">{m.de === "bot" ? "Bot de cheKalo" : "Repartidor"}</span>
            {m.lineas.map((l) => <span key={l} className="linea">{l}</span>)}
            {m.opciones && <span className="opciones">{m.opciones}</span>}
          </li>
        ))}
      </ul>
      {etapa === 2 && (
        <p className="nota-chat">
          La IA solo interpreta el mensaje. El total lo calcula el código y lo confirma una persona.
        </p>
      )}
    </figure>
  );
}
