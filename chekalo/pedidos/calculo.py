"""Cálculo de importes. Todo en centavos enteros."""


def importe(cantidad: int, precio_centavos: int, faltante: int = 0, danada: int = 0) -> int:
    """Lo que se cobra por un artículo: solo las piezas que llegaron bien."""
    if min(cantidad, precio_centavos, faltante, danada) < 0 or faltante + danada > cantidad:
        raise ValueError("cantidades inválidas")
    return (cantidad - faltante - danada) * precio_centavos


def total_centavos(lineas) -> int:
    """Total cobrable. Cada línea es (cantidad, precio_centavos[, faltante, danada]),
    el orden de `SELECT cantidad, precio_centavos, faltante, danada FROM pedido_lineas`."""
    return sum(importe(*linea) for linea in lineas)


def pesos(centavos: int) -> str:
    """273000 -> "$2,730.00". Para mostrar; nunca se calcula con esto."""
    if type(centavos) is not int or centavos < 0:
        raise ValueError(f"centavos inválidos: {centavos!r}")
    return f"${centavos // 100:,}.{centavos % 100:02d}"
