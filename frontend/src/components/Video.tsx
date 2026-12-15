import { useState } from "react";
import { resolverVideo } from "../lib/video";
import { Revelar } from "./Revelar";

const TELEFONO = new URL("../assets/video-telefono.webp", import.meta.url).href;

function Cartel() {
  return (
    <>
      <span className="cartel-texto">
        <span className="cartel-mensaje">«faltaron 2 refrescos y una galleta rota»</span>
        <span className="cartel-accion">
          <svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="24" /><path d="M19 14.5v19L34.5 24z" /></svg>
          <span>Ver el video<small>2:20, con voz y subtítulos</small></span>
        </span>
      </span>
      <img src={TELEFONO} alt="" width="560" height="866" loading="lazy" />
    </>
  );
}

export function Video({ url }: { url: string | null }) {
  const [cargar, setCargar] = useState(false);
  if (!url) return null;
  const video = resolverVideo(url);
  return (
    <Revelar as="section" id="video" className="seccion" aria-labelledby="t-video">
      <div className="video-cuerpo">
        <div>
          <h2 id="t-video">Nadie pagó los refrescos que faltaron</h2>
          <p className="intro">
            El repartidor lo escribió como se lo diría a un amigo. La cuenta bajó de <b className="num">$0.19</b> a{" "}
            <b className="num">$0.16</b> y la tienda pagó desde su banco, sin pluma ni discusiones.
          </p>
          <p className="video-nota">El pedido es de prueba. Los centavos son de verdad.</p>
        </div>
        {video.tipo === "enlace" && (
          <a className="cartel" href={video.url} target="_blank" rel="noopener noreferrer">
            <Cartel /><span className="sr-only"> (se abre en otra pestaña)</span>
          </a>
        )}
        {video.tipo === "youtube" && !cargar && (
          <button type="button" className="cartel" onClick={() => setCargar(true)}>
            <Cartel /><span className="sr-only"> (se carga desde YouTube)</span>
          </button>
        )}
        {video.tipo === "youtube" && cargar && (
          <div className="video-marco">
            {/* El clic ya pidió verlo: arranca solo, y el foco pasa al video porque el botón desaparece. */}
            <iframe
              ref={(marco) => marco?.focus()}
              src={`${video.incrustado}?autoplay=1`}
              title="Video de cheKalo"
              referrerPolicy="strict-origin-when-cross-origin"
              allow="autoplay; fullscreen; picture-in-picture"
              allowFullScreen
            />
          </div>
        )}
      </div>
    </Revelar>
  );
}
