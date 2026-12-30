"""Horários de negociação: decide se o candle do dia já fechou e se vale atualizar.

Feriados não têm fonte oficial gratuita estável; o app trata feriado como dia sem
candle novo (nenhum dado é inventado). Só o horário regular é considerado.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

HOURS = {"B3": ("America/Sao_Paulo", time(10, 0), time(18, 0)),
         "EUA": ("America/New_York", time(9, 30), time(16, 0))}


def is_open(market: str, now: datetime | None = None) -> bool:
    if market == "CRIPTO":
        return True
    if market not in HOURS:
        return False
    tz, a, b = HOURS[market]
    n = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(tz))
    return n.weekday() < 5 and a <= n.time() < b


def last_bar_partial(market: str, tz: str, bar_date, now: datetime | None = None) -> bool:
    """O candle diário `bar_date` ainda está em formação?"""
    n = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(tz))
    if bar_date.date() < n.date():
        return False
    if market not in HOURS:  # cripto e outras bolsas: só fecha na virada do dia
        return True
    close = datetime.combine(n.date(), HOURS[market][2], ZoneInfo(tz)) + timedelta(minutes=20)  # atraso + folga
    return n < close


def last_expected_session(market: str, tz: str, now: datetime | None = None):
    """Data do último pregão que já deveria ter candle (sem considerar feriados)."""
    n = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(tz))
    d = n.date()
    if market == "CRIPTO":
        return d
    opened = market in HOURS and n.time() >= (datetime.combine(d, HOURS[market][1]) + timedelta(minutes=30)).time()
    if not opened:
        d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d
