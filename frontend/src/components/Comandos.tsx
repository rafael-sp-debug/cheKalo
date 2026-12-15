// Los mismos que textos.COMANDOS del bot; una prueba de Python compara las dos listas.
const GRUPOS = [
  {
    para: "Para la demo",
    comandos: [
      { comando: "/demo", texto: "Crea un pedido de ejemplo y empieza el recorrido." },
      { comando: "/pedidos", texto: "Como tienda: revisa, acepta o paga tus pedidos. También pide otro cobro si el anterior venció." },
      { comando: "/entregas", texto: "Como repartidor: abre tus entregas pendientes." },
      { comando: "/resumen", texto: "Como proveedor: ve lo cobrado hoy, lo que falta por cobrar y lo que más faltó. También puedes probarlo después de /demo, con tus pedidos de ejemplo." },
      { comando: "/ayuda", texto: "Explica qué puede hacer el bot." },
    ],
  },
  {
    para: "Solo para proveedores",
    comandos: [
      { comando: "/invitar", texto: "Crea un enlace para sumar a un repartidor." },
      { comando: "/cancelar", texto: "Cancela un pedido que todavía no se acepta." },
    ],
  },
] as const;

export function Comandos() {
  return (
    <div className="comandos">
      <h3>Comandos del bot</h3>
      <p className="intro">Escríbelos en el chat de Telegram, o toca el botón de menú junto al cuadro de texto.</p>
      <div className="comandos-grupos">
        {GRUPOS.map((g) => (
          <div key={g.para}>
            <h4>{g.para}</h4>
            <dl>
              {g.comandos.map((c) => (
                <div key={c.comando} className="comando">
                  <dt className="num">{c.comando}</dt>
                  <dd>{c.texto}</dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </div>
    </div>
  );
}
