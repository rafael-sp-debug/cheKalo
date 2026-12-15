import type { Config } from "../lib/api";
import type { Remoto } from "../lib/useRemoto";
import { Comandos } from "./Comandos";
import { DemoTelefono } from "./DemoTelefono";
import { Revelar } from "./Revelar";

export function Prueba({ config, recargar }: { config: Remoto<Config>; recargar: () => void }) {
  return (
    <Revelar as="section" id="pruebalo" className="seccion" aria-labelledby="t-prueba">
      <h2 id="t-prueba">Pruébalo tú</h2>
      <p className="intro">
        Dos personas, dos teléfonos: el repartidor marca lo que llegó y la tienda paga solo eso. Toca los botones de cada uno.
        Es una simulación; para un cobro real de centavos, usa el bot en Telegram.
      </p>
      <div className="prueba">
        <DemoTelefono />
        <div className="prueba-real">
          <div className="prueba-real-cab">
            <div>
              <h3>Con cobro real, en Telegram</h3>
              <p>Haces los dos papeles en tu propio chat: cada mensaje dice si te toca ser repartidor o tienda.</p>
            </div>
            <div className="prueba-accion">
            {config.estado === "cargando" && <p>Revisando si la demo está activa…</p>}
            {config.estado === "error" && (
              <>
                <p className="error">No pudimos saber si la demo está activa ({config.mensaje}).</p>
                <button type="button" className="boton" onClick={recargar}>Reintentar</button>
              </>
            )}
            {config.estado === "listo" && config.datos.botUsuario && (
              <a
                className="boton primario"
                href={`https://t.me/${config.datos.botUsuario}?start=demo`}
                target="_blank"
                rel="noopener noreferrer"
              >
                Abrir la demo en Telegram<span className="sr-only"> (se abre en otra pestaña)</span>
              </a>
            )}
            {config.estado === "listo" && !config.datos.botUsuario && (
              <p className="pronto">La demo en Telegram se activa pronto.</p>
            )}
            </div>
          </div>
          <ul className="requisitos">
            <li><strong>Telegram en tu teléfono</strong>Compartes tu contacto con un botón. Nunca escribes el número, así que nadie puede mandarle cobros a otra persona.</li>
            <li><strong>Un banco con CoDi activo</strong>En el mismo número que usas en Telegram. Ahí te llega el cobro para aprobarlo.</li>
            <li><strong>Unos centavos</strong>El cobro de ejemplo es de $0.16 y llega a una cuenta de pruebas de Pey. No se devuelve.</li>
          </ul>
        </div>
      </div>
      <Comandos />
    </Revelar>
  );
}
