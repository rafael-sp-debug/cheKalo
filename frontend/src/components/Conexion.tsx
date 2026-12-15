import { Viaje } from "./Viaje";
import { Revelar } from "./Revelar";

export function Conexion() {
  return (
    <section id="conexion" className="seccion" aria-labelledby="t-conexion">
      <Revelar>
        <h2 id="t-conexion">Cómo viaja el cobro</h2>
        <p className="intro">Sigue la moneda: el dinero solo se mueve cuando la tienda aprueba, y va directo al proveedor.</p>
      </Revelar>
      <Viaje />
    </section>
  );
}
