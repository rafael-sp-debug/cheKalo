// Objetos de la repisa de «Lo que sigue». Todos se paran en y=132, el borde de la tabla.
import type { ReactNode } from "react";

const Objeto = ({ children }: { children: ReactNode }) => <svg viewBox="0 0 160 132" aria-hidden="true">{children}</svg>;

export const Mensajes = () => (
  <Objeto>
    <rect x="36" y="14" width="64" height="118" rx="10" className="v-marco" />
    <rect x="41" y="24" width="54" height="99" rx="4" className="v-pantalla" />
    <rect x="46" y="34" width="32" height="13" rx="4" className="v-globo" />
    <rect x="58" y="53" width="32" height="13" rx="4" className="o-suave" />
    <rect x="46" y="72" width="38" height="20" rx="4" className="v-globo" />
    <rect x="46" y="103" width="44" height="13" rx="4" className="v-verde" />
    <path d="M90 4h44a8 8 0 0 1 8 8v24a8 8 0 0 1-8 8h-30l-12 11v-11h-2a8 8 0 0 1-8-8V12a8 8 0 0 1 8-8z" className="v-verde" />
    <path d="M94 17h36M94 29h22" className="v-trazo-claro" />
  </Objeto>
);

export const PuestoNuevo = () => (
  <Objeto>
    <rect x="26" y="54" width="108" height="78" className="v-muro-tienda" />
    <rect x="37" y="86" width="46" height="28" rx="2" className="v-vidrio" />
    <rect x="94" y="84" width="28" height="48" className="v-puerta" />
    <circle cx="116" cy="109" r="2" className="c-tapon" />
    {[0, 1, 2, 3, 4, 5].map((i) => (
      <path key={i} d={`M${20 + i * 20} 50h20v17a10 10 0 0 1-20 0z`} className={i % 2 ? "v-toldo-b" : "v-toldo-a"} />
    ))}
    {/* Letrero sin nombre: lo pone el proveedor que se da de alta */}
    <rect x="34" y="14" width="92" height="32" rx="5" className="o-letrero" />
    <path d="M80 22v16M72 30h16" className="o-mas" />
  </Objeto>
);

const BOTELLA = "M-4 0h8v15q0 5 6 10q4 4 4 10v55h-28v-55q0-6 4-10q6-5 6-10z";
export const CajaAMedias = () => (
  <Objeto>
    <rect x="18" y="58" width="124" height="60" className="c-interior" />
    {[36, 65, 95, 124].map((x, i) => (
      <g key={x} transform={`translate(${x} 28)`}>
        {i < 2 ? (
          <>
            <path d={BOTELLA} className="c-vidrio" />
            <rect x="-5.5" y="-5" width="11" height="7" className="c-tapon" />
            <rect x="-10" y="38" width="3.5" height="40" className="c-brillo" />
          </>
        ) : <path d={BOTELLA} className="o-falta" />}
      </g>
    ))}
    <path d="M12 72h136v26H12zM12 103h136v29H12z" className="c-tapa-ext" />
    <path d="M12 72h13v60H12zM135 72h13v60h-13z" className="c-lado-d" />
    <path d="M18.5 79v.1M18.5 125v.1M141.5 79v.1M141.5 125v.1" className="o-clavo" />
  </Objeto>
);

export const Reporte = () => (
  <Objeto>
    <rect x="34" y="14" width="92" height="118" rx="6" className="c-lado-i" />
    <rect x="42" y="26" width="76" height="98" className="c-papel" />
    <rect x="62" y="6" width="36" height="18" rx="4" className="v-marco" />
    <path d="M50 40h34" className="v-nota-raya" />
    <rect x="50" y="51" width="60" height="12" rx="2" className="v-toldo-a" />
    <rect x="50" y="69" width="40" height="12" rx="2" className="c-tapon" />
    <rect x="50" y="87" width="24" height="12" rx="2" className="c-vidrio" />
    <path d="M50 111h60" className="v-nota-raya" />
  </Objeto>
);

export const Factura = () => (
  <Objeto>
    <path d="M48 12l8-6 8 6 8-6 8 6 8-6 8 6 8-6 8 6v88H48z" className="c-papel" />
    <path d="M58 26h30M58 38h44M58 50h44" className="v-nota-raya" />
    <circle cx="94" cy="68" r="15" className="v-verde" />
    <path d="M87 68l5 6 9-11" className="v-trazo-claro" />
    <path d="M34 84h92a8 8 0 0 1 8 8v40H26V92a8 8 0 0 1 8-8z" className="v-marco" />
    <path d="M42 92h76" className="o-ranura" />
    <rect x="38" y="106" width="36" height="14" rx="3" className="o-suave" />
    <circle cx="104" cy="113" r="5" className="c-tapon" />
    <circle cx="119" cy="113" r="5" className="v-toldo-a" />
  </Objeto>
);
