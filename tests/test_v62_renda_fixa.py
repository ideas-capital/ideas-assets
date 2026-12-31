"""v6.2: comparador de renda fixa. Contas conferidas à mão, sem rede."""
from datetime import date

import pytest

from pwass.core import db
from pwass.engine import rendafixa as R
from tests.test_v6_servicos import page

HOJE = date(2027, 1, 4)
TIT = [{"titulo": "Tesouro Selic", "vencimento": "2029-03-01", "taxa": 0.06}, {"titulo": "Tesouro Prefixado", "vencimento": "2027-01-10", "taxa": 13.0},
       {"titulo": "Tesouro Prefixado", "vencimento": "2029-01-01", "taxa": 13.4}, {"titulo": "Tesouro Prefixado", "vencimento": "2032-01-01", "taxa": 13.9},
       {"titulo": "Tesouro IPCA+", "vencimento": "2029-05-15", "taxa": 6.9}, {"titulo": "Tesouro IPCA+ com Juros Semestrais", "vencimento": "2029-01-02", "taxa": 7.0}]
C = R.Cenario(cdi=0.1365, ipca=0.05, dolar=0.0, spread=0.01)


def by(rows):
    return {r["nome"].split(" (")[0]: r for r in rows}


def comp(valor=10000, meses=24, cen=C, cdb=("cdi", 1.0), lci=("cdi", 0.9), **k):
    return by(R.comparar(valor, meses, cen, cdb, lci, TIT, k.pop("us", 0.045), HOJE, **k))


@pytest.mark.parametrize("dias,ir", [(180, 0.225), (181, 0.20), (360, 0.20), (361, 0.175), (720, 0.175), (721, 0.15)])
def test_tabela_regressiva_nos_limites(dias, ir):
    assert R.ir_regressivo(dias) == ir


def test_cdb_de_dois_anos_na_mao():
    r = comp()["CDB"]
    bruto = 10000 * 1.1365 ** 2
    assert r["bruto"] == pytest.approx(bruto) and r["imposto"] == pytest.approx((bruto - 10000) * 0.15)
    assert r["liquido"] == pytest.approx(bruto - r["imposto"]) and r["ano"] == pytest.approx((r["liquido"] / 10000) ** 0.5 - 1)
    assert r["real"] == pytest.approx((1 + r["ano"]) / 1.05 - 1)


def test_lci_isenta_ate_2026_e_5_por_cento_depois():
    a, b = comp(lci_antiga=True)["LCI/LCA"], comp()["LCI/LCA"]
    assert a["imposto"] == 0 and b["imposto"] == pytest.approx((b["bruto"] - 10000) * 0.05)


def test_percentual_do_cdi_incide_na_taxa_diaria():
    d = (1.1365 ** (1 / 252) - 1) * 0.9
    assert comp()["LCI/LCA"]["bruto"] == pytest.approx(10000 * (1 + d) ** 504)


def test_lci_curta_nao_existe():
    r = comp(meses=3)["LCI/LCA"]
    assert r["liquido"] is None and "6 meses" in r["aviso"]


def test_custodia_do_tesouro_e_isencao_do_selic():
    r = comp(valor=5000)
    assert r["Tesouro Selic 2029"]["custos"] == 0 and r["Tesouro Prefixado 2029"]["custos"] > 0
    g = comp(valor=20000)["Tesouro Selic 2029"]
    assert g["custos"] == pytest.approx(0.002 * 2 * ((20000 - 10000) + (g["bruto"] - 10000)) / 2)


def test_titulo_e_o_primeiro_que_vence_depois_do_prazo_sem_cupom():
    assert "Tesouro Prefixado 2029" in comp(meses=23) and "Tesouro IPCA+ 2029" in comp(meses=23)
    r = comp(meses=36)["Tesouro Prefixado 2032"]
    assert "antes do vencimento" in r["aviso"]
    assert not comp(meses=23)["Tesouro Prefixado 2029"]["aviso"]


def test_prazo_maior_que_todos_os_titulos_avisa_reinvestimento():
    assert "reaplicar" in comp(meses=60)["Tesouro IPCA+ 2029"]["aviso"]


def test_treasury_na_mao_com_imposto_sobre_cambio():
    r = comp(cen=R.Cenario(0.1365, 0.05, 0.10, 0.01))["Treasury dos EUA"]
    ent = 10000 * (1 - 0.011 - 0.01)
    fim = ent * 1.045 ** 2 * 1.1 ** 2
    assert r["bruto"] == pytest.approx(fim) and r["imposto"] == pytest.approx((fim - ent) * 0.15)
    assert r["liquido"] == pytest.approx(fim - r["imposto"] - fim * (0.0038 + 0.01))
    assert comp(cen=R.Cenario(0.1365, 0.05, -0.2, 0.01))["Treasury dos EUA"]["imposto"] == 0


def test_dolar_de_empate_iguala_o_cdb():
    x = R.dolar_empate(10000, 24, C, 0.045, comp()["CDB"]["liquido"])
    assert comp(cen=R.Cenario(0.1365, 0.05, x, 0.01))["Treasury dos EUA"]["liquido"] == pytest.approx(comp()["CDB"]["liquido"], abs=0.01)


def test_cdb_equivalente_a_lci():
    p = R.cdb_equivalente(24, C, comp()["LCI/LCA"]["liquido"] / 10000)
    assert comp(cdb=("cdi", p))["CDB"]["liquido"] == pytest.approx(comp()["LCI/LCA"]["liquido"], abs=0.01)


def test_dado_ausente_nao_vira_zero_e_ordem_e_pelo_liquido():
    rows = R.comparar(10000, 24, C, ("cdi", 1.0), ("pre", 0.12), [], None, HOJE)
    assert {r["nome"] for r in rows} == {"CDB", "LCI/LCA"}
    v = [r["liquido"] for r in R.comparar(10000, 24, C, ("ipca", 0.07), ("cdi", 0.9), TIT, 0.045, HOJE)]
    assert v == sorted(v, reverse=True)


def test_acima_do_fgc_avisa():
    assert "250" in comp(valor=240000)["CDB"]["aviso"] and not comp()["CDB"]["aviso"]


def tela(at):
    at.segmented_control[0].set_value("Renda fixa").run()
    return " ".join(h.proto.body for h in at.get("html"))


def test_tela_com_e_sem_taxas():
    at = page("calculadora.py")
    t = tela(at)
    assert not at.exception and "Preencha" in t
    db.cache_put("macro_br", {"cdi": {"valor": 13.65, "data": "2026-12-30"}, "selic": {"valor": 13.75, "data": "2026-12-30"}, "focus_ipca": {"valor": 5.5, "data": "2026-12-24"}}, "bcb")
    db.cache_put("tesouro_direto", {"data": "2026-12-30", "titulos": [{**x, "vencimento": f"{date.today().year + 3}-03-01"} for x in TIT]}, "tesouro")
    db.cache_put("treasuries", {"data": "2026-12-30", "taxas": {"1": 4.7, "2": 4.8}}, "fred")
    at = page("calculadora.py")
    t = tela(at)
    assert not at.exception and "Tesouro Selic" in t and "Treasury" in t and "E se o cenário mudar" in t
