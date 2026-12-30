"""Alertas locais. Cada disparo explica o motivo e fica no histórico. Nenhuma ordem é enviada."""
from __future__ import annotations

import json

from pwass.core import db
from pwass.services import notify, wallet

# tipo -> (rótulo, precisa de valor?, valor sugerido)
TIPOS = {
    "preco_acima": ("Preço subir até", True), "preco_abaixo": ("Preço cair até", True),
    "rompe_resistencia": ("Rompimento de resistência", False), "perde_suporte": ("Perda de suporte", False),
    "cruza_curtas": ("Cruzamento EMA20 × EMA50", False), "cruza_longas": ("Cruzamento MM50 × MM200", False),
    "rsi_acima": ("RSI acima de", True), "rsi_abaixo": ("RSI abaixo de", True),
    "zona_fundamentos": ("Chegar perto da zona de compra fundamentalista", False), "muda_tendencia": ("Mudança de tendência", False),
    "muda_avaliacao": ("Mudança na avaliação", False), "estrategia": ("Estratégia A ou B em formação ou com sinal", False),
    "balanco": ("Balanço nos próximos dias", False),
}


def create(symbol: str, tipo: str, valor: float | None = None, repetir: bool = False) -> int:
    if tipo not in TIPOS:
        raise ValueError("Tipo de alerta inválido.")
    if TIPOS[tipo][1]:
        if valor is None or not valor > 0:
            raise ValueError("Informe um valor maior que zero.")
        if tipo.startswith("rsi") and valor >= 100:
            raise ValueError("O RSI vai de 0 a 100.")
    return db.execute("INSERT INTO alertas(simbolo,tipo,parametro,repetir,criado) VALUES(?,?,?,?,?)",
                      (symbol, tipo, db.dumps(valor), int(repetir), db.now()))


def listing(active: bool | None = None) -> list[dict]:
    q = "SELECT * FROM alertas" + ("" if active is None else f" WHERE ativo={int(active)}") + " ORDER BY id DESC"
    return [{**r, "parametro": json.loads(r["parametro"] or "null")} for r in db.query(q)]


def delete(alert_id: int) -> None:
    db.execute("DELETE FROM alertas WHERE id=?", (alert_id,))


def symbols() -> list[str]:
    """Ativos com alerta ligado: entram na varredura mesmo fora da lista do radar."""
    return [r["simbolo"] for r in db.query("SELECT DISTINCT simbolo FROM alertas WHERE ativo=1")]


def _br(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def snapshot(r: dict) -> dict:
    """O que precisa ser lembrado de uma varredura para a outra."""
    return {k: r.get(k) for k in ("preco", "fechamento", "candle", "decisao", "principal", "intermediaria", "A", "B", "rsi", "ema20", "ema50", "sma50", "sma200",
                                  "suporte", "resistencia")}


def check(tipo: str, valor, r: dict, old: dict | None) -> str | None:
    """Mensagem se o alerta deve disparar agora. `old` = varredura anterior (None na primeira)."""
    s, p, o = r["simbolo"], r["preco"], old or {}
    close, before = r.get("fechamento") or p, o.get("fechamento")
    if tipo == "preco_acima":
        return f"{s} atingiu {_br(p)} (alvo do alerta: {_br(valor)}). {_ctx(r)}" if p >= valor else None
    if tipo == "preco_abaixo":
        return f"{s} caiu para {_br(p)} (nível do alerta: {_br(valor)}). {_ctx(r)}" if p <= valor else None
    if tipo in ("rsi_acima", "rsi_abaixo"):
        v = r.get("rsi")
        if v is None or not (v >= valor if tipo == "rsi_acima" else v <= valor):
            return None
        return f"RSI de {s} em {v:.0f} ({'acima' if tipo == 'rsi_acima' else 'abaixo'} de {valor:.0f}). RSI sozinho não é sinal de entrada nem de saída. {_ctx(r)}"
    if tipo == "zona_fundamentos":
        z = r.get("zona_justo")
        if not z or p > z[1] * 1.03:
            return None
        where = "está dentro ou abaixo" if p <= z[1] else "está a menos de 3%"
        return f"{s} em {_br(p)} {where} da zona de compra fundamentalista ({_br(z[0])} a {_br(z[1])}). {_ctx(r)}"
    if tipo == "balanco":
        e = r.get("evento") or {}
        return f"{s}: {e['texto'][0].lower() + e['texto'][1:]} {_ctx(r)}" if e.get("nivel") in ("trava", "aviso") else None
    if not old:
        return None  # os demais comparam com a varredura anterior
    if tipo == "rompe_resistencia":
        z = o.get("resistencia")
        if z and before is not None and before <= z["max"] < close:
            return f"{s} fechou em {_br(close)}, acima da resistência de {_br(z['max'])}. Volume {_vol(r)}. {r['textoB']}"
    if tipo == "perde_suporte":
        z = o.get("suporte")
        if z and before is not None and before >= z["min"] > close:
            return f"{s} fechou em {_br(close)}, abaixo do suporte de {_br(z['min'])}. {_ctx(r)}"
    if tipo in ("cruza_curtas", "cruza_longas"):
        a, b, na, nb = ("ema20", "ema50", "EMA20", "EMA50") if tipo == "cruza_curtas" else ("sma50", "sma200", "MM50", "MM200")
        if all(x is not None for x in (r.get(a), r.get(b), o.get(a), o.get(b))) and (r[a] > r[b]) != (o[a] > o[b]):
            return f"{s}: {na} cruzou para {'cima' if r[a] > r[b] else 'baixo'} da {nb}. {_ctx(r)}"
    if tipo == "muda_tendencia":
        ch = [f"{n} passou de {o[k]} para {r[k]}" for k, n in (("principal", "tendência semanal"), ("intermediaria", "tendência diária")) if o.get(k) and o[k] != r[k]]
        if ch:
            return f"{s}: {' e '.join(ch)}. {_ctx(r)}"
    if tipo == "muda_avaliacao" and o.get("decisao") and o["decisao"] != r["decisao"]:
        return f"{s}: avaliação mudou de {o['decisao']} para {r['decisao']}. {r['motivo']}"
    if tipo == "estrategia":
        for k in ("A", "B"):
            if r[k] in ("SINAL", "EM FORMAÇÃO") and o.get(k) != r[k]:
                if r[k] == "SINAL":
                    return f"{s}: sinal da Estratégia {k}. {r['texto' + k]} Avaliação geral: {r['decisao']}. {r['motivo']}"
                return (f"{s} entrou na região de interesse da Estratégia {k}. {_ctx(r)} {r['texto' + k]} "
                        "Não existe confirmação de entrada neste momento.")
    return None


def _vol(r):
    return f"{_br(r['vol_rel'])}× a média" if r.get("vol_rel") else "sem dado"


def _ctx(r: dict) -> str:
    return f"Tendência semanal: {r['principal']}; diária: {r['intermediaria']}. Avaliação: {r['decisao']}."


def fire(symbol: str, tipo: str, msg: str, price: float | None, key: str, alert_id: int | None = None) -> bool:
    """Grava uma vez só por chave e notifica."""
    with db.connect() as con:
        n = con.execute("INSERT OR IGNORE INTO alertas_hist(criado,alerta_id,simbolo,tipo,mensagem,preco,chave) VALUES(?,?,?,?,?,?,?)",
                        (db.now(), alert_id, symbol, tipo, msg, price, key)).rowcount
    if n and db.get_config("notificar", True):
        notify.send(f"IDEAS CAPITAL · {symbol}", msg)
    return bool(n)


def evaluate(rows: list[dict]) -> int:
    """Confere todos os alertas contra a varredura nova. Devolve quantos dispararam."""
    n = 0
    pos = wallet.open_positions()
    auto = db.get_config("alertas_auto", True)
    states = db.get_config("alertas_estado", {})
    by = {}
    for a in listing(active=True):
        by.setdefault(a["simbolo"], []).append(a)
    for r in rows:
        s, old = r["simbolo"], states.get(r["simbolo"])
        for a in by.get(s, []):
            est = json.loads(a["estado"]) if a["estado"] else {}
            msg = check(a["tipo"], a["parametro"], r, old)
            level = a["tipo"].startswith(("preco", "rsi", "zona", "balanco"))
            if msg and not (level and est.get("dentro")):  # nível só dispara ao ENTRAR na condição
                n += fire(s, a["tipo"], msg, r["preco"], f"{a['id']}-{r['criado']}", a["id"])
                if not a["repetir"]:
                    db.execute("UPDATE alertas SET ativo=0 WHERE id=?", (a["id"],))
            if level:
                db.execute("UPDATE alertas SET estado=? WHERE id=?", (db.dumps({"dentro": bool(msg)}), a["id"]))
        if auto and old:
            for t in ("estrategia", "muda_avaliacao"):
                msg = check(t, None, r, old)
                if msg:
                    n += fire(s, t, msg, r["preco"], f"auto-{t}-{s}-{r['candle']}-{r['A']}-{r['B']}-{r['decisao']}")
        p = pos.get(s)
        e = r.get("evento") or {}
        if auto and p and e.get("nivel") == "trava":
            n += fire(s, "balanco", f"Você tem {s}: {e['texto'][0].lower() + e['texto'][1:]} O resultado pode abrir um gap que passa direto pelo stop.", r["preco"], f"balanco-{s}-{e['data']}")
        if p and p["stop"] and r["preco"] <= p["stop"]:
            n += fire(s, "stop", f"{s} em {_br(r['preco'])} atingiu o stop da sua posição ({_br(p['stop'])}). O app não envia ordens: a decisão é sua.",
                      r["preco"], f"stop-{s}-{p['stop']}-{p['inicio']}")
        if p and p["alvo"] and r["preco"] >= p["alvo"]:
            n += fire(s, "alvo", f"{s} em {_br(r['preco'])} atingiu o alvo da sua posição ({_br(p['alvo'])}). Avalie realizar parte do lucro.",
                      r["preco"], f"alvo-{s}-{p['alvo']}-{p['inicio']}")
        states[s] = snapshot(r)
    db.set_config("alertas_estado", states)
    return n


def history(n: int = 100) -> list[dict]:
    return db.query("SELECT * FROM alertas_hist ORDER BY id DESC LIMIT ?", (n,))


def unread() -> int:
    return db.one("SELECT COUNT(*) n FROM alertas_hist WHERE lido=0")["n"]


def mark_read() -> None:
    db.execute("UPDATE alertas_hist SET lido=1 WHERE lido=0")
