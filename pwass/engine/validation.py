"""Validação honesta das estratégias: fora da amostra, walk-forward, sensibilidade,
Monte Carlo e comparação com entradas aleatórias.

Classificação (critérios em config/estrategias_ab.yaml, fixados antes do resultado):
- VALIDADA: passou em TODOS os testes fora da amostra.
- EXPERIMENTAL: falhou em algum ou não há operações suficientes.
- REPROVADA: perde dinheiro fora da amostra.
"""
from __future__ import annotations

import itertools
import math

import numpy as np
import pandas as pd

from pwass.engine import quant as Q


def _pool(res: list[Q.Result]) -> pd.DataFrame:
    t = [r.trades for r in res if not r.trades.empty]
    return pd.concat(t, ignore_index=True) if t else pd.DataFrame(columns=Q.TRADE_COLS)


PROTOCOLO = 2  # 2: caixa rende juro, margem por blocos de mês e comparação com a mesma exposição


def portfolio(res: list[Q.Result], cash: pd.Series | None = None) -> tuple[pd.Series, pd.Series]:
    """Carteira com fatias iguais: cada ativo tem 1/N do capital, rendendo `cash` (retorno diário) quando fora."""
    if not res:
        return pd.Series(dtype=float), pd.Series(dtype=float)
    idle = lambda r: 0.0 if cash is None else (1 - r.weight) * cash.reindex(r.daily.index).fillna(0.0)  # noqa: E731
    a = pd.concat([r.daily + idle(r) for r in res], axis=1).mean(axis=1).sort_index()
    b = pd.concat([r.bh for r in res], axis=1).mean(axis=1).sort_index()
    return a, b


def _cash_daily(cash: pd.Series | None, data: dict) -> pd.Series | None:
    """Índice de juro -> retorno em cada dia de negociação (junta os dias em que o juro correu sem pregão)."""
    if cash is None:
        return None
    days = sorted(set().union(*(d.index for d in data.values())))
    ix = pd.DatetimeIndex(days)
    return cash.reindex(ix.union(cash.index)).ffill().reindex(ix).pct_change().fillna(0.0)


def block_ci(t: pd.DataFrame, n: int, rng) -> tuple[float, float]:
    """Faixa de 5% a 95% da expectativa sorteando MESES inteiros: operações da mesma época andam juntas."""
    if len(t) < 20:
        return math.nan, math.nan
    g = t["R"].groupby(pd.to_datetime(t["Entrada"]).dt.to_period("M")).agg(["sum", "count"]).to_numpy(float)
    k = rng.integers(0, len(g), (n, len(g)))
    m = g[k, 0].sum(axis=1) / g[k, 1].sum(axis=1)
    return float(np.percentile(m, 5)), float(np.percentile(m, 95))


def extra_stats(t: pd.DataFrame) -> dict:
    """Piores 5% das operações, maior sequência de perdas e quanto do ganho bruto vem das 10% melhores."""
    if t.empty:
        return {}
    r = t.sort_values("Saída")["R"].to_numpy(float)
    run = best = 0
    for x in r:
        run = run + 1 if x <= 0 else 0
        best = max(best, run)
    w, k = np.sort(r[r > 0])[::-1], max(int(len(r) * 0.1), 1)
    return {"cvar_r": float(np.sort(r)[:max(int(len(r) * 0.05), 1)].mean()), "seq_perdas": best, "concentracao": float(w[:k].sum() / w.sum()) if len(w) else math.nan}


def _run(data, sigs, sid, p, cfg, cost, start=None, end=None):
    return [Q.backtest(d, sid, p, cfg, cost, start, end, sigs[t]) for t, d in data.items()]


def grid(cfg: dict, sid: str) -> list[dict]:
    g = cfg["grade"][sid]
    return [{**cfg[sid], **dict(zip(g, v))} for v in itertools.product(*g.values())]


def validate(data: dict[str, pd.DataFrame], sid: str, group: str, cfg: dict | None = None, ppy: int = 252,
             seed: int = 7, progress=None, cash: pd.Series | None = None) -> dict:
    """Roda a bateria completa num grupo de ativos. `data`: ticker -> candles diários fechados."""
    cfg = cfg or Q.config()
    v, p, cost = cfg["validacao"], cfg[sid], Q.cost_side(cfg, group)
    say = progress or (lambda *_: None)
    t0 = pd.Timestamp(v["inicio"])
    data = {t: d for t, d in data.items() if len(d[d.index >= t0]) > 750}
    if not data:
        return {"situacao": "EXPERIMENTAL", "motivos": ["Sem histórico suficiente nos ativos do grupo."], "grupo": group, "estrategia": sid, "protocolo": PROTOCOLO}
    first, last = max(t0, min(d.index[0] for d in data.values())), max(d.index[-1] for d in data.values())
    split = first + (last - first) * v["fracao_treino"]
    sig0 = {t: Q.signals(d, sid, p, cfg) for t, d in data.items()}
    say(0.05, "Treino e fora da amostra")
    train = _run(data, sig0, sid, p, cfg, cost, first, split)
    test = _run(data, sig0, sid, p, cfg, cost, split, None)
    tr_t, te_t = _pool(train), _pool(test)
    ts, tr = Q.trade_stats(te_t), Q.trade_stats(tr_t)
    idle = _cash_daily(cash, data)
    pf_curve, bh_curve = portfolio(test, idle)
    expo = float(np.mean([r.weight.mean() for r in test]))
    juro = idle.reindex(bh_curve.index).fillna(0.0) if idle is not None else pd.Series(0.0, bh_curve.index)
    M, same = Q.metrics(pf_curve, ppy), Q.metrics(expo * bh_curve + (1 - expo) * juro, ppy)
    full = _run(data, sig0, sid, p, cfg, cost, first, None)
    fcurve, fbh = portfolio(full, idle)

    # ---- custos em dobro
    stress = Q.trade_stats(_pool(_run(data, sig0, sid, p, cfg, 2 * cost, split, None)))

    # ---- sensibilidade: toda a grade, nos dois períodos
    combos, table = grid(cfg, sid), []
    per_combo = []
    keys = list(cfg["grade"][sid])
    for i, q in enumerate(combos):
        say(0.1 + 0.5 * i / len(combos), f"Sensibilidade {i + 1}/{len(combos)}")
        sg = {t: Q.signals(d, sid, q, cfg) for t, d in data.items()}
        allt = _pool(_run(data, sg, sid, q, cfg, cost, first, None))
        per_combo.append(allt)
        a, b = allt[allt["Entrada"] < split], allt[allt["Entrada"] >= split]
        table.append({**{k: q[k] for k in keys}, "exp_treino": Q.trade_stats(a)["expectativa_r"],
                      "exp_fora": Q.trade_stats(b)["expectativa_r"], "pf_fora": Q.trade_stats(b)["profit_factor"], "ops_fora": len(b)})
    neigh = float(np.mean([(x["exp_fora"] or 0) > 0 for x in table]))

    # ---- walk-forward ancorado: escolhe na janela passada, mede na seguinte
    k = v["dobras_walk_forward"]
    edges = [first + (last - first) * (0.4 + 0.6 * i / k) for i in range(k + 1)]
    folds, wf = [], []
    for i in range(k):
        a, b = edges[i], edges[i + 1]
        score = [Q.trade_stats(t[t["Saída"] < a]) for t in per_combo]
        best = max(range(len(combos)), key=lambda j: score[j]["expectativa_r"] if score[j]["operacoes"] >= 20 else -9)
        t = per_combo[best]
        t = t[(t["Entrada"] >= a) & (t["Entrada"] < b)]
        s = Q.trade_stats(t)
        wf.append(t)
        folds.append({"inicio": a, "fim": b, "parametros": {x: combos[best][x] for x in keys}, "ops": s["operacoes"],
                      "expectativa_r": s["expectativa_r"], "profit_factor": s["profit_factor"]})
    wf_t = pd.concat(wf, ignore_index=True)
    wfs = Q.trade_stats(wf_t)
    pos = float(np.mean([(f["expectativa_r"] == f["expectativa_r"]) and f["expectativa_r"] > 0 for f in folds]))

    # ---- entradas aleatórias com a mesma gestão, mesma tendência e mesma frequência
    say(0.7, "Entradas aleatórias")
    rng = np.random.default_rng(seed)
    n_rand = 200
    rnd = random_entries(data, sig0, sid, p, cfg, cost, split, te_t, rng, n_rand)
    pct = float((rnd < ts["expectativa_r"]).mean() * 100) if len(rnd) and ts["operacoes"] else math.nan

    say(0.9, "Monte Carlo")
    mc = monte_carlo(te_t, v["simulacoes"], rng)

    lo, hi = block_ci(te_t, v["simulacoes"], rng)

    # ---- veredito
    tests = [
        ("Operações fora da amostra", ts["operacoes"] >= v["min_operacoes_fora"], f"{ts['operacoes']} (mínimo {v['min_operacoes_fora']})"),
        ("Profit factor fora da amostra", ts["profit_factor"] >= v["min_profit_factor"], f"{ts['profit_factor']:.2f} (mínimo {v['min_profit_factor']})"),
        ("Expectativa com 95% de confiança acima de zero", lo > 0, f"pior cenário de 5%: {lo:+.3f} R"),
        ("Walk-forward positivo", pos >= v["min_dobras_positivas"] and (wfs["expectativa_r"] or 0) > 0, f"{pos:.0%} das janelas; média {wfs['expectativa_r']:+.3f} R"),
        ("Parâmetros vizinhos positivos", neigh >= v["min_vizinhos_positivos"], f"{neigh:.0%} das {len(combos)} combinações"),
        ("Sobrevive a custos em dobro", (stress["expectativa_r"] or 0) > 0, f"{stress['expectativa_r']:+.3f} R"),
        ("Melhor que entrada aleatória", pct >= v["aleatorio_percentil"], f"percentil {pct:.0f} (mínimo {v['aleatorio_percentil']})"),
        ("Rende mais que a mesma exposição sem estratégia", M["cagr"] > same["cagr"], f"{M['cagr']:+.1%} contra {same['cagr']:+.1%} ao ano"),
    ]
    tests = [{"teste": a, "ok": bool(b), "valor": c} for a, b, c in tests]
    if all(t["ok"] for t in tests):
        sit = "VALIDADA"
    elif ts["operacoes"] >= v["min_operacoes_fora"] and ts["expectativa_r"] <= 0:
        sit = "REPROVADA"
    else:
        sit = "EXPERIMENTAL"
    curve = pd.DataFrame({"e": (1 + fcurve).cumprod(), "b": (1 + fbh).cumprod()}).resample("W").last().dropna()
    return {
        "estrategia": sid, "grupo": group, "situacao": sit, "testes": tests, "ativos": sorted(data), "parametros": p, "custo_lado": cost,
        "periodo": [first, last], "corte": split, "treino": tr, "fora": ts,
        "protocolo": PROTOCOLO, "caixa_rende": cash is not None, "extras": extra_stats(te_t), "faixa_expectativa": [lo, hi], "mesma_exposicao": same, "juro_fora": Q.metrics(juro, ppy)["cagr"],
        "carteira_fora": M, "bh_fora": Q.metrics(bh_curve, ppy),
        "exposicao_fora": expo,
        "custo_dobrado": stress, "sensibilidade": table, "walk_forward": folds, "wf_total": wfs,
        "aleatorio": {"percentil": pct, "media": float(rnd.mean()) if len(rnd) else None, "n": n_rand}, "monte_carlo": mc,
        "curva": {"d": [f"{x:%Y-%m-%d}" for x in curve.index], "e": curve["e"].round(4).tolist(), "b": curve["b"].round(4).tolist()},
        "aviso": "O universo são empresas/moedas que continuam relevantes hoje (viés de sobrevivência): o resultado real tende a ser pior.",
    }


def random_entries(data, sigs, sid, p, cfg, cost, start, trades, rng, n) -> np.ndarray:
    """Expectativa (R) de `n` sorteios: mesma tendência, mesmo stop e alvos, dia de entrada sorteado.
    Se a estratégia não supera isto, o ganho vem da alta do mercado, não do gatilho."""
    pools = []
    for t, d in data.items():
        s = sigs[t]
        base = s["c_tendencia"].to_numpy() & s["stop"].notna().to_numpy() & s["atr"].notna().to_numpy()
        if sid == "A":
            base &= s["c_intermediaria"].to_numpy()
        i0 = d.index.searchsorted(pd.Timestamp(start))
        idx = np.flatnonzero(base)
        idx = idx[(idx >= i0) & (idx < len(d) - 2)]
        if not len(idx):
            continue
        # resultado de cada entrada possível, isolada (amostra de até 250 por ativo)
        idx = np.sort(rng.choice(idx, min(250, len(idx)), replace=False))
        c, a = d["Close"].to_numpy(float), s["atr"].to_numpy(float)
        alt = s.assign(stop=np.where(s["sinal"], s["stop"], d["Low"].rolling(5).min() - 0.5 * a), limite=np.nan)
        for j in idx:
            one = np.zeros(len(d), bool)
            one[j] = True
            end = d.index[min(j + p["max_dias"] + 3, len(d) - 1)]
            r = Q.backtest(d, sid, p, cfg, cost, d.index[j + 1], end, alt, one).trades
            if len(r):
                pools.append(float(r["R"].iloc[0]))
    k = len(trades)
    if not pools or not k:
        return np.array([])
    return rng.choice(np.array(pools), (n * 10, k)).mean(axis=1)


def monte_carlo(t: pd.DataFrame, n: int, rng, risk: float = 0.01) -> dict:
    """Reamostra a ordem das operações arriscando 1% do capital em cada uma."""
    r = t["R"].to_numpy(float)
    if len(r) < 20:
        return {"n": 0}
    s = rng.choice(r, (n, len(r)))
    eq = np.cumprod(1 + np.clip(risk * s, -0.99, None), axis=1)
    peak = np.maximum(np.maximum.accumulate(eq, axis=1), 1)
    dd = (eq / peak - 1).min(axis=1)
    return {"n": n, "ops": len(r), "exp_p5": float(np.percentile(s.mean(axis=1), 5)), "exp_p95": float(np.percentile(s.mean(axis=1), 95)),
            "ret_p5": float(np.percentile(eq[:, -1] - 1, 5)), "ret_p50": float(np.median(eq[:, -1] - 1)),
            "ret_p95": float(np.percentile(eq[:, -1] - 1, 95)), "dd_p50": float(np.median(dd)), "dd_p5": float(np.percentile(dd, 5)),
            "prob_perda": float((eq[:, -1] < 1).mean())}
