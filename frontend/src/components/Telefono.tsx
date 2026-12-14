import type { ReactNode } from "react";

/** Marco de teléfono genérico (no imita ninguna marca). La barra de estado es decorativa. */
export function Telefono({ etiqueta, cabecera, children, className }: {
  etiqueta: string;
  cabecera?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`telefono${className ? ` ${className}` : ""}`} role="group" aria-label={etiqueta}>
      <div className="telefono-pantalla">
        <div className="telefono-estado" aria-hidden="true">
          <span>9:41</span>
          <span className="telefono-isla" />
          <span className="telefono-bateria"><i /></span>
        </div>
        {cabecera && <div className="telefono-cabecera">{cabecera}</div>}
        <div className="telefono-contenido">{children}</div>
      </div>
    </div>
  );
}

/** Cabecera de conversación: avatar con iniciales, nombre y una línea de apoyo. */
export function CabeceraChat({ nombre, detalle }: { nombre: string; detalle: string }) {
  return (
    <>
      <span className="avatar" aria-hidden="true">cK</span>
      <span className="cabecera-chat">
        <strong>{nombre}</strong>
        <small>{detalle}</small>
      </span>
    </>
  );
}
