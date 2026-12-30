"""Tabela dos ativos americanos defensivos, medida com dados reais e refeita uma vez por dia."""
from __future__ import annotations

from pwass.core import db
from pwass.data import assets as A
from pwass.data import history
from pwass.data.base import ProviderError
from pwass.engine import defensive

KEY = "defensivos"


def groups() -> dict[str, list[str]]:
    return A.config()["defensivos"]


def refresh(progress=None) -> dict:
    bench = history.get("SPY").df
    rows, miss, todo = [], [], [(g, s) for g, ts in groups().items() for s in ts]
    for i, (g, s) in enumerate(todo):
        if progress:
            progress(i / len(todo), f"Medindo {s}")
        try:
            h = history.get(s)
            m = defensive.measure(h.df, bench)
        except (history.DataUnavailable, ProviderError):
            m = None
        if m:
            rows.append({"simbolo": s, "nome": h.asset.name, "grupo": g, "preco": h.price, **m})
        else:
            miss.append(s)
    out = {"itens": rows, "faltam": miss, "criado": db.now()}
    if rows:
        db.cache_put(KEY, out, "yahoo")
    return out


def last() -> dict | None:
    r = db.cache_get(KEY, None)
    return r[0] if r else None


def due() -> bool:
    return db.cache_get(KEY, 20 * 3600) is None
