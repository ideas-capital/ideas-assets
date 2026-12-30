"""Data do próximo balanço: Yahoo; reserva, projeção pelos comunicados oficiais da SEC (8-K, item 2.02)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pwass.data import edgar
from pwass.data.base import NotFound
from pwass.data.macro import cached
from pwass.data.quotes import YAHOO


def today(asset) -> date:
    return datetime.now(ZoneInfo(asset.tz)).date()


def _yahoo(asset) -> dict:
    import yfinance as yf

    def run():
        c = yf.Ticker(asset.yahoo).calendar
        if not c:
            raise NotFound(f"Yahoo sem agenda para {asset.symbol}")
        return c
    c = YAHOO.call(run)
    return {"datas": [str(d) for d in c.get("Earnings Date") or []], "estimada": c.get("Is Earnings Date Estimate") is not False, "fonte": "Yahoo Finance"}


def project(past: list[str], hoje: date) -> date | None:
    """Mesma semana do ano anterior (364 dias). Só com padrão trimestral claro: 3 a 5 resultados em 13 meses."""
    ds = sorted({date.fromisoformat(x) for x in past})
    recent = [d for d in ds if timedelta(0) <= hoje - d <= timedelta(days=395)]
    if not 3 <= len(recent) <= 5:
        return None
    return min((d + timedelta(days=364) for d in recent if d + timedelta(days=364) >= hoje), default=None)


def get(asset) -> dict | bool:
    """False quando a classe não divulga balanço de empresa. Sem data: 'datas' vazio."""
    if asset.cls not in ("acao", "bdr"):
        return False
    hoje, out = today(asset), {"datas": [], "estimada": None, "fonte": None}
    try:
        out = cached(f"balanco_{asset.symbol}", 12, lambda: _yahoo(asset), "yahoo")[0]
    except Exception:  # noqa: BLE001 — sem agenda, a tela mostra que a data está ausente
        pass
    if not any(x >= str(hoje) for x in out["datas"]) and asset.market == "EUA":
        try:
            p = project(edgar.result_dates(asset.yahoo), hoje)
            if p:
                return {"datas": [str(p)], "estimada": True, "fonte": "projeção pelos comunicados da SEC"}
        except Exception:  # noqa: BLE001 — reserva da reserva
            pass
    return out
