import { useRef, useState, type KeyboardEvent } from "react";
import { dinero } from "../lib/dinero";
import { ejemplo as crearEjemplo, totalEntregado, totalPedido, type Modo } from "../lib/ejemplo";
import { Ajuste } from "./Ajuste";
import { Celular } from "./Celular";
import { Chat } from "./Chat";
import { Cierre } from "./Cierre";
import { Diagrama } from "./Diagrama";
import { Evidencia } from "./Evidencia";

const PASOS = [
  { corto: "Llega", titulo: "El repartidor llega con el pedido", texto: "El bot muestra lo que el proveedor mandó en la nota y el repartidor elige entre entrega completa o un problema." },
  { corto: "Faltante", titulo: "Cuenta lo que faltó, con sus palabras", texto: "Escribe como hablaría. El bot lo interpreta, arma el desglose por artículo y pide confirmar." },
  { corto: "Evidencia", titulo: "La foto queda como evidencia", texto: "Si hubo un problema, el bot pide una foto. La tienda la verá junto al desglose." },
  { corto: "Ajuste", titulo: "El total baja a lo que llegó", texto: "El código recalcula con las cantidades entregadas. La foto no cambia el monto: el total sale de esta tabla." },
  { corto: "Cobro", titulo: "La tienda acepta y aprueba en su banco", texto: "Al aceptar, le llega un cobro CoDi por el total ajustado. Ella decide si lo aprueba." },
  { corto: "Conexión", titulo: "Cómo viaja el cobro", texto: "Toca cada nodo para ver qué hace y qué dice cada flecha." },
  { corto: "Pagado", titulo: "El pedido queda pagado", texto: "Al confirmarse el pago, el pedido cambia a Pagado y se avisa a ambas partes." },
] as const;

const REAL = "Ver el ejemplo con precios reales";

export function Recorrido() {
  const [paso, setPaso] = useState(0);
  const [modo, setModo] = useState<Modo>("demo");
  const botones = useRef<(HTMLButtonElement | null)[]>([]);
  const ejemplo = crearEjemplo(modo);
  const actual = PASOS[paso];
  const ultimo = paso === PASOS.length - 1;

  const ir = (destino: number, enfocar = false) => {
    const limitado = Math.min(PASOS.length - 1, Math.max(0, destino));
    setPaso(limitado);
    if (enfocar) botones.current[limitado]?.focus();
  };

  const alTeclear = (e: KeyboardEvent<HTMLOListElement>) => {
    const mapa: Record<string, number> = {
      ArrowRight: paso + 1, ArrowDown: paso + 1, ArrowLeft: paso - 1, ArrowUp: paso - 1, Home: 0, End: PASOS.length - 1,
    };
    if (e.key in mapa) {
      e.preventDefault();
      ir(mapa[e.key], true);
    }
  };

  return (
    <section id="como-funciona" className="seccion recorrido" aria-labelledby="t-recorrido">
      <h2 id="t-recorrido">Así se cobra lo que llegó</h2>
      <p className="intro">Un pedido de ejemplo, paso a paso. Usa Siguiente y Anterior, o salta con los números.</p>

      <ol className="pasos" aria-label="Pasos del recorrido" onKeyDown={alTeclear}>
        {PASOS.map((p, i) => (
          <li key={p.corto}>
            <button
              type="button"
              ref={(el) => { botones.current[i] = el; }}
              aria-current={i === paso ? "step" : undefined}
              aria-label={`Paso ${i + 1}: ${p.corto}`}
              onClick={() => ir(i)}
            >
              <span className="paso-num">{i + 1}</span>
              <span className="paso-corto">{p.corto}</span>
            </button>
          </li>
        ))}
      </ol>

      <div className="escenario">
        <div className="escenario-texto">
          <p className="kicker">Paso {paso + 1} de {PASOS.length}</p>
          <h3>{actual.titulo}</h3>
          <p>{actual.texto}</p>
          {(paso === 3 || paso === 4 || paso === 6) && (
            <div className="modo">
              <button
                type="button"
                role="switch"
                aria-checked={modo === "real"}
                className="interruptor"
                onClick={() => setModo(modo === "demo" ? "real" : "demo")}
              >
                <span className="interruptor-pista" aria-hidden="true"><span /></span>
                {REAL}
              </button>
              <p className="modo-nota">
                {modo === "demo"
                  ? `Modo demo: un centavo por pieza, ${dinero(totalPedido(ejemplo))} → ${dinero(totalEntregado(ejemplo))}.`
                  : `Ejemplo del README: ${dinero(totalPedido(ejemplo))} → ${dinero(totalEntregado(ejemplo))}. No es un cobro de la demo.`}
              </p>
            </div>
          )}
        </div>
        <div className="escenario-vista">
          {paso === 0 && <Chat etapa={1} ejemplo={ejemplo} />}
          {paso === 1 && <Chat etapa={2} ejemplo={ejemplo} />}
          {paso === 2 && <Evidencia />}
          {paso === 3 && <Ajuste key={modo} ejemplo={ejemplo} />}
          {paso === 4 && <Celular key={modo} ejemplo={ejemplo} />}
          {paso === 5 && <Diagrama />}
          {paso === 6 && <Cierre key={modo} ejemplo={ejemplo} />}
        </div>
      </div>

      <div className="controles">
        <button type="button" className="boton" aria-disabled={paso === 0} onClick={() => paso > 0 && ir(paso - 1)}>Anterior</button>
        <button type="button" className="boton primario" onClick={() => ir(ultimo ? 0 : paso + 1)}>
          {ultimo ? "Volver al paso 1" : "Siguiente"}
        </button>
      </div>
      <p className="sr-only" role="status">Paso {paso + 1} de {PASOS.length}: {actual.titulo}</p>
    </section>
  );
}
