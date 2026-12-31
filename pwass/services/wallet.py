"""Carteira: banco + preços + motor de carteira. Os dados nunca saem do computador."""
from __future__ import annotations

from datetime import date

import pandas as pd

from pwass.core import db
from pwass.data import assets as A
from pwass.data import etf, history, macro
from pwass.data.base import ProviderError
from pwass.engine import portfolio as P
from pwass.engine import xray as X

TIPOS = {"COMPRA": "Compra", "VENDA": "Venda", "PROVENTO": "Provento", "DESDOBRAMENTO": "Desdobramento/grupamento"}


def is_foreign(a: A.Asset) -> bool:
    """Exposição cambial: cotado em outra moeda, BDR ou ETF brasileiro de ativos do exterior."""
    return a.currency != "BRL" or a.cls == "bdr" or a.symbol in A.config()["etf_exterior"]


def _asset(s: str) -> A.Asset:
    return A.known(s) or A.get(s)


def operations() -> list[dict]:
    return db.query("SELECT * FROM operacoes ORDER BY data, id")


def _splits(sym: str, ops: list[dict]) -> pd.Series:
    """Desdobramentos da fonte desde a primeira operação, menos os que você já lançou à mão (±10 dias)."""
    h = history.load(sym, "1d")
    s = h["Splits"][(h["Splits"] > 0)] if not h.empty else pd.Series(dtype=float)
    mine = [pd.Timestamp(o["data"]) for o in ops if o["simbolo"] == sym and o["tipo"] == "DESDOBRAMENTO"]
    s = s[[not any(abs((d - m).days) <= 10 for m in mine) for d in s.index]] if len(s) else s
    return s


def with_splits(ops: list[dict]) -> list[dict]:
    """Inclui automaticamente os desdobramentos ocorridos depois da primeira compra."""
    out = list(ops)
    for sym in {o["simbolo"] for o in ops}:
        first = min(o["data"] for o in ops if o["simbolo"] == sym)
        for d, f in _splits(sym, ops).items():
            if f"{d:%Y-%m-%d}" > first:
                out.append({"id": 0, "data": f"{d:%Y-%m-%d}", "simbolo": sym, "tipo": "DESDOBRAMENTO", "quantidade": float(f), "preco": 0, "taxas": 0, "cambio": 1.0, "auto": True})
    return out


def _brl_map(ops) -> dict[str, bool]:
    return {s: _asset(s).currency == "BRL" for s in {o["simbolo"] for o in ops}}


def open_positions() -> dict[str, dict]:
    ops = operations()
    if not ops:
        return {}
    return {s: p for s, p in P.positions(with_splits(ops), _brl_map(ops)).items() if p["q"] > P.EPS}


def add(sym: str, tipo: str, data: date | str, quantidade: float, preco: float, taxas: float = 0, cambio: float | None = None,
        stop: float | None = None, alvo: float | None = None, nota: str = "") -> int:
    """Valida simulando a carteira inteira antes de gravar: venda maior que a posição é recusada."""
    a = _asset(sym)
    d = str(data)
    if pd.Timestamp(d) > pd.Timestamp.today():
        raise P.InvalidOperation("A data da operação está no futuro.")
    if tipo not in TIPOS:
        raise P.InvalidOperation("Tipo de operação inválido.")
    if tipo in ("COMPRA", "VENDA") and (quantidade <= 0 or preco <= 0):
        raise P.InvalidOperation("Quantidade e preço precisam ser maiores que zero.")
    if tipo == "PROVENTO" and preco <= 0:
        raise P.InvalidOperation("Informe o valor do provento.")
    if tipo == "COMPRA" and stop and stop >= preco:
        raise P.InvalidOperation("O stop precisa ficar abaixo do preço de compra.")
    if tipo == "COMPRA" and alvo and alvo <= preco:
        raise P.InvalidOperation("O alvo precisa ficar acima do preço de compra.")
    if a.currency != "BRL" and not cambio and tipo != "DESDOBRAMENTO":
        raise P.InvalidOperation(f"{a.symbol} é cotado em {a.currency}: informe o câmbio do dia da operação.")
    op = {"data": d, "simbolo": a.symbol, "tipo": tipo, "quantidade": float(quantidade), "preco": float(preco), "taxas": float(taxas or 0),
          "cambio": float(cambio) if cambio else 1.0, "stop": stop or None, "alvo": alvo or None, "nota": nota[:300]}
    cur = operations()
    ops = with_splits(cur + [{**op, "id": 10**9}])
    P.positions(ops, _brl_map(ops))
    A.save(a) if not A.known(a.symbol) else None
    return db.execute("INSERT INTO operacoes(data,simbolo,tipo,quantidade,preco,taxas,cambio,stop,alvo,nota,criado) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (*[op[k] for k in ("data", "simbolo", "tipo", "quantidade", "preco", "taxas", "cambio", "stop", "alvo", "nota")], db.now()))


def remove(op_id: int) -> None:
    left = [o for o in operations() if o["id"] != op_id]
    ops = with_splits(left)
    P.positions(ops, _brl_map(ops))  # apagar uma compra pode deixar uma venda sem lastro: recusa
    db.execute("DELETE FROM operacoes WHERE id=?", (op_id,))


def fx_to_brl(currency: str) -> tuple[float, str]:
    if currency == "BRL":
        return 1.0, ""
    if currency == "USD":
        return macro.usdbrl()
    h = history.get(f"{currency}BRL=X")
    return h.price, f"Yahoo {h.df.index[-1]:%d/%m/%Y}"


def snapshot(refresh: bool = True) -> dict:
    """Fotografia da carteira: tabela, totais, séries e câmbio usado."""
    ops = operations()
    if not ops:
        return {"ops": [], "pos": {}, "tabela": pd.DataFrame(), "totais": P.totals(pd.DataFrame(), {}), "hist": {}, "cambio": {}, "erros": {}}
    allops = with_splits(ops)
    pos = P.positions(allops, _brl_map(ops))
    prices, fx, info, hist, err, fxi = {}, {}, {}, {}, {}, {}
    for s in pos:
        a = _asset(s)
        info[s] = {"classe": a.cls_label, "moeda": a.currency, "exterior": is_foreign(a)}
        try:
            h = history.get(a, "1d", refresh)
            hist[s], prices[s] = h, h.price
        except history.DataUnavailable as e:
            err[s] = str(e)
        if a.currency not in fxi:
            try:
                fxi[a.currency] = fx_to_brl(a.currency)
            except Exception as e:  # noqa: BLE001
                err[a.currency] = f"câmbio indisponível: {e}"
        if a.currency in fxi:
            fx[s] = fxi[a.currency][0]
    df = P.valued(pos, prices, fx, info)
    return {"ops": ops, "pos": pos, "tabela": df, "totais": P.totals(df, pos), "hist": hist, "cambio": fxi, "erros": err}


def _fx_series(currency: str, idx) -> pd.Series:
    if currency == "BRL":
        return pd.Series(1.0, idx)
    h = history.get("BRL=X" if currency == "USD" else f"{currency}BRL=X")
    return h.df["Close"]


def curves(snap: dict) -> pd.DataFrame:
    """Evolução patrimonial diária reconstruída a partir das operações."""
    ops = [o for o in snap["ops"] if o["simbolo"] in snap["hist"]]
    closes = {s: h.df["Close"] for s, h in snap["hist"].items()}
    fx = {s: _fx_series(h.asset.currency, h.df.index) for s, h in snap["hist"].items()}
    sp = {}
    for s, h in snap["hist"].items():
        x = h.df["Splits"]
        sp[s] = x[x > 0]
    return P.history_curve(ops, closes, fx, sp)


def flows(ops: list[dict]) -> list[tuple[str, float]]:
    """Dinheiro que entrou (negativo) e saiu (positivo) da carteira, em reais, por data."""
    out = []
    for o in ops:
        q, px, tx, fx = o["quantidade"], o["preco"], o["taxas"] or 0, o["cambio"] or 1.0
        v = {"COMPRA": -(q * px + tx), "VENDA": q * px - tx, "PROVENTO": (q * px if q else px) - tx}.get(o["tipo"])
        if v is not None:
            out.append((o["data"], v * fx))
    return out


def closes_brl(snap: dict) -> dict[str, pd.Series]:
    out = {}
    for s, h in snap["hist"].items():
        f = _fx_series(h.asset.currency, h.df.index)
        out[s] = h.df["Close"] * f.reindex(h.df.index.union(f.index)).ffill().reindex(h.df.index)
    return out


def record_day() -> None:
    """Grava o valor do dia (histórico que sobrevive mesmo se uma fonte sumir)."""
    s = snapshot(refresh=True)
    if not s["ops"] or s["erros"]:
        return
    t = s["totais"]
    db.execute("INSERT INTO patrimonio VALUES(?,?,?,?) ON CONFLICT(dia) DO UPDATE SET valor_brl=excluded.valor_brl, "
               "investido_brl=excluded.investido_brl, dados=excluded.dados", (f"{date.today():%Y-%m-%d}", t["valor"], t["investido"], db.dumps(t)))


def received_dividends(ops: list[dict]) -> list[dict]:
    """Proventos que a fonte mostra no período em que você tinha o papel e que ainda não foram lançados."""
    out = []
    allops = with_splits(ops)
    for s in {o["simbolo"] for o in ops}:
        h = history.load(s, "1d")
        if h.empty:
            continue
        mine = [o for o in allops if o["simbolo"] == s]
        div = h["Dividends"][h["Dividends"] > 0]
        for d, v in div.items():
            before = [o for o in mine if o["data"] < f"{d:%Y-%m-%d}"]
            if not before:
                continue
            q = P.positions(before, {s: True})[s]["q"]
            if q <= P.EPS or any(o["tipo"] == "PROVENTO" and abs((pd.Timestamp(o["data"]) - d).days) <= 75 and
                                 abs((o["quantidade"] * o["preco"] if o["quantidade"] else o["preco"]) / (q * v * _later(h, d)) - 1) < 0.25 for o in mine):
                continue
            k = _later(h, d)
            out.append({"simbolo": s, "data": f"{d:%Y-%m-%d}", "quantidade": q, "por_unidade": float(v) * k, "total": q * float(v) * k})
    return sorted(out, key=lambda x: x["data"], reverse=True)


def _later(h: pd.DataFrame, d) -> float:
    """O provento da fonte já vem dividido pelos desdobramentos posteriores; isto desfaz o ajuste."""
    s = h["Splits"][(h.index > d) & (h["Splits"] > 0)]
    return float(s.prod()) if len(s) else 1.0


def xray(snap: dict) -> dict | None:
    """Empresas dentro dos ETFs da carteira somadas às posições diretas. None se não há ETF."""
    df = snap["tabela"]
    etfs = [s for s in df["simbolo"] if _asset(s).cls == "etf"] if not df.empty else []
    if not etfs:
        return None
    H, info, miss = {}, {}, {}
    for s in etfs:
        try:
            info[s] = etf.get(_asset(s))
            H[s] = {p["simbolo"]: p["peso"] for p in info[s]["posicoes"]}
        except ProviderError as e:
            miss[s] = str(e)
    k = list(H)
    pairs = [(a, b, X.overlap(H[a], H[b])) for i, a in enumerate(k) for b in k[i + 1:]]
    return {"linhas": [r for r in X.exposure(dict(zip(df["simbolo"], df["peso"])), H) if r["via"] > 0], "pares": [p for p in pairs if p[2]], "etfs": info, "sem": miss}
