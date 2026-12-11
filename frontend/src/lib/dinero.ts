// Pesos enteros sin decimales ($2,730); con centavos solo si los hay ($0.19).
export function dinero(centavos: number): string {
  const pesos = Math.trunc(centavos / 100);
  const resto = centavos % 100;
  const miles = pesos.toLocaleString("es-MX");
  return resto === 0 ? `$${miles}` : `$${miles}.${String(resto).padStart(2, "0")}`;
}
