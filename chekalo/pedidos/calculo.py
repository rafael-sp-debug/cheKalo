"""Cálculo de importes. Todo en centavos enteros."""


def importe(cantidad: int, precio_centavos: int, faltante: int = 0, danada: int = 0) -> int:
    """Lo que se cobra por un artículo: solo las piezas que llegaron bien."""
    if min(cantidad, precio_centavos, faltante, danada) < 0 or faltante + danada > cantidad:
        raise ValueError("cantidades inválidas")
    return (cantidad - faltante - danada) * precio_centavos


def pesos(centavos: int) -> str:
    """273000 -> "$2,730.00". Para mostrar; nunca se calcula con esto."""
    return f"${centavos // 100:,}.{centavos % 100:02d}"
