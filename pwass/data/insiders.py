"""Compras de executivos e conselheiros: formulários 4 oficiais da SEC (só empresas americanas).

Conta só o código P, compra em mercado aberto com dinheiro do próprio bolso. Bônus em ações,
exercício de opção e derivativo ficam fora. Venda é só contada: muitas são programadas ou para pagar imposto.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date, timedelta

from pwass.core import db
from pwass.data import edgar
from pwass.data.etf import _n

DIAS = 180
MAX_FORMS = 60


def parse(xml: str) -> list[dict]:
    r = ET.fromstring(xml)
    own = r.find("reportingOwner")
    tx = lambda n, p: (n.findtext(p) or "").strip() if n is not None else ""  # noqa: E731
    rel = own.find("reportingOwnerRelationship") if own is not None else None
    yes = lambda p: tx(rel, p).lower() in ("1", "true")  # noqa: E731
    role = tx(rel, "officerTitle") or ("Conselheiro" if yes("isDirector") else "Dono de mais de 10%" if yes("isTenPercentOwner") else "Ligado à empresa")
    out = []
    for t in r.iterfind("nonDerivativeTable/nonDerivativeTransaction"):
        n, p = _n(tx(t, "transactionAmounts/transactionShares/value")), _n(tx(t, "transactionAmounts/transactionPricePerShare/value"))
        out.append({"data": tx(t, "transactionDate/value")[:10], "nome": tx(own, "reportingOwnerId/rptOwnerName").title(), "cargo": role,
                    "codigo": tx(t, "transactionCoding/transactionCode"), "acoes": n or 0, "preco": p or 0})
    return out


def summary(ts: list[dict]) -> dict:
    seen, buys = set(), []
    for t in ts:
        k = (t["data"], t["acoes"], t["preco"])  # a mesma compra pode ser declarada por donos conjuntos
        if t["codigo"] == "P" and t["acoes"] * t["preco"] > 0 and k not in seen:
            seen.add(k)
            buys.append({**t, "valor": t["acoes"] * t["preco"]})
    buys.sort(key=lambda t: (t["data"], t["valor"]), reverse=True)
    who = len({b["nome"] for b in buys})
    txt = ("Nenhuma compra em mercado aberto no período. É o comum em empresas grandes e não é sinal ruim." if not buys else
           "Compra em grupo: mais de uma pessoa de dentro comprou com dinheiro próprio." if who > 1 else "Uma pessoa de dentro comprou com dinheiro próprio.")
    return {"compras": buys, "pessoas": who, "valor": sum(b["valor"] for b in buys), "vendas": sum(t["codigo"] == "S" for t in ts), "texto": txt}


def get(asset, progress=None) -> dict:
    """Formulário entregue não muda: cada um é baixado uma vez só."""
    since = str(date.today() - timedelta(days=DIAS))
    fs = [f for f in edgar.form4(asset.yahoo) if f[0] >= since]
    c, ts = edgar.cik(asset.yahoo), []
    use = fs[:MAX_FORMS]
    for i, (_, acc, doc) in enumerate(use):
        if progress:
            progress(i / len(use), f"Lendo formulário {i + 1} de {len(use)}")
        key = f"form4_{acc}"
        hit = db.cache_get(key, None)
        if not hit:
            db.cache_put(key, parse(edgar.SEC.text(f"https://www.sec.gov/Archives/edgar/data/{c}/{acc.replace('-', '')}/{doc.split('/')[-1]}")), "sec")
            hit = db.cache_get(key, None)
        ts += hit[0]
    return {**summary([t for t in ts if t["data"] >= since]), "formularios": len(use), "cortado": len(fs) > MAX_FORMS, "dias": DIAS}
