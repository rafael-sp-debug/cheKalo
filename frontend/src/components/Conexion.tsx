import { Diagrama } from "./Diagrama";
import { Revelar } from "./Revelar";

export function Conexion() {
  return (
    <section id="conexion" className="seccion" aria-labelledby="t-conexion">
      <Revelar>
        <h2 id="t-conexion">Cómo viaja el cobro</h2>
        <p className="intro">Toca cada nodo para ver qué hace y qué dice cada flecha.</p>
      </Revelar>
      <Diagrama />
    </section>
  );
}
