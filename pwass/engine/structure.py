"""Price action: topos e fundos, suporte/resistência, rompimentos, padrões de candle.

Tudo é calculado com candles FECHADOS. Um topo/fundo só existe depois de confirmado
por `k` candles à direita: por isso a estrutura nunca "sabe" o futuro.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from pwass.engine import indicators as I
from pwass.engine.fmt import br, pc


# ------------------------------------------------------------------ topos e fundos
def pivots(df: pd.DataFrame, k: int = 5) -> pd.DataFrame:
    """Topos (tipo=1) e fundos (tipo=-1) confirmados: extremo de uma janela de k candles de cada lado."""
    h, l = df["High"], df["Low"]
    w = 2 * k + 1
    top = (h == h.rolling(w, center=True, min_periods=w).max()) & (h > h.shift(1))
    bot = (l == l.rolling(w, center=True, min_periods=w).min()) & (l < l.shift(1))
    p = pd.concat([pd.DataFrame({"preco": h[top], "tipo": 1}), pd.DataFrame({"preco": l[bot], "tipo": -1})])
    p["pos"] = df.index.get_indexer(p.index)
    p["vol"] = df["Volume"].reindex(p.index)
    return p.sort_values(["pos", "tipo"])


def zigzag(p: pd.DataFrame, min_move: float) -> pd.DataFrame:
    """Alterna topo/fundo e descarta oscilações menores que `min_move` (em preço)."""
    out: list[dict] = []
    for r in p.reset_index(names="data").to_dict("records"):
        if out and out[-1]["tipo"] == r["tipo"]:
            if (r["preco"] - out[-1]["preco"]) * r["tipo"] > 0:
                out[-1] = r
        elif not out or abs(r["preco"] - out[-1]["preco"]) >= min_move:
            out.append(r)
    return pd.DataFrame(out, columns=["data", "preco", "tipo", "pos", "vol"])


def market_structure(df: pd.DataFrame, k: int = 5) -> dict:
    """Topos e fundos ascendentes/descendentes a partir dos dois últimos de cada tipo."""
    a = I.atr(df).iloc[-1]
    if len(df) < 60 or not np.isfinite(a):
        return {"tipo": "indefinida", "texto": "Histórico insuficiente para ler a estrutura.", "pontos": []}
    z = zigzag(pivots(df, k), 1.5 * a)
    tops, bots = z[z["tipo"] == 1].tail(2), z[z["tipo"] == -1].tail(2)
    pts = [{"data": r.data, "preco": float(r.preco), "tipo": int(r.tipo)} for r in z.tail(8).itertuples()]
    if len(tops) < 2 or len(bots) < 2:
        return {"tipo": "indefinida", "texto": "Poucos topos e fundos relevantes para definir a estrutura.", "pontos": pts}
    tol = 0.25 * a
    ht, hb = tops["preco"].diff().iloc[-1], bots["preco"].diff().iloc[-1]
    last_bot, last_top = float(bots["preco"].iloc[-1]), float(tops["preco"].iloc[-1])
    c = float(df["Close"].iloc[-1])
    if ht > tol and hb > tol:
        kind, txt = "alta", "Topos e fundos ascendentes."
        if c < last_bot:
            kind, txt = "quebra_baixa", "Vinha de topos e fundos ascendentes, mas perdeu o último fundo: estrutura de alta quebrada."
    elif ht < -tol and hb < -tol:
        kind, txt = "baixa", "Topos e fundos descendentes."
        if c > last_top:
            kind, txt = "quebra_alta", "Vinha de topos e fundos descendentes, mas superou o último topo: possível reversão."
    else:
        kind, txt = "lateral", "Topos e fundos sem direção definida (lateral ou transição)."
    return {"tipo": kind, "texto": txt, "pontos": pts, "ultimo_fundo": last_bot, "ultimo_topo": last_top}


# ------------------------------------------------------------------ suporte e resistência
def levels(df: pd.DataFrame, lookback: int = 500, k: int = 5, max_each: int = 3) -> list[dict]:
    """Regiões de suporte e resistência com justificativa.

    1. Pega topos e fundos confirmados dos últimos `lookback` candles.
    2. Agrupa os que estão a menos de 0,75 ATR um do outro.
    3. Pontua: recorrência (toques), relevância (amplitude da reação), recência e volume.
    4. Só mantém regiões com 2+ toques, ou o extremo do período.
    """
    d = df.iloc[-lookback:]
    a = float(I.atr(df).iloc[-1])
    if len(d) < 60 or not a > 0:
        return []
    price = float(d["Close"].iloc[-1])
    p = pivots(d, k)
    if p.empty:
        return []
    vavg = float(d["Volume"].mean()) or math.nan
    h, l = d["High"].to_numpy(), d["Low"].to_numpy()
    react = []
    for r in p.itertuples():  # quanto o preço andou nos 10 candles seguintes ao toque, em ATR
        seg = slice(r.pos, min(r.pos + 11, len(d)))
        react.append((r.preco - l[seg].min() if r.tipo == 1 else h[seg].max() - r.preco) / a)
    p = p.assign(reacao=react).sort_values("preco")
    groups, cur = [], []
    for r in p.itertuples():
        if cur and r.preco - np.mean([x.preco for x in cur]) > 0.75 * a:
            groups.append(cur)
            cur = []
        cur.append(r)
    groups.append(cur)
    hi_ext, lo_ext = float(d["High"].max()), float(d["Low"].min())
    out = []
    for g in groups:
        px = np.array([x.preco for x in g])
        # toques em candles vizinhos contam como um só
        pos = sorted(x.pos for x in g)
        touches = 1 + sum(b - a_ > k for a_, b in zip(pos, pos[1:]))
        extreme = px.max() >= hi_ext or px.min() <= lo_ext
        if touches < 2 and not extreme:
            continue
        rec = 1 - (len(d) - 1 - pos[-1]) / len(d)
        vol = np.nanmean([x.vol for x in g]) / vavg if vavg == vavg else 1.0
        reac = float(np.mean([x.reacao for x in g]))
        score = min(touches, 6) / 6 * 40 + min(reac, 6) / 6 * 25 + rec * 20 + min(vol, 2) / 2 * 15
        lo, hi = float(px.min()), float(px.max())
        pad = 0.15 * a
        mid = float(np.median(px))
        why = (f"{touches} toque(s), reação média de {br(reac, 1)}× ATR, último há {len(d) - 1 - pos[-1]} candles"
               + (f", volume {br(vol, 1)}× a média" if d["Volume"].sum() > 0 else "") + (", extremo do período" if extreme else ""))
        out.append({"preco": mid, "min": lo - pad, "max": hi + pad, "toques": touches, "forca": round(score),
                    "tipo": "suporte" if mid < price else "resistencia", "dist": mid / price - 1, "porque": why,
                    "desde": d.index[pos[0]]})
    res = []
    for side in ("suporte", "resistencia"):
        near = [x for x in out if x["tipo"] == side and abs(x["preco"] - price) <= 15 * a]
        top = sorted(near, key=lambda x: -(x["forca"] - 2.0 * abs(x["preco"] - price) / a))[:max_each]
        res += sorted(top, key=lambda x: abs(x["dist"]))
    return res


# ------------------------------------------------------------------ consolidação, rompimento, reteste
def consolidation(df: pd.DataFrame, n: int = 30, width_atr: float = 7.0) -> pd.DataFrame:
    """Série: faixa dos `n` candles anteriores e se ela é estreita (consolidação). Sem olhar o dia atual."""
    hh, ll = df["High"].rolling(n).max().shift(1), df["Low"].rolling(n).min().shift(1)
    a = I.atr(df).shift(1)
    ex = (df["Close"].shift(1) - df["Close"].shift(n)).abs()  # deslocamento líquido pequeno = sem tendência
    return pd.DataFrame({"topo": hh, "base": ll, "ativa": ((hh - ll) <= width_atr * a) & (ex <= 0.5 * (hh - ll))})


def breakouts(df: pd.DataFrame, n: int = 30, look: int = 25) -> list[dict]:
    """Rompimentos, falsos rompimentos e retestes nos últimos `look` candles, contra a faixa de `n` candles."""
    hh, ll = df["High"].rolling(n).max().shift(1), df["Low"].rolling(n).min().shift(1)
    a, rv = I.atr(df), I.rel_volume(df["Volume"])
    c, out = df["Close"], []
    i = max(n + 1, len(df) - look)
    while i < len(df):
        for side, lvl, broke in ((1, hh.iloc[i], c.iloc[i] > hh.iloc[i]), (-1, ll.iloc[i], c.iloc[i] < ll.iloc[i])):
            if not broke or not np.isfinite(lvl):
                continue
            after = df.iloc[i + 1:i + 11]
            back = (after["Close"] - lvl) * side < 0
            state = "rompimento"
            if back.iloc[:5].any():
                state = "falso rompimento"
            elif len(after) and ((after["Low"] if side == 1 else -after["High"]) <= lvl * side + 0.5 * a.iloc[i]).any() and not back.any():
                state = "rompimento com reteste"
            v = rv.iloc[i]
            out.append({"data": df.index[i], "lado": side, "nivel": float(lvl), "estado": state,
                        "volume": float(v) if np.isfinite(v) else None, "ha": len(df) - 1 - i})
            i += 5  # o mesmo movimento não conta de novo
            break
        i += 1
    return out


# ------------------------------------------------------------------ candles
def candles(df: pd.DataFrame, look: int = 3) -> list[dict]:
    """Padrões nos últimos candles. São contexto, nunca sinal isolado."""
    out = []
    a = I.atr(df)
    trend = I.ema(df["Close"], 20)
    for i in range(max(1, len(df) - look), len(df)):
        o, h, l, c = (float(df[k].iloc[i]) for k in ("Open", "High", "Low", "Close"))
        po, ph, pl, pc = (float(df[k].iloc[i - 1]) for k in ("Open", "High", "Low", "Close"))
        rng, body = h - l, abs(c - o)
        if rng <= 0 or not np.isfinite(a.iloc[i]) or rng < 0.4 * a.iloc[i]:
            continue
        up, lo = h - max(o, c), min(o, c) - l
        d = df.index[i]
        big = rng >= 0.8 * a.iloc[i]
        if lo >= 2 * body and lo >= 0.6 * rng and big:
            out.append({"data": d, "nome": "Pin bar de alta (rejeição de preços baixos)", "vies": 1})
        elif up >= 2 * body and up >= 0.6 * rng and big:
            out.append({"data": d, "nome": "Pin bar de baixa (rejeição de preços altos)", "vies": -1})
        if h <= ph and l >= pl:
            out.append({"data": d, "nome": "Inside bar (compressão)", "vies": 0})
        if c > o and pc < po and c >= po and o <= pc and body > abs(pc - po) and big:
            out.append({"data": d, "nome": "Engolfo de alta" + ("" if pc < trend.iloc[i - 1] else " (fora de fundo)"), "vies": 1})
        if c < o and pc > po and c <= po and o >= pc and body > abs(pc - po) and big:
            out.append({"data": d, "nome": "Engolfo de baixa" + ("" if pc > trend.iloc[i - 1] else " (fora de topo)"), "vies": -1})
    return out


# ------------------------------------------------------------------ volatilidade, Fibonacci, liquidez
def vol_regime(df: pd.DataFrame, ppy: int = 252) -> dict:
    """Volatilidade de 21 dias contra a própria história de 3 anos."""
    v = I.hist_vol(df["Close"], 21, ppy).dropna().iloc[-3 * ppy:]
    if len(v) < 120:
        return {"regime": "indefinido", "texto": "Histórico curto para classificar a volatilidade."}
    pct = float((v <= v.iloc[-1]).mean() * 100)
    before = float((v <= v.iloc[-22]).mean() * 100)
    r = "comprimida" if pct <= 20 else "elevada" if pct >= 80 else "normal"
    rb = "comprimida" if before <= 20 else "elevada" if before >= 80 else "normal"
    bw = I.bollinger(df["Close"])
    w = ((bw["upper"] - bw["lower"]) / bw["mid"]).dropna().iloc[-252:]
    expand = len(w) > 30 and w.iloc[-1] > 1.4 * w.iloc[-10:].min() and w.iloc[-10:].min() <= w.quantile(0.3)
    return {"regime": r, "vol": float(v.iloc[-1]), "percentil": pct, "mudou": r != rb, "antes": rb, "expansao": bool(expand),
            "texto": f"Volatilidade anualizada de {pc(v.iloc[-1])}, percentil {pct:.0f} de 3 anos ({r})."
                     + (" Expansão a partir de compressão." if expand else "")}


def fibonacci(df: pd.DataFrame, lookback: int = 120) -> dict | None:
    """Retrações do último movimento relevante (mínimo de 4 ATR)."""
    w = df.iloc[-lookback:]
    a = float(I.atr(df).iloc[-1])
    hi, lo = float(w["High"].max()), float(w["Low"].min())
    if not a > 0 or hi - lo < 4 * a:
        return None
    up = w["High"].idxmax() > w["Low"].idxmin()
    lv = {f: (hi - (hi - lo) * f) if up else (lo + (hi - lo) * f) for f in (0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0)}
    return {"alta": bool(up), "topo": hi, "fundo": lo, "niveis": lv}


def liquidity_zones(df: pd.DataFrame, k: int = 3, tol: float = 0.15) -> list[dict]:
    """Topos ou fundos praticamente iguais e ainda não varridos: onde tendem a se acumular stops.
    Exige 2+ extremos a menos de `tol` ATR e volume no período; senão não é informado."""
    d = df.iloc[-120:]
    a = float(I.atr(df).iloc[-1])
    if d["Volume"].sum() <= 0 or not a > 0:
        return []
    p, out = pivots(d, k), []
    for side in (1, -1):
        s = p[p["tipo"] == side]
        for i in range(len(s) - 1, 0, -1):
            ref = s.iloc[i]
            near = s.iloc[:i][(s.iloc[:i]["preco"] - ref["preco"]).abs() <= tol * a]
            if near.empty:
                continue
            ext = max(ref["preco"], near["preco"].max()) if side == 1 else min(ref["preco"], near["preco"].min())
            later = d.iloc[int(ref["pos"]) + 1:]
            swept = (later["High"] > ext).any() if side == 1 else (later["Low"] < ext).any()
            if not swept:
                out.append({"preco": float(ext), "lado": side, "n": len(near) + 1})
                break
    return out
