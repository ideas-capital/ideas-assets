"""Juros, inflação, câmbio e dados on-chain, com cópia local para funcionar offline."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from pwass.core import db, secrets
from pwass.data import brasil, fred
from pwass.data.base import NotFound, Provider, ProviderError


class BCB(Provider):
    id, name = "bcb", "Banco Central (SGS e Focus)"
    provides = "Selic, CDI, IPCA, PTAX e expectativa de inflação"
    limit = "sem limite publicado; app consulta a cada 6 h"
    delay = "oficial, diário/mensal"
    terms = "Dados abertos do BCB"

    def ping(self):
        self.call(lambda: brasil.sgs(432, last=1, timeout=20), retries=0)


class Tesouro(Provider):
    id, name = "tesouro", "Tesouro Transparente"
    provides = "Taxas de todos os títulos do Tesouro Direto"
    limit = "arquivo único de ~15 MB; app baixa 1×/dia"
    delay = "oficial, diário"
    terms = "Dados abertos (ODbL)"
    timeout = 180

    def ping(self):
        rates_br()


class Fred(Provider):
    id, name = "fred", "FRED (Fed de St. Louis)"
    provides = "Juros, inflação e crédito dos EUA"
    limit = "CSV público sem chave; app consulta a cada 12 h"
    delay = "oficial, diário/mensal"
    terms = "Uso pessoal, citar a fonte"

    def ping(self):
        self.call(lambda: fred.series("DGS10", timeout=20), retries=0)


class CoinMetrics(Provider):
    id, name = "coinmetrics", "CoinMetrics Community"
    provides = "On-chain de BTC e ETH: MVRV, preço realizado, endereços ativos"
    limit = "10 req/6 s"
    delay = "diário"
    terms = "CC BY-NC 4.0: uso não comercial"
    min_interval = 0.7

    def series(self, base: str) -> pd.DataFrame:
        rows, url = [], "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
        params = {"assets": base.lower(), "metrics": "CapMVRVCur,AdrActCnt,PriceUSD", "page_size": 10000, "start_time": "2012-01-01"}
        d = self.call(lambda: self.get(url, params).json())
        rows += d["data"]
        if not rows:
            raise NotFound(f"CoinMetrics não cobre {base}")
        df = pd.DataFrame(rows)
        df.index = pd.to_datetime(df["time"]).dt.tz_localize(None)
        return df[[c for c in ("CapMVRVCur", "AdrActCnt", "PriceUSD") if c in df]].apply(pd.to_numeric, errors="coerce")

    def ping(self):
        self.call(lambda: self.get("https://community-api.coinmetrics.io/v4/catalog-v2/asset-metrics", {"assets": "btc", "metrics": "CapMVRVCur"}), retries=0)


class CoinGecko(Provider):
    id, name = "coingecko", "CoinGecko"
    provides = "Dominância e capitalização total do mercado cripto"
    limit = "~5–15 req/min sem chave (varia); 30/min com chave Demo grátis"
    delay = "~1–5 min"
    terms = "Atribuição obrigatória à CoinGecko"
    min_interval = 6
    key_name = "COINGECKO_API_KEY"

    def _headers(self):
        k = secrets.get("COINGECKO_API_KEY")
        return {"x-cg-demo-api-key": k} if k else {}

    def global_(self) -> dict:
        d = self.call(lambda: self.get("https://api.coingecko.com/api/v3/global", headers=self._headers()).json(), retries=0)["data"]
        return {"btc_dom": d["market_cap_percentage"]["btc"], "eth_dom": d["market_cap_percentage"]["eth"],
                "cap_usd": d["total_market_cap"]["usd"], "vol_usd": d["total_volume"]["usd"]}

    def ping(self):
        self.global_()


BCB_, TESOURO, FRED, COINMETRICS, COINGECKO = BCB(), Tesouro(), Fred(), CoinMetrics(), CoinGecko()
PROVIDERS = {p.id: p for p in (BCB_, TESOURO, FRED, COINMETRICS, COINGECKO)}


def cached(key: str, max_age_h: float, fn, source: str) -> tuple[object, str, bool]:
    """(valor, criado, vencido?). Se a rede falhar, devolve a última cópia marcada como vencida."""
    hit = db.cache_get(key, max_age_h * 3600)
    if hit:
        return hit[0], hit[2], False
    try:
        v = fn()
        db.cache_put(key, v, source)
        return v, db.now(), False
    except Exception:  # noqa: BLE001 — qualquer falha cai na cópia local
        old = db.cache_get(key, None)
        if old:
            return old[0], old[2], True
        raise


def _br_indicators() -> dict:
    s = lambda sid: BCB_.call(lambda: brasil.sgs(sid, last=1))  # noqa: E731
    out = {}
    for k, sid in (("selic", 432), ("cdi", 4389), ("ipca_12m", 13522), ("ptax", 1)):
        v = s(sid)
        out[k] = {"valor": float(v.iloc[-1]), "data": f"{v.index[-1]:%Y-%m-%d}"}
    f, d = BCB_.call(brasil.focus_ipca_12m)
    out["focus_ipca"] = {"valor": f, "data": datetime.strptime(d, "%d/%m/%Y").strftime("%Y-%m-%d")}
    return out


def _tesouro() -> dict:
    df = brasil.tesouro_hoje(TESOURO.call(lambda: brasil.tesouro(TESOURO.timeout)))
    df = df[df["Taxa"] > 0]
    cut = pd.Timestamp.now() + pd.Timedelta(days=5 * 365)
    out = {"data": f"{df['Data'].max():%Y-%m-%d}"}
    for key, title in (("pre", "Tesouro Prefixado"), ("ipca", "Tesouro IPCA+")):
        t = df[df["Titulo"] == title].sort_values("Vencimento")
        long = t[t["Vencimento"] >= cut]
        r = (long if len(long) else t.tail(1)).iloc[0]
        out[key] = {"taxa": float(r["Taxa"]), "vencimento": f"{r['Vencimento']:%Y-%m-%d}"}
    out["titulos"] = [{"titulo": r.Titulo, "vencimento": f"{r.Vencimento:%Y-%m-%d}", "taxa": float(r.Taxa)} for r in df.itertuples()]
    return out


def brazil():
    return cached("macro_br", 6, _br_indicators, "bcb")


def rates_br():
    return cached("tesouro_direto", 20, _tesouro, "tesouro")


def us_yield10() -> tuple[float, str, bool]:
    """Treasury de 10 anos em %: FRED; se falhar, índice ^TNX do Yahoo."""
    def run():
        try:
            s = FRED.call(lambda: fred.series("DGS10", timeout=15), retries=0)
            return {"valor": float(s.iloc[-1]), "data": f"{s.index[-1]:%Y-%m-%d}", "fonte": "FRED"}
        except ProviderError:
            from pwass.data import history
            h = history.get("^TNX")
            return {"valor": h.price, "data": f"{h.df.index[-1]:%Y-%m-%d}", "fonte": "Yahoo (^TNX)"}
    return cached("us10y", 12, run, "fred")


def us_yields() -> tuple[dict, str, bool]:
    """Curva de Treasuries: {'data', 'taxas': {prazo em anos: %}}."""
    def run():
        s = {y: FRED.call(lambda sid=sid: fred.series(sid, timeout=20), retries=0) for y, sid in (("0.25", "DGS3MO"), ("1", "DGS1"), ("2", "DGS2"), ("3", "DGS3"), ("5", "DGS5"), ("10", "DGS10"))}
        return {"data": f"{min(x.index[-1] for x in s.values()):%Y-%m-%d}", "taxas": {y: float(x.iloc[-1]) for y, x in s.items()}}
    return cached("treasuries", 12, run, "fred")


def cash_index(currency: str) -> pd.Series:
    """Dinheiro parado rendendo juro desde 2010: CDI diário (BRL) ou T-Bill de 3 meses (USD). Índice que começa em 1."""
    def run():
        if currency == "BRL":
            # séries diárias do BCB aceitam no máximo 10 anos por consulta
            y, parts = datetime.now().year, []
            for a in range(2010, y + 1, 8):
                b = min(a + 7, y)
                parts.append(BCB_.call(lambda a=a, b=b: brasil.sgs(12, start=f"01/01/{a}", end=f"31/12/{b}")))
            r = pd.concat(parts) / 100
        else:
            t = FRED.call(lambda: fred.series("DGS3MO", timeout=30))["2010-01-01":].dropna() / 100
            r = (1 + t.shift(1).bfill()) ** (t.index.to_series().diff().dt.days.fillna(0) / 365) - 1
        x = (1 + r).cumprod()
        return {"i": [f"{d:%Y-%m-%d}" for d in x.index], "v": [round(float(v), 8) for v in x]}
    v = cached(f"caixa_{currency}", 24, run, "bcb" if currency == "BRL" else "fred")[0]
    return pd.Series(v["v"], pd.to_datetime(v["i"]), dtype=float)


def usdbrl() -> tuple[float, str]:
    """Dólar para converter a carteira: Yahoo; reserva PTAX."""
    from pwass.data import history
    try:
        h = history.get("BRL=X")
        return h.price, f"Yahoo {h.df.index[-1]:%d/%m/%Y}"
    except Exception:  # noqa: BLE001
        v = brazil()[0]["ptax"]
        return v["valor"], f"PTAX {v['data']}"


def onchain(base: str) -> tuple[pd.DataFrame, str, bool]:
    def run():
        df = COINMETRICS.series(base)
        return {"i": [f"{d:%Y-%m-%d}" for d in df.index], **{c: [None if pd.isna(x) else float(x) for x in df[c]] for c in df}}
    v, when, old = cached(f"onchain_{base}", 12, run, "coinmetrics")
    df = pd.DataFrame({k: x for k, x in v.items() if k != "i"}, index=pd.to_datetime(v["i"]), dtype=float)
    return df, when, old


def dominance():
    return cached("cripto_global", 1, COINGECKO.global_, "coingecko")


def age_h(iso: str) -> float:
    return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 3600
