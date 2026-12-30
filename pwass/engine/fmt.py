"""Números em português dentro dos textos gerados pelos motores."""
from __future__ import annotations


def br(x: float, d: int = 2) -> str:
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pc(x: float, d: int = 0, sign: bool = False) -> str:
    return (f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%").replace(".", ",")
