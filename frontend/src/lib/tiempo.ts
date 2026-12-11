const formato = new Intl.RelativeTimeFormat("es-MX", { numeric: "auto" });

const UNIDADES: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86400],
  ["hour", 3600],
  ["minute", 60],
];

// creadoEn viene en segundos de época, como lo guarda la base.
export function hace(creadoEn: number, ahoraMs: number = Date.now()): string {
  const diferencia = Math.round(creadoEn - ahoraMs / 1000);
  if (Math.abs(diferencia) < 60) return "hace un momento";
  for (const [unidad, segundos] of UNIDADES) {
    if (Math.abs(diferencia) >= segundos) {
      return formato.format(Math.trunc(diferencia / segundos), unidad);
    }
  }
  return "hace un momento";
}
