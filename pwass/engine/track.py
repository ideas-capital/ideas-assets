"""Acerto do próprio app: o que o preço fez depois de cada avaliação, contra o índice do mercado."""
from __future__ import annotations

import numpy as np
import pandas as pd

MINIMO = 30  # abaixo disso a estatística é só curiosidade


def _ret(d: pd.DataFrame, a: pd.Timestamp, b: pd.Timestamp) -> float | None:
    x = d[(d.index >= a) & (d.index <= b)]
    if len(x) < 2:
        return None
    return float((x["Close"].iloc[-1] + x["Dividends"].iloc[1:].sum()) / x["Open"].iloc[0] - 1)


def outcome(df: pd.DataFrame, bench: pd.DataFrame | None, date: str, n: int) -> dict | None:
    """Compra na abertura seguinte ao candle avaliado e mede `n` pregões depois. None: ainda não completou o prazo."""
    i = int(df.index.searchsorted(pd.Timestamp(date), side="right"))
    if i == 0 or i - 1 + n >= len(df):
        return None
    a, b = df.index[i], df.index[i - 1 + n]
    r = _ret(df, a, b)
    if r is None:
        return None
    m = _ret(bench, a, b) if bench is not None else None
    return {"retorno": r, "excesso": r - m if m is not None else None}


def weekly(obs: list[dict]) -> list[dict]:
    """Uma observação por ativo, grupo e semana: avaliações repetidas todo dia são o mesmo caso."""
    seen, out = set(), []
    for o in sorted(obs, key=lambda x: x["data"]):
        k = (o["simbolo"], o["grupo"], *pd.Timestamp(o["data"]).isocalendar()[:2])
        if k not in seen:
            seen.add(k)
            out.append(o)
    return out


def stats(rows: list[dict]) -> dict[str, dict]:
    out = {}
    for g in dict.fromkeys(r["grupo"] for r in rows):
        x = [r for r in rows if r["grupo"] == g]
        e = [r["excesso"] for r in x if r["excesso"] is not None]
        ret = [r["retorno"] for r in x]
        out[g] = {"n": len(x), "mediana": float(np.median(ret)), "subiu": float(np.mean([v > 0 for v in ret])),
                  "excesso": float(np.median(e)) if e else None, "bateu": float(np.mean([v > 0 for v in e])) if e else None, "suficiente": len(x) >= MINIMO}
    return out
