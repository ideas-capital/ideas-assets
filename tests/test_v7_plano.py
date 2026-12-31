"""v7: plano de alocação, aporte, acertos, retorno do dinheiro, imposto, estresse e validação mais dura."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from pwass.core import db
from pwass.data import assets as A
from pwass.data import macro
from pwass.engine import decision, events, fiscal, plan, portfolio, track, validation
from pwass.services import acertos, analysis, plano, wallet
from tests.conftest import candles
from tests.test_v6_motores import ctx
from tests.test_v6_servicos import page, seed

ALVO = {"Renda fixa no Brasil": 0.4, "Ações brasileiras": 0.2, "Exterior": 0.4}


# ------------------------------------------------------------------ aporte
def test_aporte_vai_para_o_que_falta_e_nunca_vende():
    r = plan.distribute({"Renda fixa no Brasil": 6000, "Ações brasileiras": 1000, "Exterior": 2000}, ALVO, 1000)
    # total 10.000 → alvos 4000/2000/4000 → faltam 0/1000/2000
    assert r == {"Ações brasileiras": pytest.approx(1000 / 3), "Exterior": pytest.approx(2000 / 3)}


def test_aporte_grande_zera_os_desvios():
    v = {"Renda fixa no Brasil": 100, "Ações brasileiras": 0, "Exterior": 0}
    r = plan.distribute(v, ALVO, 9900)
    assert sum(r.values()) == pytest.approx(9900) and all((v[c] + r.get(c, 0)) / 10000 == pytest.approx(ALVO[c]) for c in ALVO)


def test_aporte_minimo_junta_em_menos_classes():
    r = plan.distribute({"Renda fixa no Brasil": 6000, "Ações brasileiras": 1000, "Exterior": 2000}, ALVO, 1000, minimo=400)
    assert r == {"Exterior": pytest.approx(1000)}
    assert plan.distribute({"Exterior": 0}, {"Exterior": 1.0}, 100, minimo=400) == {"Exterior": 100}


def test_valor_fora_do_plano_conta_no_total_e_nao_recebe():
    r = plan.distribute({"Cripto": 5000, "Exterior": 0}, {"Exterior": 1.0}, 1000)
    assert r == {"Exterior": 1000}


def test_reserva_vem_antes():
    assert plan.to_reserve(1000, 5000, 5600) == 600 and plan.to_reserve(1000, 0, 5600) == 1000 and plan.to_reserve(1000, 6000, 5600) == 0


def test_politica_precisa_somar_cem_e_banda_marca_desvio():
    with pytest.raises(ValueError):
        plan.check({"Exterior": 0.9})
    with pytest.raises(ValueError):
        plan.check({"Inventada": 1.0})
    s = {x["classe"]: x for x in plan.status({"Renda fixa no Brasil": 5000, "Ações brasileiras": 2200, "Exterior": 2800}, ALVO, 0.05)}
    assert s["Renda fixa no Brasil"]["estado"] == "acima" and s["Exterior"]["estado"] == "abaixo" and s["Ações brasileiras"]["estado"] == "na faixa"


@pytest.mark.parametrize("a,c", [(("PETR4", "acao", "B3", "BRL"), "Ações brasileiras"), (("HGLG11", "fii", "B3", "BRL"), "FIIs"), (("IVVB11", "etf", "B3", "BRL"), "Exterior"),
                                 (("AAPL", "acao", "EUA", "USD"), "Exterior"), (("SGOV", "etf", "EUA", "USD"), "Renda fixa em dólar"), (("BTC", "cripto", "CRIPTO", "USD"), "Cripto"),
                                 (("HASH11", "etf", "B3", "BRL"), "Cripto"), (("BOVA11", "etf", "B3", "BRL"), "Ações brasileiras"), (("AAPL34", "bdr", "B3", "BRL"), "Exterior"),
                                 (("LFTS11", "etf", "B3", "BRL"), "Renda fixa no Brasil")])
def test_classe_de_cada_ativo(a, c):
    assert plano.bucket(A.Asset(*a, a[0])) == c


def test_plano_completo_com_versoes_saldos_e_motivo():
    d = seed()
    wallet.add("PETR4", "COMPRA", f"{d.index[-50]:%Y-%m-%d}", 10, 40)
    assert plano.current() is None
    base = {"alvos": {"Renda fixa no Brasil": 0.5, "Ações brasileiras": 0.5}, "banda": 0.05, "reserva_meta": 1000.0, "aporte_mensal": 500.0, "minimo": 0.0, "ativos": {"Ações brasileiras": ["PETR4", "WEGE3"]}}
    plano.save(base, "primeira")
    plano.save({**base, "banda": 0.10}, "banda maior")
    assert plano.current()["banda"] == 0.10 and [v["nota"] for v in plano.versions()] == ["banda maior", "primeira"]
    plano.save_balance("CDB", "Renda fixa no Brasil", 300, False)
    plano.save_balance("Poupança", "Renda fixa no Brasil", 400, True)
    r = plano.contribution(2000)
    assert r["reserva"] == 600 and sum(x["valor"] for x in r["destinos"]) == pytest.approx(1400)
    assert r["valores"]["Renda fixa no Brasil"] == 300  # reserva não conta como investimento
    x = next(x for x in r["destinos"] if x["classe"] == "Ações brasileiras")
    assert x["ativo"] == "WEGE3" and "alvo de 50%" in x["motivo"]


def test_plano_entra_no_backup_restaurado(tmp_path):
    plano.save({"alvos": {"Exterior": 1.0}, "banda": 0.05, "reserva_meta": 0, "aporte_mensal": 0, "minimo": 0, "ativos": {}}, "x")
    f = db.backup()
    db.execute("DELETE FROM politica")
    db.restore(f)
    assert plano.current()["alvos"] == {"Exterior": 1.0}
    assert {"politica", "saldos"} <= set(db.PESSOAIS)


# ------------------------------------------------------------------ estratégias em observação
def test_sinal_experimental_fica_em_observacao_sem_compra():
    d = decision.decide(ctx(validacao={"A": "EXPERIMENTAL", "B": "NÃO TESTADA"}))
    assert d["decisao"] == "AGUARDAR" and d["observacao"] == ["A"] and "observação" in d["motivo"] and not d["plano"]["valido"] and "papel" in d["plano"]["nota"]
    assert decision.decide(ctx())["observacao"] == []


def test_observacao_respeita_bloqueio_e_balanco():
    e = {"A": "EXPERIMENTAL", "B": "EXPERIMENTAL"}
    assert decision.decide(ctx(validacao=e, rsi=80))["decisao"] == "NÃO COMPRAR"
    ev = events.balanco({"datas": ["2027-01-15"], "estimada": False, "fonte": "x"}, date(2027, 1, 14))
    assert "resultado" in decision.decide(ctx(validacao=e, evento=ev))["motivo"]


# ------------------------------------------------------------------ acertos
def _bars(o, c):
    i = pd.bdate_range("2026-01-05", periods=len(o))
    return pd.DataFrame({"Open": o, "Close": c, "Dividends": 0.0}, index=i, dtype=float)


def test_retorno_depois_da_avaliacao_entra_na_abertura_seguinte():
    a, b = _bars([10, 20, 21, 22], [10, 21, 22, 24]), _bars([100, 100, 100, 100], [100, 100, 100, 110])
    r = track.outcome(a, b, "2026-01-05", 3)
    assert r["retorno"] == pytest.approx(24 / 20 - 1) and r["excesso"] == pytest.approx(0.2 - 0.1)
    assert track.outcome(a, b, "2026-01-05", 4) is None  # ainda em aberto


def test_uma_observacao_por_semana_e_estatistica():
    obs = [{"simbolo": "X", "data": d, "grupo": "AGUARDAR"} for d in ("2026-01-05", "2026-01-06", "2026-01-12")]
    assert len(track.weekly(obs)) == 2
    s = track.stats([{"grupo": "AGUARDAR", "retorno": r, "excesso": e} for r, e in ((0.1, 0.05), (-0.1, -0.05), (0.2, 0.1))])["AGUARDAR"]
    assert s["n"] == 3 and s["mediana"] == pytest.approx(0.1) and s["bateu"] == pytest.approx(2 / 3) and not s["suficiente"]


def test_acertos_le_o_historico_gravado():
    seed("PETR4")
    d = seed("BOVA11", "etf", seed=9)
    for k in (100, 60):
        dia = f"{d.index[-k]:%Y-%m-%d}"
        db.execute("INSERT INTO analises(criado,simbolo,preco,moeda,decisao,qualidade,confiabilidade,dados) VALUES(?,?,?,?,?,?,?,?)",
                   (dia, "PETR4", 40, "BRL", "NÃO COMPRAR", 1, 1, db.dumps({"mercado": "B3", "dados": {"sinal_em": dia}, "A": {"situacao": "SINAL"}, "B": {"situacao": "AGUARDAR"}})))
    r = acertos.report(20)
    assert r["grupos"]["NÃO COMPRAR"]["n"] == 2 and r["grupos"]["Sinal da estratégia A (observação)"]["n"] == 2 and r["abertas"] == 0


# ------------------------------------------------------------------ retorno do dinheiro
def test_mwr_na_mao():
    # 1000 no começo, 1000 após um ano, vale 2310 no fim do segundo: 10% ao ano → 1210 + 1100
    f = [("2024-01-01", -1000), ("2024-12-31", -1000), ("2025-12-31", 2310)]
    assert portfolio.xirr(f) == pytest.approx(0.10, abs=2e-4)
    assert portfolio.xirr([("2024-01-01", -1000)]) is None and portfolio.xirr([("2024-01-01", -100), ("2024-01-01", 110)]) is None


def test_mesmos_aportes_no_cdi():
    ix = pd.Series([1.0, 1.1, 1.21], pd.to_datetime(["2024-01-01", "2024-12-31", "2025-12-31"]))
    assert portfolio.same_flows([("2024-01-01", -1000), ("2024-12-31", -1000)], ix) == pytest.approx(1210 + 1100)
    assert portfolio.same_flows([("2024-01-01", -1000), ("2024-12-31", 500)], ix) == pytest.approx(1210 - 550)


# ------------------------------------------------------------------ imposto
def op(i, d, s, t, q, p, fx=1.0, tx=0):
    return {"id": i, "data": d, "simbolo": s, "tipo": t, "quantidade": q, "preco": p, "taxas": tx, "cambio": fx}


INFO = {"PETR4": "acao", "HGLG11": "fii", "BOVA11": "etf"}


def test_isencao_vale_para_o_mes_e_so_para_acoes():
    ops = [op(1, "2026-01-05", "PETR4", "COMPRA", 1000, 20), op(2, "2026-02-05", "PETR4", "VENDA", 500, 40), op(3, "2026-03-05", "PETR4", "VENDA", 500, 40.02),
           op(4, "2026-01-05", "BOVA11", "COMPRA", 10, 100), op(5, "2026-02-06", "BOVA11", "VENDA", 10, 110)]
    m = {x["mes"]: x for x in fiscal.b3(ops, INFO)}
    assert m["2026-02"]["vendas_acoes"] == 20000 and m["2026-02"]["isento"] == 10000 and m["2026-02"]["imposto"] == pytest.approx(100 * 0.15)
    assert m["2026-03"]["isento"] == 0 and m["2026-03"]["imposto"] == pytest.approx(500 * 20.02 * 0.15)


def test_prejuizo_compensa_e_fii_tem_conta_separada():
    ops = [op(1, "2026-01-05", "BOVA11", "COMPRA", 20, 100), op(2, "2026-01-05", "HGLG11", "COMPRA", 10, 100), op(3, "2026-02-05", "BOVA11", "VENDA", 10, 90),
           op(4, "2026-03-05", "BOVA11", "VENDA", 10, 120), op(5, "2026-03-05", "HGLG11", "VENDA", 10, 150)]
    m = {x["mes"]: x for x in fiscal.b3(ops, INFO)}
    assert m["2026-02"]["imposto"] == 0 and m["2026-03"]["imposto"] == pytest.approx((200 - 100) * 0.15 + 500 * 0.20)


def test_compra_e_venda_no_mesmo_dia_e_sinalizada():
    m = fiscal.b3([op(1, "2026-01-05", "PETR4", "COMPRA", 100, 20), op(2, "2026-01-05", "PETR4", "VENDA", 100, 21)], INFO)
    assert m[0]["day_trade"] and m[0]["isento"] == 0


def test_exterior_inclui_cambio_e_proventos_no_ano():
    ops = [op(1, "2025-01-05", "AAPL", "COMPRA", 10, 100, 5.0), op(2, "2026-02-05", "AAPL", "VENDA", 10, 100, 6.0), op(3, "2026-03-05", "AAPL", "PROVENTO", 0, 10, 6.0, 3)]
    r = fiscal.abroad(ops, {"AAPL"})
    assert r["2026"]["ganhos"] == pytest.approx(1000) and r["2026"]["proventos"] == pytest.approx(60) and r["2026"]["imposto"] == pytest.approx(1060 * 0.15 - 18)


def test_heranca_eua_conta_so_o_que_fica_la():
    t = pd.DataFrame([{"simbolo": "AAPL", "valor_brl": 250000.0}, {"simbolo": "IVVB11", "valor_brl": 900000.0}])
    r = fiscal.us_estate(t, {"AAPL"}, 5.0)
    assert r["valor"] == 50000 and r["nivel"] == "perto"
    assert fiscal.us_estate(t, {"AAPL"}, 4.0)["nivel"] == "acima"


# ------------------------------------------------------------------ estresse
def test_estresse_soma_choque_e_cambio():
    r = plan.stress({"Ações brasileiras": 1000, "Exterior": 1000}, {"Ações brasileiras": -0.4, "Exterior": -0.3, "dolar": 0.2})
    assert r["perda"] == pytest.approx(-400 + 1000 * (0.7 * 1.2 - 1)) and r["pct"] == pytest.approx(r["perda"] / 2000)


# ------------------------------------------------------------------ validação
def test_caixa_parado_rende_juro_na_validacao():
    data = {f"T{i}": candles(1600, seed=i) for i in range(4)}
    ix = data["T0"].index
    cash = pd.Series(1.0004 ** np.arange(len(ix)), ix)
    a, b = validation.validate(data, "A", "acoes_br"), validation.validate(data, "A", "acoes_br", cash=cash)
    assert b["carteira_fora"]["cagr"] > a["carteira_fora"]["cagr"] + 0.03
    assert b["fora"] == a["fora"] and b["protocolo"] == 2
    e = b["mesma_exposicao"]["cagr"]
    assert min(b["bh_fora"]["cagr"], b["juro_fora"]) - 0.02 <= e <= max(b["bh_fora"]["cagr"], b["juro_fora"]) + 0.02


def test_margem_por_blocos_e_mais_larga_quando_as_operacoes_andam_juntas():
    r = np.repeat(np.random.default_rng(0).normal(0.1, 1, 30), 10)  # 10 operações iguais por mês
    t = pd.DataFrame({"R": r, "Entrada": np.repeat(pd.date_range("2020-01-15", periods=30, freq="MS"), 10)})
    b = validation.block_ci(t, 2000, np.random.default_rng(1))
    m = validation.monte_carlo(t, 2000, np.random.default_rng(1))
    assert b[1] - b[0] > 2 * (m["exp_p95"] - m["exp_p5"])


def test_resultado_antigo_no_banco_nao_vence_o_protocolo_novo():
    db.execute("INSERT INTO backtests(criado,estrategia,grupo,parametros,situacao,resultado) VALUES('2026-12-30','A','acoes_eua','{}','VALIDADA',?)", (db.dumps({"situacao": "VALIDADA", "estrategia": "A"}),))
    assert analysis.validation_status("acoes_eua")["A"]["protocolo"] == 2


# ------------------------------------------------------------------ telas
def _txt(at):
    return " ".join(h.proto.body for h in at.get("html"))


def test_telas_do_plano(monkeypatch):
    at = page("plano.py")
    assert not at.exception and "Meu plano" in _txt(at) + " ".join(t.label for t in at.tabs)
    d = seed()
    wallet.add("PETR4", "COMPRA", f"{d.index[-50]:%Y-%m-%d}", 10, 40)
    plano.save({"alvos": {"Renda fixa no Brasil": 0.5, "Ações brasileiras": 0.5}, "banda": 0.05, "reserva_meta": 1000.0, "aporte_mensal": 500.0, "minimo": 0.0, "ativos": {}}, "")
    monkeypatch.setattr(macro, "cash_index", lambda c: pd.Series(1.0004 ** np.arange(len(d)), d.index))
    at = page("plano.py")
    assert not at.exception and "Reserva" in _txt(at)
    at = page("painel.py")
    assert not at.exception and "Seu plano" in _txt(at)
    at = page("carteira.py")
    assert not at.exception and "seu dinheiro" in _txt(at).lower() and "isenção" in _txt(at).lower()


def test_metade_vendida_no_alvo_volta_a_render_juro():
    from pwass.engine import quant
    d = candles(1600, seed=3)
    cfg = quant.config()
    r = quant.backtest(d, "A", cfg["A"], cfg, 0.001)
    assert set(r.weight.round(6).unique()) == {0.0, 1 - cfg["parcial_no_alvo1"], 1.0}
    assert (r.weight > 0).equals(r.in_market)
