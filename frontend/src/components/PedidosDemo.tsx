import { dinero } from "../lib/dinero";
import { leerPedidos, type PedidoDemo } from "../lib/api";
import { hace } from "../lib/tiempo";
import { useRemoto } from "../lib/useRemoto";
import { Escalonar, Hijo, Revelar } from "./Revelar";

const ESTADOS: Record<string, string> = {
  PENDIENTE: "Esperando la entrega", EN_AJUSTE: "Ajustando faltantes",
  POR_ACEPTAR: "Esperando que la tienda acepte", OBJETADO: "La tienda objetó",
  ACEPTADO: "Aceptado, por cobrar", PAGADO: "Pagado", CANCELADO: "Cancelado",
};

function Fila({ p, ahora }: { p: PedidoDemo; ahora: number }) {
  const cambio = p.entregadoCentavos !== null && p.entregadoCentavos !== p.pedidoCentavos;
  return (
    <Hijo as="li" className={`pedido-fila${p.pagado ? " pagada" : ""}`}>
      <span className="pedido-estado">{ESTADOS[p.estado] ?? p.estado}</span>
      <span className="pedido-montos num">
        <span className={cambio ? "pedido-antes" : undefined}>{dinero(p.pedidoCentavos)}</span>
        {" → "}
        {p.entregadoCentavos === null ? <em>sin ajustar</em> : <strong className={cambio ? "baja" : undefined}>{dinero(p.entregadoCentavos)}</strong>}
      </span>
      <span className={`pedido-pago${p.pagado ? " si" : ""}`}>{p.pagado ? "✓ Pagado" : "Sin pagar"}</span>
      <time className="pedido-fecha" dateTime={new Date(p.creadoEn * 1000).toISOString()}>{hace(p.creadoEn, ahora)}</time>
    </Hijo>
  );
}

export function PedidosDemo() {
  const { remoto, recargar } = useRemoto("/api/publico/pedidos-demo", leerPedidos);

  return (
    <Revelar as="section" id="pedidos" className="seccion" aria-labelledby="t-pedidos">
      <h2 id="t-pedidos">Últimos pedidos de la demo</h2>
      <p className="intro">Los diez más recientes, sin nombres ni teléfonos.</p>
      <div aria-live="polite" aria-busy={remoto.estado === "cargando"}>
        {remoto.estado === "cargando" && <p className="estado-lista">Cargando pedidos…</p>}
        {remoto.estado === "error" && (
          <div className="estado-lista">
            <p className="error">No pudimos cargar los pedidos ({remoto.mensaje}).</p>
            <button type="button" className="boton" onClick={recargar}>Reintentar</button>
          </div>
        )}
        {remoto.estado === "listo" && remoto.datos.length === 0 && (
          <p className="estado-lista">Todavía no hay pedidos de prueba. Cuando alguien pruebe la demo, aparecerá aquí.</p>
        )}
        {remoto.estado === "listo" && remoto.datos.length > 0 && (
          <Escalonar as="ul" className="pedidos">
            {remoto.datos.map((p, i) => <Fila key={`${p.creadoEn}-${i}`} p={p} ahora={remoto.recibidoEn} />)}
          </Escalonar>
        )}
      </div>
      {remoto.estado === "listo" && (
        <button type="button" className="boton chico" onClick={recargar}>Actualizar lista</button>
      )}
    </Revelar>
  );
}
