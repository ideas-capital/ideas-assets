"""Comparador de renda fixa: quanto sobra no bolso em cada opção, no mesmo prazo e no mesmo cenário.

Tudo é levado até o fim do prazo pela taxa contratada. Vender antes do vencimento pode render mais ou
menos que isso, e o motor avisa em vez de estimar. Taxa que falta tira a opção da lista.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import yaml

from pwass.core.paths import ROOT

FOLGA = 45  # dias entre o fim do prazo e o vencimento do título sem que isso mude a conta


@dataclass(frozen=True)
class Cenario:
    """Médias ao ano durante todo o prazo. São hipóteses de quem usa, não previsão."""
    cdi: float
    ipca: float
    dolar: float = 0.0   # variação do dólar em reais
    spread: float = 0.01  # custo da corretora no câmbio, em cada ida e volta


def regras() -> dict:
    return yaml.safe_load((ROOT / "config" / "renda_fixa.yaml").read_text(encoding="utf-8"))


def ir_regressivo(dias: int, g: dict | None = None) -> float:
    return next(a for lim, a in (g or regras())["ir_regressivo"] if lim is None or dias <= lim)


def fator(oferta: tuple[str, float], meses: int, cen: Cenario) -> float:
    """Crescimento bruto. ('cdi', 1.0) = 100% do CDI; ('pre', 0.13); ('ipca', 0.07) = IPCA + 7%."""
    tipo, x = oferta
    n = meses / 12
    if tipo == "cdi":  # o percentual incide na taxa de cada dia útil
        return (1 + ((1 + cen.cdi) ** (1 / 252) - 1) * x) ** (252 * n)
    return (1 + x) ** n if tipo == "pre" else ((1 + cen.ipca) * (1 + x)) ** n


def _linha(nome: str, oferta: str, valor: float, meses: int, cen: Cenario, bruto: float, imposto: float, custos: float, aviso: str = "", **k) -> dict:
    liq = bruto - imposto - custos
    ano = (liq / valor) ** (12 / meses) - 1
    return {"nome": nome, "oferta": oferta, "bruto": bruto, "imposto": imposto, "custos": custos, "liquido": liq, "ganho": liq - valor, "ano": ano,
            "real": (1 + ano) / (1 + cen.ipca) - 1, "aviso": aviso, **k}


def _texto(o: tuple[str, float]) -> str:
    p = f"{o[1] * 100:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return {"cdi": f"{p}% do CDI", "pre": f"{p}% ao ano", "ipca": f"IPCA + {p}%"}[o[0]]


def _titulo(titulos: list[dict], nome: str, fim: date, hoje: date) -> dict | None:
    """Primeiro sem cupom que vence no fim do prazo ou depois; se nenhum alcança, o mais longo."""
    ts = sorted((t for t in titulos if t["titulo"] == nome and date.fromisoformat(t["vencimento"]) > hoje + timedelta(days=30)), key=lambda t: t["vencimento"])
    return next((t for t in ts if date.fromisoformat(t["vencimento"]) >= fim - timedelta(days=FOLGA)), ts[-1] if ts else None)


def treasury(valor: float, meses: int, cen: Cenario, taxa: float, g: dict | None = None) -> tuple[float, float, float]:
    """(bruto, imposto, custos de volta) em reais. O custo de ida já sai do valor aplicado."""
    g, n = g or regras(), meses / 12
    ent = valor * (1 - g["iof_envio"] - cen.spread)
    fim = ent * ((1 + taxa) * (1 + cen.dolar)) ** n
    return fim, max(fim - ent, 0) * g["exterior_ir"], fim * (g["iof_volta"] + cen.spread)


def comparar(valor: float, meses: int, cen: Cenario, cdb: tuple, lci: tuple, titulos: list[dict], us: float | None, hoje: date, lci_antiga: bool = False) -> list[dict]:
    g, n, dias = regras(), meses / 12, round(meses * 365 / 12)
    fim, ir, rows = hoje + timedelta(days=dias), ir_regressivo(dias), []

    def fgc(b):
        return "Passa dos R$ 250 mil cobertos pelo FGC por banco." if b > g["fgc"] else ""
    b = valor * fator(cdb, meses, cen)
    rows.append(_linha("CDB", _texto(cdb), valor, meses, cen, b, (b - valor) * ir, 0.0, fgc(b), garantia="FGC", liquidez="conforme o banco"))
    low = g["lci_minimo_meses_ipca" if lci[0] == "ipca" else "lci_minimo_meses"]
    if meses < low:
        rows.append({"nome": "LCI/LCA", "oferta": _texto(lci), "liquido": None, "aviso": f"Não existe neste prazo: o mínimo é de {low} meses.", "garantia": "FGC", "liquidez": "só depois da carência"})
    else:
        b = valor * fator(lci, meses, cen)
        rows.append(_linha("LCI/LCA", _texto(lci), valor, meses, cen, b, (b - valor) * g["lci_ir_antiga" if lci_antiga else "lci_ir"], 0.0, fgc(b), garantia="FGC", liquidez="só depois da carência"))
    for nome, tipo in (("Tesouro Selic", "selic"), ("Tesouro Prefixado", "pre"), ("Tesouro IPCA+", "ipca")):
        t = _titulo(titulos, nome, fim, hoje)
        if not t:
            continue
        x, v = t["taxa"] / 100, date.fromisoformat(t["vencimento"])
        b = valor * (((1 + cen.cdi) * (1 + x)) ** n if tipo == "selic" else fator((tipo, x), meses, cen))
        free = g["custodia_isencao_selic"] if tipo == "selic" else 0
        fee = g["custodia_tesouro"] * n * (max(valor - free, 0) + max(b - free, 0)) / 2
        gap = (v - fim).days
        warn = ("Vence antes do seu prazo: seria preciso reaplicar, talvez a outra taxa." if gap < -FOLGA else
                "Seu prazo acaba antes do vencimento: a venda é a preço de mercado e pode render mais ou menos que isto." if gap > FOLGA and tipo != "selic" else "")
        rows.append(_linha(f"{nome} {v.year}", f"Selic + {_texto(('pre', x)).split(' ')[0]}" if tipo == "selic" else _texto((tipo, x)), valor, meses, cen, b, (b - valor) * ir, fee, warn,
                           garantia="Tesouro Nacional", liquidez="diária" if tipo == "selic" else "diária, a preço de mercado"))
    if us is not None:
        b, tax, cost = treasury(valor, meses, cen, us, g)
        rows.append(_linha("Treasury dos EUA", f"{_texto(('pre', us))}, em dólar", valor, meses, cen, b, tax, cost, "Depende do dólar: veja o ponto de empate.", garantia="Governo dos EUA", liquidez="diária, a preço de mercado"))
    return sorted(rows, key=lambda r: (r["liquido"] is None, -(r["liquido"] or 0)))


def _raiz(f, a: float, b: float) -> float | None:
    """Bisseção para função crescente."""
    if f(a) > 0 or f(b) < 0:
        return None
    for _ in range(80):
        m = (a + b) / 2
        a, b = (m, b) if f(m) < 0 else (a, m)
    return (a + b) / 2


def dolar_empate(valor: float, meses: int, cen: Cenario, us: float, alvo: float) -> float | None:
    """Variação do dólar ao ano que faz o Treasury sobrar o mesmo que `alvo`."""
    def f(d):
        b, t, c = treasury(valor, meses, Cenario(cen.cdi, cen.ipca, d, cen.spread), us)
        return b - t - c - alvo
    return _raiz(f, -0.9, 5.0)


def cdb_equivalente(meses: int, cen: Cenario, fator_liquido: float) -> float | None:
    """Percentual do CDI que um CDB precisa pagar para sobrar o mesmo."""
    ir = ir_regressivo(round(meses * 365 / 12))
    return _raiz(lambda p: (fator(("cdi", p), meses, cen) - 1) * (1 - ir) + 1 - fator_liquido, 0.0, 5.0)
