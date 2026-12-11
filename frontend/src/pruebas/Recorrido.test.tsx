import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { Recorrido } from "../components/Recorrido";

describe("Recorrido", () => {
  it("avanza y retrocede, y avisa el paso", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    expect(screen.getByRole("heading", { name: "El repartidor llega con el pedido" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Paso 1: Llega" })).toHaveAttribute("aria-current", "step");

    await u.click(screen.getByRole("button", { name: "Siguiente" }));
    expect(screen.getByRole("heading", { name: "Cuenta lo que faltó, con sus palabras" })).toBeInTheDocument();
    expect(screen.getByText("faltaron 2 refrescos y 1 galleta llegó rota")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Paso 2 de 7: Cuenta lo que faltó");

    await u.click(screen.getByRole("button", { name: "Anterior" }));
    expect(screen.getByRole("button", { name: "Paso 1: Llega" })).toHaveAttribute("aria-current", "step");
  });

  it("no retrocede del primer paso y vuelve al inicio desde el último", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    await u.click(screen.getByRole("button", { name: "Anterior" }));
    expect(screen.getByRole("button", { name: "Paso 1: Llega" })).toHaveAttribute("aria-current", "step");
    await u.click(screen.getByRole("button", { name: "Paso 7: Pagado" }));
    await u.click(screen.getByRole("button", { name: "Volver al paso 1" }));
    expect(screen.getByRole("button", { name: "Paso 1: Llega" })).toHaveAttribute("aria-current", "step");
  });

  it("se mueve con las flechas del teclado", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    screen.getByRole("button", { name: "Paso 1: Llega" }).focus();
    await u.keyboard("{ArrowRight}{ArrowRight}");
    expect(screen.getByRole("button", { name: "Paso 3: Evidencia" })).toHaveAttribute("aria-current", "step");
    expect(screen.getByRole("button", { name: "Paso 3: Evidencia" })).toHaveFocus();
    await u.keyboard("{End}");
    expect(screen.getByRole("button", { name: "Paso 7: Pagado" })).toHaveAttribute("aria-current", "step");
  });

  it("ArrowDown, ArrowUp y Home también mueven el paso", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    screen.getByRole("button", { name: "Paso 1: Llega" }).focus();
    await u.keyboard("{ArrowDown}");
    expect(screen.getByRole("button", { name: "Paso 2: Faltante" })).toHaveFocus();
    await u.keyboard("{ArrowDown}{ArrowUp}");
    expect(screen.getByRole("button", { name: "Paso 2: Faltante" })).toHaveAttribute("aria-current", "step");
    await u.keyboard("{End}{Home}");
    expect(screen.getByRole("button", { name: "Paso 1: Llega" })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Paso 1: Llega" })).toHaveAttribute("aria-current", "step");
  });

  it("al aprobar en el celular el foco pasa al resultado, no al body", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    await u.click(screen.getByRole("button", { name: "Paso 5: Cobro" }));
    const estado = screen.getAllByRole("status").find((e) => e.classList.contains("celular-ok"))!;
    expect(estado).toBeEmptyDOMElement();
    await u.click(screen.getByRole("button", { name: "Aprobar" }));
    expect(estado).toHaveTextContent("Aprobado. Pey avisa a cheKalo del pago.");
    expect(estado).toHaveFocus();
    expect(document.body).not.toHaveFocus();
  });

  it("el total baja animado a $0.16 y el interruptor muestra $2,730 → $2,250", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    await u.click(screen.getByRole("button", { name: "Paso 4: Ajuste" }));
    expect(screen.getByText("Pedido original").nextElementSibling).toHaveTextContent("$0.19");
    await waitFor(() => expect(screen.getByText("Total a cobrar: $0.16")).toBeInTheDocument(), { timeout: 3000 });

    await u.click(screen.getByRole("switch", { name: /precios reales/ }));
    expect(screen.getByText("Pedido original").nextElementSibling).toHaveTextContent("$2,730");
    await waitFor(() => expect(screen.getByText("Total a cobrar: $2,250")).toBeInTheDocument(), { timeout: 3000 });
  });

  it("el diagrama explica el nodo que se toca", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    await u.click(screen.getByRole("button", { name: "Paso 6: Conexión" }));
    await u.click(screen.getByRole("button", { name: /Aviso de pago/ }));
    expect(screen.getByRole("button", { name: /Aviso de pago/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/consulta a Pey cada minuto/)).toBeInTheDocument();
  });
});
