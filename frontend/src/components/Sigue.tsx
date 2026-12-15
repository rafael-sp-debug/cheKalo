import { Escalonar, Hijo, Revelar } from "./Revelar";

// Solo lo que todavía NO existe: al terminar algo, se quita de aquí y se cuenta en el recorrido.
const PENDIENTES = [
  { titulo: "WhatsApp", texto: "El mismo recorrido, en la app que las tiendas ya usan." },
  { titulo: "Alta de proveedores en línea", texto: "Que cada proveedor se registre y conecte su cuenta sin ayuda del equipo." },
  { titulo: "Historial e inventario", texto: "Lo que cada tienda pidió, recibió y le faltó, en un solo lugar." },
  { titulo: "Recordatorio para volver a pedir", texto: "Avisar al proveedor qué pide más cada tienda, para ofrecérselo antes de que se acabe." },
  { titulo: "Reporte de faltantes", texto: "Qué productos faltan o se dañan más, por ruta y por semana." },
  { titulo: "Factura correcta a la primera", texto: "Al confirmarse el pago, emitir la factura por lo que de verdad llegó, sin notas de crédito por faltantes." },
] as const;

export function Sigue() {
  return (
    <Revelar as="section" id="lo-que-sigue" className="seccion" aria-labelledby="t-sigue">
      <h2 id="t-sigue">Lo que sigue</h2>
      <p className="intro">Hoy funciona en Telegram, con botones o con palabras, y cobra por CoDi. Esto es lo que queremos agregar.</p>
      <Escalonar as="ul" className="sigue">
        {PENDIENTES.map((p) => (
          <Hijo as="li" key={p.titulo}>
            <h3>{p.titulo}</h3>
            <p>{p.texto}</p>
          </Hijo>
        ))}
      </Escalonar>
    </Revelar>
  );
}
