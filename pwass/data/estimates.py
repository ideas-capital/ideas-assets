"""Expectativas dos analistas (consenso via Yahoo). Só contexto: não entra na decisão nem na pontuação.

Analista erra e costuma ser otimista. A direção das revisões diz mais que o nível do preço-alvo.
"""
from __future__ import annotations

from pwass.data.base import NotFound
from pwass.data.etf import _n
from pwass.data.macro import cached
from pwass.data.quotes import YAHOO

MIN_ANALISTAS = 3
LIMIAR = 0.01  # mudança de 1% em 90 dias já é revisão, não arredondamento


def _at(df, row: str, col: str) -> float | None:
    return _n(df.loc[row, col]) if df is not None and len(df) and row in df.index and col in df.columns else None


def parse(t) -> dict:
    """`t`: yfinance.Ticker. Períodos 0y (ano fiscal corrente) e +1y (próximo)."""
    e, r, tr, rv, pt, rec = t.earnings_estimate, t.revenue_estimate, t.eps_trend, t.eps_revisions, t.analyst_price_targets or {}, t.recommendations
    years = [{"nome": n, "lpa": _at(e, k, "avg"), "min": _at(e, k, "low"), "max": _at(e, k, "high"), "cresc": _at(e, k, "growth"), "analistas": int(_at(e, k, "numberOfAnalysts") or 0),
              "receita": _at(r, k, "avg"), "cresc_receita": _at(r, k, "growth")} for k, n in (("0y", "Ano fiscal atual"), ("+1y", "Próximo ano fiscal"))]
    if all(y["lpa"] is None for y in years) and not _n(pt.get("median")):
        raise NotFound("Nenhum analista cobre este ativo na fonte.")
    now, old = _at(tr, "0y", "current"), _at(tr, "0y", "90daysAgo")
    ch = now / old - 1 if now is not None and old and old > 0 else None
    n = years[0]["analistas"]
    way = "poucos analistas" if n < MIN_ANALISTAS else "sem dado" if ch is None else "subindo" if ch > LIMIAR else "caindo" if ch < -LIMIAR else "estáveis"
    votes = None
    if rec is not None and len(rec):
        z = rec.iloc[0]
        votes = {"compra": int(z["strongBuy"] + z["buy"]), "neutro": int(z["hold"]), "venda": int(z["sell"] + z["strongSell"])}
    up, dn = _at(rv, "0y", "upLast30days"), _at(rv, "0y", "downLast30days")
    return {"anos": years, "analistas": n, "direcao": way, "mudanca_90d": ch, "revisoes": {"sobe": int(up or 0), "desce": int(dn or 0)} if up is not None or dn is not None else None,
            "alvo": {k: _n(pt.get(v)) for k, v in (("min", "low"), ("mediana", "median"), ("max", "high"))} if _n(pt.get("median")) else None,
            "recomendacoes": votes, "moeda": str(e["currency"].iloc[0]) if e is not None and len(e) and "currency" in e else None}


def _yahoo(asset) -> dict:
    import yfinance as yf
    return YAHOO.call(lambda: parse(yf.Ticker(asset.yahoo)))


def get(asset) -> dict | None:
    """None quando a classe não tem analistas de lucro ou a fonte não tem dado."""
    if asset.cls != "acao":
        return None
    try:
        v, when, old = cached(f"estimativas_{asset.symbol}", 24, lambda: _yahoo(asset), "yahoo")
        return {**v, "criado": when, "vencido": old}
    except Exception:  # noqa: BLE001 — contexto opcional nunca derruba a análise
        return None
