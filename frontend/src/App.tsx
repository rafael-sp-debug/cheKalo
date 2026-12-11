import { Prueba } from "./components/Prueba";
import { PedidosDemo } from "./components/PedidosDemo";
import { Recorrido } from "./components/Recorrido";
import { Video } from "./components/Video";
import { leerConfig } from "./lib/api";
import { useRemoto } from "./lib/useRemoto";

export function App() {
  const { remoto: config, recargar } = useRemoto("/api/publico/config", leerConfig);
  return (
    <>
      <a className="saltar" href="#contenido">Saltar al contenido</a>
      <header className="cabecera">
        <div className="cabecera-in">
          <p className="marca">cheKalo</p>
          <h1>Se cobra lo que llegó</h1>
          <p className="problema">
            El proveedor surte y la nota no cuadra con lo que llegó: faltan piezas o algo viene dañado,
            y la cuenta se corrige a mano. cheKalo ajusta el total a la entrega y manda el cobro por ese monto.
          </p>
          <nav aria-label="Secciones">
            <a href="#como-funciona">Cómo funciona</a>
            <a href="#pruebalo">Pruébalo</a>
            <a href="#pedidos">Pedidos de prueba</a>
          </nav>
        </div>
        <div className="nota-cab" aria-hidden="true">
          <p><span>Nota</span><span className="num">10 refrescos</span></p>
          <p><span>Llegaron</span><span className="num">8 refrescos</span></p>
          <p className="nota-sello">Se cobra: 8</p>
        </div>
      </header>
      <main id="contenido" tabIndex={-1}>
        <Recorrido />
        <Video url={config.estado === "listo" ? config.datos.videoUrl : null} />
        <Prueba config={config} recargar={recargar} />
        <PedidosDemo />
      </main>
      <footer className="pie">
        <p className="pie-titulo">Hackatón México 2026 · proyecto en construcción</p>
        <ul>
          <li>El dinero va directo de la tienda a la cuenta del proveedor; cheKalo nunca lo guarda.</li>
          <li>Cada pago lo aprueba la tienda en su banco, y solo se mandan cobros a tiendas que aceptaron recibirlos.</li>
          <li>El total lo calcula el código y lo confirma una persona; la IA solo interpreta mensajes y la foto es evidencia.</li>
        </ul>
      </footer>
    </>
  );
}
