import { useState } from "react";
import { resolverVideo } from "../lib/video";
import { Revelar } from "./Revelar";

export function Video({ url }: { url: string | null }) {
  const [cargar, setCargar] = useState(false);
  if (!url) return null;
  const video = resolverVideo(url);
  return (
    <Revelar as="section" id="video" className="seccion" aria-labelledby="t-video">
      <h2 id="t-video">El video</h2>
      {video.tipo === "youtube" && cargar && (
        <div className="video-marco">
          <iframe
            src={video.incrustado}
            title="Video de cheKalo"
            referrerPolicy="strict-origin-when-cross-origin"
            allow="fullscreen; picture-in-picture"
            allowFullScreen
          />
        </div>
      )}
      {video.tipo === "youtube" && !cargar && (
        <button type="button" className="boton primario" onClick={() => setCargar(true)}>
          Ver el video (se carga desde YouTube)
        </button>
      )}
      {video.tipo === "enlace" && (
        <a className="boton" href={video.url} target="_blank" rel="noopener noreferrer">
          Ver el video<span className="sr-only"> (se abre en otra pestaña)</span>
        </a>
      )}
    </Revelar>
  );
}
