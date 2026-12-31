"""Análise completa de um ativo. É o que roda quando você digita PETR4, no radar e nos alertas."""
from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from pwass.core import db, log
from pwass.core.paths import ROOT
from pwass.data import assets as A
from pwass.data import cvm, earnings, estimates, etf, fundamentals, history, macro
from pwass.data.base import NotFound, ProviderError
from pwass.engine import decision, events, fairvalue, mtf, quant, scorecard, structure
from pwass.engine import indicators as I
from pwass.engine.validation import PROTOCOLO


@dataclass
class Analysis:
    asset: A.Asset
    hist: history.History
    data: dict                       # tudo que é número/texto, serializável
    frames: dict[str, pd.DataFrame]  # candles por timeframe (com o candle em formação)
    trades: dict[str, pd.DataFrame]


# ------------------------------------------------------------------ validação das estratégias
def validation_status(group: str) -> dict[str, dict]:
    """Último resultado da validação por estratégia; sem nada no banco, usa o que veio com o app."""
    out = {}
    for sid in ("A", "B"):
        r = db.one("SELECT * FROM backtests WHERE estrategia=? AND grupo=? ORDER BY id DESC LIMIT 1", (sid, group))
        if r and (v := json.loads(r["resultado"])).get("protocolo", 1) >= PROTOCOLO:  # régua antiga não vale mais
            out[sid] = {**v, "criado": r["criado"]}
    if len(out) < 2:
        f = ROOT / "config" / "validacao_inicial.json"
        if f.exists():
            for x in json.loads(f.read_text(encoding="utf-8")):
                if x["grupo"] == group:
                    out.setdefault(x["estrategia"], x)
    cfg = quant.config()
    for sid, v in out.items():  # mudou o parâmetro depois do teste? então não está testado
        if v.get("parametros") and v["parametros"] != cfg[sid]:
            v["situacao"] = "NÃO TESTADA"
    return out


# ------------------------------------------------------------------ preço justo
def rates(currency: str) -> dict:
    if currency == "BRL":
        t, _, _ = macro.rates_br()
        rf, real = t["pre"]["taxa"] / 100, t["ipca"]["taxa"] / 100
        return {"rf": rf, "inflacao": (1 + rf) / (1 + real) - 1, "real": real,
                "texto": f"Tesouro Prefixado {t['pre']['vencimento'][:4]}, taxa de {t['data'][8:]}/{t['data'][5:7]}",
                "texto_infl": f"implícita entre Prefixado e IPCA+ {t['ipca']['vencimento'][:4]}"}
    y, _, _ = macro.us_yield10()
    return {"rf": y["valor"] / 100, "inflacao": fairvalue.config()["USD"]["inflacao"], "texto": f"Treasury 10 anos ({y['fonte']}, {y['data']})",
            "texto_infl": "premissa em config/valor_justo.yaml"}


def fair_value(h: history.History, progress=None) -> dict:
    """Preço justo pelo método certo da classe. Sempre devolve um dict, com `motivo` quando não dá."""
    a, price = h.asset, h.price
    base = {"disponivel": False, "tipo": a.cls, "limitacoes": [], "preco": price, "moeda": a.currency}
    d = h.df["Dividends"]
    last12 = d[d.index > h.df.index[-1] - pd.Timedelta(days=365)]
    div12, ndiv = float(last12.sum()), int((last12 > 0).sum())
    hist_div = {str(y): float(v) for y, v in d.groupby(d.index.year).sum().tail(7).items()}
    try:
        if a.is_crypto:
            on = glob = None
            try:
                on = macro.onchain(a.base)[0]
            except Exception:  # noqa: BLE001 — on-chain é complemento
                pass
            try:
                glob = macro.dominance()[0]
            except Exception:  # noqa: BLE001
                pass
            return fairvalue.crypto(h.df, on, glob)
        if a.cls == "fii":
            try:
                cvm.ensure_fiis(progress)
            except ProviderError as e:
                base["limitacoes"].append(str(e))
            f = cvm.fund(a.symbol)
            if not f:
                return {**base, "motivo": f"A CVM não tem informe mensal associado a {a.symbol}."}
            r = fairvalue.fii(f, price, div12, ndiv, rates("BRL")["real"])
            return {**r, "div_anual": hist_div}
        if a.cls == "etf":
            try:
                x = {"raiox": etf.get(a)}
            except ProviderError as e:
                x = {"raiox_motivo": str(e), "raiox_falhou": not isinstance(e, NotFound)}
            return {**base, **x, "motivo": "ETF é uma cesta: não existe preço justo próprio. O preço acompanha os ativos do índice; avalie o índice e a taxa.",
                    "indicadores": {"dy": div12 / price if div12 else None}}
        if a.cls in ("indice", "cambio", "fundo"):
            return {**base, "motivo": f"{a.cls_label}: não há modelo de preço justo aplicável."}
        f = fundamentals.get(a, progress)
        bench = history.get("^BVSP" if a.market == "B3" else "^GSPC").df["Close"]
        cfg = fairvalue.config()
        b = fairvalue.beta(h.df["Close"], bench, cfg["beta_min"], cfg["beta_max"])
        own = []
        for y in f["anual"][-6:]:
            c = h.df["Close"][h.df.index.year == y["ano"]]
            if len(c) > 100 and y.get("lucro") and f["acoes"]:
                own.append(float(c.iloc[-1]) / (y["lucro"] / f["acoes"]))
        r = fairvalue.stock(f, price, rates(f["moeda"]), b, fundamentals.peers(a.symbol), own, cfg, div12)
        r.update({"div_anual": hist_div, "nome": f.get("nome"), "resumo": f.get("resumo"), "setor": f.get("setor") or a.sector, "financeira": f["financeira"],
                  "historico": [{k: y.get(k) for k in ("ano", "receita", "ebit", "lucro", "cfo", "capex")} for y in f["anual"]],
                  "anual": [{k: y.get(k) for k in ("ano", "receita", "ebit", "lucro", "cfo", "capex", "pl")} for y in f["anual"][-6:]]})
        return r
    except fundamentals.NoFundamentals as e:
        return {**base, "motivo": str(e)}
    except (ProviderError, history.DataUnavailable) as e:
        return {**base, "motivo": f"Fonte de fundamentos indisponível agora: {e}"}
    except Exception as e:  # noqa: BLE001 — fundamento com formato inesperado não pode derrubar a parte técnica
        log.error("preço justo", f"{a.symbol}: {type(e).__name__}: {e}")
        return {**base, "motivo": "Não consegui montar o preço justo com os dados recebidos (detalhe nos logs)."}


def _fair_cached(h, mode: str, progress=None) -> dict | None:
    """mode: 'novo' (até 12 h), 'cache' (só o que já existe, até 10 dias), 'radar' (recalcula se passou de 3 dias)."""
    key = f"justo_{h.asset.symbol}"
    age = {"novo": 12, "cache": 240, "radar": 72}[mode]
    hit = db.cache_get(key, age * 3600)
    if hit and abs(h.price / hit[0]["preco"] - 1) < (0.002 if mode == "novo" else 0.05):
        return hit[0]
    if mode == "cache" and not hit:
        return None
    v = fair_value(h, progress)
    if v.get("raiox_falhou"):
        return v
    if v.get("disponivel") or v.get("tipo") == "cripto" or "indisponível" not in v.get("motivo", ""):
        db.cache_put(key, v, "fairvalue")
    return v


# ------------------------------------------------------------------ comparação com o histórico
def historical_context(df: pd.DataFrame) -> dict | None:
    """O que aconteceu 21 pregões depois de situações parecidas (mesmo lado da MM200 e distância semelhante)."""
    c = df["Close"]
    m = I.sma(c, 200)
    dist = (c / m - 1).dropna()
    if len(dist) < 750:
        return None
    fwd = (c.shift(-21) / c - 1).reindex(dist.index)
    pct = float((dist <= dist.iloc[-1]).mean() * 100)
    lo, hi = np.percentile(dist, [max(pct - 10, 0), min(pct + 10, 100)])
    same = fwd[(dist >= lo) & (dist <= hi) & (np.sign(dist) == np.sign(dist.iloc[-1]))].dropna()
    if len(same) < 60:
        return None
    al = fwd.dropna()
    return {"dist": float(dist.iloc[-1]), "percentil": pct, "n": len(same), "episodios": int(1 + (same.index.to_series().diff().dt.days > 30).sum()),
            "mediana": float(same.median()), "positivos": float((same > 0).mean()), "p10": float(same.quantile(0.1)), "p90": float(same.quantile(0.9)),
            "mediana_geral": float(al.median()), "positivos_geral": float((al > 0).mean())}


# ------------------------------------------------------------------ análise
def analyze(ticker, *, intraday: bool = True, fair: str = "novo", check: bool = True, refresh: bool = True, position: dict | None = None,
            save: bool = True, progress=None) -> Analysis:
    say = progress or (lambda *_: None)
    say(0.05, "Buscando cotações")
    h = history.get(ticker, "1d", refresh)
    a = h.asset
    frames = {"1d": h.df}
    for tf in ("1w", "1M"):
        frames[tf] = history.get(a, tf, refresh=False).df
    notes = list(h.notes)
    closed = {"1d": h.closed}
    for tf in ("1w", "1M"):  # semana/mês em formação entra na leitura; é o que o investidor vê no gráfico
        closed[tf] = frames[tf]
    if intraday:
        say(0.2, "Buscando candles de 4 h e 1 h")
        for tf in ("4h", "1h"):
            try:
                x = history.get(a, tf, refresh)
                if len(x.df) >= 60:
                    frames[tf], closed[tf] = x.df, x.closed
                else:
                    notes.append(f"{history.TFS[tf]}: só {len(x.df)} candles disponíveis.")
            except (history.DataUnavailable, ProviderError) as e:
                notes.append(f"{history.TFS[tf]} indisponível: {e}")
    d = h.closed
    if len(d) < 30:
        raise history.DataUnavailable(f"{a.symbol} tem só {len(d)} pregões: histórico insuficiente para análise.")
    say(0.35, "Lendo tendências e estrutura")
    c = d["Close"]
    atr = float(I.atr(d).iloc[-1])
    last = lambda s: float(s.iloc[-1]) if len(s) and pd.notna(s.iloc[-1]) else math.nan  # noqa: E731
    cfg = quant.config()
    group = A.ref_group(a)
    val = validation_status(group)
    cost = quant.cost_side(cfg, group)
    strat, trades, own = {}, {}, {}
    say(0.45, "Rodando as estratégias")
    for sid in ("A", "B"):
        if len(d) >= 260:
            sg = quant.signals(d, sid, cfg[sid], cfg)
            r = quant.backtest(d, sid, cfg[sid], cfg, cost, cfg["validacao"]["inicio"], None, sg)
            own[sid] = {**quant.summary(r, a.ppy, 0.0, cfg["imposto"][group]), "aberta": r.open_trade}
            trades[sid] = r.trades
        else:
            sg = None
        strat[sid] = quant.today(d, sid, cfg[sid], cfg, sg)
    fv = None
    if fair != "nao":
        say(0.6, "Avaliando fundamentos")
        fv = _fair_cached(h, fair, progress=lambda p, t: say(0.6 + 0.3 * p, t))
    chk = None
    if check:
        say(0.92, "Conferindo com segunda fonte")
        chk = history.crosscheck(h)
    q = h.quality
    rv = I.rel_volume(d["Volume"]) if d["Volume"].iloc[-60:].sum() > 0 else pd.Series(dtype=float)
    if position is None:
        position = _position(a.symbol)
    ind = {"rsi": last(I.rsi(c)), "atr": atr, "atr_pct": atr / float(c.iloc[-1]), "adx": last(I.adx(d)["adx"]), "macd_hist": last(I.macd(c)["hist"]),
           **{f"sma{n}": last(I.sma(c, n)) for n in (9, 20, 50, 100, 200)}, **{f"ema{n}": last(I.ema(c, n)) for n in (9, 20, 21, 50, 200)},
           "bb_sup": last(I.bollinger(c)["upper"]), "bb_inf": last(I.bollinger(c)["lower"]), "vol_rel": last(rv), "vol_media": last(d["Volume"].rolling(20).mean()),
           "obv_20d": _obv(d), "vol_hist": last(I.hist_vol(c, 21, a.ppy)),
           "max_52s": float(d["High"].iloc[-a.ppy:].max()), "min_52s": float(d["Low"].iloc[-a.ppy:].min()),
           "max_20d": float(d["High"].iloc[-20:].max()), "min_20d": float(d["Low"].iloc[-20:].min())}
    x = {"preco": h.price, "atr": atr, "rsi": ind["rsi"], "ema20": ind["ema20"], "mm200": ind["sma200"], "cripto": a.is_crypto,
         "qualidade": {"score": q.score, "issues": q.issues, "low_liquidity": q.low_liquidity, "n": q.n, "stale": q.stale_days},
         "mtf": mtf.read(closed), "estrutura": structure.market_structure(d), "niveis": structure.levels(d), "candles": structure.candles(d),
         "vol": structure.vol_regime(d, a.ppy), "A": strat["A"], "B": strat["B"], "validacao": {k: v["situacao"] for k, v in val.items()},
         "justo": fv, "vol_rel": decision.nan_none(ind["vol_rel"]), "posicao": position,
         "conferencia": None if not chk or chk[0]["ok"] is None else chk[0]["ok"]}
    ag = earnings.get(a)
    x["evento"] = None if ag is False else events.balanco(ag, earnings.today(a), a.market)
    if (ind["vol_hist"] or 1) < 0.02:  # a queda mensal da cota pelo provento já dá ~1%
        notes.append("Quase não oscila: funciona como caixa. A leitura técnica não se aplica; olhe o rendimento, na aba Defensivos do Radar.")
    dec = decision.decide(x)
    prev = float(h.df["Close"].iloc[-2])
    label, kind = h.freshness
    ret = {k: float(h.price / h.df["Close"].iloc[-1 - n] - 1) if len(h.df) > n else None
           for k, n in {"1 mês": a.ppy // 12, "3 meses": a.ppy // 4, "12 meses": a.ppy}.items()}
    dd = h.df["Close"] / h.df["Close"].cummax() - 1
    data = {"simbolo": a.symbol, "nome": a.name, "classe": a.cls, "classe_nome": a.cls_label, "mercado": a.market, "moeda": a.currency,
            "preco": h.price, "variacao": h.price / prev - 1, "retornos": ret, "drawdown_atual": float(dd.iloc[-1]), "drawdown_max": float(dd.min()),
            "dados": {"fonte": h.source_name, "hora": (h.quote_time or h.updated).isoformat(), "fuso": a.tz, "estado": label, "estado_tipo": kind,
                      "timeframe": "Diário", "ultimo_candle": f"{h.df.index[-1]:%Y-%m-%d}", "em_formacao": h.partial, "offline": h.offline,
                      "sinal_em": f"{d.index[-1]:%Y-%m-%d}", "cotado_em": _quoted(a), "avisos": notes, "conferencia": chk or []},
            "indicadores": {k: decision.nan_none(v) for k, v in ind.items()}, **{k: x[k] for k in ("qualidade", "mtf", "estrutura", "niveis", "candles", "vol")},
            "rompimentos": structure.breakouts(d), "fibonacci": structure.fibonacci(d), "liquidez": structure.liquidity_zones(d),
            "A": strat["A"], "B": strat["B"], "validacao": x["validacao"], "backtest_ativo": own, "justo": fv, "evento": x["evento"], "expectativas": estimates.get(a) if fair == "novo" else None, "contexto": historical_context(d),
            "criado": datetime.now(timezone.utc).isoformat(timespec="seconds"), **dec}
    data["resumo"] = scorecard.build(data) if a.cls == "acao" else None
    if save:
        store(data)
    return Analysis(a, h, data, frames, trades)


def _quoted(a) -> str:
    return "US$ (par USDT)" if a.is_crypto else {"BRL": "R$", "USD": "US$"}.get(a.currency, a.currency)


def _obv(d) -> str | None:
    if d["Volume"].iloc[-60:].sum() <= 0:
        return None
    o = I.obv(d).iloc[-20:]
    up, pu = o.iloc[-1] > o.iloc[0], d["Close"].iloc[-1] > d["Close"].iloc[-20]
    return ("confirma a alta" if up and pu else "confirma a queda" if not up and not pu else
            "diverge: preço cai com volume comprador" if up else "diverge: preço sobe com volume vendedor")


def _position(symbol: str) -> dict | None:
    from pwass.services import wallet
    p = wallet.open_positions().get(symbol)
    return {"stop": p["stop"], "alvo": p["alvo"], "q": p["q"], "pm": p["custo"] / p["q"]} if p else None


# ------------------------------------------------------------------ histórico de análises
def store(data: dict) -> None:
    """Uma análise por ativo a cada 6 h; mudou a decisão, grava na hora."""
    r = db.one("SELECT id,criado,decisao FROM analises WHERE simbolo=? ORDER BY id DESC LIMIT 1", (data["simbolo"],))
    recent = r and datetime.fromisoformat(r["criado"]) > datetime.now(timezone.utc) - timedelta(hours=6)
    slim = {k: v for k, v in data.items() if k not in ("fibonacci", "liquidez", "backtest_ativo")}
    args = (db.now(), data["simbolo"], data["preco"], data["moeda"], data["decisao"], data["pontuacao"]["nota"], data["confiabilidade"]["nota"], db.dumps(slim))
    if recent and r["decisao"] == data["decisao"]:
        db.execute("UPDATE analises SET criado=?,simbolo=?,preco=?,moeda=?,decisao=?,qualidade=?,confiabilidade=?,dados=? WHERE id=?", (*args, r["id"]))
    else:
        db.execute("INSERT INTO analises(criado,simbolo,preco,moeda,decisao,qualidade,confiabilidade,dados) VALUES(?,?,?,?,?,?,?,?)", args)


def many(tickers: list[str], workers: int = 4, **kw) -> tuple[list[Analysis], dict[str, str]]:
    """Várias análises em paralelo; erro de um ativo não derruba os outros."""
    out, errs = [], {}

    def run(t):
        try:
            return t, analyze(t, **kw), None
        except (history.DataUnavailable, A.InvalidTicker, ProviderError) as e:
            return t, None, str(e)
        except Exception as e:  # noqa: BLE001
            log.error("análise", f"{t}: {type(e).__name__}: {e}")
            return t, None, "erro inesperado (detalhe nos logs)"
    with ThreadPoolExecutor(workers) as ex:
        for t, r, e in ex.map(run, tickers):
            if r:
                out.append(r)
            else:
                errs[t] = e
    return out, errs
