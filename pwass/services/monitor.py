"""Radar de oportunidades: lista monitorada, varredura e organização por critérios atendidos."""
from __future__ import annotations

import json

from pwass.core import db
from pwass.data import assets as A
from pwass.services import analysis

GRUPOS = ("Brasil", "EUA", "Cripto", "Outros")
FILTROS = {
    "tendencia": "Tendência positiva", "pullback": "Pullback interessante", "rompimento": "Rompimento", "reteste": "Reteste",
    "suporte": "Perto de suporte", "rr": "Boa relação risco/retorno", "justo": "Abaixo do valor justo", "volume": "Volume relevante",
    "regime": "Mudança de volatilidade",
}
MAX_LISTA = 80


def group_of(a: A.Asset) -> str:
    return "Cripto" if a.is_crypto else {"B3": "Brasil", "EUA": "EUA"}.get(a.market, "Outros")


def watchlist() -> dict[str, str]:
    """{simbolo: grupo}. Na primeira vez, copia a lista inicial de config/ativos.yaml."""
    if db.get_config("monitor_criado") is None:
        with db.connect() as con:
            for g, ts in A.config()["radar_inicial"].items():
                con.executemany("INSERT OR IGNORE INTO monitor VALUES(?,?,?)", [(t, g, db.now()) for t in ts])
        db.set_config("monitor_criado", True)
    if db.get_config("defensivos_incluidos") is None:  # uma vez só: o que você tirar da lista não volta
        c, n = A.config(), db.one("SELECT COUNT(*) n FROM monitor")["n"]
        new = [s for g in c["defensivos_no_radar"] for s in c["defensivos"][g]][:max(MAX_LISTA - n, 0)]
        with db.connect() as con:
            con.executemany("INSERT OR IGNORE INTO monitor VALUES(?,?,?)", [(s, "EUA", db.now()) for s in new])
        db.set_config("defensivos_incluidos", True)
    return {r["simbolo"]: r["grupo"] for r in db.query("SELECT * FROM monitor ORDER BY grupo, simbolo")}


def add(ticker: str) -> A.Asset:
    a = A.get(ticker)
    if len(watchlist()) >= MAX_LISTA:
        raise ValueError(f"A lista já tem {MAX_LISTA} ativos. Remova algum para não estourar o limite das fontes.")
    from pwass.data import history
    history.get(a)  # confirma que existe antes de monitorar
    db.execute("INSERT OR IGNORE INTO monitor VALUES(?,?,?)", (a.symbol, group_of(a), db.now()))
    return a


def remove(symbol: str) -> None:
    db.execute("DELETE FROM monitor WHERE simbolo=?", (symbol,))
    db.execute("DELETE FROM radar WHERE simbolo=?", (symbol,))


def tags(d: dict) -> list[str]:
    """Quais procuras do radar este ativo atende. Tudo verificável nos dados da análise."""
    out, p, atr = [], d["preco"], d["indicadores"]["atr"] or 0
    if d["mtf"]["principal"] == "alta" and d["mtf"]["intermediaria"] == "alta":
        out.append("tendencia")
    if d["A"]["situacao"] in ("SINAL", "EM FORMAÇÃO"):
        out.append("pullback")
    rec = [b for b in d["rompimentos"] if b["lado"] == 1 and b["ha"] <= 10]
    if d["B"]["situacao"] == "SINAL" or any(b["estado"] == "rompimento" for b in rec):
        out.append("rompimento")
    if any(b["estado"] == "rompimento com reteste" for b in rec):
        out.append("reteste")
    sup = [x for x in d["niveis"] if x["tipo"] == "suporte" and x["forca"] >= 55]
    if sup and p - sup[0]["max"] <= 0.75 * atr:
        out.append("suporte")
    pl = d["plano"]
    if pl and not d["bloqueios"]:
        rr = pl.get("rr_resistencia") if pl.get("rr_resistencia") is not None else pl["rr1"]
        if rr >= 1.5 and abs(pl["dist_entrada"]) <= 0.05:
            out.append("rr")
    f = d.get("justo") or {}
    if f.get("disponivel") and f["veredito"] == "ATRATIVO" and f["confianca"] != "baixa":
        out.append("justo")
    if (d["indicadores"].get("vol_rel") or 0) >= 1.5:
        out.append("volume")
    if d["vol"].get("mudou") or d["vol"].get("expansao"):
        out.append("regime")
    return out


def row(d: dict) -> dict:
    f = d.get("justo") or {}
    p = d["plano"] or {}
    return {"simbolo": d["simbolo"], "nome": d["nome"], "classe": d["classe_nome"], "mercado": d["mercado"], "moeda": d["moeda"], "preco": d["preco"],
            "variacao": d["variacao"], "decisao": d["decisao"], "motivo": d["motivo"], "saida": d["saida"], "nota": d["pontuacao"]["nota"],
            "confiabilidade": d["confiabilidade"]["nota"], "tags": tags(d), "principal": d["mtf"]["principal"], "intermediaria": d["mtf"]["intermediaria"],
            "alinhamento": d["mtf"]["alinhamento"], "A": d["A"]["situacao"], "B": d["B"]["situacao"], "textoA": d["A"]["texto"], "textoB": d["B"]["texto"],
            "rsi": d["indicadores"]["rsi"], "vol_rel": d["indicadores"].get("vol_rel"), "sma20": d["indicadores"]["sma20"], "sma50": d["indicadores"]["sma50"],
            "sma200": d["indicadores"]["sma200"], "ema20": d["indicadores"]["ema20"], "ema50": d["indicadores"]["ema50"], "entrada": p.get("entrada"),
            "stop": p.get("stop"), "alvo1": p.get("alvo1"), "rr": p.get("rr_resistencia") if p.get("rr_resistencia") is not None else p.get("rr1"),
            "justo": f.get("valores", {}).get("Base") if f.get("disponivel") else None, "zona_justo": f.get("zona") if f.get("disponivel") else None,
            "veredito": f.get("veredito"), "suporte": next(({"min": x["min"], "max": x["max"]} for x in d["niveis"] if x["tipo"] == "suporte"), None),
            "resistencia": next(({"min": x["min"], "max": x["max"]} for x in d["niveis"] if x["tipo"] == "resistencia"), None),
            "candle": d["dados"]["sinal_em"], "fechamento": d.get("fechamento"), "estado": d["dados"]["estado"], "bloqueado": bool(d["bloqueios"]),
            "evento": d.get("evento"), "criado": d["criado"]}


ORDEM = {"COMPRA": 0, "COMPRA PARCIAL": 1, "AGUARDAR": 2, "NÃO COMPRAR": 3}


def scan(symbols: list[str], fair: str = "radar", progress=None) -> dict[str, str]:
    """Analisa e grava cada ativo. Devolve os erros. Alta do dia não pontua em lugar nenhum."""
    errs = {}
    for i, s in enumerate(symbols):
        if progress:
            progress(i / max(len(symbols), 1), f"Analisando {s} ({i + 1}/{len(symbols)})")
        got, e = analysis.many([s], workers=1, intraday=False, fair=fair, check=False)
        errs.update(e)
        for x in got:
            r = row(x.data)
            r["fechamento"] = float(x.hist.closed["Close"].iloc[-1])
            db.execute("INSERT INTO radar VALUES(?,?,?) ON CONFLICT(simbolo) DO UPDATE SET criado=excluded.criado, dados=excluded.dados",
                       (r["simbolo"], db.now(), db.dumps(r)))
    return errs


def results() -> list[dict]:
    """Ordenado pela decisão, depois por quantos critérios atende e pela nota."""
    wl = watchlist()
    rows = [json.loads(r["dados"]) | {"grupo": wl[r["simbolo"]], "varrido": r["criado"]} for r in db.query("SELECT * FROM radar") if r["simbolo"] in wl]
    return sorted(rows, key=lambda r: (ORDEM[r["decisao"]], r["bloqueado"], -r["nota"], -len(r["tags"])))
