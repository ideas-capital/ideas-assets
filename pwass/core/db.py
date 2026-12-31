"""Banco SQLite local: migrações, acesso, backup e restauração.

Regras:
- Uma conexão por operação (o Streamlit e o agendador usam threads diferentes).
- WAL ligado: leitura não trava enquanto o agendador grava.
- Chaves primárias e UNIQUE impedem candles duplicados.
- Migração nova = item novo no fim de MIGRATIONS. Nunca edite uma já publicada.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from pwass.core import paths

MIGRATIONS: list[str] = [
    # 1 — esquema inicial
    """
    CREATE TABLE ativos(
        simbolo TEXT PRIMARY KEY, nome TEXT, classe TEXT NOT NULL, mercado TEXT NOT NULL,
        moeda TEXT NOT NULL, meta TEXT, atualizado TEXT NOT NULL);
    CREATE TABLE precos(
        simbolo TEXT NOT NULL, tf TEXT NOT NULL, ts INTEGER NOT NULL,
        o REAL NOT NULL, h REAL NOT NULL, l REAL NOT NULL, c REAL NOT NULL, v REAL,
        div REAL NOT NULL DEFAULT 0, split REAL NOT NULL DEFAULT 0, fonte TEXT NOT NULL,
        PRIMARY KEY(simbolo, tf, ts)) WITHOUT ROWID;
    CREATE TABLE precos_meta(
        simbolo TEXT NOT NULL, tf TEXT NOT NULL, fonte TEXT NOT NULL, atualizado TEXT NOT NULL,
        meta TEXT, PRIMARY KEY(simbolo, tf));
    CREATE TABLE cache(chave TEXT PRIMARY KEY, valor TEXT NOT NULL, fonte TEXT, criado TEXT NOT NULL);
    CREATE TABLE provedores(
        id TEXT PRIMARY KEY, status TEXT NOT NULL, ultimo_ok TEXT, ultimo_erro TEXT, erro TEXT,
        chamadas INTEGER NOT NULL DEFAULT 0, falhas INTEGER NOT NULL DEFAULT 0,
        latencia_ms INTEGER, pausa_ate TEXT);
    CREATE TABLE divergencias(
        id INTEGER PRIMARY KEY, criado TEXT NOT NULL, simbolo TEXT NOT NULL, data TEXT NOT NULL, campo TEXT NOT NULL,
        fonte_usada TEXT NOT NULL, valor_usado REAL, fonte_outra TEXT NOT NULL, valor_outro REAL, diferenca REAL,
        UNIQUE(simbolo, data, campo, fonte_usada, fonte_outra));
    CREATE TABLE fundamentos(
        doc TEXT NOT NULL, entidade TEXT NOT NULL, ini TEXT NOT NULL, fim TEXT NOT NULL, conta TEXT NOT NULL,
        valor REAL, PRIMARY KEY(doc, entidade, ini, fim, conta)) WITHOUT ROWID;
    CREATE INDEX ix_fund_ent ON fundamentos(entidade, conta, fim);
    CREATE TABLE cargas(arquivo TEXT PRIMARY KEY, carregado TEXT NOT NULL, linhas INTEGER);
    CREATE TABLE cadastro(
        ticker TEXT PRIMARY KEY, entidade TEXT NOT NULL, nome TEXT, tipo TEXT, fator REAL NOT NULL DEFAULT 1, meta TEXT);
    CREATE TABLE analises(
        id INTEGER PRIMARY KEY, criado TEXT NOT NULL, simbolo TEXT NOT NULL, preco REAL NOT NULL, moeda TEXT,
        decisao TEXT NOT NULL, qualidade REAL, confiabilidade REAL, dados TEXT NOT NULL);
    CREATE INDEX ix_analises ON analises(simbolo, criado);
    CREATE TABLE backtests(
        id INTEGER PRIMARY KEY, criado TEXT NOT NULL, estrategia TEXT NOT NULL, grupo TEXT NOT NULL,
        parametros TEXT NOT NULL, situacao TEXT NOT NULL, resultado TEXT NOT NULL);
    CREATE INDEX ix_bt ON backtests(estrategia, grupo, criado);
    CREATE TABLE operacoes(
        id INTEGER PRIMARY KEY, data TEXT NOT NULL, simbolo TEXT NOT NULL, tipo TEXT NOT NULL
            CHECK(tipo IN ('COMPRA','VENDA','PROVENTO','DESDOBRAMENTO')),
        quantidade REAL NOT NULL DEFAULT 0 CHECK(quantidade >= 0), preco REAL NOT NULL DEFAULT 0 CHECK(preco >= 0),
        taxas REAL NOT NULL DEFAULT 0 CHECK(taxas >= 0), cambio REAL, stop REAL, alvo REAL, nota TEXT, criado TEXT NOT NULL);
    CREATE INDEX ix_op ON operacoes(simbolo, data);
    CREATE TABLE patrimonio(
        dia TEXT PRIMARY KEY, valor_brl REAL NOT NULL, investido_brl REAL NOT NULL, dados TEXT);
    CREATE TABLE metas(id INTEGER PRIMARY KEY, nome TEXT NOT NULL, valor_brl REAL NOT NULL, prazo TEXT, nota TEXT);
    CREATE TABLE alertas(
        id INTEGER PRIMARY KEY, simbolo TEXT NOT NULL, tipo TEXT NOT NULL, parametro TEXT, ativo INTEGER NOT NULL DEFAULT 1,
        repetir INTEGER NOT NULL DEFAULT 0, criado TEXT NOT NULL, estado TEXT);
    CREATE TABLE alertas_hist(
        id INTEGER PRIMARY KEY, criado TEXT NOT NULL, alerta_id INTEGER, simbolo TEXT NOT NULL, tipo TEXT NOT NULL,
        mensagem TEXT NOT NULL, preco REAL, lido INTEGER NOT NULL DEFAULT 0, chave TEXT UNIQUE);
    CREATE TABLE monitor(simbolo TEXT PRIMARY KEY, grupo TEXT NOT NULL, criado TEXT NOT NULL);
    CREATE TABLE radar(simbolo TEXT PRIMARY KEY, criado TEXT NOT NULL, dados TEXT NOT NULL);
    CREATE TABLE config(chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
    CREATE TABLE travas(nome TEXT PRIMARY KEY, dono TEXT NOT NULL, expira REAL NOT NULL);
    CREATE TABLE tarefas(
        nome TEXT PRIMARY KEY, ultima TEXT, status TEXT, detalhe TEXT, duracao_s REAL);
    CREATE TABLE logs(id INTEGER PRIMARY KEY, criado TEXT NOT NULL, nivel TEXT NOT NULL, origem TEXT NOT NULL, mensagem TEXT NOT NULL);
    """,
    # 2: plano de alocação (uma linha por versão) e saldos fora da bolsa
    """
    CREATE TABLE politica(id INTEGER PRIMARY KEY, criado TEXT NOT NULL, nota TEXT, dados TEXT NOT NULL);
    CREATE TABLE saldos(id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE, classe TEXT NOT NULL, valor_brl REAL NOT NULL CHECK(valor_brl >= 0),
        reserva INTEGER NOT NULL DEFAULT 0, atualizado TEXT NOT NULL);
    """,
]

_init_lock = threading.Lock()
_ready: set[str] = set()


class BancoInvalido(RuntimeError):
    """Arquivo que não é um backup válido deste app."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _open(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    return con


def migrate(path: Path | None = None) -> int:
    """Cria/atualiza o banco. Devolve a versão final."""
    path = path or paths.db_path()
    con = _open(path)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        v = con.execute("PRAGMA user_version").fetchone()[0]
        if v > len(MIGRATIONS):
            raise BancoInvalido("O banco foi criado por uma versão mais nova do app. Atualize o app (git pull).")
        for i in range(v, len(MIGRATIONS)):
            # script + versão na mesma transação: se cair no meio, nada fica pela metade
            con.executescript(f"BEGIN IMMEDIATE;\n{MIGRATIONS[i]}\nPRAGMA user_version={i + 1};\nCOMMIT;")
        return len(MIGRATIONS)
    finally:
        con.close()


@contextmanager
def connect():
    p = paths.db_path()
    if str(p) not in _ready or not p.exists():
        with _init_lock:
            if str(p) not in _ready or not p.exists():
                migrate(p)
                _ready.add(str(p))
    con = _open(p)
    try:
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def query(sql: str, args=()) -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def one(sql: str, args=()) -> dict | None:
    r = query(sql, args)
    return r[0] if r else None


def execute(sql: str, args=()) -> int:
    with connect() as con:
        return con.execute(sql, args).lastrowid or 0


# ------------------------------------------------------------------ chave-valor
def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=_json_default)


def _json_default(o):
    if hasattr(o, "item"):
        return o.item()
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)


def get_config(key: str, default=None):
    r = one("SELECT valor FROM config WHERE chave=?", (key,))
    return json.loads(r["valor"]) if r else default


def set_config(key: str, value) -> None:
    execute("INSERT INTO config VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (key, dumps(value)))


def cache_get(key: str, max_age_s: float | None) -> tuple[object, str, str] | None:
    """(valor, fonte, criado) se existir e não estiver vencido. max_age_s=None aceita qualquer idade."""
    r = one("SELECT * FROM cache WHERE chave=?", (key,))
    if not r:
        return None
    if max_age_s is not None:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(r["criado"])).total_seconds()
        if age > max_age_s:
            return None
    return json.loads(r["valor"]), r["fonte"], r["criado"]


def cache_put(key: str, value, source: str = "") -> None:
    execute("INSERT INTO cache VALUES(?,?,?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor, "
            "fonte=excluded.fonte, criado=excluded.criado", (key, dumps(value), source, now()))


# ------------------------------------------------------------------ backup
PESSOAIS = ("operacoes", "patrimonio", "metas", "alertas", "alertas_hist", "monitor", "config", "analises", "politica", "saldos")


def backup(dest: Path | None = None, label: str = "manual") -> Path:
    """Cópia consistente do banco, mesmo com o app em uso (API de backup do SQLite)."""
    if dest is None:
        base, n = f"ideas-{label}-{datetime.now():%Y%m%d-%H%M%S}", 0
        dest = paths.backup_dir() / f"{base}.db"
        while dest.exists():  # nunca sobrescreve um backup existente
            n += 1
            dest = paths.backup_dir() / f"{base}-{n}.db"
    with connect() as src:
        out = sqlite3.connect(dest)
        try:
            src.backup(out)
            out.execute("PRAGMA journal_mode=DELETE")
        finally:
            out.close()
    return dest


def check_file(path: Path) -> int:
    """Valida um arquivo de backup e devolve a versão do esquema."""
    try:
        con = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
        try:
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BancoInvalido("O arquivo está corrompido.")
            v = con.execute("PRAGMA user_version").fetchone()[0]
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        raise BancoInvalido("O arquivo não é um banco de dados válido.") from e
    if not {"operacoes", "precos", "config"} <= tables:
        raise BancoInvalido("O arquivo não é um backup deste aplicativo.")
    if v > len(MIGRATIONS):
        raise BancoInvalido("O backup é de uma versão mais nova do app. Atualize o app antes de restaurar.")
    return v


def restore(path: Path) -> Path:
    """Restaura um backup. Antes, guarda uma cópia do banco atual e devolve o caminho dela."""
    check_file(path)
    safety = backup(label="antes-de-restaurar")
    src = sqlite3.connect(path)
    dst = _open(paths.db_path())
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    migrate(paths.db_path())
    return safety


def rotate_backups(keep: int = 10, label: str = "auto") -> None:
    files = sorted(paths.backup_dir().glob(f"ideas-{label}-*.db"))
    for f in files[:-keep]:
        f.unlink(missing_ok=True)


def size_mb() -> float:
    p = paths.db_path()
    return p.stat().st_size / 1e6 if p.exists() else 0.0


def free_disk_gb() -> float:
    return shutil.disk_usage(paths.data_dir()).free / 1e9
