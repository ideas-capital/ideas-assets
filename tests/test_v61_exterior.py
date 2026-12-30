"""v6.1: trava de balanço, fundamentos oficiais da SEC e raio-X de ETF. Tudo sem rede."""
from datetime import date, timedelta

import pandas as pd
import pytest

from pwass.core import db, secrets
from pwass.data import assets as A
from pwass.data import earnings, edgar, etf, fundamentals
from pwass.data.base import NotFound, ProviderError
from pwass.engine import decision, events, xray
from pwass.services import alerts, analysis, wallet
from tests.test_v6_motores import ctx
from tests.test_v6_servicos import page, row, seed

QUI = date(2027, 1, 14)  # quinta-feira


def info(d, est=False):
    return {"datas": [str(d)], "estimada": est, "fonte": "teste"}


# ------------------------------------------------------------------ proximidade do balanço
@pytest.mark.parametrize("d,est,nivel,n", [
    (date(2027, 1, 14), False, "trava", 0), (date(2027, 1, 19), False, "trava", 3), (date(2027, 1, 20), False, "aviso", 4),
    (date(2027, 1, 21), True, "trava", 5), (date(2027, 1, 28), False, "aviso", 10), (date(2027, 1, 29), False, "longe", 11)])
def test_nivel_conta_pregoes_e_data_estimada_tem_folga_maior(d, est, nivel, n):
    e = events.balanco(info(d, est), QUI)
    assert (e["nivel"], e["pregoes"]) == (nivel, n)
    assert ("estimada" in e["texto"]) == est


def test_data_passada_ou_ausente_aparece_como_ausente():
    for i in (info(date(2027, 1, 13)), {"datas": [], "estimada": None, "fonte": "teste"}, None):
        e = events.balanco(i, QUI)
        assert e["nivel"] == "sem_data" and e["data"] is None and "não" in e["texto"]


def test_prazo_legal_brasileiro_sem_data():
    assert "31/03/2027" in events.balanco(None, QUI, "B3")["texto"]
    assert "15/05/2027" in events.balanco(None, date(2027, 4, 5), "B3")["texto"]
    assert "14/11/2027" in events.balanco(None, date(2027, 10, 5), "B3")["texto"]


def test_balanco_perto_segura_a_compra_sem_dizer_que_o_ativo_e_ruim():
    d = decision.decide(ctx(evento=events.balanco(info(date(2027, 1, 15)), QUI)))
    assert d["decisao"] == "AGUARDAR" and "15/01/2027" in d["motivo"] and not d["bloqueios"]
    assert not d["plano"]["valido"] and "contra a tendência" not in d["plano"]["nota"]
    assert any("gap" in r for r in d["riscos"])


def test_bloqueio_de_risco_continua_vencendo_o_evento():
    assert decision.decide(ctx(rsi=80, evento=events.balanco(info(QUI), QUI)))["decisao"] == "NÃO COMPRAR"


def test_balanco_na_janela_de_aviso_limita_a_parcial_e_longe_nao_muda():
    assert decision.decide(ctx(evento=events.balanco(info(date(2027, 1, 22)), QUI)))["decisao"] == "COMPRA PARCIAL"
    assert decision.decide(ctx(evento=events.balanco(info(date(2027, 3, 1)), QUI)))["decisao"] == "COMPRA"


def test_sem_data_avisa_nos_riscos_sem_mudar_a_decisao():
    d = decision.decide(ctx(evento=events.balanco(None, QUI)))
    assert d["decisao"] == "COMPRA" and any("balanço" in r for r in d["riscos"])


# ------------------------------------------------------------------ de onde vem a data
def test_data_do_yahoo_e_reserva_projetada_pela_sec(monkeypatch):
    a = A.Asset("AAPL", "acao", "EUA", "USD", "AAPL")
    hoje = date.today()
    monkeypatch.setattr(earnings, "_yahoo", lambda a: {"datas": [str(hoje + timedelta(days=9))], "estimada": False, "fonte": "Yahoo Finance"})
    assert earnings.get(a)["fonte"] == "Yahoo Finance"

    def off(a):
        raise ProviderError("fora")
    monkeypatch.setattr(earnings, "_yahoo", off)
    monkeypatch.setattr(edgar, "result_dates", lambda t: [str(hoje - timedelta(days=k)) for k in (20, 111, 202, 293, 384)])
    r = earnings.get(A.Asset("MSFT", "acao", "EUA", "USD", "MSFT"))
    assert r["estimada"] and "SEC" in r["fonte"] and r["datas"] == [str(hoje + timedelta(days=71))]


def test_projecao_exige_padrao_trimestral():
    t = date(2027, 1, 1)
    mensal = [str(t - timedelta(days=30 * k)) for k in range(1, 14)]
    assert earnings.project(mensal, t) is None and earnings.project([], t) is None


def test_etf_fii_e_cripto_nao_tem_balanco():
    for c, m in (("etf", "EUA"), ("fii", "B3"), ("cripto", "CRIPTO")):
        assert earnings.get(A.Asset("X", c, m, "USD", "X")) is False


def test_analise_leva_o_evento_e_posicao_e_avisada_uma_vez(monkeypatch):
    d = seed()
    amanha = date.today() + timedelta(days=1)
    monkeypatch.setattr(earnings, "_yahoo", lambda a: {"datas": [str(amanha)], "estimada": False, "fonte": "Yahoo Finance"})
    r = analysis.analyze("PETR4").data
    assert r["evento"]["nivel"] == "trava" and r["evento"]["data"] == str(amanha)
    wallet.add("PETR4", "COMPRA", f"{d.index[-100]:%Y-%m-%d}", 10, 40)
    assert alerts.evaluate([row(evento=r["evento"])]) == 1
    assert alerts.evaluate([row(evento=r["evento"], criado="outra")]) == 0
    assert "balanço" in alerts.history(1)[0]["mensagem"]


def test_alerta_de_balanco_para_ativo_sem_posicao():
    alerts.create("PETR4", "balanco")
    e = events.balanco(info(date(2027, 1, 20)), QUI)
    assert alerts.evaluate([row(evento={**e, "nivel": "longe"})]) == 0
    assert alerts.evaluate([row(evento=e, criado="b")]) == 1


# ------------------------------------------------------------------ SEC
def fact(end, val, start=None, form="10-Q", filed=None):
    return {"end": end, "val": val, "form": form, "filed": filed or end, **({"start": start} if start else {})}


def facts(**over):
    fluxo = lambda k: [fact(f"{y}-12-31", (100 + 10 * (y - 2021)) * k, f"{y}-01-01", "10-K", f"{y + 1}-02-10") for y in range(2021, 2026)] + [  # noqa: E731
        fact("2025-09-30", 100 * k, "2025-01-01"), fact("2026-09-30", 120 * k, "2026-01-01"), fact("2026-09-30", 41 * k, "2026-07-01")]
    saldo = lambda v: [fact("2025-12-31", v * 0.9, form="10-K"), fact("2026-09-30", v)]  # noqa: E731
    g = {"Revenues": fluxo(1.0), "OperatingIncomeLoss": fluxo(0.2), "NetIncomeLoss": fluxo(0.12), "NetCashProvidedByUsedInOperatingActivities": fluxo(0.18),
         "PaymentsToAcquirePropertyPlantAndEquipment": fluxo(0.05), "DepreciationDepletionAndAmortization": fluxo(0.03), "StockholdersEquity": saldo(80),
         "Assets": saldo(200), "CashAndCashEquivalentsAtCarryingValue": saldo(15), "ShortTermInvestments": saldo(5), "LongTermDebtNoncurrent": saldo(30),
         "LongTermDebtCurrent": saldo(4), "CommercialPaper": saldo(2), **over}
    u = lambda v: {"units": {"USD": v}}  # noqa: E731
    return {"entityName": "TESTE INC", "facts": {"us-gaap": {k: u(v) for k, v in g.items() if v},
            "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [fact("2026-10-20", 10)]}}}}}


def test_sec_ultimos_12_meses_e_anual():
    f = edgar.parse(facts())
    assert f["ref"] == "2026-09-30" and [r["ano"] for r in f["anual"]] == [2021, 2022, 2023, 2024, 2025]
    assert f["ttm"]["receita"] == pytest.approx(140 + 120 - 100) and f["ttm"]["lucro"] == pytest.approx(0.12 * 160)
    assert f["balanco"]["divida"] == 36 and f["balanco"]["caixa"] == 20 and f["acoes"] == 10


def test_sec_no_fim_do_exercicio_usa_o_ano_cheio():
    base = facts()["facts"]["us-gaap"]
    f = edgar.parse(facts(**{k: [x for x in v["units"]["USD"] if x["end"] <= "2025-12-31"] for k, v in base.items()}))
    assert f["ref"] == "2025-12-31" and f["ttm"]["receita"] == 140


def test_sec_reapresentacao_vale_a_mais_recente_e_proxy_nao_conta():
    f0 = facts()
    rows = f0["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    rows.append(fact("2025-12-31", 150, "2025-01-01", "10-K", "2026-08-01"))
    f0["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"].append(fact("2026-12-31", 999, "2026-01-01", "DEF 14A"))
    f = edgar.parse(f0)
    assert f["anual"][-1]["receita"] == 150 and f["ref"] == "2026-09-30"


def test_sec_troca_de_rotulo_nao_congela_a_receita():
    velho = [fact(f"{y}-12-31", 50, f"{y}-01-01", "10-K") for y in (2021, 2022)]
    novo = facts()["facts"]["us-gaap"]["Revenues"]["units"]["USD"][2:]
    f = edgar.parse(facts(Revenues=velho, RevenueFromContractWithCustomerExcludingAssessedTax=novo))
    assert [r["receita"] for r in f["anual"]] == [50, 50, 120, 130, 140] and f["ttm"]["receita"] == pytest.approx(160)


def test_sec_doze_meses_moveis_do_trimestre_nao_viram_exercicio():
    f0 = facts()  # a Amazon publica 12 meses móveis em todo 10-Q
    f0["facts"]["us-gaap"]["NetCashProvidedByUsedInOperatingActivities"]["units"]["USD"].append(fact("2026-06-30", 77, "2025-07-01"))
    assert [r["ano"] for r in edgar.parse(f0)["anual"]] == [2021, 2022, 2023, 2024, 2025]


def test_sec_junta_rotulos_equivalentes_do_caixa_operacional():
    c = facts()["facts"]["us-gaap"]["NetCashProvidedByUsedInOperatingActivities"]["units"]["USD"]
    f = edgar.parse(facts(NetCashProvidedByUsedInOperatingActivities=[x for x in c if x["end"] <= "2025-12-31"],
                          NetCashProvidedByUsedInOperatingActivitiesContinuingOperations=[x for x in c if x["end"] > "2025-12-31"]))
    assert f["ttm"]["cfo"] == pytest.approx(0.18 * 160)


def test_sec_dado_faltante_fica_ausente():
    f = edgar.parse(facts(LongTermDebtNoncurrent=None, LongTermDebtCurrent=None, CommercialPaper=None, OperatingIncomeLoss=None))
    assert f["balanco"]["divida"] is None and f["ttm"]["ebit"] is None


def test_sec_ifrs_e_moeda_estrangeira_sao_recusadas():
    with pytest.raises(NotFound):
        edgar.parse({"facts": {"ifrs-full": {}}})


def test_sec_acoes_antigas_sao_descartadas_e_split_posterior_corrige():
    f0 = facts()
    f0["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]["shares"] = [fact("2011-02-17", 3)]
    assert edgar.parse(f0)["acoes"] is None
    s = pd.Series([10.0], index=[pd.Timestamp("2026-11-10")])
    assert fundamentals.after_splits(10, "2026-10-20", s) == 100
    assert fundamentals.after_splits(10, "2026-11-20", s) == 10


YF = {"fonte": "Yahoo Finance (não oficial)", "moeda": "USD", "ref": "2026-09-30", "nome": "Teste", "setor": "Tecnologia", "industria": "x", "resumo": "y", "financeira": False,
      "acoes": 11.0, "anual": [], "ttm": {"receita": 160.0}, "balanco": {"divida": 40.0}, "avisos": [], "idade_dias": 90}


def _us(monkeypatch, f0=None, yahoo=YF, err=None):
    secrets.save("SEC_USER_AGENT", "Fulano fulano@teste.com")

    def comp(t):
        if err:
            raise err
        return {"fatos": f0 or facts(), "sic": 3571, "nome": "Teste Inc"}
    monkeypatch.setattr(edgar, "company", comp)

    def y(a):
        if yahoo is None:
            raise ProviderError("fora")
        return {**yahoo, "avisos": []}
    monkeypatch.setattr(fundamentals, "_yahoo", y)
    return fundamentals.get(A.Asset("TST", "acao", "EUA", "USD", "TST"))


def test_eua_usa_sec_e_descreve_com_yahoo(monkeypatch):
    f = _us(monkeypatch)
    assert f["fonte"].startswith("SEC") and f["acoes"] == 10 and f["setor"] == "Tecnologia" and f["balanco"]["divida"] == 36


def test_eua_divergencia_e_complemento_sao_ditos(monkeypatch):
    f = _us(monkeypatch, facts(LongTermDebtNoncurrent=None, LongTermDebtCurrent=None, CommercialPaper=None), {**YF, "ttm": {"receita": 120.0}})
    assert f["balanco"]["divida"] == 40 and any("Yahoo" in a and "ívida" in a for a in f["avisos"]) and any("Divergência" in a for a in f["avisos"])


def test_ebit_que_a_sec_nao_traz_vem_do_yahoo_com_aviso_e_so_no_mesmo_periodo(monkeypatch):
    y = {**YF, "ttm": {"receita": 160.0, "ebit": 30.0}, "anual": [{"ano": 2025, "ebit": 25.0}]}
    f = _us(monkeypatch, facts(OperatingIncomeLoss=None), y)
    assert f["ttm"]["ebit"] == 30 and f["anual"][-1]["ebit"] == 25 and any("operacional" in a and "Yahoo" in a for a in f["avisos"])
    db.execute("DELETE FROM cache")
    assert _us(monkeypatch, facts(OperatingIncomeLoss=None), {**y, "ref": "2026-06-30"})["ttm"]["ebit"] is None


def test_eua_sem_yahoo_ainda_funciona_e_sem_sec_cai_no_yahoo_avisando(monkeypatch):
    assert _us(monkeypatch, yahoo=None)["acoes"] == 10
    db.execute("DELETE FROM cache")
    f = _us(monkeypatch, err=NotFound("SEC: sem demonstrativos em US GAAP"))
    assert f["fonte"].startswith("Yahoo") and any("SEC" in a for a in f["avisos"])


def test_eua_sem_identificacao_explica_como_ligar_a_sec(monkeypatch):
    monkeypatch.setattr(fundamentals, "_yahoo", lambda a: {**YF, "avisos": []})
    f = fundamentals.get(A.Asset("TST", "acao", "EUA", "USD", "TST"))
    assert f["fonte"].startswith("Yahoo") and any("Configurações" in a for a in f["avisos"])


def test_identificacao_da_sec_exige_email():
    secrets.save("SEC_USER_AGENT", "so um nome")
    with pytest.raises(ProviderError):
        edgar.agent()


# ------------------------------------------------------------------ raio-X
H = {"SPY": {"AAPL": 0.08, "NVDA": 0.06, "GOOGL": 0.03, "GOOG": 0.02}, "QQQ": {"AAPL": 0.10, "NVDA": 0.09}}


def test_exposicao_soma_direto_e_dentro_dos_etfs():
    r = {x["simbolo"]: x for x in xray.exposure({"AAPL": 0.2, "SPY": 0.5, "QQQ": 0.3}, H)}
    assert r["AAPL"]["direto"] == 0.2 and r["AAPL"]["via"] == pytest.approx(0.5 * 0.08 + 0.3 * 0.10) and r["AAPL"]["total"] == pytest.approx(0.27)
    assert r["GOOGL"]["via"] == pytest.approx(0.025) and "GOOG" not in r and "SPY" not in r


def test_sobreposicao_entre_etfs_e_minimo_comum():
    assert xray.overlap(H["SPY"], H["QQQ"]) == pytest.approx(0.14) and xray.overlap(H["SPY"], {}) is None


class Funds:
    fund_overview = {"categoryName": "Trading--Leveraged Equity", "family": "F"}
    fund_operations = pd.DataFrame({"X": [0.0095, 0.03, 1.0], "Category Average": [0.007, 0.9, 1.0]}, index=["Annual Report Expense Ratio", "Annual Holdings Turnover", "Total Net Assets"])
    top_holdings = pd.DataFrame({"Name": ["Apple Inc"], "Holding Percent": [0.08]}, index=pd.Index(["AAPL"], name="Symbol"))
    sector_weightings = {"technology": 0.6, "energy": 0.0}
    asset_classes = {"stockPosition": 0.99, "cashPosition": 0.01}


def test_etf_normaliza_e_marca_alavancado():
    e = etf.parse(Funds)
    assert e["taxa"] == 0.0095 and e["posicoes"] == [{"simbolo": "AAPL", "nome": "Apple Inc", "peso": 0.08}] and e["setores"] == {"Tecnologia": 0.6} and e["alavancado"]


def test_etf_brasileiro_usa_o_espelho_e_nao_copia_a_taxa(monkeypatch):
    seen = []
    monkeypatch.setattr(etf, "_yahoo", lambda t: seen.append(t) or etf.parse(Funds))
    e = etf.get(A.Asset("IVVB11", "etf", "B3", "BRL", "IVVB11.SA"))
    assert seen == ["IVV"] and e["espelho"] == "IVV" and e["taxa"] is None
    with pytest.raises(NotFound):
        etf.get(A.Asset("BOVA11", "etf", "B3", "BRL", "BOVA11.SA"))


def test_telas_mostram_balanco_e_raio_x(monkeypatch):
    d = seed("SPY", "etf", "EUA", "USD")
    seed("AAPL", "acao", "EUA", "USD", seed=4)
    seed("BRL=X", "cambio", "OUTRO", "BRL", seed=5, start=5)
    monkeypatch.setattr(etf, "_yahoo", lambda t: etf.parse(Funds))
    monkeypatch.setattr(earnings, "_yahoo", lambda a: info(date.today() + timedelta(days=1)))
    for s in ("SPY", "AAPL"):
        wallet.add(s, "COMPRA", f"{d.index[-50]:%Y-%m-%d}", 5, 50, cambio=5.0)
    txt = lambda at: " ".join(h.proto.body for h in at.get("html"))  # noqa: E731
    at = page("carteira.py")
    assert not at.exception and "dentro de ETFs" in txt(at)
    at = page("analisar.py", {"ativo": "SPY"})
    assert not at.exception and "Maiores posições" in txt(at)
    at = page("analisar.py", {"ativo": "AAPL"})
    assert not at.exception and "Balanço" in txt(at)
