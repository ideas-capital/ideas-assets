"""Painel de saúde das integrações."""
from __future__ import annotations

from pwass.core import db, secrets
from pwass.data import cvm, edgar, macro, quotes
from pwass.data.base import NeedsKey, NotFound


def providers() -> list:
    return [*quotes.QUOTE.values(), cvm.P, edgar.SEC, *macro.PROVIDERS.values()]


def panel() -> list[dict]:
    st = {r["id"]: r for r in db.query("SELECT * FROM provedores")}
    out = []
    for p in providers():
        r = st.get(p.id, {})
        state = "pausa" if r and not p.available() else r.get("status", "sem uso")
        out.append({"id": p.id, "nome": p.name, "estado": state, "ultimo_ok": r.get("ultimo_ok"), "erro": r.get("erro"), "chamadas": r.get("chamadas", 0),
                    "falhas": r.get("falhas", 0), "latencia": r.get("latencia_ms"), "limite": p.limit, "atraso": p.delay, "serve": p.provides, "termos": p.terms,
                    "chave": (f"chave opcional: {'configurada' if secrets.get(p.key_name) else 'não configurada'}" if p.key_name else "")})
    return out


def test_all(progress=None) -> dict[str, str]:
    """Chama cada fonte de verdade. 'ok' ou o motivo da falha."""
    out, ps = {}, providers()
    for i, p in enumerate(ps):
        if progress:
            progress(i / len(ps), f"Testando {p.name}")
        db.execute("UPDATE provedores SET pausa_ate=NULL WHERE id=?", (p.id,))
        try:
            p.ping()
            out[p.id] = "ok"
        except (NotFound, NeedsKey) as e:
            out[p.id] = str(e)
        except Exception as e:  # noqa: BLE001 — o provedor já registrou a falha
            out[p.id] = str(e)[:200]
    return out


def clear_cache() -> None:
    """Apaga só o que pode ser baixado de novo."""
    with db.connect() as con:
        for t in ("precos", "precos_meta", "cache", "fundamentos", "cargas", "cadastro", "radar", "divergencias"):
            con.execute(f"DELETE FROM {t}")  # noqa: S608 — nomes fixos acima
