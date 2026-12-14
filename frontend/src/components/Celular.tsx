import { useEffect, useRef, useState } from "react";
import { dinero } from "../lib/dinero";
import { totalEntregado, type Ejemplo } from "../lib/ejemplo";
import { Telefono } from "./Telefono";

export function Celular({ ejemplo }: { ejemplo: Ejemplo }) {
  const [aprobado, setAprobado] = useState(false);
  const resultado = useRef<HTMLParagraphElement>(null);
  const [r, a, g] = ejemplo.lineas;
  // El botón desaparece al aprobar: el foco pasa al resultado para no caer en body.
  useEffect(() => {
    if (aprobado) resultado.current?.focus();
  }, [aprobado]);

  return (
    <div className="celular-caja">
      <Telefono className="celular" etiqueta="Maqueta de la pantalla de un banco" cabecera={<strong className="celular-barra">Mi banco <span>(maqueta)</span></strong>}>
        <div className="celular-cuerpo">
          <p className="celular-aviso">Solicitud de cobro CoDi</p>
          <p className="celular-monto num">{dinero(totalEntregado(ejemplo))}</p>
          <dl>
            <dt>Concepto</dt>
            <dd>Pedido de ejemplo: {r.entregado} refrescos, {a.entregado} aguas, {g.entregado} galletas</dd>
            <dt>Para</dt>
            <dd>Cuenta del proveedor<br /><small>Ejemplo; en la demo, el proveedor es el equipo</small></dd>
          </dl>
          {!aprobado && (
            <button type="button" className="boton primario ancho" onClick={() => setAprobado(true)}>Aprobar</button>
          )}
          <p className="celular-ok" role="status" tabIndex={-1} ref={resultado}>
            {aprobado ? "Aprobado. Pey avisa a cheKalo del pago." : ""}
          </p>
        </div>
      </Telefono>
      <p className="nota-chat">
        Pantalla genérica, no es de ningún banco. CoDi no hace cargos automáticos: la tienda aprueba cada pago.
      </p>
    </div>
  );
}
