"""Quanto você tem de cada empresa de verdade: direto + dentro dos ETFs.

Só as ~10 maiores posições de cada ETF são conhecidas, então todo resultado aqui é um PISO.
"""
from __future__ import annotations

SAME = {"GOOG": "GOOGL", "BRK-A": "BRK-B", "BRK.A": "BRK-B", "BRK.B": "BRK-B"}  # classes da mesma empresa


def _merge(h: dict[str, float]) -> dict[str, float]:
    out: dict[str, float] = {}
    for s, w in h.items():
        out[SAME.get(s, s)] = out.get(SAME.get(s, s), 0.0) + w
    return out


def exposure(weights: dict[str, float], holdings: dict[str, dict[str, float]]) -> list[dict]:
    """`weights`: peso de cada ativo na carteira. `holdings`: {etf: {empresa: peso no etf}}."""
    direct = _merge({s: w for s, w in weights.items() if s not in holdings})
    via: dict[str, dict[str, float]] = {}
    for e, h in holdings.items():
        for s, w in _merge(h).items():
            via.setdefault(s, {})[e] = weights.get(e, 0.0) * w
    rows = [{"simbolo": s, "direto": direct.get(s, 0.0), "via": sum(via.get(s, {}).values()), "etfs": via.get(s, {})} for s in {*direct, *via}]
    return sorted(({**r, "total": r["direto"] + r["via"]} for r in rows), key=lambda r: -r["total"])


def overlap(a: dict[str, float], b: dict[str, float]) -> float | None:
    """Soma dos menores pesos em comum: parte dos dois ETFs que é comprovadamente a mesma coisa."""
    if not a or not b:
        return None
    a, b = _merge(a), _merge(b)
    return sum(min(w, b[s]) for s, w in a.items() if s in b)
