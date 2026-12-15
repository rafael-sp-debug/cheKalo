"""Código corto que la persona compara entre el chat y su banco. Lo usan cobros y el bot."""
from __future__ import annotations

from typing import Optional


def codigo_de_cobro(clave: str) -> str:
    return clave[:4].upper()


def concepto_de_cobro(pedido_id: Optional[int], clave: str) -> str:
    """Sin acentos ni signos: Pey solo admite letras, números y espacios, de 1 a 40."""
    que = f"Pedido {pedido_id}" if pedido_id else "Verificacion"
    return f"{que} codigo {codigo_de_cobro(clave)}"
