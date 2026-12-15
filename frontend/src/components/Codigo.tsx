import { Revelar } from "./Revelar";

const REPO = "https://github.com/rafael-sp-debug/cheKalo";

const ARCHIVOS = [
  { ruta: "chekalo/pedidos/calculo.py", promesa: "Se cobra solo lo que llegó", texto: "Resta lo que faltó y lo dañado, pieza por pieza y en centavos enteros." },
  { ruta: "chekalo/cobros/servicio.py", promesa: "Un pedido, un solo cobro a la vez", texto: "Antes de mandar otro, revisa en Pey qué pasó con el anterior." },
  { ruta: "chekalo/interprete/reglas.py", promesa: "Si no entiende, no adivina", texto: "Lee «faltaron 2 refrescos». Ante la duda, muestra los botones." },
] as const;

const OtraPestana = () => <span className="sr-only"> (se abre en otra pestaña)</span>;

export function Codigo() {
  return (
    <Revelar as="section" id="codigo" className="seccion" aria-labelledby="t-codigo">
      <div className="codigo-cuerpo">
        <div>
          <h2 id="t-codigo">Revisa tú las cuentas</h2>
          <p className="intro">
            Todo el código de cheKalo está en GitHub: el bot, los cobros y esta página. Si quieres comprobar lo que
            prometemos, empieza por estos tres archivos.
          </p>
          <a className="boton primario" href={REPO} target="_blank" rel="noopener noreferrer">
            Ver el código en GitHub<OtraPestana />
          </a>
        </div>
        <ul className="codigo-archivos">
          {ARCHIVOS.map(({ ruta, promesa, texto }) => (
            <li key={ruta}>
              <h3>{promesa}</h3>
              <p>{texto}</p>
              <a href={`${REPO}/blob/main/${ruta}`} target="_blank" rel="noopener noreferrer">{ruta}<OtraPestana /></a>
            </li>
          ))}
        </ul>
      </div>
    </Revelar>
  );
}
