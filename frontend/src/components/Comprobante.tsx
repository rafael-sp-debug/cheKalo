import { useEffect, type ReactNode } from "react";
import { leerComprobante } from "../lib/api";
import { dinero } from "../lib/dinero";
import { useRemoto } from "../lib/useRemoto";

const RUTA = /^\/comprobante\/([^/]+)\/?$/;

// null: no es un comprobante y se muestra la portada.
export function claveDeRuta(pathname: string): string | null {
  const m = RUTA.exec(pathname);
  if (!m) return null;
  try {
    return decodeURIComponent(m[1]);
  } catch {
    // Un % mal formado no es una clave válida; el servidor responderá 404 y se verá el error.
    return m[1];
  }
}

const fecha = new Intl.DateTimeFormat("es-MX", { timeZone: "America/Mexico_City", dateStyle: "long", timeStyle: "short" });

function Marco({ children }: { children: ReactNode }) {
  return (
    <main className="comprobante" id="contenido">
      <div className="ticket-caja comprobante-caja">{children}</div>
    </main>
  );
}

export function Comprobante({ clave }: { clave: string }) {
  const { remoto, recargar } = useRemoto(`/api/publico/comprobante/${encodeURIComponent(clave)}`, leerComprobante);

  useEffect(() => {
    document.title = "Comprobante de pago · cheKalo";
  }, []);

  if (remoto.estado !== "listo") {
    return (
      <Marco>
        <div className="ticket ticket-recto" aria-live="polite" aria-busy={remoto.estado === "cargando"}>
          <p className="ticket-marca">cheKalo</p>
          {remoto.estado === "cargando" && <p className="ticket-sub">Cargando el comprobante…</p>}
          {remoto.estado === "error" && (
            <>
              <p className="error comprobante-error">No pudimos mostrar este comprobante. Revisa el enlace o intenta de nuevo.</p>
              <button type="button" className="boton ancho" onClick={recargar}>Intentar de nuevo</button>
            </>
          )}
        </div>
      </Marco>
    );
  }

  const c = remoto.datos;
  return (
    <Marco>
      <article className="ticket ticket-recto num" aria-labelledby="t-comprobante">
        <p className="ticket-marca">cheKalo</p>
        <h1 id="t-comprobante" className="ticket-sub comprobante-titulo">Comprobante de pago</h1>
        {c.esDemo && <p className="ticket-sub comprobante-demo">Pedido de prueba, pagado con centavos reales.</p>}
        <div className="ticket-corte" />
        <p className="comprobante-dato"><span>Se pagó a</span><strong>{c.proveedor}</strong></p>
        {!c.esDemo && <p className="comprobante-dato"><span>Pedido</span><span>{c.folio}</span></p>}
        <div className="ticket-corte" />
        <p className="ticket-fila ticket-enc"><span>Artículo</span><span>Pedido</span><span>Llegó</span></p>
        {c.lineas.map((l, i) => (
          <p key={`${l.articulo}-${i}`} className="ticket-fila">
            <span>
              {l.articulo}
              {l.faltante > 0 && <small className="comprobante-nota">faltaron {l.faltante}</small>}
              {l.danada > 0 && <small className="comprobante-nota">{l.danada} {l.danada === 1 ? "dañada" : "dañadas"}</small>}
            </span>
            <span>{l.pedido}</span>
            <span className={l.llego !== l.pedido ? "ticket-falta" : undefined}>{l.llego}</span>
          </p>
        ))}
        <div className="ticket-corte" />
        {c.pedidoCentavos !== c.pagadoCentavos && (
          <p className="ticket-monto"><span>Total del pedido</span><span>{dinero(c.pedidoCentavos)}</span></p>
        )}
        <p className="ticket-monto ticket-total comprobante-total"><span>Total pagado</span><span>{dinero(c.pagadoCentavos)}</span></p>
        <div className="ticket-corte" />
        <p className="comprobante-dato"><span>Fecha (Ciudad de México)</span><span>{fecha.format(new Date(c.pagadoEn * 1000))}</span></p>
        {c.claveRastreo !== null && (
          <p className="comprobante-dato"><span>Clave de rastreo</span><span>{c.claveRastreo}</span></p>
        )}
        <div className="ticket-corte" />
        <p className="ticket-sub">Este comprobante no es una factura.</p>
      </article>
    </Marco>
  );
}
