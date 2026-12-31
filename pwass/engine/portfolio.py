"""Carteira: posições, custo médio, resultado, proventos, exposição e simulação de aportes.

Regra do custo médio (a mesma da Receita): compra soma valor + taxas; venda reduz a
quantidade e mantém o preço médio; provento não altera o custo.
Valores em moeda do ativo e em R$; o câmbio da compra é o informado na operação.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

EPS = 1e-9


class InvalidOperation(ValueError):
    pass


def positions(ops: list[dict], brl: dict[str, bool] | None = None) -> dict[str, dict]:
    """Processa as operações em ordem de data. `brl[simbolo]`: ativo cotado em real (câmbio = 1)."""
    pos: dict[str, dict] = {}
    rank = {"DESDOBRAMENTO": 0, "COMPRA": 1, "PROVENTO": 2, "VENDA": 3}
    for o in sorted(ops, key=lambda x: (x["data"], rank[x["tipo"]], x.get("id") or 0)):
        s = o["simbolo"]
        p = pos.setdefault(s, {"q": 0.0, "custo": 0.0, "custo_brl": 0.0, "realizado": 0.0, "realizado_brl": 0.0, "proventos": 0.0,
                               "proventos_brl": 0.0, "taxas": 0.0, "stop": None, "alvo": None, "inicio": None, "vendido_custo_brl": 0.0})
        fx = 1.0 if (brl or {}).get(s, True) else float(o.get("cambio") or 0)
        if fx <= 0:
            raise InvalidOperation(f"{s} em {o['data']}: informe o câmbio da operação.")
        q, px, tx = float(o["quantidade"]), float(o["preco"]), float(o.get("taxas") or 0)
        p["taxas"] += tx
        if o["tipo"] == "COMPRA":
            if p["q"] <= EPS:
                p["inicio"] = o["data"]
            p["q"] += q
            p["custo"] += q * px + tx
            p["custo_brl"] += (q * px + tx) * fx
            p["stop"], p["alvo"] = o.get("stop") or p["stop"], o.get("alvo") or p["alvo"]
        elif o["tipo"] == "VENDA":
            if q > p["q"] + 1e-6:
                raise InvalidOperation(f"{s} em {o['data']}: venda de {q:g} maior que a posição de {p['q']:g}.")
            f = q / p["q"] if p["q"] else 0
            c, cb = p["custo"] * f, p["custo_brl"] * f
            p["realizado"] += q * px - tx - c
            p["realizado_brl"] += (q * px - tx) * fx - cb
            p["vendido_custo_brl"] += cb
            p["q"] -= q
            p["custo"] -= c
            p["custo_brl"] -= cb
            if p["q"] <= EPS:
                p.update(q=0.0, custo=0.0, custo_brl=0.0, stop=None, alvo=None)
        elif o["tipo"] == "PROVENTO":     # preco = valor total recebido quando quantidade = 0; senão valor por unidade
            v = (q * px if q else px) - tx
            p["proventos"] += v
            p["proventos_brl"] += v * fx
        elif o["tipo"] == "DESDOBRAMENTO":  # quantidade = fator (2 = 1 vira 2; 0,1 = grupamento de 10)
            if q <= 0:
                raise InvalidOperation(f"{s} em {o['data']}: fator de desdobramento inválido.")
            p["q"] *= q
            for k in ("stop", "alvo"):
                p[k] = p[k] / q if p[k] else None
    return pos


def valued(pos: dict[str, dict], prices: dict[str, float], fx: dict[str, float], info: dict[str, dict]) -> pd.DataFrame:
    """Tabela com valor de mercado e resultado em R$. Ativo sem preço fica com NaN (não vira zero)."""
    rows = []
    for s, p in pos.items():
        if p["q"] <= EPS:
            continue
        px, f = prices.get(s, math.nan), fx.get(s, math.nan)
        mv = p["q"] * px * f
        rows.append({"simbolo": s, "classe": info[s]["classe"], "moeda": info[s]["moeda"], "exterior": info[s]["exterior"], "quantidade": p["q"],
                     "preco_medio": p["custo"] / p["q"], "preco": px, "custo_brl": p["custo_brl"], "valor_brl": mv,
                     "resultado_brl": mv - p["custo_brl"], "resultado_pct": mv / p["custo_brl"] - 1 if p["custo_brl"] else math.nan,
                     "variacao_ativo": px / (p["custo"] / p["q"]) - 1 if p["custo"] else math.nan,
                     "proventos_brl": p["proventos_brl"], "stop": p["stop"], "alvo": p["alvo"], "inicio": p["inicio"]})
    df = pd.DataFrame(rows)
    if not df.empty:
        df["peso"] = df["valor_brl"] / df["valor_brl"].sum()
        df = df.sort_values("valor_brl", ascending=False).reset_index(drop=True)
    return df


def totals(df: pd.DataFrame, pos: dict[str, dict]) -> dict:
    real = sum(p["realizado_brl"] for p in pos.values())
    prov = sum(p["proventos_brl"] for p in pos.values())
    if df.empty:
        return {"investido": 0.0, "valor": 0.0, "nao_realizado": 0.0, "realizado": real, "proventos": prov, "rentabilidade": math.nan,
                "sem_preco": [], "hhi": math.nan, "exterior": math.nan}
    ok = df[df["valor_brl"].notna()]
    inv, val = float(ok["custo_brl"].sum()), float(ok["valor_brl"].sum())
    base = inv + sum(p["vendido_custo_brl"] for p in pos.values())
    return {"investido": inv, "valor": val, "nao_realizado": val - inv, "realizado": real, "proventos": prov,
            "rentabilidade": (val - inv + real + prov) / base if base else math.nan, "sem_preco": df[df["valor_brl"].isna()]["simbolo"].tolist(),
            "hhi": float((ok["peso"] ** 2).sum()), "exterior": float(ok.loc[ok["exterior"], "valor_brl"].sum() / val) if val else math.nan}


def history_curve(ops: list[dict], closes: dict[str, pd.Series], fx: dict[str, pd.Series], splits: dict[str, pd.Series]) -> pd.DataFrame:
    """Evolução diária em R$: valor, aportes líquidos e cota (retorno ponderado pelo tempo).

    Os fechamentos são ajustados por desdobramento; por isso a quantidade antiga é levada
    para a base de hoje multiplicando pelos desdobramentos posteriores.
    """
    if not ops:
        return pd.DataFrame()
    syms = [s for s in dict.fromkeys(o["simbolo"] for o in ops) if s in closes and len(closes[s])]
    d0 = pd.Timestamp(min(o["data"] for o in ops))
    idx = pd.bdate_range(d0, max(closes[s].index[-1] for s in syms)) if syms else pd.DatetimeIndex([])
    if not len(idx):
        return pd.DataFrame()
    val, flow = pd.Series(0.0, idx), pd.Series(0.0, idx)
    for s in syms:
        c = closes[s].reindex(idx.union(closes[s].index)).ffill().reindex(idx)
        f = fx[s].reindex(idx.union(fx[s].index)).ffill().bfill().reindex(idx)
        q = pd.Series(0.0, idx)
        sp = splits.get(s, pd.Series(dtype=float, index=pd.DatetimeIndex([])))
        for o in (x for x in ops if x["simbolo"] == s):
            d = idx[min(idx.searchsorted(pd.Timestamp(o["data"])), len(idx) - 1)]
            later = sp[(sp.index > pd.Timestamp(o["data"])) & (sp > 0)]
            k = float(later.prod()) if len(later) else 1.0
            fxo = float(o.get("cambio") or f[d])
            n, px, tx = float(o["quantidade"]), float(o["preco"]), float(o.get("taxas") or 0)
            if o["tipo"] == "COMPRA":
                q[d:] += n * k
                flow[d] += (n * px + tx) * fxo
            elif o["tipo"] == "VENDA":
                q[d:] -= n * k
                flow[d] -= (n * px - tx) * fxo
            elif o["tipo"] == "PROVENTO":
                flow[d] -= ((n * px if n else px) - tx) * fxo
        val += (q.clip(lower=0) * c * f).fillna(0)
    prev = val.shift(1).fillna(0)
    base = prev + flow.clip(lower=0)      # aporte entra no começo do dia; resgate sai no fim
    r = ((val - flow.clip(upper=0)) / base - 1).where(base > 1e-6, 0.0)
    cota = (1 + r).cumprod()
    return pd.DataFrame({"valor": val, "aportes": flow.cumsum(), "cota": cota, "drawdown": cota / cota.cummax() - 1})


def xirr(flows: list[tuple[str, float]]) -> float | None:
    """Taxa anual que iguala os fluxos (retorno ponderado pelo dinheiro). Aporte é negativo; resgate e valor final, positivos."""
    if not flows:
        return None
    t0 = min(pd.Timestamp(d) for d, _ in flows)
    f = [((pd.Timestamp(d) - t0).days / 365.0, float(v)) for d, v in flows]
    if max(t for t, _ in f) <= 0 or not (any(v > 0 for _, v in f) and any(v < 0 for _, v in f)):
        return None
    npv = lambda r: sum(v / (1 + r) ** t for t, v in f)  # noqa: E731
    lo, hi = -0.9999, 100.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if npv(lo) * npv(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def same_flows(flows: list[tuple[str, float]], index: pd.Series) -> float:
    """Quanto valeriam hoje os mesmos aportes e resgates, nas mesmas datas, aplicados em outro índice."""
    return float(sum(-v * index.iloc[-1] / index.iloc[max(index.index.searchsorted(pd.Timestamp(d), side="right") - 1, 0)] for d, v in flows))


def correlation(closes: dict[str, pd.Series], days: int = 252) -> pd.DataFrame:
    """Correlação dos retornos SEMANAIS: evita misturar calendário de bolsa com cripto 24/7."""
    if len(closes) < 2:
        return pd.DataFrame()
    w = pd.concat({s: c.resample("W-FRI").last() for s, c in closes.items()}, axis=1).pct_change().iloc[-max(days // 5, 26):]
    return w.corr(min_periods=20)


def risk_stats(weights: dict[str, float], closes_brl: dict[str, pd.Series]) -> dict:
    """Volatilidade, pior queda e contribuição de risco da composição, com retornos semanais de até 3 anos."""
    cols = [s for s, w in weights.items() if w > 0 and s in closes_brl]
    r = pd.concat({s: closes_brl[s].resample("W-FRI").last() for s in cols}, axis=1).pct_change().iloc[-156:].dropna() if cols else pd.DataFrame()
    if len(r) < 26:
        return {}
    w = np.array([weights[s] for s in cols])
    w = w / w.sum()
    cov = r.cov().to_numpy() * 52
    vol = float(math.sqrt(w @ cov @ w))
    p = (1 + r @ w).cumprod()
    contrib = dict(zip(cols, (w * (cov @ w) / vol ** 2).tolist())) if vol > 0 else {}
    return {"vol": vol, "drawdown": float((p / p.cummax() - 1).min()), "contribuicao": contrib, "semanas": len(r)}


def simulate(df: pd.DataFrame, buys: dict[str, tuple[float, str, bool]]) -> pd.DataFrame:
    """Composição antes e depois dos aportes. buys: {simbolo: (valor em R$, classe, exterior)}."""
    cur = df[["simbolo", "classe", "exterior", "valor_brl"]].copy() if not df.empty else pd.DataFrame(columns=["simbolo", "classe", "exterior", "valor_brl"])
    cur = cur.set_index("simbolo")
    cur["depois"] = cur["valor_brl"].astype(float)
    for s, (v, cls, ext) in buys.items():
        if v < 0:
            raise ValueError("Aporte não pode ser negativo.")
        if s in cur.index:
            cur.loc[s, "depois"] += v
        else:
            cur.loc[s] = [cls, ext, 0.0, v]
    t0, t1 = cur["valor_brl"].sum(), cur["depois"].sum()
    cur["peso_antes"] = cur["valor_brl"] / t0 if t0 else 0.0
    cur["peso_depois"] = cur["depois"] / t1 if t1 else 0.0
    return cur.reset_index()
