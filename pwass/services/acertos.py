"""Mede o que aconteceu depois de cada avaliação gravada. Só usa a cópia local de preços."""
from __future__ import annotations

import json

import pandas as pd

from pwass.core import db
from pwass.data import history
from pwass.engine import track

INDICE = {"B3": "BOVA11", "EUA": "SPY", "CRIPTO": "BTC"}
PRAZOS = {20: "1 mês", 60: "3 meses", 120: "6 meses"}


def report(n: int) -> dict:
    """{'grupos': estatística por avaliação, 'abertas': casos que ainda não completaram o prazo}."""
    obs = []
    for r in db.query("SELECT simbolo,decisao,dados FROM analises ORDER BY id"):
        d = json.loads(r["dados"])
        day = (d.get("dados") or {}).get("sinal_em")
        if not day:
            continue
        g = [r["decisao"]] + [f"Sinal da estratégia {k} (observação)" for k in ("A", "B") if (d.get(k) or {}).get("situacao") == "SINAL"]
        obs += [{"simbolo": r["simbolo"], "data": str(day)[:10], "grupo": x, "mercado": d.get("mercado")} for x in g]
    px: dict[str, pd.DataFrame] = {}

    def load(s):
        if s not in px:
            px[s] = history.load(s, "1d")
        return px[s]
    rows, opened = [], 0
    for o in track.weekly(obs):
        df, b = load(o["simbolo"]), INDICE.get(o["mercado"])
        bench = load(b) if b and b != o["simbolo"] else None
        x = track.outcome(df, bench if bench is not None and len(bench) else None, o["data"], n) if len(df) else None
        if x:
            rows.append({**o, **x})
        else:
            opened += 1
    return {"grupos": track.stats(rows), "abertas": opened}
