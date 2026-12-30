"""Indicadores, price action, estratégias, backtest, preço justo, decisão, risco e carteira."""
import math

import numpy as np
import pandas as pd
import pytest

from pwass.engine import decision, fairvalue, mtf, portfolio, quant, risk, structure, validation
from pwass.engine import indicators as I
from tests.conftest import candles, flat

CFG = quant.config()


# ------------------------------------------------------------------ indicadores
def test_rsi_de_wilder_contra_exemplo_publicado():
    # série clássica do livro/planilha de Wilder (StockCharts): após 14 variações o RSI é ~70,5 com média simples inicial
    px = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28]
    d = np.diff(px)
    g, l = d[d > 0].sum() / 14, -d[d < 0].sum() / 14
    assert 100 - 100 / (1 + g / l) == pytest.approx(70.5, abs=0.1)
    long = pd.Series(np.r_[np.full(300, 44.0) + np.sin(np.arange(300)), px])
    assert 55 < I.rsi(long).iloc[-1] < 85


def test_atr_macd_obv_na_mao():
    d = flat([(10, 12, 9, 11), (11, 15, 11, 14), (14, 14, 8, 9)])
    assert I.true_range(d).tolist() == [3, 4, 6]
    assert I.atr(d, 2).iloc[-1] == pytest.approx(((3 + 4) / 2 + 6) / 2)
    assert I.obv(d.assign(Volume=[10.0, 20.0, 30.0])).tolist() == [0, 20, -10]
    c = pd.Series(np.arange(1.0, 100.0))
    m = I.macd(c)
    assert m["macd"].iloc[-1] == pytest.approx(I.ema(c, 12).iloc[-1] - I.ema(c, 26).iloc[-1])


def test_adx_alto_em_tendencia_e_volume_relativo_sem_o_proprio_dia():
    d = flat([(i, i + 1.2, i - 0.2, i + 1) for i in range(10, 90)])
    assert I.adx(d)["adx"].iloc[-1] > 90
    v = pd.Series([100.0] * 20 + [300.0])
    assert I.rel_volume(v).iloc[-1] == 3


def test_vwap_reinicia_no_dia():
    d = flat([(10, 10, 10, 10), (20, 20, 20, 20), (30, 30, 30, 30)])
    assert I.vwap(d, pd.Series([1, 1, 2], index=d.index)).tolist() == [10, 15, 30]


# ------------------------------------------------------------------ price action
def zig(points, step=10, noise=0.2):
    xs = np.interp(np.arange((len(points) - 1) * step + 1), np.arange(len(points)) * step, points)
    return flat([(x - noise, x + noise * 2, x - noise * 2, x + noise) for x in xs])


def test_estruturas():
    assert structure.market_structure(zig([50, 60, 55, 68, 62, 75, 69, 80]))["tipo"] == "alta"
    assert structure.market_structure(zig([80, 69, 75, 62, 68, 55, 60, 50]))["tipo"] == "baixa"
    assert structure.market_structure(zig([50, 60, 50, 60, 50, 60, 50, 56]))["tipo"] == "lateral"


def test_suporte_exige_recorrencia():
    lv = structure.levels(zig([55, 50, 60, 50, 60, 50, 60, 50, 56]))
    s, r = [x for x in lv if x["tipo"] == "suporte"], [x for x in lv if x["tipo"] == "resistencia"]
    assert s[0]["preco"] == pytest.approx(50, abs=1) and r[0]["preco"] == pytest.approx(60, abs=1) and s[0]["toques"] >= 2


def test_rompimento_e_falso_rompimento():
    base = [(50, 51, 49, 50)] * 40
    up = flat(base + [(50, 54, 50, 53.5)] + [(53.5, 55, 53, 54)] * 6)
    assert structure.breakouts(up)[0]["estado"] == "rompimento"
    fake = flat(base + [(50, 54, 50, 53.5), (53, 53, 49, 49.5)] + [(49.5, 50.5, 49, 50)] * 5)
    assert structure.breakouts(fake)[0]["estado"] == "falso rompimento"
    ret = flat(base + [(50, 54, 50, 53.5), (53, 54, 52.8, 53.6), (53.6, 53.8, 51.1, 53)] + [(53, 55, 52.8, 54)] * 4)
    assert structure.breakouts(ret)[0]["estado"] == "rompimento com reteste"


def test_padroes_de_candle():
    b = [(50, 51, 49, 50)] * 30
    n = lambda rows: [c["nome"] for c in structure.candles(flat(b + rows), 1)]  # noqa: E731
    assert any("Pin bar de alta" in x for x in n([(50, 50.4, 46, 50.2)]))
    assert any("Engolfo de alta" in x for x in n([(50, 50.2, 47.8, 48), (47.9, 51.5, 47.5, 51)]))
    assert any("Inside" in x for x in n([(50, 53, 47, 51), (50.5, 51.5, 49.5, 50.2)]))


@pytest.mark.parametrize("sid", ["A", "B"])
def test_sem_olhar_o_futuro(sid):
    """O sinal de um dia é idêntico com ou sem os dias seguintes."""
    d = candles(700, seed=4)
    full = quant.signals(d, sid, CFG[sid], CFG)
    for cut in (450, 560, 640):
        pd.testing.assert_frame_equal(full.iloc[:cut], quant.signals(d.iloc[:cut], sid, CFG[sid], CFG))


# ------------------------------------------------------------------ backtest
def run(rows, stop, div=None, cost=0.0, **p):
    d = flat(rows)
    if div:
        d.iloc[div[0], d.columns.get_loc("Dividends")] = div[1]
    sig = pd.DataFrame({"sinal": [True] + [False] * (len(d) - 1), "stop": stop, "limite": np.nan, "atr": 1.0}, index=d.index)
    return quant.backtest(d, "A", {**CFG["A"], **p}, CFG, cost, sig=sig)


def test_execucao_na_abertura_seguinte_com_parcial():
    # entra a 100 (abertura), stop 98 -> R=2; alvo1 103 vende metade; alvo2 106 vende o resto
    r = run([(99, 100, 98, 99), (100, 101, 99.5, 100.5), (101, 103.5, 100.5, 103), (103, 107, 102, 106)], 98)
    t = r.trades.iloc[0]
    assert (t["Preço entrada"], t["Stop"], t["Alvo 1"], t["Alvo 2"]) == (100, 98, 103, 106)
    assert t["R"] == pytest.approx(0.5 * 1.5 + 0.5 * 3) and t["Retorno"] == pytest.approx(0.045)
    assert (1 + r.daily).prod() - 1 == pytest.approx(0.045)


def test_stop_vence_alvo_no_mesmo_candle_e_gap_piora_saida():
    assert run([(99, 100, 98, 99), (100, 107, 97, 105)], 98).trades.iloc[0]["R"] == pytest.approx(-1)
    t = run([(99, 100, 98, 99), (100, 101, 99, 100), (95, 96, 94, 95)], 98).trades.iloc[0]
    assert t["Preço saída"] == 95 and t["R"] == pytest.approx(-2.5)


def test_provento_e_custo_entram_na_conta():
    base = [(99, 100, 98, 99), (100, 101, 99, 100), (100, 101, 97, 98)]
    assert run(base, 98, (2, 1.0)).trades.iloc[0]["Retorno"] == pytest.approx(-0.01)
    t = run(base, 98, cost=0.001).trades.iloc[0]
    assert t["Retorno"] == pytest.approx(98 * 0.999 / (100 * 1.001) - 1)


def test_risco_longo_demais_nao_opera_e_tempo_maximo():
    assert run([(99, 100, 98, 99)] + [(100, 101, 99, 100)] * 5, 90).trades.empty
    t = run([(99, 100, 98, 99)] + [(100, 101, 99, 100)] * 9, 98, max_dias=5).trades.iloc[0]
    assert t["Motivo"] == "tempo" and t["Dias"] == 5


def test_metricas_na_mao():
    idx = pd.bdate_range("2024-01-01", periods=30)
    r = pd.Series([0.1, -0.2] + [0.0] * 28, idx)
    m = quant.metrics(r)
    assert m["retorno"] == pytest.approx(-0.12) and m["drawdown"] == pytest.approx(-0.2)
    t = pd.DataFrame({"R": [2, -1, -1, 1.5], "Retorno": [0.04, -0.02, -0.02, 0.03], "Dias": [1, 2, 3, 4], "Saída": pd.to_datetime(["2024-01-05", "2024-02-05", "2025-01-05", "2025-02-05"])})
    s = quant.trade_stats(t)
    assert s["profit_factor"] == 1.75 and s["acerto"] == 0.5 and s["expectativa_r"] == 0.375
    y1 = 1.04 * 0.98
    y1 -= (y1 - 1) * 0.15
    y2 = y1 * 0.98 * 1.03
    assert quant.after_tax(t, 0.15) == pytest.approx(y2 - (y2 - y1) * 0.15 - 1)


def test_validacao_nao_inventa_vantagem_em_passeio_aleatorio():
    data = {f"T{i}": candles(1600, drift=0.0, seed=i) for i in range(8)}
    for sid in ("A", "B"):
        r = validation.validate(data, sid, "acoes_br")
        assert r["situacao"] in ("EXPERIMENTAL", "REPROVADA")


# ------------------------------------------------------------------ preço justo
def test_dcf_sem_crescimento_vira_perpetuidade():
    # NOPAT 75, sem crescimento: valor = 75/0,10 = 750; menos dívida 50; 100 ações
    r = fairvalue.dcf(1000, 0.10, 0.25, 0.10, 0.0, 0.0, 0.10, 50, 0, 100)
    assert r["valor"] == pytest.approx(7.0, rel=1e-6)
    with pytest.raises(ValueError):
        fairvalue.dcf(1000, 0.1, 0.25, 0.1, 0.0, 0.09, 0.10, 0, 0, 1)


def fund(**k):
    y = lambda a, r: {"ano": a, "receita": r, "bruto": r * 0.4, "ebit": r * 0.2, "lucro": r * 0.12, "cfo": r * 0.18, "capex": r * 0.05, "da": r * 0.03, "ativo": r * 1.5, "pl": r * 0.8, "acoes": 100}  # noqa: E731
    f = {"fonte": "teste", "moeda": "BRL", "ref": "2026-09-30", "idade_dias": 90, "financeira": False, "acoes": 100.0, "avisos": [],
         "anual": [y(2021 + i, 1000 * 1.08 ** i) for i in range(5)], "ttm": {**y(2026, 1450)}, "balanco": {"pl": 1100, "div_cp": 100, "div_lp": 300, "caixa": 150, "ativo": 2200}}
    f["anual"][-1].update(k)
    return f


RATES = {"rf": 0.12, "inflacao": 0.05, "texto": "teste"}


def test_preco_justo_cenarios_ordenados_e_zona_abaixo():
    r = fairvalue.stock(fund(), 15.0, RATES, {"beta": 1.0}, {"grupo": "x", "itens": {}, "pl": 10, "ev_ebitda": 6}, [9, 10, 11])
    v = r["valores"]
    assert r["disponivel"] and v["Conservador"] < v["Base"] < v["Otimista"] and r["zona"][0] < r["zona"][1] < v["Base"]
    assert len(r["metodos"]) == 4 and r["premissas"] and r["sensibilidade"]


@pytest.mark.parametrize("mut", [{"acoes": None}, {"idade_dias": 600}, {"anual": []}])
def test_sem_dados_nao_inventa_preco(mut):
    r = fairvalue.stock({**fund(), **mut}, 15.0, RATES, {"beta": 1.0}, None, [])
    assert not r["disponivel"] and r["motivo"] and "valores" not in r


def test_um_metodo_so_nao_basta_e_banco_nao_tem_dcf():
    f = fund()
    assert not fairvalue.stock({**f, "ttm": {**f["ttm"], "lucro": -5}, "anual": [{**y, "lucro": -5} for y in f["anual"]]}, 15, RATES, {"beta": 1.0}, None, [])["disponivel"]
    b = {**f, "financeira": True, "anual": [{**y, "ebit": None} for y in f["anual"]]}
    r = fairvalue.stock(b, 15, RATES, {"beta": 1.0}, {"grupo": "b", "itens": {}, "pl": 8}, [])
    assert not any("DCF" in m or "EBITDA" in m for m in r["metodos"])


def test_cripto_nunca_tem_preco_justo():
    r = fairvalue.crypto(candles(1500, freq="D"), None, None)
    assert not r["disponivel"] and "valores" not in r and r["experimental"]


def test_beta():
    b = candles(800, seed=1)["Close"]
    r = b.pct_change().fillna(0)
    assert fairvalue.beta((1 + 1.5 * r).cumprod(), b, 0.5, 2)["bruto"] == pytest.approx(1.5, abs=0.05)


# ------------------------------------------------------------------ decisão
def ctx(**k):
    st = lambda i, s: {"id": i, "nome": i, "situacao": s, "texto": "t", "atendidos": 5 if s == "SINAL" else 2, "total": 5, "plano": {"entrada": 100, "stop": 96, "alvo1": 106, "alvo2": 112, "rr1": 1.5, "rr2": 3, "zona": [98, 100]}}  # noqa: E731
    x = {"preco": 100.0, "atr": 2.0, "rsi": 55, "ema20": 99.0, "mm200": 90.0, "qualidade": {"score": 95, "issues": [], "low_liquidity": False, "n": 2000, "stale": 0},
         "mtf": {"alinhamento": "alinhado_alta", "principal": "alta", "intermediaria": "alta", "texto": ""}, "estrutura": {"tipo": "alta", "ultimo_fundo": 94, "ultimo_topo": 103},
         "niveis": [], "candles": [], "vol": {"regime": "normal"}, "A": st("A", "SINAL"), "B": st("B", "AGUARDAR"), "validacao": {"A": "VALIDADA", "B": "VALIDADA"}, "justo": None, "vol_rel": 1.2}
    return {**x, **k}


def test_compra_so_com_tudo_alinhado():
    assert decision.decide(ctx())["decisao"] == "COMPRA"


def test_estrategia_experimental_limita_a_parcial_e_reprovada_nao_compra():
    d = decision.decide(ctx(validacao={"A": "EXPERIMENTAL", "B": "EXPERIMENTAL"}))
    assert d["decisao"] == "COMPRA PARCIAL" and d["ressalvas"]
    d = decision.decide(ctx(validacao={"A": "REPROVADA", "B": "EXPERIMENTAL"}))
    assert d["decisao"] == "AGUARDAR" and any("reprovada" in c for c in d["conflitos"])


@pytest.mark.parametrize("k", [{"rsi": 80}, {"ema20": 90.0}, {"qualidade": {"score": 40, "issues": ["x"], "low_liquidity": False, "n": 100, "stale": 9}},
                               {"mtf": {"alinhamento": "alinhado_baixa", "principal": "baixa", "intermediaria": "baixa", "texto": ""}},
                               {"niveis": [{"tipo": "resistencia", "preco": 102.5, "min": 102, "max": 103, "dist": 0.02, "forca": 80}]}])
def test_bloqueios_vencem_o_sinal(k):
    d = decision.decide(ctx(**k))
    assert d["decisao"] == "NÃO COMPRAR" and not d["plano"]["valido"]


def test_saida_separada_da_entrada_e_conflito_visivel():
    d = decision.decide(ctx(posicao={"stop": 101, "alvo": None}))
    assert d["decisao"] == "COMPRA" and d["saida"] == "VENDER"
    fv = {"disponivel": True, "veredito": "MUITO CARO", "texto": "", "confianca": "boa"}
    d = decision.decide(ctx(justo=fv))
    assert d["decisao"] == "COMPRA PARCIAL" and any("valor justo" in c for c in d["conflitos"])


def test_notas_entre_0_e_100_e_sem_dado_sai_da_conta():
    d = decision.decide(ctx())
    assert 0 <= d["pontuacao"]["nota"] <= 100 and 0 <= d["confiabilidade"]["nota"] <= 100
    assert next(i for i in d["pontuacao"]["itens"] if i["criterio"] == "Fundamentos")["pontos"] is None


def test_mtf_sem_dados_informa():
    r = mtf.read({"1d": candles(30), "1w": None, "1M": None, "4h": None, "1h": None})
    assert r["alinhamento"] == "indefinido" and "Precisa de" in r["tfs"]["1w"]["texto"]


# ------------------------------------------------------------------ risco
def test_tamanho_pelo_risco():
    r = risk.size(entrada=50, stop=45, alvo=65, capital=50000, patrimonio=100000, risco_max=0.01, max_ativo=1, max_classe=1, custo=0)
    assert r.quantidade == 200 and r.risco == 1000 and r.ganho == 3000 and r.rr == 3 and r.limitante == "risco máximo por operação"


def test_mais_volatil_posicao_menor_e_limites():
    k = dict(entrada=50, alvo=None, capital=1e6, patrimonio=1e5, max_ativo=1, max_classe=1, custo=0)
    assert risk.size(stop=40, **k).quantidade < risk.size(stop=48, **k).quantidade
    r = risk.size(entrada=50, stop=49, alvo=None, capital=1e6, patrimonio=1e5, max_ativo=0.1, expo_ativo=8000, custo=0)
    assert r.valor == 2000 and r.limitante == "limite por ativo"
    assert risk.size(entrada=50, stop=49, alvo=None, capital=1e6, patrimonio=1e5, max_ativo=0.1, expo_ativo=20000).quantidade == 0


@pytest.mark.parametrize("k", [{"stop": 55}, {"stop": 0}, {"alvo": 40}, {"patrimonio": 0}, {"entrada": math.nan}])
def test_entradas_invalidas(k):
    with pytest.raises(ValueError):
        risk.size(**{**dict(entrada=50, stop=45, alvo=60, capital=1000, patrimonio=1000), **k})


# ------------------------------------------------------------------ carteira
def op(i, d, t, q, p, tx=0, fx=1.0, s="X"):
    return {"id": i, "data": d, "simbolo": s, "tipo": t, "quantidade": q, "preco": p, "taxas": tx, "cambio": fx}


def test_custo_medio_venda_provento_e_desdobramento():
    ops = [op(1, "2024-01-02", "COMPRA", 100, 10, 10), op(2, "2024-02-01", "COMPRA", 100, 20), op(3, "2024-03-01", "DESDOBRAMENTO", 2, 0), op(4, "2024-04-01", "VENDA", 100, 9, 5), op(5, "2024-05-01", "PROVENTO", 0, 30)]
    p = portfolio.positions(ops)["X"]
    assert p["q"] == 300 and p["custo"] / p["q"] == pytest.approx(7.525) and p["realizado"] == pytest.approx(900 - 5 - 752.5) and p["proventos"] == 30


def test_venda_maior_que_posicao_e_cambio_obrigatorio():
    with pytest.raises(portfolio.InvalidOperation):
        portfolio.positions([op(1, "2024-01-02", "COMPRA", 1, 10), op(2, "2024-01-03", "VENDA", 2, 10)])
    with pytest.raises(portfolio.InvalidOperation):
        portfolio.positions([op(1, "2024-01-02", "COMPRA", 1, 10, fx=None)], {"X": False})


def test_cota_ignora_aporte():
    idx = pd.bdate_range("2024-01-01", periods=5)
    c = pd.Series([10, 10, 11, 11, 11.0], idx)
    ops = [op(1, "2024-01-01", "COMPRA", 10, 10), op(2, "2024-01-04", "COMPRA", 1000, 11)]
    h = portfolio.history_curve(ops, {"X": c}, {"X": pd.Series(1.0, idx)}, {})
    assert h["cota"].iloc[-1] == pytest.approx(1.1) and h["valor"].iloc[-1] == pytest.approx(11110)


def test_preco_ausente_nao_vira_zero_e_simulacao():
    pos = portfolio.positions([op(1, "2024-01-02", "COMPRA", 10, 10), op(2, "2024-01-02", "COMPRA", 10, 10, s="Y")])
    info = {s: {"classe": "Ação", "moeda": "BRL", "exterior": False} for s in "XY"}
    df = portfolio.valued(pos, {"X": 12.0}, {"X": 1, "Y": 1}, info)
    t = portfolio.totals(df, pos)
    assert t["sem_preco"] == ["Y"] and t["valor"] == 120
    s = portfolio.simulate(df[df["simbolo"] == "X"], {"Z": (120.0, "ETF", True)})
    assert s.set_index("simbolo").loc["Z", "peso_depois"] == 0.5


@pytest.mark.parametrize("sid", ["A", "B"])
def test_entrada_sempre_dentro_da_regiao_mostrada(sid):
    n = 0
    for seed in range(12):
        t = quant.today(candles(500, seed=seed), sid, CFG[sid], CFG)
        if t["plano"]:
            p, n = t["plano"], n + 1
            assert p["zona"][0] <= p["entrada"] <= p["zona"][1] and p["stop"] < p["entrada"] < p["alvo1"] < p["alvo2"]
    assert n > 3
