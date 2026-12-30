"""Provedores de cotação. Ordem de preferência por classe em `ORDER`."""
from __future__ import annotations

import io
import time
import zipfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from pwass.core import db, secrets
from pwass.data.base import COLS, NotFound, Provider, ProviderError, frame

SP = ZoneInfo("America/Sao_Paulo")


class Yahoo(Provider):
    id, name = "yahoo", "Yahoo Finance (yfinance)"
    provides = "B3, EUA, ETFs, índices, câmbio e cripto: diário e 1 h (730 dias), proventos e desdobramentos"
    limit = "não oficial; app limita a ~3 req/s"
    delay = "15 min (B3 e bolsas); quase imediato em cripto"
    terms = "Uso pessoal; fonte não oficial"
    min_interval = 0.3

    def supports(self, asset, tf):
        return bool(asset.yahoo) and tf in ("1d", "1h")

    def bars(self, asset, tf, start=None):
        import yfinance as yf

        def run():
            t = yf.Ticker(asset.yahoo)
            kw = dict(interval=tf, auto_adjust=False, actions=True)
            if tf == "1h":
                kw["period"] = "730d" if start is None else "1mo"
            elif start is None:
                kw["period"] = "max"
            else:
                kw["start"] = start.strftime("%Y-%m-%d")
            df = t.history(**kw)
            meta = dict(t.history_metadata or {}) if not df.empty else {}
            if df.empty:  # distingue "ativo não existe" de "Yahoo fora do ar"
                probe = self.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{asset.yahoo}",
                                 {"range": "5d", "interval": "1d"})
                if (probe.json().get("chart", {}).get("result") or [{}])[0].get("timestamp"):
                    raise ProviderError("Yahoo respondeu sem candles; tente de novo em instantes")
                raise NotFound(f"Yahoo não tem dados de {asset.symbol}")
            return df, meta

        df, meta = self.call(run)
        df = df.rename(columns={"Stock Splits": "Splits"})
        for c in ("Dividends", "Splits"):
            if c not in df:
                df[c] = 0.0
        df = df[COLS].copy()
        idx = pd.DatetimeIndex(df.index)
        if tf == "1d":
            df.index = idx.tz_localize(None).normalize() if idx.tz is not None else idx.normalize()
        else:
            df.index = idx.tz_convert("UTC").tz_localize(None)
        q = meta.get("regularMarketTime")
        fixed = []
        if tf == "1d" and asset.market in ("B3", "EUA") and asset.cls != "cambio" and q is not None:
            day = pd.Timestamp(q).tz_convert(meta.get("exchangeTimezoneName") or asset.tz).tz_localize(None).normalize()
            if needs_rebuild(df, day):
                df, fixed = self._rebuild(asset, df, day, meta.get("regularMarketPrice"))
        return df, {"reconstruido": fixed, "moeda": meta.get("currency"), "tipo": meta.get("instrumentType"),
                    "nome": meta.get("longName") or meta.get("shortName"), "fuso": meta.get("exchangeTimezoneName"),
                    "bolsa": meta.get("fullExchangeName"), "preco": meta.get("regularMarketPrice"),
                    "hora": pd.Timestamp(q).tz_convert("UTC").isoformat()
                    if q is not None and pd.Timestamp(q).tzinfo else None}

    def _rebuild(self, asset, df, day, price):
        """Monta o candle do último pregão com os de 1 h + o fechamento informado pela fonte."""
        import yfinance as yf
        full, df = df, df[df.index != day]
        fallback = df if full["Volume"].iloc[-21:-1].median() > 0 else full  # índice e papel sem volume: candle plano pode ser real
        try:
            h = self.call(lambda: yf.Ticker(asset.yahoo).history(period="5d", interval="1h", auto_adjust=False), retries=0)
        except ProviderError:
            return fallback, []
        h = h[h.index.tz_localize(None).normalize() == day] if len(h) else h
        if len(h) < 3 or not price:
            return fallback, []  # melhor ficar um pregão atrás do que usar candle falso
        row = {"Open": h["Open"].iloc[0], "High": max(h["High"].max(), price), "Low": min(h["Low"].min(), price), "Close": price,
               "Volume": h["Volume"].sum(), "Dividends": 0.0, "Splits": 0.0}
        return pd.concat([df, pd.DataFrame(row, index=[day])]), [f"{day:%Y-%m-%d}"]

    def ping(self):
        self.call(lambda: self.get("https://query1.finance.yahoo.com/v8/finance/chart/SPY",
                                   {"range": "1d", "interval": "1d"}), retries=0)


def needs_rebuild(df: pd.DataFrame, day: pd.Timestamp) -> bool:
    """De madrugada o Yahoo troca o candle do último pregão por um provisório (O=H=L=C, volume 0) ou o omite."""
    if day not in df.index:
        return len(df) > 0 and day > df.index[-1]
    r = df.loc[day]
    return bool(r["Volume"] == 0 and r["Open"] == r["High"] == r["Low"] == r["Close"])


class Brapi(Provider):
    id, name = "brapi", "brapi.dev"
    provides = "Catálogo completo da B3 (sem chave) e cotações; histórico grátis curto (3 meses)"
    limit = "20 req/min sem chave; sem chave só PETR4, VALE3, ITUB4 e MGLU3 têm histórico"
    delay = "~15–30 min no plano grátis"
    terms = "Termos da brapi.dev; chave grátis opcional"
    min_interval = 3.1
    key_name = "BRAPI_TOKEN"
    FREE = {"PETR4", "VALE3", "ITUB4", "MGLU3"}

    def _headers(self):
        k = secrets.get("BRAPI_TOKEN")
        return {"Authorization": f"Bearer {k}"} if k else {}

    def supports(self, asset, tf):
        return asset.market == "B3" and tf == "1d" and (asset.symbol in self.FREE or bool(secrets.get("BRAPI_TOKEN")))

    def bars(self, asset, tf, start=None):
        d = self.call(lambda: self.get(f"https://brapi.dev/api/quote/{asset.symbol}",
                                       {"range": "3mo", "interval": "1d"}, self._headers()).json())
        r = (d.get("results") or [{}])[0]
        rows = [(x["date"], x["open"], x["high"], x["low"], x["close"], x["volume"])
                for x in r.get("historicalDataPrice") or [] if x.get("close")]
        if not rows:
            raise NotFound(f"brapi não tem histórico de {asset.symbol}")
        df = frame(rows)
        df.index = df.index.tz_localize("UTC").tz_convert(SP).tz_localize(None).normalize()
        return df, {"moeda": r.get("currency"), "nome": r.get("longName"), "fuso": "America/Sao_Paulo",
                    "preco": r.get("regularMarketPrice"), "hora": r.get("regularMarketTime"), "curto": True}

    def catalog(self) -> dict[str, dict]:
        """Todos os papéis da B3 com tipo (ação, unit, FII, ETF, BDR...). Cache de 7 dias."""
        hit = db.cache_get("b3_catalogo", 7 * 86400)
        if hit:
            return hit[0]
        out: dict[str, dict] = {}
        try:
            for page in range(1, 6):
                d = self.call(lambda p=page: self.get("https://brapi.dev/api/quote/list", {"limit": 2000, "page": p},
                                                      self._headers()).json())
                for s in d.get("stocks", []):
                    out[s["stock"]] = {"nome": s.get("name"), "tipo": s.get("subType") or s.get("type"),
                                       "setor": s.get("subsector") or s.get("sector")}
                if not d.get("hasNextPage"):
                    break
            if len(out) > 500:
                db.cache_put("b3_catalogo", out, self.id)
                return out
        except ProviderError:
            pass
        old = db.cache_get("b3_catalogo", None)
        return old[0] if old else out

    def ping(self):
        self.call(lambda: self.get("https://brapi.dev/api/quote/PETR4", headers=self._headers()), retries=0)


class B3(Provider):
    id, name = "b3", "B3 (COTAHIST diário)"
    provides = "Fechamento oficial da bolsa; usado para conferir as outras fontes"
    limit = "arquivo público diário (~0,5 MB); no máximo 1 por pregão"
    delay = "fim do dia (oficial)"
    terms = "Dados públicos da B3"
    min_interval = 1.0
    timeout = 60

    def day(self, d: pd.Timestamp) -> dict[str, list]:
        """{ticker: [abertura, máxima, mínima, fechamento, quantidade]} do pregão, sem ajustes."""
        key = f"cotahist_{d:%Y%m%d}"
        hit = db.cache_get(key, None)
        if hit:
            return hit[0]

        def run():
            r = self.get(f"https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_D{d:%d%m%Y}.ZIP")
            if not r.content.startswith(b"PK"):
                raise NotFound(f"B3 não publicou arquivo em {d:%d/%m/%Y}")
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                return z.read(z.namelist()[0]).decode("latin-1")

        out = parse_cotahist(self.call(run))
        if out:
            db.cache_put(key, out, self.id)
        return out

    def ping(self):
        d = recent_session()
        for _ in range(6):
            try:
                self.day(d)
                return
            except NotFound:
                d = recent_session((datetime.now(SP).date() - d.date()).days + 1)
        raise ProviderError("B3 sem arquivo recente")


def parse_cotahist(text: str) -> dict[str, list]:
    """Layout oficial SeriesHistoricas_Layout.pdf: registro 01, mercado à vista (010), preços ÷ 100."""
    out = {}
    for ln in text.splitlines():
        if ln[:2] != "01" or ln[24:27] != "010" or ln[10:12] == "96":  # 96 = fracionário
            continue
        p = lambda a, b: int(ln[a:b]) / 100  # noqa: E731
        factor = int(ln[210:217] or 1) or 1   # cotação por lote de 1.000, por exemplo
        out[ln[12:24].strip()] = [round(x / factor, 6) for x in (p(56, 69), p(69, 82), p(82, 95), p(108, 121))] + [int(ln[152:170])]
    return out


_MS = {"1d": 86_400_000, "4h": 14_400_000, "1h": 3_600_000}


class Binance(Provider):
    id, name = "binance", "Binance (dados públicos)"
    provides = "Cripto em USDT: diário, 4 h e 1 h, com volume real da corretora"
    limit = "6.000 de peso/min (app usa < 1%)"
    delay = "tempo quase real"
    terms = "Endpoint público de dados de mercado, sem chave"
    min_interval = 0.12
    BASE = "https://data-api.binance.vision/api/v3"
    DEPTH = {"4h": 4000, "1h": 4000}

    def supports(self, asset, tf):
        return asset.cls == "cripto" and tf in _MS

    def bars(self, asset, tf, start=None):
        step = _MS[tf]
        now = int(time.time() * 1000)
        if start is not None:
            cur = int(start.timestamp() * 1000)
        elif tf == "1d":
            cur = int(pd.Timestamp("2017-08-01").timestamp() * 1000)
        else:
            cur = now - self.DEPTH[tf] * step
        rows: list = []
        while cur < now:
            def run(c=cur):
                try:
                    return self.get(f"{self.BASE}/klines", {"symbol": f"{asset.base}USDT", "interval": tf,
                                                            "startTime": c, "limit": 1000}).json()
                except ProviderError as e:
                    if "HTTP 400" in str(e):
                        raise NotFound(f"Binance não lista {asset.base}/USDT") from e
                    raise
            part = self.call(run)
            if not part:
                break
            rows += [r[:6] for r in part]
            nxt = part[-1][0] + step
            if len(part) < 1000 or nxt <= cur:
                break
            cur = nxt
        if not rows:
            raise NotFound(f"Binance não tem dados de {asset.base}")
        df = frame(rows, unit="ms")
        return df, {"moeda": "USD", "cotado_em": "USDT", "fuso": "UTC", "preco": float(df["Close"].iloc[-1]),
                    "hora": pd.Timestamp.now(tz="UTC").isoformat()}

    def ping(self):
        self.call(lambda: self.get(f"{self.BASE}/ping"), retries=0)


class Kraken(Provider):
    id, name = "kraken", "Kraken"
    provides = "Cripto em US$: últimos 720 candles (reserva)"
    limit = "~1 req/s"
    delay = "tempo quase real"
    terms = "API pública, sem chave"
    min_interval = 1.1

    def supports(self, asset, tf):
        return asset.cls == "cripto" and tf in _MS

    def bars(self, asset, tf, start=None):
        pair = {"BTC": "XBTUSD"}.get(asset.base, f"{asset.base}USD")
        d = self.call(lambda: self.get("https://api.kraken.com/0/public/OHLC",
                                       {"pair": pair, "interval": _MS[tf] // 60000}).json())
        if d.get("error"):
            raise NotFound(f"Kraken: {d['error'][0]}")
        rows = next(v for k, v in d["result"].items() if k != "last")
        df = frame([(r[0], r[1], r[2], r[3], r[4], r[6]) for r in rows])
        return df, {"moeda": "USD", "fuso": "UTC", "preco": float(df["Close"].iloc[-1]), "curto": True,
                    "hora": pd.Timestamp.now(tz="UTC").isoformat()}

    def ping(self):
        self.call(lambda: self.get("https://api.kraken.com/0/public/Time"), retries=0)


class Coinbase(Provider):
    id, name = "coinbase", "Coinbase Exchange"
    provides = "Preço de cripto em US$ para conferir a Binance"
    limit = "10 req/s"
    delay = "tempo quase real"
    terms = "API pública, sem chave"
    min_interval = 0.2

    def last(self, base: str) -> float:
        r = self.call(lambda: self.get(f"https://api.exchange.coinbase.com/products/{base}-USD/ticker").json())
        return float(r["price"])

    def ping(self):
        self.last("BTC")


def recent_session(days_back: int = 1) -> pd.Timestamp:
    d = datetime.now(SP).date() - timedelta(days=days_back)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return pd.Timestamp(d)


YAHOO, BRAPI, B3P, BINANCE, KRAKEN, COINBASE = Yahoo(), Brapi(), B3(), Binance(), Kraken(), Coinbase()
QUOTE = {p.id: p for p in (YAHOO, BRAPI, B3P, BINANCE, KRAKEN, COINBASE)}
ORDER = {"cripto": [BINANCE, KRAKEN, YAHOO], "padrao": [YAHOO, BRAPI]}


def providers_for(asset, tf: str) -> list[Provider]:
    return [p for p in ORDER.get(asset.cls, ORDER["padrao"]) if p.supports(asset, tf)]
