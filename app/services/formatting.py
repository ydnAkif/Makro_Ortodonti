"""Türkçe para ve sayı biçimi: ₺1.234,56 (binlik nokta, ondalık virgül)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation


def format_number(value: object, decimals: int = 2) -> str:
    """1234.5 → '1.234,50'."""
    try:
        number = Decimal(str(value if value is not None else 0))
    except (InvalidOperation, ValueError):
        number = Decimal("0")
    text = f"{abs(number):,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"-{text}" if number < 0 else text


def format_tl(value: object, decimals: int = 2) -> str:
    """1234.5 → '₺1.234,50'; eksi değer '-₺280,00'."""
    text = format_number(value, decimals)
    return f"-₺{text[1:]}" if text.startswith("-") else f"₺{text}"
