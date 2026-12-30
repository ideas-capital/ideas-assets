"""Leitura de múltiplos períodos, orientada a swing trade.

Tendência principal = semanal · intermediária = diário · momento de entrada = 4 h (ou diário).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from pwass.engine import indicators as I

ALTA, BAIXA, LATERAL, SEM = "alta", "baixa", "lateral", "sem dados"


def trend(df: pd.DataFrame, fast: int, slow: int) -> dict:
    """Tendência por três votos: preço × média lenta, média rápida × lenta, inclinação da lenta."""
    c = df["Close"]
    if len(c) < slow + 6:
        return {"tendencia": SEM, "texto": f"Precisa de {slow + 6} candles; há {len(c)}.", "votos": 0}
    f, s = I.ema(c, fast), I.sma(c, slow)
    a = I.atr(df).iloc[-1]
    slope = s.iloc[-1] - s.iloc[-6]
    votes = int(np.sign(c.iloc[-1] - s.iloc[-1])) + int(np.sign(f.iloc[-1] - s.iloc[-1])) + (0 if abs(slope) < 0.1 * a else int(np.sign(slope)))
    t = ALTA if votes >= 2 else BAIXA if votes <= -2 else LATERAL
    pos = "acima" if c.iloc[-1] > s.iloc[-1] else "abaixo"
    inc = "plana" if abs(slope) < 0.1 * a else "subindo" if slope > 0 else "caindo"
    return {"tendencia": t, "votos": votes, "rsi": float(I.rsi(c).iloc[-1]),
            "texto": f"Preço {pos} da MM{slow} ({inc}); EMA{fast} {'acima' if f.iloc[-1] > s.iloc[-1] else 'abaixo'} da MM{slow}."}


def momentum(df: pd.DataFrame) -> dict:
    """Momento de curto prazo: MACD e EMA9 × EMA21."""
    c = df["Close"]
    if len(c) < 40:
        return {"tendencia": SEM, "texto": "Sem candles suficientes.", "votos": 0}
    m = I.macd(c)["hist"]
    e9, e21 = I.ema(c, 9).iloc[-1], I.ema(c, 21).iloc[-1]
    v = int(np.sign(e9 - e21)) + int(np.sign(m.iloc[-1])) + int(np.sign(m.iloc[-1] - m.iloc[-3]))
    t = ALTA if v >= 2 else BAIXA if v <= -2 else LATERAL
    return {"tendencia": t, "votos": v, "rsi": float(I.rsi(c).iloc[-1]),
            "texto": f"EMA9 {'acima' if e9 > e21 else 'abaixo'} da EMA21; MACD {'positivo' if m.iloc[-1] > 0 else 'negativo'} e "
                     f"{'melhorando' if m.iloc[-1] > m.iloc[-3] else 'piorando'}."}


def read(frames: dict[str, pd.DataFrame | None]) -> dict:
    """frames: {'1M','1w','1d','4h','1h'} -> candles fechados (ou None)."""
    g = lambda k: frames.get(k) if frames.get(k) is not None else pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"], dtype=float)  # noqa: E731
    out = {"1M": trend(g("1M"), 6, 12), "1w": trend(g("1w"), 10, 40), "1d": trend(g("1d"), 20, 50),
           "4h": momentum(g("4h")), "1h": momentum(g("1h"))}
    d = g("1d")
    long_ = trend(d, 50, 200) if len(d) else {"tendencia": SEM}
    main = out["1w"]["tendencia"] if out["1w"]["tendencia"] != SEM else long_["tendencia"]
    mid = out["1d"]["tendencia"]
    entry_tf = "4h" if out["4h"]["tendencia"] != SEM else "1d"
    entry = out["4h"]["tendencia"] if entry_tf == "4h" else momentum(d)["tendencia"]
    if SEM in (main, mid):
        align, txt = "indefinido", "Faltam dados para comparar os períodos."
    elif main == mid == ALTA:
        align = "alinhado_alta" if entry == ALTA else "alta_com_pausa"
        txt = "Semanal e diário em alta" + (", com momento a favor." if entry == ALTA else "; o curto prazo ainda não confirma.")
    elif main == mid == BAIXA:
        align, txt = "alinhado_baixa", "Semanal e diário em baixa: comprar aqui é operar contra a tendência."
    elif {main, mid} == {ALTA, BAIXA}:
        align = "conflito"
        txt = f"Conflito: semanal em {main}, diário em {mid}." + (" Pode ser correção dentro da alta." if main == ALTA else " Pode ser só repique dentro da baixa.")
    else:
        align, txt = "misto", f"Sem alinhamento claro: semanal {main}, diário {mid}."
    return {"tfs": out, "longa": long_, "principal": main, "intermediaria": mid, "entrada": entry, "entrada_tf": entry_tf,
            "alinhamento": align, "texto": txt}
