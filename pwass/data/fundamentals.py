"""Fundamentos num formato único, venham da CVM (Brasil) ou do Yahoo (EUA).

Saída: {'fonte','moeda','ref','financeira','acoes','anual':[...],'ttm':{},'balanco':{},'avisos':[]}
Valores monetários em unidades da moeda; `acoes` já é por ticker negociado (unit considerada).
"""
from __future__ import annotations

import math

import pandas as pd

from pwass.core import db
from pwass.data import assets as A
from pwass.data import cvm
from pwass.data.base import ProviderError
from pwass.data.macro import cached
from pwass.data.quotes import YAHOO


class NoFundamentals(RuntimeError):
    """Motivo legível de não haver base para preço justo."""


def _f(x):
    try:
        x = float(x)
        return None if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError):
        return None


def get(asset: A.Asset, progress=None) -> dict:
    if asset.cls == "bdr":
        raise NoFundamentals("BDR: analise a ação original no exterior (o BDR replica aquele papel mais o câmbio).")
    if asset.cls not in ("acao",):
        raise NoFundamentals(f"{asset.cls_label} não tem demonstrativos de empresa.")
    if asset.market == "B3":
        return _brazil(asset, progress)
    v, _, old = cached(f"fund_{asset.symbol}", 24, lambda: _yahoo(asset), "yahoo")
    if old:
        v["avisos"] = v["avisos"] + ["Fundamentos vieram da última cópia salva (fonte indisponível agora)."]
    return v


def _brazil(asset, progress) -> dict:
    warn = []
    try:
        cvm.ensure_companies(progress=progress)
    except ProviderError as e:
        warn.append(f"CVM indisponível agora ({e}); usando o que já estava salvo.")
    c = cvm.company(asset.symbol)
    if not c or c["anual"].empty:
        raise NoFundamentals(f"A CVM não tem balanços associados a {asset.symbol}." + (f" {warn[0]}" if warn else ""))
    if not c["fator"]:
        raise NoFundamentals("Não foi possível confirmar quantas ações compõem a unit; preço por unit ficaria errado.")
    rows = []
    for d, r in c["anual"].iterrows():
        x = {k: _f(v) for k, v in r.items()}
        x["lucro"] = cvm.net_income(x)
        rows.append({"ano": d.year, **x})
    ttm = {k: _f(v) for k, v in c["ttm"].items()}
    ttm["lucro"] = cvm.net_income(ttm)
    shares = c["acoes"]
    if shares:
        shares /= c["fator"]
    else:
        warn.append("Número de ações não informado na CVM.")
    age = (pd.Timestamp.now() - c["ref"]).days
    if age > 200:
        warn.append(f"Último balanço é de {c['ref']:%d/%m/%Y}.")
    for r in [*rows, ttm]:
        r["da"] = abs(r["da"]) if r.get("da") is not None else None
        r["capex"] = abs(r["capex"]) if r.get("capex") is not None else None
        r["ir"] = r.get("ir")
    fin = all(r.get("ebit") is None for r in rows)
    return {"fonte": "CVM (DFP/ITR, dados oficiais)", "moeda": "BRL", "ref": f"{c['ref']:%Y-%m-%d}", "nome": c["nome"],
            "financeira": fin, "acoes": shares, "anual": rows, "ttm": ttm, "balanco": c["balanco"], "avisos": warn,
            "idade_dias": age}


_INC = {"receita": ("Total Revenue", "Operating Revenue"), "bruto": ("Gross Profit",), "ebit": ("EBIT", "Operating Income"),
        "lucro": ("Net Income Common Stockholders", "Net Income"), "da": ("Reconciled Depreciation",)}
_CF = {"cfo": ("Operating Cash Flow",), "capex": ("Capital Expenditure",)}
_BS = {"ativo": ("Total Assets",), "ativo_circ": ("Current Assets",), "passivo_circ": ("Current Liabilities",),
       "caixa": ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"), "divida": ("Total Debt",),
       "pl": ("Stockholders Equity", "Common Stock Equity"), "minor": ("Minority Interest",), "acoes": ("Ordinary Shares Number", "Share Issued"),
       "div_lp": ("Long Term Debt",)}


def _pick(df, names, col):
    for n in names:
        if df is not None and n in df.index and col in df.columns:
            v = _f(df.loc[n, col])
            if v is not None:
                return v
    return None


def _yahoo(asset) -> dict:
    import yfinance as yf

    def run():
        t = yf.Ticker(asset.yahoo)
        info = t.info or {}
        if not info.get("quoteType"):
            raise ProviderError("Yahoo não devolveu fundamentos")
        return info, t.income_stmt, t.cashflow, t.balance_sheet, t.ttm_income_stmt, t.ttm_cashflow, t.quarterly_balance_sheet
    info, inc, cf, bs, tinc, tcf, qbs = YAHOO.call(run)
    warn = []
    cur, fin = info.get("currency"), info.get("financialCurrency")
    if fin and cur and fin != cur:
        raise NoFundamentals(f"Balanço em {fin} e preço em {cur} (ADR): a conta por ação ficaria distorcida.")
    if inc is None or inc.empty:
        raise NoFundamentals("O Yahoo não tem demonstrativos deste ativo.")
    rows = []
    for d in sorted(inc.columns):
        r = {"ano": d.year, **{k: _pick(inc, n, d) for k, n in _INC.items()}, **{k: _pick(cf, n, d) for k, n in _CF.items()},
             **{k: _pick(bs, n, d) for k, n in _BS.items()}}
        if r["receita"] or r["lucro"]:
            r["capex"] = abs(r["capex"]) if r["capex"] is not None else None
            rows.append(r)
    last = lambda df: df.columns[0] if df is not None and len(df.columns) else None  # noqa: E731
    ttm = {**{k: _pick(tinc, n, last(tinc)) for k, n in _INC.items()}, **{k: _pick(tcf, n, last(tcf)) for k, n in _CF.items()}}
    if not ttm.get("receita") or ttm.get("lucro") is None:
        ttm = {k: rows[-1].get(k) for k in (*_INC, *_CF)}
        warn.append("Sem últimos 12 meses; usando o último ano fiscal.")
    ttm["capex"] = abs(ttm["capex"]) if ttm.get("capex") is not None else None
    q = qbs if qbs is not None and len(qbs.columns) else bs
    bal = {k: _pick(q, n, last(q)) for k, n in _BS.items()}
    # defesa contra balanço em outra moeda com rótulo errado
    tr = _f(info.get("totalRevenue"))
    if tr and ttm.get("receita") and not 0.6 < ttm["receita"] / tr < 1.7:
        raise NoFundamentals("Os números do Yahoo se contradizem (provável troca de moeda no balanço); preço justo não calculado.")
    fin_sector = info.get("sector") == "Financial Services" and not any(k in (info.get("industry") or "") for k in ("Credit Services", "Financial Data", "Capital Markets"))
    shares = _f(info.get("impliedSharesOutstanding")) or _f(info.get("sharesOutstanding"))
    ref = last(tinc) or last(inc)
    return {"fonte": "Yahoo Finance (não oficial)", "moeda": cur or "USD", "ref": f"{ref:%Y-%m-%d}", "nome": info.get("longName"),
            "setor": info.get("sector"), "industria": info.get("industry"), "resumo": (info.get("longBusinessSummary") or "")[:600],
            "financeira": fin_sector, "acoes": shares, "anual": rows, "ttm": ttm, "balanco": bal, "avisos": warn,
            "idade_dias": (pd.Timestamp.now() - ref).days}


# ------------------------------------------------------------------ pares
def peer_group(symbol: str) -> tuple[str, list[str]] | None:
    for g, ts in A.config()["pares"].items():
        if symbol in ts:
            return g, [t for t in ts if t != symbol]
    return None


def multiples(ticker: str) -> dict | None:
    """P/L, P/VP e EV/EBITDA correntes de um ticker (Yahoo, cache de 24 h)."""
    def run():
        import yfinance as yf
        i = YAHOO.call(lambda: yf.Ticker(A.resolve(ticker, catalog={}).yahoo).info or {})
        if not i.get("quoteType"):
            raise ProviderError("sem múltiplos")
        return {"pl": _f(i.get("trailingPE")), "pvp": _f(i.get("priceToBook")), "ev_ebitda": _f(i.get("enterpriseToEbitda")),
                "roe": _f(i.get("returnOnEquity"))}
    try:
        return cached(f"mult_{ticker}", 24, run, "yahoo")[0]
    except Exception:  # noqa: BLE001 — um par sem dado não derruba os outros
        return None


def peers(symbol: str) -> dict | None:
    """Medianas dos comparáveis, com quem entrou na conta."""
    g = peer_group(symbol)
    if not g:
        return None
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:
        ms = dict(zip(g[1], ex.map(multiples, g[1])))
    out = {"grupo": g[0], "itens": {t: m for t, m in ms.items() if m}}
    for k, lo, hi in (("pl", 1, 60), ("pvp", 0.1, 30), ("ev_ebitda", 1, 40)):
        v = [m[k] for m in out["itens"].values() if m.get(k) and lo < m[k] < hi]
        out[k] = float(pd.Series(v).median()) if len(v) >= 2 else None
    return out


def clear() -> None:
    db.execute("DELETE FROM cache WHERE chave LIKE 'fund_%' OR chave LIKE 'mult_%'")
