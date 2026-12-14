import { dinero } from "../lib/dinero";
import { totalEntregado, type Ejemplo } from "../lib/ejemplo";
import { Burbuja } from "./Chat";
import { Sello } from "./Evidencia";
import { Revelar } from "./Revelar";

export function Cierre({ ejemplo }: { ejemplo: Ejemplo }) {
  const monto = dinero(totalEntregado(ejemplo));
  return (
    <div className="cierre">
      <Revelar className="nota-pedido">
        <p className="nota-fila"><span>Pedido de ejemplo</span><span className="num">{monto}</span></p>
        <p className="nota-fila"><span>Estado</span><strong>Pagado</strong></p>
        <Sello className="sello-pagado" retraso={0.4} aria-hidden>Pagado</Sello>
      </Revelar>
      <ul className="chat-lista">
        <Burbuja orden={1} className="burbuja bot">
          <span className="quien">Ejemplo de aviso a la tienda</span>
          <span className="linea">Recibimos tu pago de {monto}. El pedido quedó pagado.</span>
        </Burbuja>
        <Burbuja orden={2} className="burbuja bot">
          <span className="quien">Ejemplo de aviso al repartidor</span>
          <span className="linea">La tienda pagó {monto}. Entrega cerrada.</span>
        </Burbuja>
      </ul>
    </div>
  );
}
