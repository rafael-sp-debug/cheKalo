import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { Comprobante, claveDeRuta } from "../components/Comprobante";

afterEach(() => vi.unstubAllGlobals());

const URL = "/api/publico/comprobante/abc-123";
const COMPLETO = {
  proveedor: "cheKalo demo", folio: "Demo", es_demo: true,
  lineas: [
    { articulo: "Refresco", pedido: 10, llego: 8, faltante: 2, danada: 0, importe_centavos: 8 },
    { articulo: "Galleta", pedido: 3, llego: 2, faltante: 0, danada: 1, importe_centavos: 6 },
  ],
  pedido_centavos: 19, pagado_centavos: 16, pagado_en: 1800000005, clave_rastreo: "0192191042",
};

type Respuesta = { estado?: number; json?: () => Promise<unknown> };
function responder(...respuestas: Respuesta[]) {
  const pedidas: string[] = [];
  vi.stubGlobal("fetch", (url: string) => {
    pedidas.push(url);
    const r = respuestas[Math.min(pedidas.length - 1, respuestas.length - 1)];
    const estado = r.estado ?? 200;
    return Promise.resolve({ ok: estado < 400, status: estado, json: r.json ?? (() => Promise.resolve(COMPLETO)) });
  });
  return pedidas;
}

describe("Comprobante", () => {
  it("muestra el ticket completo", async () => {
    const pedidas = responder({});
    render(<Comprobante clave="abc-123" />);
    expect(await screen.findByRole("heading", { name: "Comprobante de pago" })).toBeInTheDocument();
    expect(pedidas).toEqual([URL]);
    expect(screen.getByText("cheKalo demo")).toBeInTheDocument();
    expect(screen.getByText(/pagado con centavos reales/)).toBeInTheDocument();
    expect(screen.getByText("faltaron 2")).toBeInTheDocument();
    expect(screen.getByText("1 dañada")).toBeInTheDocument();
    expect(screen.getByText("Total del pedido").nextSibling).toHaveTextContent("$0.19");
    expect(screen.getByText("Total pagado").nextSibling).toHaveTextContent("$0.16");
    expect(screen.getByText("0192191042")).toBeInTheDocument();
    expect(screen.getByText(/Ciudad de México/)).toBeInTheDocument();
    expect(screen.getByText("Este comprobante no es una factura.")).toBeInTheDocument();
    expect(document.title).toBe("Comprobante de pago · cheKalo");
  });

  it("sin clave de rastreo no aparece esa línea ni el total repetido", async () => {
    responder({ json: () => Promise.resolve({ ...COMPLETO, clave_rastreo: null, pedido_centavos: 16, es_demo: false }) });
    render(<Comprobante clave="abc-123" />);
    await screen.findByText("Total pagado");
    expect(screen.queryByText("Clave de rastreo")).not.toBeInTheDocument();
    expect(screen.queryByText("Total del pedido")).not.toBeInTheDocument();
    expect(screen.queryByText(/Pedido de prueba/)).not.toBeInTheDocument();
    expect(screen.getByText(COMPLETO.folio)).toBeInTheDocument();
  });

  it("un 404 muestra el error", async () => {
    responder({ estado: 404 });
    render(<Comprobante clave="abc-123" />);
    expect(await screen.findByText("No pudimos mostrar este comprobante. Revisa el enlace o intenta de nuevo.")).toBeInTheDocument();
  });

  it("el reintento vuelve a pedir y muestra el comprobante", async () => {
    const pedidas = responder({ estado: 500 }, {});
    render(<Comprobante clave="abc-123" />);
    await userEvent.click(await screen.findByRole("button", { name: "Intentar de nuevo" }));
    expect(await screen.findByRole("heading", { name: "Comprobante de pago" })).toBeInTheDocument();
    expect(pedidas).toHaveLength(2);
  });

  it("un JSON mal formado muestra el error", async () => {
    responder({ json: () => Promise.resolve({ ...COMPLETO, lineas: "no es lista" }) });
    render(<Comprobante clave="abc-123" />);
    expect(await screen.findByText(/No pudimos mostrar este comprobante/)).toBeInTheDocument();
  });

  it("codifica la clave al armar la URL", async () => {
    const pedidas = responder({ estado: 404 });
    render(<Comprobante clave="a/b?c" />);
    await screen.findByRole("button");
    expect(pedidas).toEqual(["/api/publico/comprobante/a%2Fb%3Fc"]);
  });
});

describe("ruta", () => {
  it("solo /comprobante/{clave} es un comprobante", () => {
    expect(claveDeRuta("/comprobante/abc-123")).toBe("abc-123");
    expect(claveDeRuta("/comprobante/abc-123/")).toBe("abc-123");
    expect(claveDeRuta("/comprobante/a%2Fb")).toBe("a/b");
    expect(claveDeRuta("/")).toBeNull();
    expect(claveDeRuta("/comprobante")).toBeNull();
    expect(claveDeRuta("/comprobante/a/b")).toBeNull();
  });

  it("en / sigue la portada", () => {
    vi.stubGlobal("fetch", () => Promise.reject(new Error("sin red")));
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    render(<App />);
    expect(screen.getByRole("heading", { level: 1, name: "Se cobra lo que llegó" })).toBeInTheDocument();
    error.mockRestore();
  });
});
