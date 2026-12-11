const ANFITRIONES = new Set([
  "youtube.com", "www.youtube.com", "m.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com",
]);
const ID = /^[A-Za-z0-9_-]{11}$/;

export type VideoResuelto =
  | { tipo: "youtube"; incrustado: string }
  | { tipo: "enlace"; url: string };

function idDeYoutube(url: URL): string | null {
  let candidato: string | null = null;
  if (url.hostname === "youtu.be") {
    candidato = url.pathname.split("/")[1] ?? null;
  } else if (ANFITRIONES.has(url.hostname)) {
    const [, primero, segundo] = url.pathname.split("/");
    if (primero === "watch") candidato = url.searchParams.get("v");
    else if (primero === "embed" || primero === "shorts" || primero === "live") candidato = segundo ?? null;
  }
  return candidato !== null && ID.test(candidato) ? candidato : null;
}

// Solo https: la URL viene de configuración, pero aquí se vuelve a comprobar antes de usarla en un href o iframe.
export function resolverVideo(crudo: string): VideoResuelto {
  const url = new URL(crudo);
  if (url.protocol !== "https:") throw new Error("La URL del video debe ser https");
  const id = idDeYoutube(url);
  if (id) return { tipo: "youtube", incrustado: `https://www.youtube-nocookie.com/embed/${id}` };
  return { tipo: "enlace", url: url.href };
}
