import { dinero } from "../lib/dinero";
import { totalEntregado, totalPedido, type Ejemplo } from "../lib/ejemplo";
import { Burbuja } from "./Chat";
import { Sello } from "./Evidencia";
import { Revelar } from "./Revelar";

export function Cierre({ ejemplo }: { ejemplo: Ejemplo }) {
  const monto = dinero(totalEntregado(ejemplo));
  return (
    <div className="cierre">
      <Revelar className="ticket-caja cierre-ticket">
        <div className="ticket num">
          <p className="ticket-marca">cheKalo</p>
          <p className="ticket-sub">Comprobante · ejemplo</p>
          <div className="ticket-corte" />
          <p className="ticket-fila ticket-enc"><span>Artículo</span><span>Pedido</span><span>Llegó</span></p>
          {ejemplo.lineas.map((l) => (
            <p key={l.clave} className="ticket-fila">
              <span>{l.nombre}</span><span>{l.pedido}</span>
              <span className={l.entregado !== l.pedido ? "ticket-falta" : undefined}>{l.entregado}</span>
            </p>
          ))}
          <div className="ticket-corte" />
          <p className="ticket-monto"><span>Pedido</span><span>{dinero(totalPedido(ejemplo))}</span></p>
          <p className="ticket-monto ticket-total"><span>Pagado</span><span>{monto}</span></p>
          <Sello className="sello-pagado" retraso={0.4} aria-hidden>Pagado</Sello>
        </div>
      </Revelar>
      <ul className="cierre-avisos">
        <Burbuja orden={1} className="cierre-aviso">
          <strong>A la tienda</strong>
          <span>Recibimos tu pago de {monto}. El pedido quedó pagado.</span>
        </Burbuja>
        <Burbuja orden={2} className="cierre-aviso">
          <strong>Al repartidor</strong>
          <span>La tienda pagó {monto}. Entrega cerrada.</span>
        </Burbuja>
      </ul>
    </div>
  );
}
