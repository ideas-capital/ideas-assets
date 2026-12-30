"""O que é "defensivo" aqui: oscila bem menos que o S&P 500 E nunca caiu mais que ele na mesma janela.

É medida do passado, não garantia. Retorno total em dólar: preço + proventos, antes de imposto.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

BETA_MAX = 0.75
ANOS = 10


def total_return(df: pd.DataFrame) -> pd.Series:
    c = df["Close"]
    return ((c + df["Dividends"].fillna(0)) / c.shift(1)).fillna(1.0).cumprod()


def measure(df: pd.DataFrame, bench: pd.DataFrame) -> dict | None:
    """Últimos 10 anos, ou o que houver. Menos de 2 anos em comum: None."""
    j = pd.concat([total_return(df), total_return(bench)], axis=1, keys=["a", "b"]).dropna()
    j = j[j.index >= j.index[-1] - pd.DateOffset(years=ANOS)] if len(j) else j
    if len(j) < 500:
        return None
    r, w = j.pct_change().dropna(), j.resample("W-FRI").last().pct_change().dropna()
    dd = (j / j.cummax() - 1).min()
    n = (j.index[-1] - j.index[0]).days / 365.25
    div = df["Dividends"][df.index > df.index[-1] - pd.Timedelta(days=365)].sum()
    b = float(w.cov().loc["a", "b"] / w["b"].var())
    return {"anos": n, "beta": b, "vol": float(r["a"].std() * np.sqrt(252)), "queda": float(dd["a"]), "queda_mercado": float(dd["b"]),
            "retorno_ano": float((j["a"].iloc[-1] / j["a"].iloc[0]) ** (1 / n) - 1), "dy": float(div / df["Close"].iloc[-1]), "atende": bool(b <= BETA_MAX and dd["a"] > dd["b"])}
