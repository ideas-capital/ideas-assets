"""Cada teste usa um banco vazio próprio e fica SEM rede: nada aqui depende da internet."""
import numpy as np
import pandas as pd
import pytest

from pwass.data import base


@pytest.fixture(autouse=True)
def isolado(tmp_path, monkeypatch):
    monkeypatch.setenv("IDEAS_DADOS", str(tmp_path / "dados"))
    monkeypatch.setenv("IDEAS_SEM_AGENDADOR", "1")
    for k in ("BRAPI_TOKEN", "OPENROUTER_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    from pwass.core import secrets
    monkeypatch.setattr(secrets, "FILE", tmp_path / "secrets.toml")

    def off(*a, **k):
        raise base.requests.ConnectionError("sem internet (teste)")
    monkeypatch.setattr(base.requests, "get", off)
    monkeypatch.setattr(base.requests, "post", off)
    import yfinance as yf

    def yoff(*a, **k):
        raise ConnectionError("sem internet (teste)")
    monkeypatch.setattr(yf.Ticker, "history", yoff)
    monkeypatch.setattr(yf, "download", yoff)
    for p in ("info", "calendar", "funds_data"):
        monkeypatch.setattr(yf.Ticker, p, property(yoff))
    from types import SimpleNamespace

    from pwass.data import brasil
    fast = SimpleNamespace(sleep=lambda s: None, monotonic=base.time.monotonic, time=base.time.time)
    monkeypatch.setattr(base, "time", fast)
    monkeypatch.setattr(brasil, "time", fast)


def candles(n=600, drift=0.0006, vol=0.012, seed=1, start=50.0, end=None, freq="B"):
    """Passeio aleatório com semente fixa: conjunto controlado, nunca apresentado como dado real."""
    rng = np.random.default_rng(seed)
    end = end or pd.Timestamp.today().normalize() - pd.Timedelta(days=1)
    idx = pd.date_range(end=end, periods=n, freq=freq)
    c = start * np.exp(np.cumsum(rng.normal(drift, vol, n)))
    o = np.r_[start, c[:-1]] * (1 + rng.normal(0, vol / 4, n))
    h, l = np.maximum(o, c) * (1 + abs(rng.normal(0, vol / 2, n))), np.minimum(o, c) * (1 - abs(rng.normal(0, vol / 2, n)))
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": rng.integers(1_000_000, 3_000_000, n).astype(float), "Dividends": 0.0, "Splits": 0.0}, index=idx)


def flat(rows, start="2024-01-01"):
    """Candles escritos à mão: [(o,h,l,c), ...]."""
    d = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], dtype=float, index=pd.bdate_range(start, periods=len(rows)))
    return d.assign(Volume=1e6, Dividends=0.0, Splits=0.0)
