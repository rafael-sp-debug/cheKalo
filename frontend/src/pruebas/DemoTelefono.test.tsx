import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { DemoTelefono } from "../components/DemoTelefono";

const log = (quien: "repartidor" | "tienda" = "repartidor") => screen.getByRole("log", { name: `Mensajes: ${quien}` });

describe("Demo simulada en el teléfono", () => {
  it("recorre el flujo con faltantes y termina pagado por lo que llegó", async () => {
    const u = userEvent.setup();
    render(<DemoTelefono pausa={0} />);
    expect(within(log()).getByText("Total: $0.19")).toBeInTheDocument();

    await u.click(screen.getByRole("button", { name: "Hubo un problema" }));
    await u.click(screen.getByRole("button", { name: "Faltó 1 refresco" }));
    await u.click(screen.getByRole("button", { name: "Faltó 1 refresco" }));
    await u.click(screen.getByRole("button", { name: "Dañado 1 galleta" }));
    expect(screen.getByText(/A cobrar: \$0\.16/)).toBeInTheDocument();

    await u.click(screen.getByRole("button", { name: "Listo" }));
    await u.click(screen.getByRole("button", { name: "Seguir sin foto" }));
    expect(within(log()).getByText("Refrescos: 10 → 8")).toBeInTheDocument();
    expect(screen.getByText("Eres el repartidor.")).toBeInTheDocument();
    expect(within(log("tienda")).queryByRole("listitem")).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Confirmar $0.16" }));
    // El turno y los botones pasan al teléfono de la tienda.
    expect(screen.getByText("Ahora eres la tienda.")).toBeInTheDocument();
    expect(within(log("tienda")).getByText("A pagar: $0.16")).toBeInTheDocument();
    expect(within(screen.getByRole("group", { name: "Teléfono del repartidor" })).queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tienda" })).toHaveAttribute("aria-pressed", "true");
    await u.click(screen.getByRole("button", { name: "Aceptar y pagar $0.16" }));

    const banco = screen.getByRole("dialog", { name: /Cobro CoDi/ });
    expect(within(banco).getByRole("button", { name: "Aprobar" })).toHaveFocus();
    await u.click(within(banco).getByRole("button", { name: "Aprobar" }));
    expect(within(log("tienda")).getByText("Pagado: $0.16 ✓")).toBeInTheDocument();
    expect(within(log()).getByText("La tienda pagó $0.16 ✓")).toBeInTheDocument();

    // La tienda ve su comprobante, vuelve a pedir lo que faltó y los dos se califican.
    const comprobante = within(log("tienda")).getByRole("group", { name: /Comprobante de pago/ });
    expect(within(comprobante).getByText("$0.16")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Pedir lo que faltó" }));
    for (const quien of ["tienda", "repartidor"] as const) {
      expect(within(log(quien)).getByText("Refrescos: 2")).toBeInTheDocument();
      expect(within(log(quien)).getByText("Galletas: 1")).toBeInTheDocument();
    }
    expect(screen.queryByRole("button", { name: "Pedir lo que faltó" })).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Calificar la entrega" }));
    await u.click(screen.getByRole("button", { name: "5 de 5 estrellas" }));
    expect(within(log()).getByText(/calificó la entrega: ★★★★★/)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "4 de 5 estrellas" }));
    expect(within(log("tienda")).getByText(/te calificó: ★★★★☆/)).toBeInTheDocument();

    const reinicio = screen.getByRole("button", { name: "Empezar de nuevo" });
    expect(reinicio).toHaveFocus();
    await u.click(reinicio);
    expect(screen.getByRole("button", { name: "Hubo un problema" })).toBeInTheDocument();
  });

  it("con todo completo no ofrece pedir faltantes", async () => {
    const u = userEvent.setup();
    render(<DemoTelefono pausa={0} />);
    for (const n of ["Entrega completa", "Confirmar $0.19", "Aceptar y pagar $0.19", "Aprobar"]) await u.click(screen.getByRole("button", { name: n }));
    expect(screen.queryByRole("button", { name: "Pedir lo que faltó" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Calificar la entrega" })).toHaveFocus();
  });

  it("si no llegó nada, el pedido se cancela en vez de cobrar $0", async () => {
    const u = userEvent.setup();
    render(<DemoTelefono pausa={0} />);
    await u.click(screen.getByRole("button", { name: "Hubo un problema" }));
    for (const n of ["Faltó 1 refresco", "Faltó 1 agua", "Faltó 1 galleta"]) {
      const b = screen.getByRole("button", { name: n });
      for (let i = 0; i < 10; i++) await u.click(b);
    }
    await u.click(screen.getByRole("button", { name: "Listo" }));
    expect(within(log()).getByText(/quedó cancelado/)).toBeInTheDocument();
    expect(within(log("tienda")).getByText(/No se te cobra/)).toBeInTheDocument();
  });

  it("la foto del repartidor le llega a la tienda junto al desglose", async () => {
    const u = userEvent.setup();
    render(<DemoTelefono pausa={0} />);
    const foto = (quien: "repartidor" | "tienda") => within(log(quien)).queryByRole("img", { name: /caja de cartón/ });
    await u.click(screen.getByRole("button", { name: "Hubo un problema" }));
    await u.click(screen.getByRole("button", { name: "Dañado 1 galleta" }));
    await u.click(screen.getByRole("button", { name: "Listo" }));
    await u.click(screen.getByRole("button", { name: "Mandar foto" }));
    expect(foto("repartidor")).toBeInTheDocument();
    expect(foto("tienda")).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Confirmar $0.18" }));
    expect(foto("tienda")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: /Aceptar y pagar/ }));
    expect(foto("tienda")).not.toBeInTheDocument();
  });
});
