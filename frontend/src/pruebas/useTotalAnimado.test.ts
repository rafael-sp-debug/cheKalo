import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useTotalAnimado } from "../components/useTotalAnimado";

let cuadros: FrameRequestCallback[] = [];
let reloj = 0;

beforeEach(() => {
  cuadros = [];
  reloj = 0;
  vi.spyOn(performance, "now").mockImplementation(() => reloj);
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => cuadros.push(cb));
  vi.stubGlobal("cancelAnimationFrame", () => {});
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function avanzar(ms: number) {
  reloj = ms;
  const cb = cuadros.pop()!;
  act(() => cb(ms));
}

describe("useTotalAnimado", () => {
  it("pasa por valores intermedios múltiplos del paso y termina en el destino", () => {
    const { result } = renderHook(() => useTotalAnimado(19, 16, 1));
    expect(result.current).toBe(19);
    avanzar(300);
    expect(result.current).toBeGreaterThan(16);
    expect(result.current).toBeLessThan(19);
    avanzar(1200);
    expect(result.current).toBe(16);
  });

  it("respeta el paso en los valores intermedios", () => {
    const { result } = renderHook(() => useTotalAnimado(273000, 225000, 1000));
    avanzar(400);
    expect(result.current % 1000).toBe(0);
    expect(result.current).toBeLessThan(273000);
    expect(result.current).toBeGreaterThan(225000);
  });

  it("con movimiento reducido salta directo al destino sin animar", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const { result } = renderHook(() => useTotalAnimado(19, 16, 1));
    expect(result.current).toBe(16);
    expect(cuadros).toHaveLength(0);
  });

  it("con activo=false devuelve desde sin pedir cuadros y al activarse termina en hasta", () => {
    const { result, rerender } = renderHook(({ activo }) => useTotalAnimado(19, 16, 1, activo), { initialProps: { activo: false } });
    expect(result.current).toBe(19);
    expect(cuadros).toHaveLength(0);

    rerender({ activo: true });
    expect(cuadros).toHaveLength(1);
    avanzar(1200);
    expect(result.current).toBe(16);
  });
});
