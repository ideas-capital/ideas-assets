"""Estimativa de imposto sobre os lançamentos da carteira. Ajuda a se organizar; não substitui a apuração oficial."""
from __future__ import annotations

import pandas as pd

from pwass.engine import portfolio as P

REGRA_B3 = {"isencao_acoes_mes": 20000, "aliquota": 0.15, "aliquota_fii": 0.20}


def _sales(ops: list[dict], syms: set[str], brl: bool) -> list[dict]:
    """Ganho em reais de cada venda, pelo custo médio."""
    out = []
    for s in sorted(syms):
        mine = [o for o in ops if o["simbolo"] == s]
        sells = sorted((o for o in mine if o["tipo"] == "VENDA"), key=lambda o: (o["data"], o["id"]))
        prev = 0.0
        for k, o in enumerate(sells):
            later = {x["id"] for x in sells[k + 1:]}
            upto = [x for x in mine if x["data"] <= o["data"] and not (x["tipo"] == "VENDA" and x["id"] in later)]
            r = P.positions(upto, {s: brl})[s]["realizado_brl"]
            fx = 1.0 if brl else float(o["cambio"])
            out.append({"simbolo": s, "data": o["data"], "valor": o["quantidade"] * o["preco"] * fx, "ganho": r - prev,
                        "mesmo_dia": any(x["tipo"] == "COMPRA" and x["data"] == o["data"] for x in mine)})
            prev = r
    return out


def b3(ops: list[dict], cls: dict[str, str], rule: dict | None = None) -> list[dict]:
    """Mês a mês. `cls[simbolo]`: classe do ativo; só entram ação, FII, ETF e BDR.
    Compra e venda no mesmo dia (day trade) e as demais classes têm regra própria: aparecem, mas ficam fora da conta."""
    rule = {**REGRA_B3, **(rule or {})}
    months: dict[str, dict] = {}
    for v in _sales(ops, set(cls), True):
        m = months.setdefault(v["data"][:7], {"vendas_acoes": 0.0, "acoes": 0.0, "outros": 0.0, "fii": 0.0, "day_trade": [], "fora": []})
        k = cls[v["simbolo"]]
        if k == "acao":
            m["vendas_acoes"] += v["valor"]
        if v["mesmo_dia"]:
            m["day_trade"].append(v["simbolo"])
        elif k not in ("acao", "fii", "etf", "bdr"):
            m["fora"].append(v["simbolo"])
        else:
            m["acoes" if k == "acao" else "fii" if k == "fii" else "outros"] += v["ganho"]
    out, loss, loss_fii = [], 0.0, 0.0
    for k in sorted(months):
        m = months[k]
        free = m["acoes"] if m["acoes"] > 0 and m["vendas_acoes"] <= rule["isencao_acoes_mes"] else 0.0
        net, fii = m["acoes"] - free + m["outros"] - loss, m["fii"] - loss_fii
        loss, loss_fii = max(-net, 0.0), max(-fii, 0.0)
        out.append({"mes": k, "vendas_acoes": m["vendas_acoes"], "isento": free, "ganho": m["acoes"] + m["outros"] + m["fii"],
                    "imposto": max(net, 0) * rule["aliquota"] + max(fii, 0) * rule["aliquota_fii"], "prejuizo": loss, "prejuizo_fii": loss_fii,
                    "day_trade": sorted(set(m["day_trade"])), "fora": sorted(set(m["fora"]))})
    return out


def abroad(ops: list[dict], syms: set[str], rate: float = 0.15) -> dict[str, dict]:
    """Ano a ano, em reais: ganho das vendas (com a variação do câmbio) mais proventos; o imposto retido lá fora abate."""
    years: dict[str, dict] = {}
    new = lambda: {"ganhos": 0.0, "proventos": 0.0, "retido": 0.0}  # noqa: E731
    for v in _sales(ops, syms, False):
        years.setdefault(v["data"][:4], new())["ganhos"] += v["ganho"]
    for o in ops:
        if o["simbolo"] in syms and o["tipo"] == "PROVENTO":
            y, fx = years.setdefault(o["data"][:4], new()), float(o["cambio"])
            y["proventos"] += (o["quantidade"] * o["preco"] if o["quantidade"] else o["preco"]) * fx
            y["retido"] += float(o.get("taxas") or 0) * fx
    loss = 0.0
    for k in sorted(years):
        y = years[k]
        net = y["ganhos"] + y["proventos"] - loss
        loss = max(-net, 0.0)
        y["prejuizo"], y["imposto"] = loss, max(max(net, 0) * rate - y["retido"], 0.0)
    return years


def us_estate(df: pd.DataFrame, us: set[str], usdbrl: float, limit: float = 60000, warn: float = 0.7) -> dict:
    """Ações e ETFs guardados nos EUA contra o limite do imposto de herança americano para não residentes."""
    v = float(df.loc[df["simbolo"].isin(us), "valor_brl"].sum()) / usdbrl if len(df) else 0.0
    return {"valor": v, "limite": limit, "nivel": "acima" if v > limit else "perto" if v >= warn * limit else "ok"}
