"""Estratégias A (pullback em tendência) e B (rompimento com volume): sinais e backtest.

Regras de execução, iguais no backtest e no sinal de hoje:
- Sinal no FECHAMENTO do candle t; ordem na ABERTURA de t+1. Nada de olhar o futuro.
- Se stop e alvo cabem no mesmo candle, conta o STOP (hipótese conservadora).
- Gap contra: sai na abertura, pior que o stop. Gap a favor: vende na abertura.
- Custos por lado: corretagem + taxas + spread + slippage.
- Preço ajustado só por desdobramento; provento recebido entra como caixa na operação.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import yaml

from pwass.core.paths import ROOT
from pwass.engine import indicators as I
from pwass.engine.fmt import br
from pwass.engine.structure import consolidation


def config() -> dict:
    return yaml.safe_load((ROOT / "config" / "estrategias_ab.yaml").read_text(encoding="utf-8"))


def cost_side(cfg: dict, group: str) -> float:
    return float(sum(cfg["custos"][group].values()))


# ------------------------------------------------------------------ sinais
def signals(df: pd.DataFrame, sid: str, p: dict, cfg: dict) -> pd.DataFrame:
    """Por candle: cada critério (colunas c_*), `sinal`, `stop` sugerido e `limite` (entrada no reteste)."""
    return _signals_a(df, p, cfg) if sid == "A" else _signals_b(df, p, cfg)


def _signals_a(df, p, cfg):
    c, a = df["Close"], I.atr(df)
    s50, s200 = I.sma(c, p["mm_rapida"]), I.sma(c, p["mm_lenta"])
    e20, e50 = I.ema(c, p["ema_curta"]), I.ema(c, p["ema_media"])
    n = p["janela_pullback"]
    low_n = df["Low"].rolling(n).min()
    r = I.rsi(c)
    o = pd.DataFrame(index=df.index)
    o["c_tendencia"] = (s50 > s200) & (c > s200)
    o["c_intermediaria"] = e20 > e50
    # tocou a região das médias e não a perdeu no fechamento
    o["c_pullback"] = (low_n <= e20 + 0.1 * a) & (c.rolling(n).min() >= e50 - 0.5 * a)
    o["c_rsi"] = r.between(p["rsi_min"], p["rsi_max"])
    o["c_retomada"] = (c > df["High"].shift(1)) & (c > df["Open"]) & (c > e20)
    o["stop"] = low_n - p["stop_atr"] * a
    o["limite"] = np.nan
    o["zona_min"], o["zona_max"] = e50, e20
    return _finish(o, a)


def _signals_b(df, p, cfg):
    c, a = df["Close"], I.atr(df)
    k = consolidation(df, p["janela"], p["largura_atr"])
    has_vol = bool(df["Volume"].iloc[-250:].sum() > 0)
    rv = I.rel_volume(df["Volume"])
    hv = I.hist_vol(c, 21)
    vp = hv.rolling(504, min_periods=120).rank(pct=True) * 100
    top = k["topo"]
    o = pd.DataFrame(index=df.index)
    o["c_consolidacao"] = k["ativa"]
    o["c_rompimento"] = (c > top) & (c >= (df["High"] + df["Low"]) / 2)  # fechou acima e na metade de cima do candle
    o["c_volume"] = (rv >= p["volume_min"]) if has_vol else True
    o["c_tendencia"] = c > I.sma(c, p["mm_tendencia"])
    o["c_volatilidade"] = vp <= p["vol_percentil_max"]
    o["c_nao_esticado"] = (c - top) <= p["extensao_max_atr"] * a
    o["stop"] = np.maximum(top - p["stop_atr"] * a, k["base"] - 0.25 * a)
    o["limite"] = top + 0.25 * a if p["entrada"] == "reteste" else np.nan
    o["zona_min"], o["zona_max"] = top, top + p["extensao_max_atr"] * a
    o["topo"], o["base"], o["volume_rel"] = top, k["base"], rv
    return _finish(o, a)


def _finish(o, a):
    crit = [x for x in o.columns if x.startswith("c_")]
    o[crit] = o[crit].fillna(False).astype(bool)
    o["sinal"] = o[crit].all(axis=1) & o["stop"].notna() & a.notna()
    o["atr"] = a
    return o


# ------------------------------------------------------------------ backtest
@dataclass
class Result:
    trades: pd.DataFrame
    daily: pd.Series              # retorno diário com 100% do capital quando posicionado
    bh: pd.Series                 # buy & hold com proventos
    in_market: pd.Series = field(default_factory=lambda: pd.Series(dtype=bool))
    open_trade: dict | None = None
    weight: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))  # fração investida no começo do dia


TRADE_COLS = ["Sinal", "Entrada", "Preço entrada", "Stop", "Alvo 1", "Alvo 2", "Saída", "Preço saída", "Motivo", "Dias", "R", "Retorno"]


def levels(entry: float, stop: float, atr: float, p: dict, cfg: dict) -> tuple[float, float, float] | None:
    """(stop final, alvo 1, alvo 2) ou None se o risco for longo demais."""
    risk = entry - stop
    if not (np.isfinite(risk) and atr > 0) or risk <= 0:
        return None
    risk = max(risk, cfg["risco_min_atr"] * atr)
    if risk > cfg["risco_max_atr"] * atr:
        return None
    return entry - risk, entry + p["alvo1_r"] * risk, entry + p["alvo2_r"] * risk


def backtest(df: pd.DataFrame, sid: str, p: dict, cfg: dict, cost: float, start=None, end=None,
             sig: pd.DataFrame | None = None, entries: np.ndarray | None = None) -> Result:
    """Uma posição por vez. `entries` permite testar entradas aleatórias com a mesma gestão."""
    sig = signals(df, sid, p, cfg) if sig is None else sig
    o, h, l, c, dv = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close", "Dividends"))
    go = sig["sinal"].to_numpy() if entries is None else entries
    st_, lim, at = sig["stop"].to_numpy(float), sig["limite"].to_numpy(float), sig["atr"].to_numpy(float)
    n, half = len(df), cfg["parcial_no_alvo1"]
    i0 = 1 if start is None else max(1, int(df.index.searchsorted(pd.Timestamp(start))))
    i1 = n if end is None else int(df.index.searchsorted(pd.Timestamp(end)))
    daily, inm, wt, trades = np.zeros(n), np.zeros(n, bool), np.zeros(n), []
    open_trade = None
    i = i0
    while i < i1:
        s = i - 1                       # candle do sinal
        if not go[s] or s < i0 - 1:
            i += 1
            continue
        e = i
        px = o[e]
        if np.isfinite(lim[s]):         # reteste: ordem limitada válida por 10 candles
            e = next((j for j in range(i, min(i + 10, i1)) if l[j] <= lim[s]), -1)
            if e < 0:
                i += 1
                continue
            px = min(o[e], lim[s])
        lv = levels(px, st_[s], at[s], p, cfg)
        if lv is None:
            i += 1
            continue
        stop, t1, t2 = lv
        risk, cur_stop, left, cash = px - stop, stop, 1.0, 0.0   # cash: receita acumulada por unidade
        paid = px * (1 + cost)
        prev_val, reason, x = paid, None, e
        while x < i1:
            inm[x], wt[x] = True, left
            if x > e:
                cash += left * dv[x]    # provento: quem dormiu comprado recebe
            sold = None
            if x > e and x - e >= p["max_dias"]:
                sold, reason = o[x], "tempo"
            elif l[x] <= cur_stop:
                sold = min(o[x], cur_stop) if x > e else cur_stop
                reason = "stop" if cur_stop < px else "stop no preço de entrada"
            else:
                if left == 1.0 and h[x] >= t1:
                    cash += half * max(o[x] if x > e else t1, t1) * (1 - cost)
                    left, cur_stop = 1 - half, max(cur_stop, px)
                if h[x] >= t2 and left < 1.0:
                    sold, reason = max(o[x] if x > e else t2, t2), "alvo 2"
            if sold is not None:
                cash += left * sold * (1 - cost)
                left = 0.0
            val = cash + left * c[x]
            daily[x] = val / prev_val - 1
            prev_val = val
            if left == 0.0:
                break
            x += 1
        if left > 0:                    # ainda aberta no fim do período
            open_trade = {"entrada": df.index[e], "preco": px, "stop": cur_stop, "alvo1": t1, "alvo2": t2,
                          "parcial": left < 1.0, "resultado": prev_val / paid - 1, "dias": i1 - 1 - e}
            break
        exit_px = sold
        trades.append((df.index[s], df.index[e], px, stop, t1, t2, df.index[x], exit_px, reason, x - e,
                       (cash - paid) / risk, cash / paid - 1))
        i = x + 1
    tr = pd.DataFrame(trades, columns=TRADE_COLS)
    ix = slice(i0, i1)
    bh = pd.Series((c[1:] + dv[1:]) / c[:-1] - 1, index=df.index[1:]).reindex(df.index).fillna(0.0)
    return Result(tr, pd.Series(daily, df.index).iloc[ix], bh.iloc[ix], pd.Series(inm, df.index).iloc[ix], open_trade, pd.Series(wt, df.index).iloc[ix])


# ------------------------------------------------------------------ métricas
def metrics(daily: pd.Series, ppy: int = 252, rf_annual: float = 0.0) -> dict:
    """Retorno acumulado, CAGR, volatilidade, Sharpe, Sortino e drawdown de uma série de retornos diários."""
    r = daily.dropna()
    if len(r) < 20:
        return {k: math.nan for k in ("retorno", "cagr", "vol", "sharpe", "sortino", "drawdown", "anos")}
    eq = (1 + r).cumprod()
    years = max((r.index[-1] - r.index[0]).days / 365.25, 1e-9)
    ex = r - ((1 + rf_annual) ** (1 / ppy) - 1)
    dn = math.sqrt(float((ex.clip(upper=0) ** 2).mean()))
    curve = np.concatenate([[1.0], eq.to_numpy()])
    return {"retorno": float(eq.iloc[-1] - 1), "cagr": float(max(eq.iloc[-1], 0) ** (1 / years) - 1), "vol": float(r.std() * math.sqrt(ppy)),
            "sharpe": float(ex.mean() / ex.std() * math.sqrt(ppy)) if ex.std() > 1e-12 else math.nan,
            "sortino": float(ex.mean() / dn * math.sqrt(ppy)) if dn > 1e-12 else math.nan,
            "drawdown": float((curve / np.maximum.accumulate(curve) - 1).min()), "anos": years}


def trade_stats(t: pd.DataFrame) -> dict:
    n = len(t)
    if not n:
        return {"operacoes": 0, "acerto": math.nan, "profit_factor": math.nan, "expectativa_r": math.nan,
                "media": math.nan, "dias": math.nan, "payoff": math.nan}
    w, x = t.loc[t["R"] > 0, "R"], t.loc[t["R"] <= 0, "R"]
    return {"operacoes": n, "acerto": len(w) / n, "profit_factor": float(w.sum() / -x.sum()) if x.sum() < 0 else math.inf,
            "expectativa_r": float(t["R"].mean()), "media": float(t["Retorno"].mean()), "dias": float(t["Dias"].mean()),
            "payoff": float(w.mean() / -x.mean()) if len(w) and x.mean() < 0 else math.nan}


def after_tax(t: pd.DataFrame, rate: float) -> float:
    """Retorno composto das operações depois do imposto anual sobre o lucro líquido, compensando prejuízos."""
    if t.empty:
        return 0.0
    cap, carry = 1.0, 0.0
    for _, g in t.groupby(t["Saída"].dt.year):
        start = cap
        cap *= float((1 + g["Retorno"]).prod())
        gain = cap - start + carry
        cap -= max(gain, 0) * rate
        carry = min(gain, 0.0)
    return cap - 1


def summary(r: Result, ppy: int, rf: float = 0.0, tax: float = 0.0) -> dict:
    m, b = metrics(r.daily, ppy, rf), metrics(r.bh, ppy, rf)
    out = {**m, **trade_stats(r.trades), "exposicao": float(r.in_market.mean()) if len(r.in_market) else 0.0,
           **{f"bh_{k}": v for k, v in b.items()}}
    at = after_tax(r.trades, tax)
    out["cagr_liquido"] = (1 + at) ** (1 / m["anos"]) - 1 if m["anos"] == m["anos"] and m["anos"] > 0 else math.nan
    return out


# ------------------------------------------------------------------ situação de hoje
LABELS = {"c_tendencia": "Tendência principal", "c_intermediaria": "Tendência intermediária (EMA20 > EMA50)",
          "c_pullback": "Pullback na região EMA20–EMA50", "c_rsi": "RSI na faixa de momentum", "c_retomada": "Confirmação de retomada compradora",
          "c_consolidacao": "Consolidação identificada", "c_rompimento": "Fechamento acima da resistência", "c_volume": "Volume acima da média",
          "c_volatilidade": "Volatilidade fora do extremo", "c_nao_esticado": "Preço não esticado"}


def today(closed: pd.DataFrame, sid: str, p: dict, cfg: dict, sig: pd.DataFrame | None = None) -> dict:
    """Situação da estratégia no último candle fechado, com o plano hipotético de operação."""
    if len(closed) < 210:
        return {"id": sid, "nome": p["nome"], "situacao": "SEM DADOS", "criterios": [], "plano": None,
                "texto": f"Precisa de pelo menos 210 candles diários; há {len(closed)}."}
    sig = signals(closed, sid, p, cfg) if sig is None else sig
    s = sig.iloc[-1]
    price = float(closed["Close"].iloc[-1])
    crit = [{"nome": LABELS[c], "ok": bool(s[c])} for c in sig.columns if c.startswith("c_")]
    ok = sum(x["ok"] for x in crit)
    entry = float(s["limite"]) if np.isfinite(s["limite"]) else price
    if sid == "B" and not s["sinal"] and np.isfinite(s["topo"]):
        entry = max(price, float(s["topo"]))  # ainda não rompeu: a entrada seria no rompimento, não no preço de hoje
    lv = levels(entry, float(s["stop"]), float(s["atr"]), p, cfg) if np.isfinite(s["stop"]) else None
    plan = None
    if lv:
        plan = {"entrada": entry, "stop": lv[0], "alvo1": lv[1], "alvo2": lv[2], "risco_pct": (entry - lv[0]) / entry,
                "rr1": p["alvo1_r"], "rr2": p["alvo2_r"], "zona": [min(entry, float(s["zona_min"]), float(s["zona_max"])), max(entry, float(s["zona_max"])) if sid == "B" else max(entry, float(s["zona_min"]), float(s["zona_max"]))]}
    miss = [x["nome"].lower() for x in crit if not x["ok"]]
    trend = bool(s["c_tendencia"]) and (sid == "B" or bool(s["c_intermediaria"]))
    if s["sinal"] and lv:
        state, txt = "SINAL", "Todos os critérios atendidos no último fechamento. Entrada pela regra: abertura do próximo pregão."
    elif s["sinal"]:
        state, txt = "FORA DO RISCO", "Critérios atendidos, mas o stop ficaria longe demais: operação descartada."
    elif not trend:
        state, txt = "FORA", "Sem tendência de alta: a estratégia não opera aqui."
    elif sid == "A" and s["c_pullback"]:
        state, txt = "EM FORMAÇÃO", "Pullback na região de interesse; falta: " + ", ".join(miss) + "."
    elif sid == "B" and s["c_consolidacao"]:
        state = "EM FORMAÇÃO"
        txt = f"Consolidação com resistência em {br(s['topo'])}; falta: " + ", ".join(miss) + "."
    else:
        state, txt = "AGUARDAR", "Tendência favorável, sem gatilho; falta: " + ", ".join(miss) + "."
    return {"id": sid, "nome": p["nome"], "situacao": state, "criterios": crit, "atendidos": ok, "total": len(crit),
            "plano": plan, "texto": txt, "data": closed.index[-1],
            "nivel": float(s["topo"]) if sid == "B" and np.isfinite(s.get("topo", np.nan)) else None,
            "volume_rel": float(s["volume_rel"]) if sid == "B" and np.isfinite(s.get("volume_rel", np.nan)) else None}
