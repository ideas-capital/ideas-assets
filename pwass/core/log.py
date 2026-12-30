"""Registro de eventos no banco local, com remoção de credenciais."""
from __future__ import annotations

import re

from pwass.core import db

# token=..., apikey=..., Authorization: Bearer ..., sk-or-..., AIza...
_SECRET = re.compile(
    r"((?:api[_-]?key|token|access_key|key|authorization|password|senha)[\"']?\s*[=:]\s*[\"']?(?:bearer\s+)?)[^\s&\"',)]+"
    r"|\bbearer\s+[\w.\-]+|\bsk-[\w-]{8,}|\bAIza[\w-]{10,}", re.I)


def redact(text) -> str:
    return _SECRET.sub(lambda m: (m.group(1) or "") + "***", str(text))


def log(level: str, origin: str, message) -> None:
    try:
        db.execute("INSERT INTO logs(criado,nivel,origem,mensagem) VALUES(?,?,?,?)",
                   (db.now(), level, origin, redact(message)[:800]))
    except Exception:  # noqa: BLE001 — log nunca derruba o app
        pass


def info(origin, message):
    log("INFO", origin, message)


def error(origin, message):
    log("ERRO", origin, message)


def recent(n: int = 200) -> list[dict]:
    return db.query("SELECT criado,nivel,origem,mensagem FROM logs ORDER BY id DESC LIMIT ?", (n,))


def trim(keep: int = 3000) -> None:
    db.execute("DELETE FROM logs WHERE id <= (SELECT COALESCE(MAX(id),0) FROM logs) - ?", (keep,))
