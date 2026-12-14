import { resolverVideo } from "./video";

export interface Config {
  botUsuario: string | null;
  videoUrl: string | null;
}

export interface PedidoDemo {
  estado: string;
  pedidoCentavos: number;
  entregadoCentavos: number | null;
  pagado: boolean;
  creadoEn: number;
}

const USUARIO_BOT = /^[A-Za-z][A-Za-z0-9_]{2,31}$/;

function objeto(valor: unknown, donde: string): Record<string, unknown> {
  if (typeof valor !== "object" || valor === null || Array.isArray(valor)) {
    throw new Error(`Respuesta inesperada en ${donde}`);
  }
  return valor as Record<string, unknown>;
}

function textoOpcional(o: Record<string, unknown>, campo: string): string | null {
  const v = o[campo];
  if (v === null || v === undefined) return null;
  if (typeof v !== "string") throw new Error(`El campo ${campo} no es texto`);
  return v.trim() === "" ? null : v.trim();
}

function entero(o: Record<string, unknown>, campo: string): number {
  const v = o[campo];
  if (typeof v !== "number" || !Number.isInteger(v)) throw new Error(`El campo ${campo} no es un entero`);
  return v;
}

// Un campo opcional inválido se descarta y se registra, sin tumbar al otro.
function campoTolerante(campo: string, leer: () => string | null): string | null {
  try {
    return leer();
  } catch (error) {
    console.error(`Configuración pública: se ignora ${campo}`, error);
    return null;
  }
}

export function leerConfig(json: unknown): Config {
  const o = objeto(json, "la configuración");
  return {
    botUsuario: campoTolerante("bot_usuario", () => {
      const crudo = textoOpcional(o, "bot_usuario");
      if (crudo === null) return null;
      const bot = crudo.replace(/^@/, "");
      if (!USUARIO_BOT.test(bot)) throw new Error("no es un usuario de Telegram válido");
      return bot;
    }),
    videoUrl: campoTolerante("video_url", () => {
      const video = textoOpcional(o, "video_url");
      if (video !== null) resolverVideo(video);
      return video;
    }),
  };
}

export function leerPedidos(json: unknown): PedidoDemo[] {
  if (!Array.isArray(json)) throw new Error("La lista de pedidos no es una lista");
  return json.map((item) => {
    const o = objeto(item, "un pedido");
    if (typeof o.estado !== "string") throw new Error("El estado del pedido no es texto");
    if (typeof o.pagado !== "boolean") throw new Error("El campo pagado no es booleano");
    const entregado = o.entregado_centavos;
    if (entregado !== null && (typeof entregado !== "number" || !Number.isInteger(entregado))) {
      throw new Error("El monto entregado no es un entero");
    }
    return {
      estado: o.estado,
      pedidoCentavos: entero(o, "pedido_centavos"),
      entregadoCentavos: entregado as number | null,
      pagado: o.pagado,
      creadoEn: entero(o, "creado_en"),
    };
  });
}

export async function pedirJson<T>(url: string, leer: (json: unknown) => T, signal: AbortSignal): Promise<T> {
  let respuesta: Response;
  try {
    respuesta = await fetch(url, { signal, headers: { Accept: "application/json" } });
  } catch (e) {
    // fetch solo falla así cuando no hubo respuesta: sin red o servidor apagado.
    if (signal.aborted) throw e;
    throw new Error("sin conexión con el servidor", { cause: e });
  }
  if (!respuesta.ok) throw new Error(`El servidor respondió ${respuesta.status}`);
  return leer(await respuesta.json());
}
