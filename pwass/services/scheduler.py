"""Automação: atualiza radar, carteira e alertas enquanto o app está aberto.

- Uma thread só, e uma trava no banco: abrir o app duas vezes não duplica requisições.
- Cada mercado tem o próprio intervalo e só roda no pregão (mais uma vez após o fechamento).
- Roda com o app aberto. Fechou a janela, para; ao abrir, atualiza o que ficou para trás.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pwass.core import db, log
from pwass.data import calendar
from pwass.services import alerts, defensivos, monitor, wallet

DEFAULT = {"ativo": True, "Brasil": 30, "EUA": 30, "Cripto": 60, "carteira": 30, "validacao_dias": 30}
MERCADO = {"Brasil": "B3", "EUA": "EUA", "Cripto": "CRIPTO", "Outros": "EUA"}
_me = f"{os.getpid()}-{uuid.uuid4().hex[:6]}"
_thread: threading.Thread | None = None
_stop = threading.Event()
_run_lock = threading.Lock()


def settings() -> dict:
    return {**DEFAULT, **db.get_config("automacao", {})}


# ------------------------------------------------------------------ trava entre processos
def acquire(name: str, seconds: float, owner: str = _me) -> bool:
    now = time.time()
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        r = con.execute("SELECT dono,expira FROM travas WHERE nome=?", (name,)).fetchone()
        if r and r["dono"] != owner and r["expira"] > now:
            return False
        con.execute("INSERT INTO travas VALUES(?,?,?) ON CONFLICT(nome) DO UPDATE SET dono=excluded.dono, expira=excluded.expira",
                    (name, owner, now + seconds))
        return True


def release(name: str, owner: str = _me) -> None:
    db.execute("DELETE FROM travas WHERE nome=? AND dono=?", (name, owner))


# ------------------------------------------------------------------ quando rodar
def due_market(group: str, last: datetime | None, minutes: float, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if last is None:
        return True
    m = MERCADO[group]
    if calendar.is_open(m, now):
        return now - last >= timedelta(minutes=minutes)
    if m == "CRIPTO":
        return now - last >= timedelta(minutes=minutes)
    # mercado fechado: uma passada depois do último fechamento (com 25 min para a fonte consolidar)
    tz, _, close = calendar.HOURS[m]
    n = now.astimezone(ZoneInfo(tz))
    d = n.date()
    for _ in range(5):
        c = datetime.combine(d, close, ZoneInfo(tz)) + timedelta(minutes=25)
        if d.weekday() < 5 and c <= n:
            return last < c
        d -= timedelta(days=1)
    return False


def _last(name: str) -> datetime | None:
    r = db.one("SELECT ultima FROM tarefas WHERE nome=?", (name,))
    return datetime.fromisoformat(r["ultima"]) if r and r["ultima"] else None


def _record(name: str, status: str, detail: str, t0: float) -> None:
    db.execute("INSERT INTO tarefas VALUES(?,?,?,?,?) ON CONFLICT(nome) DO UPDATE SET ultima=excluded.ultima,status=excluded.status,"
               "detalhe=excluded.detalhe,duracao_s=excluded.duracao_s", (name, db.now(), status, detail[:400], round(time.monotonic() - t0, 1)))


# ------------------------------------------------------------------ tarefas
def run_radar(group: str, progress=None) -> str:
    """Varre um grupo da lista + ativos com alerta ou posição nesse mercado, e confere os alertas."""
    from pwass.data import assets as A
    wl = monitor.watchlist()
    extra = {s for s in [*alerts.symbols(), *wallet.open_positions()] if s not in wl}
    syms = [s for s, g in wl.items() if g == group] + sorted(s for s in extra if monitor.group_of(A.get(s)) == group)
    errs = monitor.scan(syms, progress=progress)
    rows = [json.loads(r["dados"]) for s in syms if s not in errs for r in db.query("SELECT dados FROM radar WHERE simbolo=?", (s,))]
    fired = alerts.evaluate(rows)
    if group == "EUA" and defensivos.due():
        try:
            defensivos.refresh()
        except Exception as e:  # noqa: BLE001 — a tabela é complementar; não derruba o radar
            log.error("defensivos", e)
    for s in extra:
        db.execute("DELETE FROM radar WHERE simbolo=?", (s,))
    msg = f"{len(rows)} de {len(syms)} ativos, {fired} alerta(s)"
    return msg + (f"; falhou: {', '.join(list(errs)[:8])}" if errs else "")


def run_validation(progress=None) -> str:
    """Repete a bateria de validação das estratégias A e B nos três grupos."""
    from pwass.data import assets as A
    from pwass.data import history, macro
    from pwass.engine import quant, validation
    cfg, out = quant.config(), []
    jobs = [(g, s) for g in A.config()["validacao"] for s in ("A", "B")]
    data, cash = {}, {}
    for i, (g, sid) in enumerate(jobs):
        say = (lambda p, t, i=i, g=g, sid=sid: progress((i + p) / len(jobs), f"Estratégia {sid}, {g}: {t}")) if progress else None
        if g not in data:
            data[g] = {}
            for t in A.config()["validacao"][g]:
                try:
                    data[g][t] = history.get(t).closed
                except Exception as e:  # noqa: BLE001
                    log.error("validação", f"{t}: {e}")
        cur = "BRL" if g == "acoes_br" else "USD"
        if cur not in cash:
            cash[cur] = macro.cash_index(cur)  # sem o juro não há comparação justa: a tarefa falha e avisa
        r = validation.validate(data[g], sid, g, cfg, 365 if g == "cripto" else 252, progress=say, cash=cash[cur])
        db.execute("INSERT INTO backtests(criado,estrategia,grupo,parametros,situacao,resultado) VALUES(?,?,?,?,?,?)",
                   (db.now(), sid, g, db.dumps(cfg[sid]), r["situacao"], db.dumps(r)))
        out.append(f"{sid}/{g}: {r['situacao'].lower()}")
    return "; ".join(out)


def run_maintenance() -> str:
    """Backup automático, limpeza de cache vencido e de logs antigos."""
    db.backup(label="auto")
    db.rotate_backups(10)
    lim = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    with db.connect() as con:
        n = con.execute("DELETE FROM cache WHERE criado<? AND chave NOT IN ('b3_catalogo','macro_br','tesouro_direto','us10y','caixa_BRL','caixa_USD')", (lim,)).rowcount
        con.execute("DELETE FROM backtests WHERE id NOT IN (SELECT id FROM backtests ORDER BY id DESC LIMIT 60)")
    log.trim()
    with db.connect() as con:
        con.execute("PRAGMA optimize")
    return f"backup feito; {n} item(ns) de cache removido(s)"


def run_wallet() -> str:
    if not wallet.operations():
        return "carteira vazia"
    wallet.record_day()
    return "patrimônio do dia gravado"


def _maintenance_due(now: datetime) -> bool:
    last = _last("manutencao")
    return last is None or now - last >= timedelta(hours=24)


def pending(now: datetime | None = None) -> list[str]:
    now, c, out = now or datetime.now(timezone.utc), settings(), []
    for g in ("Brasil", "EUA", "Cripto"):
        if due_market(g, _last(f"radar_{g}"), max(5, c[g]), now):
            out.append(f"radar_{g}")
    last = _last("carteira")
    if last is None or now - last >= timedelta(minutes=max(10, c["carteira"])):
        out.append("carteira")
    if _maintenance_due(now):
        out.append("manutencao")
    v = db.one("SELECT MAX(criado) c FROM backtests")["c"]
    if v and now - datetime.fromisoformat(v) >= timedelta(days=c["validacao_dias"]):
        out.append("validacao")  # a primeira rodada completa é pedida na tela Estratégias
    return out


JOBS = {"carteira": run_wallet, "manutencao": run_maintenance, "validacao": run_validation,
        **{f"radar_{g}": (lambda progress=None, g=g: run_radar(g, progress)) for g in ("Brasil", "EUA", "Cripto")}}


def run(name: str, progress=None) -> tuple[bool, str]:
    """Executa uma tarefa agora (botão da tela ou agendador). Nunca duas iguais ao mesmo tempo."""
    if not acquire(f"tarefa_{name}", 1200, f"{_me}-{threading.get_ident()}"):
        return False, "Esta atualização já está em andamento."
    t0 = time.monotonic()
    try:
        fn = JOBS[name]
        msg = fn(progress=progress) if progress and name.startswith(("radar", "valid")) else fn()
        _record(name, "ok", msg, t0)
        return True, msg
    except Exception as e:  # noqa: BLE001 — uma tarefa com erro não para as outras
        log.error("agendador", f"{name}: {type(e).__name__}: {e}")
        _record(name, "falha", str(e), t0)
        return False, f"Falhou: {log.redact(e)}"
    finally:
        release(f"tarefa_{name}", f"{_me}-{threading.get_ident()}")


def _loop() -> None:
    _stop.wait(5)  # deixa a tela abrir primeiro
    while not _stop.is_set():
        try:
            if settings()["ativo"] and acquire("agendador", 90):
                for name in pending():
                    if _stop.is_set():
                        break
                    acquire("agendador", 1200)
                    run(name)
                acquire("agendador", 90)
        except Exception as e:  # noqa: BLE001
            log.error("agendador", e)
        _stop.wait(30)


def start() -> None:
    """Liga o agendador uma vez por processo."""
    global _thread
    with _run_lock:
        if os.getenv("IDEAS_SEM_AGENDADOR") or (_thread and _thread.is_alive()):
            return
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="agendador", daemon=True)
        _thread.start()


def status() -> list[dict]:
    return db.query("SELECT * FROM tarefas ORDER BY nome")
