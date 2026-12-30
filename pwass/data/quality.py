"""Validação dos candles: limpa o que é erro certo e mede a confiança do resto.

O que é corrigido: duplicados, datas futuras, preço nulo/zero, máxima e mínima incoerentes.
O que só é avisado: buracos, saltos sem evento, atraso, pouco volume, histórico curto.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from pwass.data import calendar

LIQ_MIN = {"BRL": 2_000_000, "USD": 2_000_000}   # volume financeiro médio diário considerado mínimo


@dataclass
class Quality:
    score: int = 100
    issues: list[str] = field(default_factory=list)
    fixed: list[str] = field(default_factory=list)
    stale_days: int = 0
    n: int = 0
    liquidity: float | None = None    # volume financeiro médio de 20 dias, na moeda do ativo
    low_liquidity: bool = False

    def hit(self, points: int, msg: str) -> None:
        self.score = max(0, self.score - points)
        self.issues.append(msg)

    @property
    def label(self) -> str:
        return "Alta" if self.score >= 80 else "Média" if self.score >= 55 else "Baixa"


def clean(df: pd.DataFrame, now: datetime | None = None, daily: bool = True) -> tuple[pd.DataFrame, list[str]]:
    """Remove erros objetivos. Devolve (candles, lista do que foi corrigido)."""
    fixed = []
    d = df.sort_index()
    d = d[~d.index.isna()]
    if (n := int(d.index.duplicated(keep="last").sum())):
        d = d[~d.index.duplicated(keep="last")]
        fixed.append(f"{n} candle(s) duplicado(s) removido(s)")
    limit = pd.Timestamp((now or datetime.now(timezone.utc)).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)) + pd.Timedelta(days=1)
    if (n := int((d.index > limit).sum())):
        d = d[d.index <= limit]
        fixed.append(f"{n} candle(s) com data futura removido(s)")
    ohlc = ["Open", "High", "Low", "Close"]
    bad = ~(np.isfinite(d["Close"].astype(float)) & (d["Close"] > 0))
    if (n := int(bad.sum())):
        d = d[~bad]
        fixed.append(f"{n} candle(s) sem fechamento válido removido(s)")
    if d.empty:
        return d, fixed
    d = d.copy()
    for c in ("Open", "High", "Low"):
        d[c] = d[c].where(d[c] > 0).fillna(d["Close"])
    hi, lo = d[ohlc].max(axis=1), d[ohlc].min(axis=1)
    tol = d["Close"] * 1e-4
    if (n := int(((hi - d["High"] > tol) | (d["Low"] - lo > tol)).sum())):
        fixed.append(f"{n} candle(s) com máxima/mínima incoerente ajustado(s)")
    d["High"], d["Low"] = hi, lo
    d["Volume"] = d["Volume"].fillna(0).clip(lower=0)
    d[["Dividends", "Splits"]] = d[["Dividends", "Splits"]].fillna(0.0)
    return d, fixed


def assess(df: pd.DataFrame, asset, fixed: list[str] | None = None, now: datetime | None = None) -> Quality:
    """Nota de 0 a 100 para um histórico diário já limpo."""
    q = Quality(n=len(df), fixed=fixed or [])
    if df.empty:
        q.hit(100, "sem dados")
        return q
    if len(df) < 60:
        q.hit(60, f"só {len(df)} candles: insuficiente para análise técnica")
    elif len(df) < 220:
        q.hit(35, f"só {len(df)} candles: MM200 e tendência principal indisponíveis")
    elif len(df) < 500:
        q.hit(10, "menos de 2 anos de histórico")
    exp = calendar.last_expected_session(asset.market, asset.tz, now)
    last = df.index[-1].date()
    q.stale_days = max(0, (exp - last).days if asset.is_crypto else int(np.busday_count(last, exp)))
    if q.stale_days >= 5:
        q.hit(45, f"último candle é de {last:%d/%m/%Y}: dado desatualizado")
    elif q.stale_days >= 2:
        q.hit(15, f"último candle é de {last:%d/%m/%Y} ({q.stale_days} pregões atrás; pode ser feriado)")
    recent = df.iloc[-750:]
    gaps = recent.index.to_series().diff().dt.days
    if (n := int((gaps > (2 if asset.is_crypto else 7)).sum())):
        q.hit(min(15, 5 * n), f"{n} buraco(s) no histórico recente")
    jump = recent["Close"].pct_change().abs()
    lim = 0.60 if asset.is_crypto else 0.40
    sus = jump[(jump > lim) & (recent["Splits"] == 0)]
    if len(sus):
        q.hit(min(30, 15 * len(sus)), f"salto de {sus.max():.0%} em {sus.idxmax():%d/%m/%Y} sem desdobramento informado: conferir")
    if asset.cls not in ("indice", "cambio"):
        v = recent["Volume"].iloc[-60:]
        if (v == 0).mean() > 0.2:
            q.hit(20, "muitos dias sem volume")
        q.liquidity = float((recent["Close"] * recent["Volume"]).iloc[-20:].mean())
        lim_liq = LIQ_MIN.get(asset.currency)
        if lim_liq and q.liquidity < lim_liq:
            q.low_liquidity = True
            q.hit(15, "baixa liquidez: risco de spread alto e de não conseguir sair no stop")
    if fixed:
        q.hit(min(10, 3 * len(fixed)), "candles corrigidos na limpeza")
    return q
