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
          <h3>Con cobro real, en Telegram</h3>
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
          <h4>Qué necesitas</h4>
          <ul className="requisitos">
            <li>Telegram en tu teléfono.</li>
            <li>Un banco con CoDi activo en el mismo número que usas en Telegram.</li>
            <li>
              Es una demo con centavos: haces los dos papeles en tu propio chat, y cada mensaje dice si te toca ser
              repartidor o tienda. El cobro de $0.16 llega a la cuenta del
              equipo, que hace de proveedor. El bot toma tu número del contacto que compartes; nunca lo escribes,
              así que nadie puede mandarle cobros a otra persona.
            </li>
          </ul>
        </div>
      </div>
      <Comandos />
    </Revelar>
  );
}
