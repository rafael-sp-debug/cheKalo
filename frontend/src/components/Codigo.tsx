import type { ReactNode } from "react";
import { Revelar } from "./Revelar";

const REPO = "https://github.com/rafael-sp-debug/cheKalo";

// Cada dibujo va dentro de la hoja, en un área de 40 × 34 con origen en (12, 24).
const ARCHIVOS: { ruta: string; titulo: string; texto: string; dibujo: ReactNode }[] = [
  {
    ruta: "chekalo/pedidos/calculo.py", titulo: "Hace la cuenta",
    texto: "Quita lo que faltó y lo dañado. Solo suma lo que llegó bien.",
    dibujo: <path d="M18 33h10M36 33h10M41 28v10M18 47h10M36 44h10M36 50h10" />,
  },
  {
    ruta: "chekalo/interprete/reglas.py", titulo: "Entiende al repartidor",
    texto: "Lee «faltaron 2 refrescos». Si duda, saca los botones.",
    dibujo: <path d="M15 28h34v20H30l-8 7v-7h-7zM22 35h20M22 41h12" />,
  },
  {
    ruta: "chekalo/cobros/servicio.py", titulo: "Manda el cobro",
    texto: "Uno a la vez. Antes de mandar otro, revisa qué pasó con el anterior.",
    dibujo: <><circle cx="32" cy="41" r="14" /><path d="M37 36c-1-2-3-2.500-5-2.500-3 0-5 1.500-5 3.700 0 5 10 2.500 10 7.500 0 2.300-2 3.800-5 3.800-2.500 0-4.500-1-5-3M32 31v20" /></>,
  },
  {
    ruta: "chekalo/cobros/webhook.py", titulo: "Escucha el «ya pagó»",
    texto: "Revisa la firma del aviso y le pregunta a Pey si es cierto.",
    dibujo: <path d="M18 48h28c-4-4-4-7-4-11a10 10 0 0 0-20 0c0 4 0 7-4 11zM28 53c2 2.500 6 2.500 8 0" />,
  },
  {
    ruta: "chekalo/bot/manejadores.py", titulo: "Atiende el chat",
    texto: "Recibe cada botón, foto y mensaje, y decide qué sigue.",
    dibujo: <path d="M14 40l36-13-7 27-11-8-6 7-1-10zM25 43l25-16-18 19" />,
  },
  {
    ruta: "frontend/src/components/Codigo.tsx", titulo: "Dibuja esto que ves",
    texto: "Sí, este mismo icono. El archivo se está explicando solo.",
    dibujo: <path d="M25 32l-9 9 9 9M39 32l9 9-9 9M35 29l-6 24" />,
  },
];

const OtraPestana = () => <span className="sr-only"> (se abre en otra pestaña)</span>;

function Archivo({ ruta, titulo, texto, dibujo }: (typeof ARCHIVOS)[number]) {
  const nombre = ruta.slice(ruta.lastIndexOf("/") + 1);
  return (
    <a className="archivo" href={`${REPO}/blob/main/${ruta}`} target="_blank" rel="noopener noreferrer">
      <svg className="archivo-icono" viewBox="0 0 64 80" aria-hidden="true">
        <path className="archivo-hoja" d="M6 2h36l20 20v52a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4V6a4 4 0 0 1 4-4z" />
        <path className="archivo-doblez" d="M42 2v16a4 4 0 0 0 4 4h16z" />
        <g className="archivo-dibujo">{dibujo}</g>
        <path className="archivo-banda" d="M2 60h60v14a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4z" />
        <text x="32" y="73" textAnchor="middle">{nombre.slice(nombre.lastIndexOf(".") + 1).toUpperCase()}</text>
      </svg>
      <span className="archivo-hace"><strong>{titulo}</strong>{texto}</span>
      <span className="archivo-nombre">{nombre}<OtraPestana /></span>
    </a>
  );
}

export function Codigo() {
  return (
    <Revelar as="section" id="codigo" className="seccion" aria-labelledby="t-codigo">
      <div className="codigo-cuerpo">
        <div>
          <h2 id="t-codigo">El código está aquí</h2>
          <p className="intro">
            El bot, los cobros y hasta esta página: todo está en GitHub.{" "}
            <span className="con-raton">Pasa el ratón sobre un archivo y te cuenta qué hace.</span>
            <span className="sin-raton">Toca un archivo para abrirlo.</span>
          </p>
          <a className="boton primario" href={REPO} target="_blank" rel="noopener noreferrer">
            Ver el código en GitHub<OtraPestana />
          </a>
        </div>
        <ul className="archivos">
          {ARCHIVOS.map((a) => <li key={a.ruta}><Archivo {...a} /></li>)}
        </ul>
      </div>
    </Revelar>
  );
}
