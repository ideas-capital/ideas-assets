"""Plano do Renan: política versionada, saldos fora da bolsa e destino do próximo aporte. Tudo local."""
from __future__ import annotations

import json
from functools import lru_cache

import yaml

from pwass.core import db
from pwass.core.paths import ROOT
from pwass.data import assets as A
from pwass.engine import plan
from pwass.engine.fmt import pc
from pwass.engine.risk import DEFAULT_LIMITS
from pwass.services import monitor, wallet


@lru_cache(maxsize=1)
def config() -> dict:
    return yaml.safe_load((ROOT / "config" / "plano.yaml").read_text(encoding="utf-8"))


def bucket(a: A.Asset) -> str:
    c = config()
    if a.is_crypto or a.symbol in c["etf_cripto"]:
        return "Cripto"
    if a.symbol in c["etf_renda_fixa_br"]:
        return "Renda fixa no Brasil"
    if a.symbol in c["etf_renda_fixa_usd"]:
        return "Renda fixa em dólar"
    if wallet.is_foreign(a):
        return "Exterior"
    return "FIIs" if a.cls in ("fii", "fundo") else "Ações brasileiras"


# ------------------------------------------------------------------ política
def current() -> dict | None:
    r = db.one("SELECT dados FROM politica ORDER BY id DESC LIMIT 1")
    return json.loads(r["dados"]) if r else None


def versions() -> list[dict]:
    return [{"criado": r["criado"], "nota": r["nota"], **json.loads(r["dados"])} for r in db.query("SELECT * FROM politica ORDER BY id DESC")]


def save(d: dict, nota: str = "") -> None:
    """Cada mudança vira uma versão nova; as antigas ficam no histórico."""
    d = {**d, "alvos": {c: v for c, v in d["alvos"].items() if v}}
    plan.check(d["alvos"])
    db.execute("INSERT INTO politica(criado,nota,dados) VALUES(?,?,?)", (db.now(), nota.strip()[:200], db.dumps(d)))


# ------------------------------------------------------------------ saldos fora da bolsa
def balances() -> list[dict]:
    return db.query("SELECT * FROM saldos ORDER BY reserva DESC, nome")


def save_balance(nome: str, classe: str, valor: float, reserva: bool) -> None:
    if not nome.strip() or valor < 0 or classe not in plan.CLASSES:
        raise ValueError("Informe nome, classe e um valor que não seja negativo.")
    db.execute("INSERT INTO saldos(nome,classe,valor_brl,reserva,atualizado) VALUES(?,?,?,?,?) ON CONFLICT(nome) DO UPDATE SET "
               "classe=excluded.classe, valor_brl=excluded.valor_brl, reserva=excluded.reserva, atualizado=excluded.atualizado", (nome.strip()[:80], classe, valor, int(reserva), db.now()))


def remove_balance(i: int) -> None:
    db.execute("DELETE FROM saldos WHERE id=?", (i,))


# ------------------------------------------------------------------ situação e aporte
def situation(snap: dict | None = None) -> dict:
    """Valor por classe (carteira + saldos), reserva e o que ficou sem preço."""
    snap = snap or wallet.snapshot(refresh=False)
    df, vals, held = snap["tabela"], {}, {}
    for r in df.itertuples() if not df.empty else ():
        if r.valor_brl == r.valor_brl:
            c = bucket(wallet._asset(r.simbolo))
            vals[c] = vals.get(c, 0.0) + r.valor_brl
            held[r.simbolo] = r.valor_brl
    res = 0.0
    for b in balances():
        if b["reserva"]:
            res += b["valor_brl"]
        else:
            vals[b["classe"]] = vals.get(b["classe"], 0.0) + b["valor_brl"]
    p = current()
    return {"valores": vals, "ativos": held, "reserva": res, "total": sum(vals.values()), "plano": p,
            "classes": plan.status(vals, p["alvos"], p["banda"]) if p else [], "sem_preco": snap["totais"].get("sem_preco", []) + list(snap["erros"])}


def contribution(amount: float, sit: dict | None = None) -> dict:
    """Para onde vai o aporte. Não consulta sinal técnico; avisos de preço esticado são só informação."""
    s = sit or situation()
    p = s["plano"]
    if not p:
        raise ValueError("Defina o plano primeiro.")
    res = plan.to_reserve(amount, s["reserva"], p["reserva_meta"])
    rest, lim = amount - res, {**DEFAULT_LIMITS, **db.get_config("limites", {})}
    cap = lim["max_ativo"] * (s["total"] + rest)
    radar = {r["simbolo"]: r for r in monitor.results()}
    out = []
    for c, v in sorted(plan.distribute(s["valores"], p["alvos"], rest, p.get("minimo", 0)).items(), key=lambda x: -x[1]) if rest > 0 else ():
        w = s["valores"].get(c, 0) / s["total"] if s["total"] else 0.0
        cand = sorted(p.get("ativos", {}).get(c, []), key=lambda t: s["ativos"].get(t, 0.0))
        t = cand[0] if cand else None
        note = []
        if t and "Renda fixa" not in c and s["ativos"].get(t, 0) + v > cap:
            note.append(f"{t} passaria do seu limite de {pc(lim['max_ativo'])} por ativo: divida com outro ativo da classe.")
        if t and any("esticado" in x for x in (radar.get(t, {}).get("motivo", ""),)):
            note.append(f"O radar vê {t} esticado. Dividir em duas ou três datas reduz o risco de comprar no topo.")
        out.append({"classe": c, "valor": v, "ativo": t, "avisos": note,
                    "motivo": f"Tem {pc(w)} hoje. Depois do aporte, o alvo de {pc(p['alvos'][c])} pede mais."})
    after = {c: s["valores"].get(c, 0) + next((x["valor"] for x in out if x["classe"] == c), 0) for c in plan.CLASSES}
    return {"reserva": res, "destinos": out, "valores": s["valores"], "depois": plan.status(after, p["alvos"], p["banda"])}


def stress(vals: dict[str, float]) -> list[dict]:
    return [{"cenario": n, **plan.stress(vals, k)} for n, k in config()["estresse"].items()]
