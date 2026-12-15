import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

// La animación cambia el DOM en cada cuadro y waitFor revisa en cada cambio: getByText arma un
// error con todo el árbol cada vez y vuelve lenta la prueba. Comparar texto es barato.
const esperarTotal = (texto: string) =>
  waitFor(() => { if (!document.body.textContent?.includes(texto)) throw new Error(`Falta: ${texto}`); }, { timeout: 4000 });

describe("Recorrido", () => {
  it("el paso activo sigue al bloque que cruza la línea media", () => {
    simularAncho(true);
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.getByRole("link", { name: "Paso 1: Llega" })).toHaveAttribute("aria-current", "step");

    act(() => fijarVisible(bloque(2), true));
    expect(screen.getByRole("link", { name: "Paso 2: Faltante" })).toHaveAttribute("aria-current", "step");
    expect(screen.getByRole("link", { name: "Paso 1: Llega" })).not.toHaveAttribute("aria-current");
    expect(aviso()).toHaveTextContent("Paso 2 de 6: Marca lo que faltó");
  });

  it("los 6 títulos y el mensaje del repartidor existen sin simular scroll", () => {
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(6);
    expect(screen.getByText("Faltaron 2 refrescos y una galleta rota")).toBeInTheDocument();
  });

  it("el total no baja hasta que el paso 4 se ve, y con precios reales llega a $2,250", async () => {
    fijarVisibilidadPorDefecto(false);
    const u = userEvent.setup();
    render(<Recorrido />);
    const total = () => screen.getByText("A cobrar").nextElementSibling;
    expect(total()).toHaveTextContent("$0.19");
    expect(screen.queryByText("Total a cobrar: $0.16")).not.toBeInTheDocument();

    act(() => fijarVisible(bloque(4).querySelector(".paso-vista")!, true));
    await esperarTotal("Total a cobrar: $0.16");

    await u.click(screen.getByRole("switch", { name: /precios reales/ }));
    expect(screen.getByText("Pedido original").nextElementSibling).toHaveTextContent("$2,730");
    await esperarTotal("Total a cobrar: $2,250");
  }, 10_000);

  it("en escritorio la tabla del paso 4 no existe hasta que está activo y entonces el total baja a $0.16", async () => {
    simularAncho(true);
    fijarVisibilidadPorDefecto(false);
    render(<Recorrido />);
    expect(screen.queryByText("A cobrar")).not.toBeInTheDocument();
    act(() => fijarVisible(bloque(4), true));
    expect(screen.getByText("A cobrar").nextElementSibling).toHaveTextContent("$0.19");
    await esperarTotal("Total a cobrar: $0.16");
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
    expect(screen.queryAllByText("Faltaron 2 refrescos y una galleta rota")).toHaveLength(0);

    act(() => fijarVisible(bloque(2), true));
    expect(screen.getAllByText("Faltaron 2 refrescos y una galleta rota")).toHaveLength(1);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(6);
    expect(aviso()).toHaveTextContent("Paso 2 de 6");
  });
});

describe("Cómo viaja el cobro", () => {
  it("cada paso dice qué pasa y dónde está el dinero", async () => {
    const u = userEvent.setup();
    render(<Conexion />);
    expect(screen.getByRole("heading", { name: "Cómo viaja el cobro" })).toBeInTheDocument();
    expect(screen.getByText("En la cuenta de la tienda")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Paso 6: Aviso de pago" }));
    expect(screen.getByRole("button", { name: "Paso 6: Aviso de pago" })).toHaveAttribute("aria-current", "step");
    expect(screen.getByText(/consulta a Pey cada minuto/)).toBeInTheDocument();
    expect(screen.getByText("En la cuenta del proveedor")).toBeInTheDocument();
  });

  it("avanza sola, se detiene en el último paso y elegir uno la pausa", async () => {
    vi.useFakeTimers();
    try {
      render(<Conexion />);
      await act(async () => {});
      expect(screen.getByText("Paso 1 de 7")).toBeInTheDocument();
      const puntos = within(screen.getByRole("list", { name: "Pasos del cobro" })).getAllByRole("listitem");
      for (let i = 0; i < 8; i++) await act(async () => { vi.advanceTimersByTime(6500); });
      expect(screen.getByText("Paso 7 de 7")).toBeInTheDocument();
      expect(puntos.filter((p) => p.hasAttribute("data-hecho"))).toHaveLength(6);
      fireEvent.click(screen.getByRole("button", { name: "Ver otra vez" }));
      expect(screen.getByText("Paso 1 de 7")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
      await act(async () => { vi.advanceTimersByTime(20000); });
      expect(screen.getByText("Paso 2 de 7")).toBeInTheDocument();
    } finally { vi.useRealTimers(); }
  });

  it("el botón de velocidad acorta cada paso", async () => {
    vi.useFakeTimers();
    try {
      render(<Conexion />);
      await act(async () => {});
      fireEvent.click(screen.getByRole("button", { name: "Velocidad 1×" }));
      fireEvent.click(screen.getByRole("button", { name: "Velocidad 1.5×" }));
      expect(screen.getByRole("button", { name: "Velocidad 2×" })).toBeInTheDocument();
      await act(async () => { vi.advanceTimersByTime(3300); });
      expect(screen.getByText("Paso 2 de 7")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Velocidad 2×" }));
      expect(screen.getByRole("button", { name: "Velocidad 1×" })).toBeInTheDocument();
    } finally { vi.useRealTimers(); }
  });
});
