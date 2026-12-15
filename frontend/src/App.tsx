import { LazyMotion, MotionConfig, domAnimation } from "motion/react";
import { Portada, Cabecera } from "./components/Portada";
import { Revelar } from "./components/Revelar";
import { Prueba } from "./components/Prueba";
import { PedidosDemo } from "./components/PedidosDemo";
import { Codigo } from "./components/Codigo";
import { Conexion } from "./components/Conexion";
import { Recorrido } from "./components/Recorrido";
import { Sigue } from "./components/Sigue";
import { Video } from "./components/Video";
import { leerConfig } from "./lib/api";
import { useRemoto } from "./lib/useRemoto";

export function App() {
  const { remoto: config, recargar } = useRemoto("/api/publico/config", leerConfig);
  return (
    <LazyMotion features={domAnimation} strict>
      <MotionConfig reducedMotion="user">
        <a className="saltar" href="#contenido">Saltar al contenido</a>
        <Cabecera />
        <main id="contenido" tabIndex={-1}>
          <Portada />
          <Recorrido />
          <Conexion />
          <Video url={config.estado === "listo" ? config.datos.videoUrl : null} />
          <Prueba config={config} recargar={recargar} />
          <PedidosDemo />
          <Sigue />
          <Codigo />
        </main>
        <Revelar as="footer" className="pie">
          <p className="pie-titulo">Hackatón México 2026 · proyecto en construcción</p>
          <ul>
            <li>El dinero va directo de la tienda a la cuenta del proveedor; cheKalo nunca lo guarda.</li>
            <li>Cada pago lo aprueba la tienda en su banco, y solo se mandan cobros a tiendas que aceptaron recibirlos.</li>
            <li>El total lo calcula el código y lo confirma una persona; la foto es evidencia y no lo cambia.</li>
          </ul>
        </Revelar>
      </MotionConfig>
    </LazyMotion>
  );
}
