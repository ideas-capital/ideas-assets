"""Composição de ETF: taxa, setores e maiores posições (Yahoo; só as ~10 maiores são públicas de graça)."""
from __future__ import annotations

import math

from pwass.data import assets as A
from pwass.data.base import NotFound
from pwass.data.macro import cached
from pwass.data.quotes import YAHOO

SETORES = {"technology": "Tecnologia", "financial_services": "Financeiro", "healthcare": "Saúde", "consumer_cyclical": "Consumo cíclico", "consumer_defensive": "Consumo básico",
           "communication_services": "Comunicação", "industrials": "Indústria", "energy": "Energia", "utilities": "Serviços públicos", "basic_materials": "Materiais básicos",
           "realestate": "Imobiliário"}
CLASSES = {"stockPosition": "Ações", "bondPosition": "Renda fixa", "cashPosition": "Caixa", "preferredPosition": "Preferenciais", "convertiblePosition": "Conversíveis", "otherPosition": "Outros"}


def _n(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def parse(f) -> dict:
    """`f`: objeto funds_data do yfinance."""
    ov, op, top = f.fund_overview or {}, f.fund_operations, f.top_holdings
    ops = lambda c: _n(op.iloc[:, c].get("Annual Report Expense Ratio")) if op is not None and op.shape[1] > c else None  # noqa: E731
    ok = lambda x: x if x and 0 < x < 0.1 else None  # noqa: E731
    cat = ov.get("categoryName") or ""
    return {"categoria": cat, "gestora": ov.get("family"), "taxa": ok(ops(0)), "taxa_categoria": ok(ops(1)),
            "alavancado": any(w in cat for w in ("Leveraged", "Inverse")),
            "posicoes": [{"simbolo": str(s), "nome": str(r["Name"]), "peso": float(r["Holding Percent"])} for s, r in top.iterrows() if _n(r["Holding Percent"])] if top is not None else [],
            "setores": {SETORES.get(k, k): float(v) for k, v in sorted((f.sector_weightings or {}).items(), key=lambda x: -(_n(x[1]) or 0)) if _n(v)},
            "classes": {CLASSES.get(k, k): float(v) for k, v in (f.asset_classes or {}).items() if _n(v)}}


def _yahoo(ticker: str) -> dict:
    import yfinance as yf
    from yfinance.exceptions import YFDataException

    def run():
        try:
            return parse(yf.Ticker(ticker).funds_data)
        except YFDataException as e:
            raise NotFound(f"O Yahoo não publica a composição de {ticker}.") from e
    return YAHOO.call(run)


def get(asset: A.Asset) -> dict:
    """ETF da B3 que replica um fundo americano mostra a carteira dele, com aviso; a taxa daqui é outra."""
    mirror = A.config()["etf_espelho"].get(asset.symbol)
    if asset.market == "B3" and not mirror:
        raise NotFound(f"Não há fonte gratuita integrada para a composição de {asset.symbol}.")
    t = mirror or asset.yahoo
    v, when, old = cached(f"etf_{t}", 24 * 7, lambda: _yahoo(t), "yahoo")
    return {**v, "espelho": mirror, "criado": when, "vencido": old, **({"taxa": None, "taxa_categoria": None} if mirror else {})}
