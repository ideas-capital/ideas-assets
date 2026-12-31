"""Imposto da carteira: lançamentos locais + regras datadas de config/fiscal.yaml."""
from __future__ import annotations

from functools import lru_cache

import yaml

from pwass.core.paths import ROOT
from pwass.engine import fiscal as F
from pwass.services import plano, wallet


@lru_cache(maxsize=1)
def rules() -> dict:
    return yaml.safe_load((ROOT / "config" / "fiscal.yaml").read_text(encoding="utf-8"))


def report(snap: dict) -> dict:
    r, ops = rules(), wallet.with_splits(snap["ops"])
    a = {s: wallet._asset(s) for s in {o["simbolo"] for o in ops}}
    # ETF de renda fixa é tributado na fonte por outra tabela: sai da conta
    cls = {s: "etf_rf" if s in plano.config()["etf_renda_fixa_br"] else x.cls for s, x in a.items() if x.market == "B3"}
    out = {s for s, x in a.items() if x.market in ("EUA", "OUTRO")}
    usd = snap["cambio"].get("USD")
    h = r["heranca_eua"]
    us = {s for s, x in a.items() if x.market == "EUA"}
    return {"b3": F.b3(ops, cls, r["b3"]), "exterior": F.abroad(ops, out, r["exterior"]["aliquota"]), "cripto": any(x.is_crypto for x in a.values()),
            "heranca": F.us_estate(snap["tabela"], us, usd[0], h["limite_usd"], h["aviso"]) if usd and us else None}
