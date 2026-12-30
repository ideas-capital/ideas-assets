"""Gráfico interativo: monta os dados e embute o Lightweight Charts local (funciona offline)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from pwass.data.history import TFS
from pwass.engine import indicators as I
from pwass.ui import theme

STATIC = Path(__file__).parent / "static"
LIMIT = {"1d": 1500, "1w": 900, "1M": 400, "4h": 1000, "1h": 1000}


@lru_cache
def _file(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def _arr(s: pd.Series, d: int) -> list:
    return [None if not np.isfinite(x) else round(float(x), d) for x in s.to_numpy(float)]


def _tf(df: pd.DataFrame, tf: str, tz: str, d: int) -> dict:
    c, n = df["Close"], LIMIT[tf]
    bb, m = I.bollinger(c), I.macd(c)
    intra = tf in ("4h", "1h")
    if intra:
        loc = df.index.tz_localize("UTC").tz_convert(tz)
        # o gráfico não conhece fuso: manda a hora local da bolsa como se fosse UTC
        t = ((loc.tz_localize(None) - pd.Timestamp(0)) // pd.Timedelta(seconds=1)).tolist()
        lab = [f"{x:%d/%m/%y %H:%M}" for x in loc]
    else:
        t = [f"{x:%Y-%m-%d}" for x in df.index]
        lab = [f"{x:%m/%Y}" if tf == "1M" else f"{x:%d/%m/%Y}" for x in df.index]
    ind = {"mm20": I.sma(c, 20), "mm50": I.sma(c, 50), "mm200": I.sma(c, 200), "ema9": I.ema(c, 9), "ema21": I.ema(c, 21), "bbs": bb["upper"],
           "bbi": bb["lower"], "atr": I.atr(df), "ml": m["macd"], "ms": m["signal"], "mh": m["hist"]}
    out = {k: _arr(v.iloc[-n:], d + 1) for k, v in ind.items()}
    out["rsi"] = _arr(I.rsi(c).iloc[-n:], 1)
    out["vm"] = _arr(df["Volume"].rolling(20).mean().iloc[-n:], 0)
    if intra and df["Volume"].sum() > 0:
        out["vwap"] = _arr(I.vwap(df, pd.Series(loc.normalize(), index=df.index)).iloc[-n:], d + 1)
    v = df.iloc[-n:]
    return {"nome": TFS[tf], "intra": intra, "t": t[-n:], "rot": lab[-n:], "o": _arr(v["Open"], d), "h": _arr(v["High"], d), "l": _arr(v["Low"], d),
            "c": _arr(v["Close"], d), "v": _arr(v["Volume"], 0), "ind": out}


def payload(an) -> dict:
    d = an.data
    dec = 2 if d["preco"] >= 1 else 5
    ops = [{"s": s, "e": f"{r['Entrada']:%Y-%m-%d}", "x": f"{r['Saída']:%Y-%m-%d}", "r": round(float(r["R"]), 2)}
           for s, t in an.trades.items() for r in t.to_dict("records")]
    p = d["plano"]
    fib = d["fibonacci"]
    return {"simbolo": d["simbolo"], "casas": dec, "tema": {**theme.tokens(), **theme.SERIES},
            "tfs": {k: _tf(an.frames[k], k, d["dados"]["fuso"], dec) for k in ("1h", "4h", "1d", "1w", "1M") if k in an.frames and len(an.frames[k]) >= 15},
            "niveis": [{k: x[k] for k in ("tipo", "min", "max", "forca")} for x in d["niveis"]],
            "plano": {**{k: p[k] for k in ("entrada", "stop", "alvo1", "alvo2", "valido")}, "zona": sorted(p["zona"]) if p.get("zona") else None} if p else None,
            "fib": {str(k): v for k, v in fib["niveis"].items()} if fib else None, "ops": ops}


def html(data: dict) -> str:
    t = data["tema"]
    # "<" escapado: nome de ativo vindo de fora nunca fecha a tag <script>
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><style>
*{{box-sizing:border-box}}html,body{{margin:0;height:100%;background:{t['panel']};color:{t['text']};font:12px Inter,"Segoe UI",system-ui,sans-serif}}
body{{display:flex;flex-direction:column;border:1px solid {t['border']};border-radius:8px;overflow:hidden}}
.bar{{display:flex;gap:4px 14px;flex-wrap:wrap;padding:8px 10px;border-bottom:1px solid {t['border']}}}.bar div{{display:flex;gap:4px;flex-wrap:wrap}}
button{{font:inherit;color:{t['muted']};background:transparent;border:1px solid transparent;border-radius:5px;padding:4px 8px;cursor:pointer}}
button:hover{{color:{t['text']};background:{t['panel2']}}}button[aria-pressed=true]{{color:{t['text']};background:{t['panel2']};border-color:{t['border']}}}
button:focus-visible{{outline:2px solid {t['accent']}}}
#leg{{padding:6px 12px 0;color:{t['muted']};white-space:pre-wrap;font-variant-numeric:tabular-nums;min-height:22px}}#g{{flex:1;min-height:0}}</style></head>
<body><div class="bar"><div><div id="tfs" role="group" aria-label="Período"></div><button type="button" id="fit">Ver tudo</button></div><div id="ops" role="group" aria-label="Indicadores e desenhos"></div></div><div id="leg"></div><div id="g"></div>
<script id="dados" type="application/json">{blob}</script><script>{_file('lightweight-charts.js')}</script><script>{_file('chart.js')}</script></body></html>"""


def render(an, height: int = 640) -> None:
    st.iframe(html(payload(an)), height=height)
