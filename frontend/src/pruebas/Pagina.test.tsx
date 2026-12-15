import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { leerPedidos } from "../lib/api";
import { App } from "../App";
import { simularRed } from "./red";
import { fijarVisibilidadPorDefecto } from "./observador";

afterEach(() => vi.unstubAllGlobals());

const SIN_PEDIDOS = { "/api/publico/pedidos-demo": { json: [] } };

describe("Pruébalo tú", () => {
  it("muestra el botón al bot solo si hay bot_usuario", async () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: "chekalo_bot", video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    const enlace = await screen.findByRole("link", { name: /Abrir la demo en Telegram/ });
    expect(enlace).toHaveAttribute("href", "https://t.me/chekalo_bot?start=demo");
    expect(screen.queryByText(/se activa pronto/)).not.toBeInTheDocument();
  });

  it("sin bot_usuario dice que se activa pronto y no hay enlace", async () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    expect(await screen.findByText("La demo en Telegram se activa pronto.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Telegram/ })).not.toBeInTheDocument();
  });

  it("descarta un bot_usuario con caracteres raros en vez de armar el enlace", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    simularRed({ "/api/publico/config": { json: { bot_usuario: "x/../y", video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    expect(await screen.findByText("La demo en Telegram se activa pronto.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Telegram/ })).not.toBeInTheDocument();
    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });

  it("acepta un bot_usuario con @ inicial", async () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: "@chekalo_bot", video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    expect(await screen.findByRole("link", { name: /Abrir la demo/ })).toHaveAttribute("href", "https://t.me/chekalo_bot?start=demo");
  });

  it("un video inválido no tumba el botón del bot", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    simularRed({ "/api/publico/config": { json: { bot_usuario: "chekalo_bot", video_url: "http://inseguro.example/v" } }, ...SIN_PEDIDOS });
    render(<App />);
    expect(await screen.findByRole("link", { name: /Abrir la demo en Telegram/ })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Nadie pagó los refrescos/ })).not.toBeInTheDocument();
    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });

  it("un bot inválido no tumba el video", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    simularRed({ "/api/publico/config": { json: { bot_usuario: "x/../y", video_url: "https://youtu.be/dQw4w9WgXcQ" } }, ...SIN_PEDIDOS });
    render(<App />);
    expect(await screen.findByRole("button", { name: /Ver el video/ })).toBeInTheDocument();
    expect(screen.getByText(/se activa pronto/)).toBeInTheDocument();
    error.mockRestore();
  });
});

describe("Video", () => {
  it("no aparece sin video_url", async () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    await screen.findByText(/se activa pronto/);
    expect(screen.queryByRole("heading", { name: /Nadie pagó los refrescos/ })).not.toBeInTheDocument();
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("incrusta YouTube con youtube-nocookie solo tras el clic", async () => {
    simularRed({
      "/api/publico/config": { json: { bot_usuario: null, video_url: "https://youtu.be/dQw4w9WgXcQ" } },
      ...SIN_PEDIDOS,
    });
    render(<App />);
    const u = userEvent.setup();
    const boton = await screen.findByRole("button", { name: /Ver el video.*se carga desde YouTube/ });
    expect(document.querySelector("iframe")).toBeNull();
    await u.click(boton);
    const marco = screen.getByTitle("Video de cheKalo");
    expect(marco).toHaveAttribute("src", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?autoplay=1");
    expect(marco).toHaveFocus();
  });

  it("deja un enlace si no es YouTube", async () => {
    simularRed({
      "/api/publico/config": { json: { bot_usuario: null, video_url: "https://videos.example.com/demo.mp4" } },
      ...SIN_PEDIDOS,
    });
    render(<App />);
    expect(await screen.findByRole("link", { name: /Ver el video/ })).toHaveAttribute("href", "https://videos.example.com/demo.mp4");
    expect(document.querySelector("iframe")).toBeNull();
  });
});

describe("Últimos pedidos", () => {
  const config = { "/api/publico/config": { json: { bot_usuario: null, video_url: null } } };

  it("muestra la carga y luego los pedidos", async () => {
    const ahora = Math.floor(Date.now() / 1000);
    simularRed({
      ...config,
      "/api/publico/pedidos-demo": {
        json: [
          { estado: "PAGADO", pedido_centavos: 19, entregado_centavos: 16, pagado: true, creado_en: ahora - 3 * 3600 },
          { estado: "PENDIENTE", pedido_centavos: 19, entregado_centavos: null, pagado: false, creado_en: ahora - 120 },
        ],
      },
    });
    render(<App />);
    expect(screen.getByText("Cargando pedidos…")).toBeInTheDocument();
    // El recorrido también muestra $0.16: se busca solo dentro de la lista de pedidos.
    const lista = within(document.getElementById("pedidos")!);
    expect(await lista.findByText("$0.16")).toBeInTheDocument();
    expect(screen.getByText("✓ Pagado")).toBeInTheDocument();
    expect(screen.getByText("sin ajustar")).toBeInTheDocument();
    expect(screen.getByText("hace 3 horas")).toBeInTheDocument();
    expect(screen.getByText("hace 2 minutos")).toBeInTheDocument();
  });

  it("muestra el vacío", async () => {
    simularRed({ ...config, ...SIN_PEDIDOS });
    render(<App />);
    expect(await screen.findByText(/Todavía no hay pedidos de prueba/)).toBeInTheDocument();
  });

  it("muestra el error y reintenta", async () => {
    const u = userEvent.setup();
    simularRed({ ...config, "/api/publico/pedidos-demo": { estado: 500 } });
    render(<App />);
    expect(await screen.findByText(/No pudimos cargar los pedidos \(El servidor respondió 500\)/)).toBeInTheDocument();
    simularRed({ ...config, ...SIN_PEDIDOS });
    await u.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText(/Todavía no hay pedidos de prueba/)).toBeInTheDocument();
  });

  it("un pedido con campos inválidos hace fallar la lista entera, sin mostrar datos a medias", async () => {
    const buenoPedido = { estado: "PAGADO", pedido_centavos: 19, entregado_centavos: 16, pagado: true, creado_en: 1 };
    for (const malo of [
      { ...buenoPedido, pedido_centavos: "19" },
      { ...buenoPedido, pagado: "si" },
      { ...buenoPedido, entregado_centavos: 1.5 },
      { ...buenoPedido, creado_en: null },
    ]) {
      expect(() => leerPedidos([buenoPedido, malo])).toThrow();
    }
    expect(leerPedidos([buenoPedido])).toHaveLength(1);
  });

  it("trata una respuesta mal formada como error", async () => {
    simularRed({ ...config, "/api/publico/pedidos-demo": { json: { no: "es lista" } } });
    render(<App />);
    expect(await screen.findByText(/La lista de pedidos no es una lista/)).toBeInTheDocument();
  });
});

describe("Revelado al deslizar", () => {
  it("el contenido está en el DOM y es accesible por rol aunque el revelado nunca dispare", async () => {
    fijarVisibilidadPorDefecto(false);
    simularRed({
      "/api/publico/config": { json: { bot_usuario: "chekalo_bot", video_url: null } },
      "/api/publico/pedidos-demo": { estado: 500 },
    });
    render(<App />);
    expect(await screen.findByRole("link", { name: /Abrir la demo en Telegram/ })).toBeInTheDocument();
    expect(await screen.findByText(/No pudimos cargar los pedidos/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });
});

describe("Estructura", () => {
  it("\"Cómo viaja el cobro\" es su propia sección, justo después del recorrido", () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    const conexion = document.getElementById("conexion")!;
    expect(conexion.previousElementSibling).toBe(document.getElementById("como-funciona"));
    expect(screen.getByRole("heading", { level: 2, name: "Cómo viaja el cobro" })).toBeInTheDocument();
  });
});

describe("Teclado", () => {
  it("el primer enfocable es Saltar al contenido y apunta a #contenido", async () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    await screen.findByText(/se activa pronto/);
    await userEvent.setup().tab();
    const saltar = screen.getByRole("link", { name: "Saltar al contenido" });
    expect(saltar).toHaveFocus();
    expect(saltar).toHaveAttribute("href", "#contenido");
    expect(document.getElementById("contenido")).not.toBeNull();
  });
});

describe("Lo que sigue", () => {
  it("separa lo que falta de lo que ya funciona", () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    const seccion = screen.getByRole("region", { name: "Lo que sigue" });
    expect(within(seccion).getByText(/Hoy funciona en Telegram, con botones o con palabras/)).toBeInTheDocument();
    expect(within(seccion).getAllByRole("listitem")).toHaveLength(5);
  });
});

describe("Código", () => {
  it("enlaza al repositorio y cada archivo, que dice qué hace", () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    const seccion = within(screen.getByRole("region", { name: "El código está aquí" }));
    const repo = "https://github.com/rafael-sp-debug/cheKalo";
    expect(seccion.getByRole("link", { name: /Ver el código en GitHub/ })).toHaveAttribute("href", repo);
    expect(seccion.getByRole("link", { name: /Hace la cuenta.*calculo\.py/ })).toHaveAttribute("href", `${repo}/blob/main/chekalo/pedidos/calculo.py`);
    expect(seccion.getAllByRole("link")).toHaveLength(7);
  });
});

describe("Comandos del bot", () => {
  it("lista los siete comandos dentro de Pruébalo tú", () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    render(<App />);
    const seccion = screen.getByRole("region", { name: "Pruébalo tú" });
    expect(within(seccion).getByRole("heading", { name: "Comandos del bot" })).toBeInTheDocument();
    expect([...seccion.querySelectorAll(".comando strong")].map((t) => t.textContent)).toEqual(
      ["/demo", "/pedidos", "/entregas", "/resumen", "/ayuda", "/invitar", "/cancelar"]);
  });

  // Ancho simulado: solo responde que sí a las consultas de ancho si `ancha`.
  const pantalla = (ancha: boolean) => vi.stubGlobal("matchMedia", (consulta: string) => ({
    matches: ancha && consulta.includes("min-width"), media: consulta, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {},
  }));

  it("en pantalla ancha el teléfono invita a tocar y luego cambia con cada comando", async () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    pantalla(true);
    render(<App />);
    const u = userEvent.setup();
    const ejemplo = within(screen.getByRole("group", { name: "Ejemplo de la respuesta del bot" }));
    expect(ejemplo.getByText(/Toca un comando/)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: /^\/invitar/ }));
    expect(ejemplo.getByText(/Manda este enlace a tu repartidor/)).toBeInTheDocument();
    expect(ejemplo.queryByText(/Toca un comando/)).toBeNull();
  });

  it("en el teléfono despliega la respuesta de un comando a la vez y la cierra al tocarlo de nuevo", async () => {
    simularRed({ "/api/publico/config": { json: { bot_usuario: null, video_url: null } }, ...SIN_PEDIDOS });
    vi.stubGlobal("scrollBy", vi.fn());
    pantalla(false);
    render(<App />);
    const u = userEvent.setup();
    const ejemplo = () => screen.queryByRole("group", { name: "Ejemplo de la respuesta del bot" });
    expect(ejemplo()).toBeNull();
    const resumen = screen.getByRole("button", { name: /^\/resumen/ });
    await u.click(resumen);
    expect(resumen).toHaveAttribute("aria-expanded", "true");
    expect(within(ejemplo()!).getByText("Cobrado hoy: $0.16 (1 pedido)")).toBeInTheDocument();
    const cancelar = screen.getByRole("button", { name: /^\/cancelar/ });
    await u.click(cancelar);
    expect(resumen).toHaveAttribute("aria-expanded", "false");
    expect(within(ejemplo()!).getByText("Pedido cancelado.")).toBeInTheDocument();
    await u.click(cancelar);
    expect(ejemplo()).toBeNull();
  });
});
