import { dinero } from "../lib/dinero";
import { totalEntregado, totalPedido, type Ejemplo } from "../lib/ejemplo";
import { useTotalAnimado } from "./useTotalAnimado";

export function Ajuste({ ejemplo, activo }: { ejemplo: Ejemplo; activo: boolean }) {
  const antes = totalPedido(ejemplo);
  const despues = totalEntregado(ejemplo);
  const mostrado = useTotalAnimado(antes, despues, ejemplo.pasoCentavos, activo);
  const terminado = mostrado === despues;

  return (
    <div className="ajuste">
      <div className="tabla-scroll">
        <table>
          <caption className="sr-only">Pedido contra entrega, por artículo</caption>
          <thead>
            <tr>
              <th scope="col">Artículo</th>
              <th scope="col" className="num">Pedido</th>
              <th scope="col" className="num">Llegó</th>
              <th scope="col" className="num">Precio</th>
              <th scope="col" className="num">Total</th>
            </tr>
          </thead>
          <tbody>
            {ejemplo.lineas.map((l) => (
              <tr key={l.clave} className={l.pedido !== l.entregado ? "falta" : undefined}>
                <th scope="row">{l.nombre}</th>
                <td className="num">{l.pedido}</td>
                <td className="num">{l.entregado}{l.pedido !== l.entregado && <span className="menos"> (−{l.pedido - l.entregado})</span>}</td>
                <td className="num">{dinero(l.precioCentavos)}</td>
                <td className="num">{dinero(l.entregado * l.precioCentavos)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="total-fila">
        <span>Pedido original</span>
        <s className="num">{dinero(antes)}</s>
      </p>
      <p className="total-fila grande">
        <span>A cobrar</span>
        <strong className="num total-valor" data-terminado={terminado}>{dinero(mostrado)}</strong>
      </p>
      <p className="sr-only" role="status">{terminado ? `Total a cobrar: ${dinero(despues)}` : ""}</p>
    </div>
  );
}
