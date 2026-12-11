import { describe, expect, it } from "vitest";
import { dinero } from "../lib/dinero";
import { hace } from "../lib/tiempo";
import { resolverVideo } from "../lib/video";

describe("dinero", () => {
  it("formatea centavos y pesos enteros", () => {
    expect(dinero(19)).toBe("$0.19");
    expect(dinero(16)).toBe("$0.16");
    expect(dinero(273000)).toBe("$2,730");
    expect(dinero(225000)).toBe("$2,250");
  });
});

describe("hace", () => {
  const ahora = 1_800_000_000_000;
  const seg = ahora / 1000;
  it("usa fechas relativas en español", () => {
    expect(hace(seg - 10, ahora)).toBe("hace un momento");
    expect(hace(seg - 300, ahora)).toBe("hace 5 minutos");
    expect(hace(seg - 7200, ahora)).toBe("hace 2 horas");
    expect(hace(seg - 86400, ahora)).toBe("ayer");
    expect(hace(seg - 3 * 86400, ahora)).toBe("hace 3 días");
  });
  it("cubre 30 días o más", () => {
    expect(hace(seg - 30 * 86400, ahora)).toBe("hace 30 días");
    expect(hace(seg - 90 * 86400, ahora)).toBe("hace 90 días");
  });
  it("con fechas futuras no inventa un pasado", () => {
    expect(hace(seg + 30, ahora)).toBe("hace un momento");
    expect(hace(seg + 7200, ahora)).toBe("dentro de 2 horas");
  });
});

describe("resolverVideo", () => {
  it("convierte las formas de YouTube a nocookie", () => {
    for (const url of [
      "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
      "https://youtu.be/dQw4w9WgXcQ?t=3",
      "https://www.youtube.com/embed/dQw4w9WgXcQ",
    ]) {
      expect(resolverVideo(url)).toEqual({ tipo: "youtube", incrustado: "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ" });
    }
  });
  it("rechaza lo que no es https y deja enlace lo que no es YouTube", () => {
    expect(() => resolverVideo("http://youtu.be/dQw4w9WgXcQ")).toThrow();
    expect(() => resolverVideo("javascript:alert(1)")).toThrow();
    expect(resolverVideo("https://www.youtube.com/watch?v=corto").tipo).toBe("enlace");
  });
});
