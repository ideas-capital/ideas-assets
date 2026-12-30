"""Indicadores técnicos puros (sem I/O) — fáceis de testar."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(close: pd.Series, window: int) -> pd.Series:
    return close.rolling(window, min_periods=window).mean()


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    """RSI de Wilder (média exponencial com alpha = 1/window)."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / window, adjust=False, min_periods=window).mean()
    avg_loss = loss.ewm(alpha=1 / window, adjust=False, min_periods=window).mean()
    rs = avg_gain / avg_loss
    out = 100 - 100 / (1 + rs)
    return out.where(avg_loss != 0, 100.0)


def bollinger(close: pd.Series, window: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, window)
    std = close.rolling(window, min_periods=window).std()
    return pd.DataFrame({"mid": mid, "upper": mid + k * std, "lower": mid - k * std})


def weekly(close: pd.Series) -> pd.Series:
    """Reamostra fechamentos diários para semanais (sexta-feira)."""
    return close.resample("W-FRI").last().dropna()


def snapshot(close: pd.Series) -> dict:
    """Leitura técnica do último pregão. Requer ~1 ano de dados diários."""
    close = close.dropna()
    last = float(close.iloc[-1])
    s50, s200 = sma(close, 50).iloc[-1], sma(close, 200).iloc[-1]
    wk = weekly(close)
    bb = bollinger(close).iloc[-1]
    return {
        "price": last,
        "sma50": float(s50),
        "sma200": float(s200),
        "sma200_w": float(sma(wk, 200).iloc[-1]) if len(wk) >= 200 else float("nan"),
        "rsi14": float(rsi(close).iloc[-1]),
        "rsi14_w": float(rsi(wk).iloc[-1]) if len(wk) >= 15 else float("nan"),
        "bb_lower": float(bb["lower"]),
        "bb_upper": float(bb["upper"]),
        # Múltiplo de Mayer = preço / SMA200 diária (usado no módulo cripto)
        "mayer": last / float(s200) if pd.notna(s200) else float("nan"),
    }


# ------------------------------------------------------------------ v6: recebem candles (OHLCV)
def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["Close"].shift(1)
    return pd.concat([df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Average True Range com suavização de Wilder."""
    return true_range(df).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    """ADX de Wilder: força da tendência (não a direção). Acima de ~25 há tendência definida."""
    up, dn = df["High"].diff(), -df["Low"].diff()
    plus = up.where((up > dn) & (up > 0), 0.0)
    minus = dn.where((dn > up) & (dn > 0), 0.0)
    w = dict(alpha=1 / n, adjust=False, min_periods=n)
    tr = true_range(df).ewm(**w).mean()
    pdi, mdi = 100 * plus.ewm(**w).mean() / tr, 100 * minus.ewm(**w).mean() / tr
    tot = pdi + mdi
    dx = (100 * (pdi - mdi).abs() / tot).where(tot > 0, 0.0)
    return pd.DataFrame({"adx": dx.ewm(**w).mean(), "pdi": pdi, "mdi": mdi})


def obv(df: pd.DataFrame) -> pd.Series:
    d = df["Close"].diff()
    return (df["Volume"] * ((d > 0).astype(float) - (d < 0).astype(float))).cumsum()


def rel_volume(volume: pd.Series, n: int = 20) -> pd.Series:
    """Volume do dia ÷ média dos `n` dias ANTERIORES (o próprio dia não entra na média)."""
    m = volume.shift(1).rolling(n, min_periods=n).mean()
    return (volume / m).where(m > 0)


def hist_vol(close: pd.Series, n: int = 21, ppy: int = 252) -> pd.Series:
    """Volatilidade histórica anualizada (desvio dos retornos logarítmicos)."""
    return np.log(close).diff().rolling(n, min_periods=n).std() * np.sqrt(ppy)


def vwap(df: pd.DataFrame, session: pd.Series) -> pd.Series:
    """VWAP reiniciado a cada pregão. Só faz sentido com candles intradiários."""
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    v = df["Volume"].groupby(session).cumsum()
    return ((tp * df["Volume"]).groupby(session).cumsum() / v).where(v > 0)
