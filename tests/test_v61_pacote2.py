"""v6.1: expectativas, compras de executivos (Form 4), resumo visual e ativos defensivos."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from pwass.core import db, secrets
from pwass.data import assets as A
from pwass.data import edgar, estimates, insiders
from pwass.engine import defensive, scorecard
from pwass.services import analysis, defensivos, monitor
from tests.conftest import candles
from tests.test_v6_servicos import page, seed


# ------------------------------------------------------------------ expectativas
class Tk:
    _i = ["0y", "+1y"]
    earnings_estimate = pd.DataFrame({"avg": [9.0, 10.0], "low": [8, 9], "high": [10, 12], "yearAgoEps": [8.0, 9.0], "numberOfAnalysts": [40, 36], "growth": [0.125, 0.11], "currency": ["USD"] * 2}, index=_i)
    revenue_estimate = pd.DataFrame({"avg": [500.0, 550.0], "growth": [0.1, 0.1]}, index=_i)
    eps_trend = pd.DataFrame({"current": [9.0, 10.0], "30daysAgo": [9.2, 10.2], "90daysAgo": [10.0, 10.5]}, index=_i)
    eps_revisions = pd.DataFrame({"upLast30days": [3, 1], "downLast30days": [20, 9]}, index=_i)
    analyst_price_targets = {"current": 100, "low": 80.0, "mean": 120.0, "median": 118.0, "high": 150.0}
    recommendations = pd.DataFrame({"period": ["0m"], "strongBuy": [5], "buy": [10], "hold": [4], "sell": [1], "strongSell": [0]})


def test_estimativas_caindo_e_alvo_so_como_faixa():
    e = estimates.parse(Tk)
    assert e["direcao"] == "caindo" and e["mudanca_90d"] == pytest.approx(9 / 10 - 1)
    assert e["anos"][1]["lpa"] == 10 and e["revisoes"] == {"sobe": 3, "desce": 20} and e["alvo"]["mediana"] == 118 and e["analistas"] == 40


def test_poucos_analistas_ou_base_negativa_nao_vira_tendencia():
    class P(Tk):
        earnings_estimate = Tk.earnings_estimate.assign(numberOfAnalysts=[1, 1])
    assert estimates.parse(P)["direcao"] == "poucos analistas"

    class N(Tk):
        eps_trend = Tk.eps_trend.assign(**{"90daysAgo": [-1.0, -1.0]})
    assert estimates.parse(N)["direcao"] == "sem dado"


def test_expectativa_nao_muda_a_decisao(monkeypatch):
    seed("AAPL", "acao", "EUA", "USD")
    a = analysis.analyze("AAPL", save=False).data
    monkeypatch.setattr(estimates, "_yahoo", lambda x: estimates.parse(Tk))
    b = analysis.analyze("AAPL", save=False).data
    assert a["expectativas"] is None and b["expectativas"]["direcao"] == "caindo"
    assert (a["decisao"], a["pontuacao"], a["ressalvas"]) == (b["decisao"], b["pontuacao"], b["ressalvas"])


# ------------------------------------------------------------------ Form 4
def form4(nome, codigo, acoes, preco, dia, cargo="CFO", tabela="nonDerivative"):
    v = lambda t, x: f"<{t}><value>{x}</value></{t}>"  # noqa: E731
    return (f"<?xml version='1.0'?><ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>{nome}</rptOwnerName></reportingOwnerId><reportingOwnerRelationship><isOfficer>1</isOfficer>"
            f"<officerTitle>{cargo}</officerTitle></reportingOwnerRelationship></reportingOwner><{tabela}Table><{tabela}Transaction>{v('transactionDate', dia)}<transactionCoding><transactionCode>{codigo}</transactionCode>"
            f"</transactionCoding><transactionAmounts>{v('transactionShares', acoes)}{v('transactionPricePerShare', preco)}</transactionAmounts></{tabela}Transaction></{tabela}Table></ownershipDocument>")


def test_so_compra_em_mercado_aberto_conta():
    d = str(date.today() - timedelta(days=5))
    xs = [form4("ANA", "P", 100, 50, d), form4("BIA", "P", 10, 40, d, "Diretora"), form4("CAIO", "A", 999, 0, d), form4("DAVI", "S", 500, 50, d), form4("EVA", "P", 7, 9, d, tabela="derivative")]
    r = insiders.summary([t for x in xs for t in insiders.parse(x)])
    assert [c["nome"] for c in r["compras"]] == ["Ana", "Bia"] and r["pessoas"] == 2 and r["valor"] == 5400 and r["vendas"] == 1
    assert "grupo" in r["texto"]


def test_mesma_compra_declarada_por_dois_donos_conta_uma_vez():
    d = str(date.today())
    assert insiders.summary(insiders.parse(form4("FUNDO A", "P", 100, 50, d)) + insiders.parse(form4("FUNDO B", "P", 100, 50, d)))["valor"] == 5000


def test_formulario_ja_lido_nao_e_baixado_de_novo(monkeypatch):
    secrets.save("SEC_USER_AGENT", "Fulano f@t.com")
    n, d = [], str(date.today())
    monkeypatch.setattr(edgar, "_profile", lambda t: {"form4": [[d, "0001-26-1", "xslF345X06/form4.xml"], ["2020-01-01", "0001-20-1", "x.xml"]]})
    monkeypatch.setattr(edgar, "cik", lambda t: 1)
    monkeypatch.setattr(edgar.SEC, "text", lambda u: n.append(u) or form4("ANA", "P", 100, 50, d))
    a = A.Asset("X", "acao", "EUA", "USD", "X")
    assert insiders.get(a)["pessoas"] == 1 and insiders.get(a)["pessoas"] == 1
    assert n == ["https://www.sec.gov/Archives/edgar/data/1/0001261/form4.xml"]


# ------------------------------------------------------------------ resumo visual
def dados(**fv):
    y = date.today().year
    f = {"disponivel": True, "margem": 0.1, "financeira": False, "premissas": [{"nome": "Juro livre de risco", "valor": 0.04}, {"nome": "Inflação de longo prazo", "valor": 0.025}], "pares": {"pl": 20},
         "indicadores": {"pl": 15, "roe": 0.2, "cresc_receita": 0.08, "cresc_lucro": 0.01, "dl_ebitda": 1.0, "fcf": 5, "liquidez": 1.5, "payout": 0.5, "dy": 0.03},
         "saude": {"pontos": 7, "de": 9}, "div_anual": {str(y - k): 1.0 + 0.1 * (6 - k) for k in range(1, 7)}, **fv}
    return {"preco": 100.0, "indicadores": {"sma200": 90}, "retornos": {"12 meses": 0.1}, "mtf": {"principal": "alta", "intermediaria": "baixa"}, "justo": f, "expectativas": None}


def test_resumo_conta_testes_e_mostra_o_que_falta():
    r = {x["nome"]: x for x in scorecard.build(dados())}
    assert list(r) == ["Valor", "Crescimento", "Saúde", "Dividendos", "Momento"]
    assert (r["Valor"]["ok"], r["Valor"]["de"]) == (3, 3) and (r["Crescimento"]["ok"], r["Crescimento"]["de"]) == (1, 2) and r["Momento"]["ok"] == 3
    assert [t for t in r["Crescimento"]["testes"] if t["ok"] is None]


def test_quem_nao_paga_dividendo_nao_e_reprovado_e_sem_fundamento_fica_sem_nota():
    r = {x["nome"]: x for x in scorecard.build(dados(div_anual={}))}
    assert r["Dividendos"]["de"] == 0 and "não paga" in r["Dividendos"]["nota"].lower()
    d = dados()
    d["justo"] = {"disponivel": False, "tipo": "acao"}
    r = {x["nome"]: x for x in scorecard.build(d)}
    assert r["Valor"]["de"] == 0 and r["Saúde"]["de"] == 0 and r["Momento"]["de"] == 4


# ------------------------------------------------------------------ defensivos
def test_medidas_de_risco_na_mao():
    i = pd.bdate_range("2016-01-01", periods=2600)
    m = np.random.default_rng(1).normal(0.0004, 0.01, 2600)
    b = pd.DataFrame({"Close": 100 * np.exp(np.cumsum(m)), "Dividends": 0.0}, index=i)
    x = defensive.measure(b.assign(Close=100 * np.exp(np.cumsum(m / 2))), b)
    assert x["beta"] == pytest.approx(0.5, abs=0.02) and x["queda"] > x["queda_mercado"] and x["atende"]
    assert not defensive.measure(b.assign(Close=100 * np.exp(np.cumsum(m * 1.5))), b)["atende"]


def test_provento_entra_no_retorno_e_na_queda():
    i = pd.bdate_range("2020-01-01", periods=600)
    c = np.full(600, 100.0)
    d = np.zeros(600)
    c[300:], d[300] = 99.0, 1.0  # caixa: a cota cai o tanto que pagou
    x = defensive.measure(pd.DataFrame({"Close": c, "Dividends": d}, index=i), pd.DataFrame({"Close": candles(600)["Close"].values, "Dividends": 0.0}, index=i))
    assert x["queda"] == pytest.approx(0, abs=1e-9) and x["retorno_ano"] == pytest.approx(0, abs=1e-9)


def test_lista_entra_uma_vez_e_o_que_voce_tirou_nao_volta():
    db.execute("INSERT INTO monitor VALUES('PETR4','Brasil','x')")
    db.set_config("monitor_criado", True)  # instalação antiga
    wl = monitor.watchlist()
    assert wl["JNJ"] == "EUA" and "SGOV" not in wl and "PETR4" in wl
    monitor.remove("JNJ")
    assert "JNJ" not in monitor.watchlist()


def test_tabela_usa_o_que_deu_e_diz_o_que_faltou():
    for k, s in enumerate(("SPY", "JNJ", "SGOV")):
        seed(s, "etf" if s != "JNJ" else "acao", "EUA", "USD", seed=k + 1, n=2600)
    r = defensivos.refresh()
    assert {x["simbolo"] for x in r["itens"]} == {"JNJ", "SGOV"} and "PG" in r["faltam"]
    assert defensivos.last()["itens"]


def test_etf_que_funciona_como_caixa_avisa():
    d = candles(600, drift=0.0, vol=0.00005, start=100)
    d.iloc[::21, 3] -= 0.3  # a cota cai todo mês o tanto que pagou
    A.save(A.Asset("SGOV", "etf", "EUA", "USD", "SGOV", "SGOV"))
    analysis.history.store("SGOV", "1d", d, "yahoo", {"fuso": "America/New_York"}, True)
    assert any("caixa" in w for w in analysis.analyze("SGOV", save=False).data["dados"]["avisos"])


def test_telas_do_pacote_2(monkeypatch):
    seed("AAPL", "acao", "EUA", "USD")
    seed("SPY", "etf", "EUA", "USD", seed=3)
    seed("JNJ", "acao", "EUA", "USD", seed=6)
    monkeypatch.setattr(estimates, "_yahoo", lambda x: estimates.parse(Tk))
    defensivos.refresh()
    txt = lambda at: " ".join(h.proto.body for h in at.get("html"))  # noqa: E731
    at = page("analisar.py", {"ativo": "AAPL"})
    assert not at.exception and "Momento" in txt(at) and "Estimativas" in txt(at)
    at = page("oportunidades.py")
    assert not at.exception and "Pior queda" in txt(at)


def test_tela_com_fundamentos_completos_mostra_a_evolucao(monkeypatch):
    from pwass.data import fundamentals
    from tests.test_v6_motores import fund
    seed("AAPL", "acao", "EUA", "USD")
    seed("^GSPC", "indice", "EUA", "USD", seed=8)
    monkeypatch.setattr(fundamentals, "get", lambda a, p=None: {**fund(), "moeda": "USD"})
    monkeypatch.setattr(analysis, "rates", lambda c: {"rf": 0.045, "inflacao": 0.025, "texto": "teste"})
    at = page("analisar.py", {"ativo": "AAPL"})
    assert not at.exception, [e.value for e in at.exception]
    assert "Evolução" in " ".join(h.proto.body for h in at.get("html"))
