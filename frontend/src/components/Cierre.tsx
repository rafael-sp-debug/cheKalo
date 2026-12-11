import { dinero } from "../lib/dinero";
import { totalEntregado, type Ejemplo } from "../lib/ejemplo";

export function Cierre({ ejemplo }: { ejemplo: Ejemplo }) {
  const monto = dinero(totalEntregado(ejemplo));
  return (
    <div className="cierre">
      <div className="nota-pedido">
        <p className="nota-fila"><span>Pedido de ejemplo</span><span className="num">{monto}</span></p>
        <p className="nota-fila"><span>Estado</span><strong>Pagado</strong></p>
        <span className="sello-pagado" aria-hidden="true">Pagado</span>
      </div>
      <ul className="chat-lista">
        <li className="burbuja bot nueva" style={{ "--retraso": "400ms" } as React.CSSProperties}>
          <span className="quien">Ejemplo de aviso a la tienda</span>
          <span className="linea">Recibimos tu pago de {monto}. El pedido quedó pagado.</span>
        </li>
        <li className="burbuja bot nueva" style={{ "--retraso": "1000ms" } as React.CSSProperties}>
          <span className="quien">Ejemplo de aviso al repartidor</span>
          <span className="linea">La tienda pagó {monto}. Entrega cerrada.</span>
        </li>
      </ul>
    </div>
  );
}
