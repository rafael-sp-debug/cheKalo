export type Modo = "demo" | "real";

export interface Linea {
  clave: string;
  nombre: string;
  pedido: number;
  entregado: number;
  precioCentavos: number;
}

export interface Ejemplo {
  modo: Modo;
  lineas: Linea[];
  // Paso de la animación del total: un centavo en demo, un peso en el ejemplo real.
  pasoCentavos: number;
}

// Demo: 1 centavo por pieza ($0.19 → $0.16). Real: el ejemplo del README ($2,730 → $2,250).
const DEMO: Linea[] = [
  { clave: "refresco", nombre: "Refrescos", pedido: 10, entregado: 8, precioCentavos: 1 },
  { clave: "agua", nombre: "Aguas", pedido: 5, entregado: 5, precioCentavos: 1 },
  { clave: "galleta", nombre: "Galletas", pedido: 4, entregado: 3, precioCentavos: 1 },
];

const REAL: Linea[] = [
  { clave: "refresco", nombre: "Refrescos", pedido: 10, entregado: 8, precioCentavos: 18000 },
  { clave: "agua", nombre: "Aguas", pedido: 5, entregado: 5, precioCentavos: 9000 },
  { clave: "galleta", nombre: "Galletas", pedido: 4, entregado: 3, precioCentavos: 12000 },
];

export function ejemplo(modo: Modo): Ejemplo {
  return modo === "demo"
    ? { modo, lineas: DEMO, pasoCentavos: 1 }
    : { modo, lineas: REAL, pasoCentavos: 100 };
}

export const totalPedido = (e: Ejemplo): number =>
  e.lineas.reduce((suma, l) => suma + l.pedido * l.precioCentavos, 0);

export const totalEntregado = (e: Ejemplo): number =>
  e.lineas.reduce((suma, l) => suma + l.entregado * l.precioCentavos, 0);
