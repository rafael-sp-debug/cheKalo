import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Conexion } from "../components/Conexion";
import { Recorrido } from "../components/Recorrido";
import { fijarVisible, fijarVisibilidadPorDefecto } from "./observador";

afterEach(() => vi.unstubAllGlobals());

const bloque = (n: number) => document.getElementById(`paso-${n}`)!;
const aviso = () => screen.getAllByRole("status").find((e) => e.textContent?.startsWith("Paso "))!;

// jsdom 31 trae matchMedia y da `true` a cualquier min-width: se fija el ancho a mano y el movimiento reducido en falso.
function simularAncho(escritorio: boolean) {
  vi.stubGlobal("matchMedia", (consulta: string) => ({
    matches: escritorio && consulta.includes("min-width"), media: consulta,
    addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {},
  }));
}
beforeEach(() => simularAncho(false));

describe("Recorrido", () => {
  it("el paso activo sigue al bloque que cruza la línea media", () => {
    simularAncho(true);
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.getByRole("link", { name: "Paso 1: Llega" })).toHaveAttribute("aria-current", "step");

    act(() => fijarVisible(bloque(2), true));
    expect(screen.getByRole("link", { name: "Paso 2: Faltante" })).toHaveAttribute("aria-current", "step");
    expect(screen.getByRole("link", { name: "Paso 1: Llega" })).not.toHaveAttribute("aria-current");
    expect(aviso()).toHaveTextContent("Paso 2 de 6: Cuenta lo que faltó, con sus palabras");
  });

  it("los 6 títulos y el mensaje del repartidor existen sin simular scroll", () => {
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(6);
    expect(screen.getByText("faltaron 2 refrescos y 1 galleta llegó rota")).toBeInTheDocument();
  });

  it("el total no baja hasta que el paso 4 se ve, y con precios reales llega a $2,250", async () => {
    fijarVisibilidadPorDefecto(false);
    const u = userEvent.setup();
    render(<Recorrido />);
    const total = () => screen.getByText("A cobrar").nextElementSibling;
    expect(total()).toHaveTextContent("$0.19");
    expect(screen.queryByText("Total a cobrar: $0.16")).not.toBeInTheDocument();

    act(() => fijarVisible(bloque(4).querySelector(".paso-vista")!, true));
    await waitFor(() => expect(screen.getByText("Total a cobrar: $0.16")).toBeInTheDocument(), { timeout: 3000 });

    await u.click(screen.getByRole("switch", { name: /precios reales/ }));
    expect(screen.getByText("Pedido original").nextElementSibling).toHaveTextContent("$2,730");
    await waitFor(() => expect(screen.getByText("Total a cobrar: $2,250")).toBeInTheDocument(), { timeout: 3000 });
  });

  it("en escritorio la tabla del paso 4 no existe hasta que está activo y entonces el total baja a $0.16", async () => {
    simularAncho(true);
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.queryByText("A cobrar")).not.toBeInTheDocument();
    act(() => fijarVisible(bloque(4), true));
    expect(screen.getByText("A cobrar").nextElementSibling).toHaveTextContent("$0.19");
    await waitFor(() => expect(screen.getByText("Total a cobrar: $0.16")).toBeInTheDocument(), { timeout: 3000 });
  });

  it("en móvil la barra es un índice de enlaces sin paso activo", () => {
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.getAllByRole("link", { name: /^Paso \d/ })).toHaveLength(6);
    for (const a of screen.getAllByRole("link", { name: /^Paso \d/ })) expect(a).not.toHaveAttribute("aria-current");
  });

  it("al aprobar en el celular el foco pasa al resultado, no al body", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    const estado = screen.getAllByRole("status").find((e) => e.classList.contains("celular-ok"))!;
    expect(estado).toBeEmptyDOMElement();
    await u.click(screen.getByRole("button", { name: "Aprobar" }));
    expect(estado).toHaveTextContent("Aprobado. Pey avisa a cheKalo del pago.");
    expect(estado).toHaveFocus();
    expect(document.body).not.toHaveFocus();
  });

  it("al activar un enlace de la barra el foco pasa al título del paso", async () => {
    const u = userEvent.setup();
    render(<Recorrido />);
    await u.click(screen.getByRole("link", { name: "Paso 3: Evidencia" }));
    expect(screen.getByRole("heading", { name: "La foto queda como evidencia" })).toHaveFocus();
  });

  it("en escritorio hay una sola barra de pasos y una sola copia del chat", () => {
    simularAncho(true);
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.getAllByRole("list", { name: "Pasos del recorrido" })).toHaveLength(1);
    expect(screen.queryAllByText("faltaron 2 refrescos y 1 galleta llegó rota")).toHaveLength(0);

    act(() => fijarVisible(bloque(2), true));
    expect(screen.getAllByText("faltaron 2 refrescos y 1 galleta llegó rota")).toHaveLength(1);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(6);
    expect(aviso()).toHaveTextContent("Paso 2 de 6");
  });
});

describe("Cómo viaja el cobro", () => {
  it("el diagrama explica el nodo que se toca", async () => {
    const u = userEvent.setup();
    render(<Conexion />);
    expect(screen.getByRole("heading", { name: "Cómo viaja el cobro" })).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: /Aviso de pago/ }));
    expect(screen.getByRole("button", { name: /Aviso de pago/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/consulta a Pey cada minuto/)).toBeInTheDocument();
  });
});
