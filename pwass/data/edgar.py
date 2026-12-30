"""Demonstrativos oficiais dos EUA: SEC EDGAR, API XBRL (companyfacts), sem chave.

A SEC exige nome e e-mail de contato em cada requisição (SEC_USER_AGENT, em Configurações).
Só aceita quem entrega 10-K/10-Q em US GAAP e dólar: em ADR (20-F) a quantidade de ações é a do
papel de origem, não a do ADR, e a conta por ação ficaria errada.
"""
from __future__ import annotations

from datetime import date

from pwass.core import secrets
from pwass.data.base import NeedsKey, NotFound, Provider
from pwass.data.macro import cached

_REV = ("RevenuesNetOfInterestExpense", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "SalesRevenueGoodsNet")
_FLOW = {
    "receita": _REV, "bruto": ("GrossProfit",), "ebit": ("OperatingIncomeLoss",),
    "lucro": ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"),
    "cfo": ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
    "da": ("DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization", "DepreciationAmortizationAndOther"),
    "_lair": ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
              "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"),
    "_juros": ("InterestExpense", "InterestExpenseNonoperating"), "_custo": ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
    "_dep": ("Depreciation",), "_amort": ("AmortizationOfIntangibleAssets",)}
_STOCK = {
    "ativo": ("Assets",), "ativo_circ": ("AssetsCurrent",), "passivo_circ": ("LiabilitiesCurrent",), "pl": ("StockholdersEquity",),
    "_pl_total": ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",), "minor": ("MinorityInterest",),
    "_cx": ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
    "_aplic": ("ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"),
    "div_lp": ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"), "_div_total_lp": ("LongTermDebt",),
    "_div_cp": ("DebtCurrent",), "_parcela": ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"),
    "_curto": ("ShortTermBorrowings", "CommercialPaper")}
_D = date.fromisoformat


class Edgar(Provider):
    id, name = "sec", "SEC EDGAR"
    provides = "Demonstrativos oficiais das empresas americanas e datas dos resultados"
    limit = "10 req/s; app usa ~4"
    delay = "oficial, no dia da entrega"
    terms = "Dados públicos; exige nome e e-mail de contato"
    min_interval = 0.25
    timeout = 60
    key_name = "SEC_USER_AGENT"

    def json(self, url: str) -> dict:
        return self.call(lambda: self.get(url, headers={"User-Agent": agent()}).json())

    def text(self, url: str) -> str:
        return self.call(lambda: self.get(url, headers={"User-Agent": agent()}).text)

    def ping(self):
        self.call(lambda: self.get("https://data.sec.gov/submissions/CIK0000320193.json", headers={"User-Agent": agent()}), retries=0)


SEC = Edgar()


def agent() -> str:
    v = secrets.get("SEC_USER_AGENT")
    if not v or "@" not in v:
        raise NeedsKey("A SEC pede nome e e-mail de contato: preencha “SEC EDGAR” em Configurações, aba Chaves.")
    return v


def cik(ticker: str) -> int:
    m = cached("sec_ciks", 24 * 7, lambda: {r["ticker"].upper(): int(r["cik_str"]) for r in SEC.json("https://www.sec.gov/files/company_tickers.json").values()}, "sec")[0]
    c = m.get(ticker.upper().replace(".", "-"))
    if c is None:
        raise NotFound(f"SEC: {ticker} não está na lista de empresas")
    return c


def _profile(ticker: str) -> dict:
    """Nome, setor (SIC) e datas dos comunicados de resultado (8-K com item 2.02)."""
    def run():
        d = SEC.json(f"https://data.sec.gov/submissions/CIK{cik(ticker):010d}.json")
        r = d["filings"]["recent"]
        return {"nome": d.get("name"), "sic": int(d.get("sic") or 0), "ramo": d.get("sicDescription"),
                "resultados": [x for f, x, i in zip(r["form"], r["filingDate"], r["items"]) if f == "8-K" and "2.02" in i][:12],
                "form4": [[x, a, d] for f, x, a, d in zip(r["form"], r["filingDate"], r["accessionNumber"], r["primaryDocument"]) if f == "4"][:100]}
    return cached(f"sec_perfil_{ticker}", 24, run, "sec")[0]


def result_dates(ticker: str) -> list[str]:
    return _profile(ticker)["resultados"]


def form4(ticker: str) -> list[list[str]]:
    """[[data de entrega, protocolo, documento]] do mais novo para o mais antigo."""
    return _profile(ticker)["form4"]


def company(ticker: str) -> dict:
    """Fatos crus (vários MB: não são guardados, só o resultado já normalizado)."""
    p = _profile(ticker)
    return {**p, "fatos": SEC.json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik(ticker):010d}.json")}


def is_financial(sic: int) -> bool:
    """Bancos, crédito e seguradoras: DCF e EV/EBITDA não se aplicam."""
    return 6000 <= sic <= 6163 or 6300 <= sic <= 6399


# ------------------------------------------------------------------ leitura do XBRL
def _facts(g: dict, tag: str, unit: str = "USD", forms: tuple = ("10-K", "10-Q")) -> dict[tuple, float]:
    """{(início, fim): valor} dos formulários pedidos; período reapresentado vale o entregue por último."""
    out = {}
    for x in sorted(g.get(tag, {}).get("units", {}).get(unit, []), key=lambda x: x["filed"]):
        if x["form"].startswith(forms):
            out[(_D(x["start"]) if x.get("start") else None, _D(x["end"]))] = float(x["val"])
    return out


def _annual(f: dict) -> dict[date, float]:
    """Exercícios fechados. `f` só com 10-K: há quem publique 12 meses móveis no 10-Q (Amazon)."""
    return {e: v for (s, e), v in f.items() if s and 350 <= (e - s).days <= 380}


def _ttm(f: dict, an: dict[date, float], ref: date) -> float | None:
    """Último ano fiscal + acumulado do ano − mesmo acumulado do ano anterior."""
    if ref in an:
        return an[ref]
    last = max((e for e in an if e < ref), default=None)
    if not last or (ref - last).days > 300:
        return None
    near = lambda a, b, k: abs((a - b).days - k) <= 10  # noqa: E731
    now = next(((s, v) for (s, e), v in f.items() if s and e == ref and near(s, last, 1)), None)
    if not now:
        return None
    old = next((v for (s, e), v in f.items() if s and near(ref, e, 365) and near(now[0], s, 365)), None)
    return an[last] + now[1] - old if old is not None else None


def _add(*v):
    v = [x for x in v if x is not None]
    return sum(v) if v else None


def _derive(r: dict) -> dict:
    """Linhas que nem toda empresa declara: monta a partir das partes, sem estimar nada."""
    if r.get("ebit") is None and r.get("_lair") is not None and r.get("_juros") is not None:
        r["ebit"], r["_ebit_montado"] = r["_lair"] + r["_juros"], True
    if r.get("bruto") is None and r.get("_custo") is not None and r.get("receita") is not None:
        r["bruto"] = r["receita"] - r["_custo"]
    if r.get("da") is None and r.get("_dep") is not None:
        r["da"] = _add(r["_dep"], r.get("_amort"))
    if r.get("capex") is not None:
        r["capex"] = abs(r["capex"])
    return r


def _balance(b: dict) -> dict:
    if b.get("pl") is None and b.get("_pl_total") is not None:
        b["pl"] = b["_pl_total"] - (b.get("minor") or 0)
    b["caixa"] = _add(b.get("_cx"), b.get("_aplic")) if b.get("_cx") is not None else None
    short = b["_div_cp"] if b.get("_div_cp") is not None else _add(b.get("_parcela"), b.get("_curto"))
    if b.get("div_lp") is not None:
        b["divida"] = _add(b["div_lp"], short)
    elif b.get("_div_total_lp") is not None:
        b["divida"] = _add(b["_div_total_lp"], b.get("_curto"))
    else:
        b["divida"] = None
    return b


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def parse(raw: dict) -> dict:
    """companyfacts → formato comum de fundamentos (sem fonte, setor nem avisos de mercado)."""
    g = raw.get("facts", {}).get("us-gaap", {})
    assets = _facts(g, "Assets")
    if not assets:
        raise NotFound("SEC: sem demonstrativos 10-K/10-Q em US GAAP e dólar")
    ref = max(e for _, e in assets)
    ttm, years = {}, {}
    for k, tags in _FLOW.items():
        fs = [(f, _annual(_facts(g, t, forms=("10-K",)))) for t in tags if (f := _facts(g, t))]
        if k == "cfo" and len(fs) > 1:  # mesmo número, rótulo trocado entre 10-K e 10-Q (AT&T)
            fs.append(({**fs[1][0], **fs[0][0]}, {**fs[1][1], **fs[0][1]}))
        vals = [_ttm(f, an, ref) for f, an in fs]
        i = next((i for i, v in enumerate(vals) if v is not None), None)
        ttm[k] = vals[i] if i is not None else None
        for _, an in ([fs[i]] if i is not None else []) + fs:  # o rótulo em uso hoje tem preferência em todos os anos
            for e, v in an.items():
                years.setdefault(e, {}).setdefault(k, v)
    at = lambda tags, e: next((v for t in tags if (v := _facts(g, t).get((None, e))) is not None), None)  # noqa: E731
    rows = []
    dil = _annual(_facts(g, "WeightedAverageNumberOfDilutedSharesOutstanding", "shares", ("10-K",)))
    for e in sorted(years):
        y = years[e]
        if y.get("receita") is None and y.get("lucro") is None:
            continue
        b = _balance({k: at(t, e) for k, t in _STOCK.items()})
        # semana 52/53: exercício que termina nos primeiros dias de janeiro pertence ao ano anterior
        ano = date.fromordinal(e.toordinal() - 6).year
        rows.append({"ano": ano, **{k: None for k in _FLOW if k[0] != "_"}, **_clean(_derive(y)), **_clean(b), "acoes": dil.get(e)})
    _derive(ttm)
    if ttm["receita"] is None or ttm["lucro"] is None or not rows:
        raise NotFound("SEC: receita ou lucro dos últimos 12 meses sem total único no arquivo")
    warn = ["EBIT montado como lucro antes dos impostos + despesa de juros: a empresa não declara lucro operacional."] if ttm.get("_ebit_montado") else []
    n, when = None, None
    for ns, tag in (("dei", "EntityCommonStockSharesOutstanding"), ("us-gaap", "CommonStockSharesOutstanding"), ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding")):
        f = _facts(raw["facts"].get(ns, {}), tag, "shares")
        cand = sorted(((e, s or e, v) for (s, e), v in f.items() if (ref - e).days <= 10 and v > 0), reverse=True)
        if cand:
            when, _, n = cand[0]
            break
    return {"ref": str(ref), "acoes": n, "acoes_em": str(when) if when else None, "anual": rows[-16:], "ttm": _clean(ttm),
            "balanco": _clean(_balance({k: at(t, ref) for k, t in _STOCK.items()})), "avisos": warn, "idade_dias": (date.today() - ref).days}
