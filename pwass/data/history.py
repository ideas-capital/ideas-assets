"""Histórico de preços: SQLite primeiro, rede só quando precisa, fallback sem misturar fontes em silêncio.

Preço técnico = ajustado por DESDOBRAMENTO, não por provento (igual ao padrão do TradingView).
Assim, suporte, stop e alvo são preços que de fato existiram. O provento entra à parte, como
caixa recebido, no backtest e na carteira.
"""
from __future__ import annotations

import json
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from pwass.core import db, log
from pwass.data import assets as A
from pwass.data import calendar, quality
from pwass.data.base import NotFound, ProviderError
from pwass.data.quotes import B3P, COINBASE, QUOTE, providers_for, recent_session

TFS = {"1d": "Diário", "1w": "Semanal", "1M": "Mensal", "4h": "4 horas", "1h": "1 hora"}
_AGG = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum", "Dividends": "sum", "Splits": "max"}
_locks: dict[tuple, threading.Lock] = defaultdict(threading.Lock)


class DataUnavailable(RuntimeError):
    """Nenhuma fonte entregou o ativo e não há cópia local."""


@dataclass
class History:
    asset: A.Asset
    tf: str
    df: pd.DataFrame
    source: str                 # id do provedor principal
    updated: datetime           # quando o app buscou
    quote_time: datetime | None # hora do último negócio informada pela fonte
    price: float
    partial: bool               # último candle ainda em formação
    quality: quality.Quality
    offline: bool = False       # veio só do banco porque a rede/fonte falhou
    notes: list[str] = field(default_factory=list)

    @property
    def closed(self) -> pd.DataFrame:
        """Só candles fechados: base de todos os sinais."""
        return self.df.iloc[:-1] if self.partial and len(self.df) > 1 else self.df

    @property
    def freshness(self) -> tuple[str, str]:
        """(rótulo, tipo de cor) — nunca chama dado atrasado de tempo real."""
        if self.offline:
            return "Offline: última cópia salva", "warn"
        if self.quality.stale_days >= 2:
            return "Desatualizado", "bad"
        if self.asset.is_crypto and self.source in ("binance", "kraken"):
            return "Quase em tempo real", "ok"
        if calendar.is_open(self.asset.market):
            return "Atrasado ~15 min", "warn"
        return "Fechamento", "info"

    @property
    def source_name(self) -> str:
        return QUOTE[self.source].name if self.source in QUOTE else self.source


# ------------------------------------------------------------------ banco
def _ts(idx: pd.DatetimeIndex) -> np.ndarray:
    return (idx - pd.Timestamp(0)) // pd.Timedelta(seconds=1)


def load(symbol: str, tf: str) -> pd.DataFrame:
    with db.connect() as con:
        rows = con.execute("SELECT ts,o,h,l,c,v,div,split,fonte FROM precos WHERE simbolo=? AND tf=? ORDER BY ts",
                           (symbol, tf)).fetchall()
    df = pd.DataFrame([tuple(r) for r in rows],
                      columns=["ts", "Open", "High", "Low", "Close", "Volume", "Dividends", "Splits", "Fonte"])
    df.index = pd.DatetimeIndex(pd.to_datetime(df.pop("ts"), unit="s"), name="Data")
    return df


def store(symbol: str, tf: str, df: pd.DataFrame, source: str, meta: dict, replace: bool) -> None:
    rows = [(symbol, tf, int(t), *map(float, r), source)
            for t, r in zip(_ts(df.index), df[["Open", "High", "Low", "Close", "Volume", "Dividends", "Splits"]].to_numpy())]
    with db.connect() as con:
        if replace:
            con.execute("DELETE FROM precos WHERE simbolo=? AND tf=?", (symbol, tf))
        con.executemany("INSERT INTO precos VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(simbolo,tf,ts) DO UPDATE SET "
                        "o=excluded.o,h=excluded.h,l=excluded.l,c=excluded.c,v=excluded.v,div=excluded.div,"
                        "split=excluded.split,fonte=excluded.fonte", rows)
        con.execute("INSERT INTO precos_meta VALUES(?,?,?,?,?) ON CONFLICT(simbolo,tf) DO UPDATE SET fonte=excluded.fonte,"
                    "atualizado=excluded.atualizado,meta=excluded.meta", (symbol, tf, source, db.now(), db.dumps(meta)))


def _meta(symbol: str, tf: str) -> dict | None:
    r = db.one("SELECT * FROM precos_meta WHERE simbolo=? AND tf=?", (symbol, tf))
    if r:
        r["meta"] = json.loads(r["meta"] or "{}")
        r["atualizado"] = datetime.fromisoformat(r["atualizado"])
    return r


def fresh(asset, tf: str, updated: datetime, now: datetime | None = None) -> bool:
    """A cópia local ainda serve? Evita requisição repetida."""
    now = now or datetime.now(timezone.utc)
    age = (now - updated).total_seconds()
    if tf != "1d":
        return age < 900
    if asset.is_crypto:
        return age < 120
    if calendar.is_open(asset.market, now):
        return age < 180
    if asset.market not in calendar.HOURS:
        return age < 1800
    # fechado: serve se foi buscada depois do último fechamento (+20 min de atraso da fonte)
    from zoneinfo import ZoneInfo
    tz, _, close = calendar.HOURS[asset.market]
    n = now.astimezone(ZoneInfo(tz))
    d = n.date() if n.time() >= close else n.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    last_close = datetime.combine(d, close, ZoneInfo(tz)) + timedelta(minutes=20)
    return updated >= last_close or (now < last_close and age < 180)


# ------------------------------------------------------------------ atualização
def _same_scale(old: pd.DataFrame, new: pd.DataFrame, tol: float) -> bool:
    j = pd.concat([old["Close"], new["Close"].rename("Close_n")], axis=1, join="inner").iloc[:-1]
    return not j.empty and float((j["Close_n"] / j["Close"] - 1).abs().max()) <= tol


def _update(asset, tf: str, old: pd.DataFrame, meta: dict | None) -> tuple[str, dict, list[str]]:
    """Busca na rede e grava. Devolve (fonte, metadados, avisos)."""
    errors, missing = [], 0
    provs = providers_for(asset, tf)
    for i, p in enumerate(provs):
        try:
            main = meta["fonte"] if meta else None
            incremental = not old.empty and main == p.id
            start = None
            if incremental:
                foreign = old.index[old["Fonte"] != p.id]  # trechos de outra fonte são refeitos pela principal
                start = min([old.index[-1], *foreign[:1]]) - pd.Timedelta(days=10 if tf == "1d" else 4)
            new, m = p.bars(asset, tf, start)
            new, _ = quality.clean(new, daily=tf == "1d")
            if new.empty:
                raise ProviderError(f"{p.name}: resposta sem candles válidos")
            if incremental:
                good = old.index[(old["Volume"] > 0) & (old["Fonte"] == p.id)]
                known = pd.DatetimeIndex([pd.Timestamp(x) for x in m.get("reconstruido") or []]).intersection(good)
                if len(known):  # já temos o candle verdadeiro desse dia: não troca pelo reconstruído
                    new, m = new.drop(known), {**m, "reconstruido": []}
                if new["Splits"].iloc[-15:].any() or not _same_scale(old, new, 0.003):
                    new, m = p.bars(asset, tf, None)  # desdobramento muda todo o passado: baixa de novo
                    new, _ = quality.clean(new, daily=tf == "1d")
                    store(asset.symbol, tf, new, p.id, m, True)
                else:
                    store(asset.symbol, tf, new, p.id, m, False)
                return p.id, m, []
            if not old.empty and m.get("curto"):
                # reserva com histórico curto: só completa o fim, e só se a escala bater
                if not _same_scale(old, new, 0.02):
                    raise ProviderError(f"{p.name}: preços não batem com o histórico salvo; não foram misturados")
                add = new[new.index > old.index[-1]]
                if len(add):
                    store(asset.symbol, tf, add, p.id, {**(meta or {}).get("meta", {}), **m}, False)
                    db.execute("UPDATE precos_meta SET fonte=? WHERE simbolo=? AND tf=?", (main, asset.symbol, tf))
                note = f"{QUOTE[main].name} indisponível: {len(add)} candle(s) recente(s) vieram de {p.name}."
                log.info("histórico", f"{asset.symbol}: {note}")
                return p.id, m, [note]
            store(asset.symbol, tf, new, p.id, m, True)
            note = [f"Fonte principal indisponível; usando {p.name}."] if i and errors else []
            return p.id, m, note
        except NotFound as e:
            missing += 1
            errors.append(str(e))
        except ProviderError as e:
            errors.append(str(e))
    if provs and missing == len(provs):
        raise NotFound(f"{asset.symbol} não foi encontrado em nenhuma fonte. Confira o ticker.")
    raise ProviderError("; ".join(errors) or f"Nenhuma fonte oferece {TFS[tf]} para {asset.symbol}")


def get(ticker, tf: str = "1d", refresh: bool = True, force: bool = False) -> History:
    """Histórico pronto para uso. Aceita texto ("PETR4") ou Asset."""
    asset = ticker if isinstance(ticker, A.Asset) else A.get(ticker)
    if tf in ("1w", "1M"):
        h = get(asset, "1d", refresh, force)
        rule = "W-FRI" if tf == "1w" and not asset.is_crypto else "W-SUN" if tf == "1w" else "ME"
        d = resample(h.df, rule)
        return History(asset, tf, d, h.source, h.updated, h.quote_time, h.price, _period_open(h.df.index[-1], rule, h.partial),
                       h.quality, h.offline, h.notes)
    base_tf = tf if tf != "4h" or asset.is_crypto else "1h"
    with _locks[(asset.symbol, base_tf)]:  # duas telas pedindo o mesmo ativo = uma requisição
        old, meta = load(asset.symbol, base_tf), _meta(asset.symbol, base_tf)
        notes, offline, used = [], False, None
        redo = bool(meta and meta["meta"].get("reconstruido")) and datetime.now(timezone.utc) - meta["atualizado"] > timedelta(minutes=30)
        if refresh and (force or meta is None or old.empty or redo or not fresh(asset, base_tf, meta["atualizado"])):
            try:
                used, m, notes = _update(asset, base_tf, old, meta)
                if base_tf == "1d":
                    A.enrich(asset, m)
            except NotFound as e:
                if old.empty:
                    raise DataUnavailable(str(e)) from e
                notes, offline = [str(e)], True
            except ProviderError as e:
                if old.empty:
                    raise DataUnavailable(f"Sem dados de {asset.symbol} agora. {e}") from e
                notes, offline = [f"Não consegui atualizar: {e}"], True
            old, meta = load(asset.symbol, base_tf), _meta(asset.symbol, base_tf)
        if old.empty:
            raise DataUnavailable(f"{asset.symbol} ainda não foi baixado.")
    if meta["meta"].get("reconstruido"):
        x = meta["meta"]["reconstruido"][-1]
        notes = [*notes, f"O candle de {x[8:]}/{x[5:7]} foi montado com os candles de 1 h: a fonte ainda não publicou o diário definitivo. O volume pode estar menor que o oficial."]
    df, fixed = quality.clean(old.drop(columns="Fonte"), daily=base_tf == "1d")
    if not refresh and not fresh(asset, base_tf, meta["atualizado"]):
        offline = offline or (datetime.now(timezone.utc) - meta["atualizado"]) > timedelta(days=2)
    q = quality.assess(df, asset, fixed) if base_tf == "1d" else quality.Quality(n=len(df))
    if tf == "4h" and base_tf == "1h":
        df = _to_4h(df, asset.tz)
    partial = calendar.last_bar_partial(asset.market, asset.tz, df.index[-1]) if base_tf == "1d" else \
        df.index[-1] + pd.Timedelta(hours=4 if tf == "4h" else 1) > pd.Timestamp.now(tz="UTC").tz_localize(None)
    qt = meta["meta"].get("hora")
    qt = datetime.fromisoformat(str(qt).replace("Z", "+00:00")) if qt else None
    return History(asset, tf, df, used or meta["fonte"], meta["atualizado"], qt, float(df["Close"].iloc[-1]), bool(partial),
                   q, offline, notes)


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    d = df.resample(rule).agg(_AGG).dropna(subset=["Close"])
    return d


def _period_open(last: pd.Timestamp, rule: str, partial_day: bool) -> bool:
    """A semana/mês do último candle ainda não terminou? (o rótulo do período é o seu último dia)"""
    end = last.to_period({"W-FRI": "W-FRI", "W-SUN": "W-SUN", "ME": "M"}[rule]).end_time.normalize()
    today = pd.Timestamp.now(tz="America/Sao_Paulo").tz_localize(None).normalize()
    return partial_day or today <= end and last.normalize() < end


def _to_4h(df: pd.DataFrame, tz: str) -> pd.DataFrame:
    """Blocos de 4 horas a partir da abertura de cada pregão (ação/ETF)."""
    loc = df.index.tz_localize("UTC").tz_convert(tz)
    day = loc.normalize()
    block = pd.Series(range(len(df)), index=df.index).groupby(day).cumcount().to_numpy() // 4
    g = df.groupby([day, block])
    out = g.agg(_AGG)
    out.index = pd.DatetimeIndex(df.index.to_series().groupby([day, block]).first().to_numpy())
    return out


# ------------------------------------------------------------------ divergência entre fontes
def crosscheck(h: History) -> list[dict]:
    """Compara o preço usado com uma segunda fonte e registra diferenças acima de 0,5%."""
    a, rows = h.asset, []
    try:
        if a.market == "B3" and a.cls != "indice":
            d = recent_session()
            for _ in range(4):
                try:
                    off = B3P.day(d)
                    break
                except NotFound:
                    d -= pd.Timedelta(days=1 if d.weekday() else 3)
            else:
                return []
            if a.symbol in off and d in h.df.index and not h.df.loc[h.df.index > d, "Splits"].any():
                rows.append((f"{d:%Y-%m-%d}", float(h.df.loc[d, "Close"]), B3P.id, off[a.symbol][3]))
        elif a.is_crypto:
            rows.append((f"{h.df.index[-1]:%Y-%m-%d}", h.price, COINBASE.id, COINBASE.last(a.base)))
    except ProviderError as e:
        return [{"ok": None, "texto": f"Conferência com segunda fonte indisponível ({e})."}]
    out = []
    for day, v, other, w in rows:
        diff = v / w - 1
        ok = abs(diff) <= 0.005
        if not ok:
            db.execute("INSERT OR REPLACE INTO divergencias(criado,simbolo,data,campo,fonte_usada,valor_usado,fonte_outra,"
                       "valor_outro,diferenca) VALUES(?,?,?,?,?,?,?,?,?)",
                       (db.now(), a.symbol, day, "fechamento", h.source, v, other, w, diff))
        out.append({"ok": ok, "data": day, "usada": h.source, "valor": v, "outra": other, "valor_outra": w, "dif": diff,
                    "texto": f"{QUOTE[other].name} em {day[8:]}/{day[5:7]}: {w:.2f} contra {v:.2f} usado ({diff:+.2%})".replace(".", ",")})
    return out
