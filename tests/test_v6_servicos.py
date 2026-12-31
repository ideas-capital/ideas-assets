"""Alertas, agendador, explicação, análise completa e telas sem internet."""
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from pwass.core import db
from pwass.core.paths import ROOT
from pwass.data import assets as A
from pwass.data import history
from pwass.services import alerts, analysis, explain, health, monitor, notify, scheduler, wallet
from pwass.ui.theme import num, pct
from tests.conftest import candles


def seed(sym="PETR4", cls="acao", mk="B3", cur="BRL", **k):
    a = A.Asset(sym, cls, mk, cur, f"{sym}.SA" if mk == "B3" else f"{sym}-USD", sym, sym if cls == "cripto" else "")
    A.save(a)
    d = candles(k.pop("n", 1200), freq="D" if cls == "cripto" else "B", **k)
    src = "binance" if cls == "cripto" else "yahoo"
    history.store(sym, "1d", d, src, {"fuso": a.tz}, True)
    return d


def test_analise_completa_offline_com_copia_local():
    seed()
    r = analysis.analyze("PETR4").data
    for k in ("decisao", "motivo", "saida", "riscos", "invalidacao", "plano", "A", "B", "justo", "pontuacao", "confiabilidade", "mtf", "estrutura"):
        assert k in r
    assert r["dados"]["fonte"] and r["dados"]["hora"] and r["dados"]["fuso"] and r["justo"]["disponivel"] is False
    assert db.one("SELECT COUNT(*) n FROM analises")["n"] == 1
    assert len(explain.narrative(r, num, pct)) >= 6


def test_mesmo_conjunto_mesma_resposta_e_historico_curto():
    seed()
    a, b = (analysis.analyze("PETR4", save=False).data for _ in range(2))
    assert a["decisao"] == b["decisao"] and a["pontuacao"] == b["pontuacao"]
    seed("NOVA3", n=100)
    r = analysis.analyze("NOVA3").data
    assert r["A"]["situacao"] == "SEM DADOS" and "COMPRA" not in r["decisao"].split(" ")[0]
    seed("ZERO3", n=20)
    with pytest.raises(history.DataUnavailable):
        analysis.analyze("ZERO3")


def test_cripto_sem_preco_justo():
    seed("BTC", "cripto", "CRIPTO", "USD", vol=0.03)
    r = analysis.analyze("BTC").data
    assert r["justo"]["tipo"] == "cripto" and not r["justo"]["disponivel"]


def test_parametro_mudado_invalida_a_validacao(monkeypatch):
    assert analysis.validation_status("acoes_br")["A"]["situacao"] != "NÃO TESTADA"
    cfg = analysis.quant.config()
    cfg["A"]["rsi_max"] = 99
    monkeypatch.setattr(analysis.quant, "config", lambda: cfg)
    assert analysis.validation_status("acoes_br")["A"]["situacao"] == "NÃO TESTADA"


# ------------------------------------------------------------------ alertas
def row(**k):
    return {"simbolo": "PETR4", "preco": 40.0, "fechamento": 40.0, "decisao": "AGUARDAR", "motivo": "m", "principal": "alta", "intermediaria": "alta", "A": "AGUARDAR", "B": "AGUARDAR", "textoA": "ta", "textoB": "tb", "rsi": 50,
            "ema20": 39, "ema50": 38, "sma50": 38, "sma200": 35, "suporte": {"min": 37, "max": 38}, "resistencia": {"min": 41, "max": 42}, "zona_justo": None, "vol_rel": 1.0, "candle": "2026-12-29", "criado": db.now(), **k}


def test_alerta_dispara_uma_vez_e_explica():
    alerts.create("PETR4", "preco_abaixo", 39, repetir=True)
    assert alerts.evaluate([row()]) == 0
    assert alerts.evaluate([row(preco=38.5, criado="a")]) == 1 and alerts.evaluate([row(preco=38.4, criado="b")]) == 0
    alerts.evaluate([row(preco=39.5, criado="c")])
    assert alerts.evaluate([row(preco=38.9, criado="d")]) == 1
    assert "38,90" in alerts.history(1)[0]["mensagem"] and "Tendência" in alerts.history(1)[0]["mensagem"]


def test_eventos_comparam_com_a_varredura_anterior():
    o = row()
    ck = lambda t, **k: alerts.check(t, None, row(**k), o)  # noqa: E731
    assert ck("rompe_resistencia", fechamento=42.5) and not ck("rompe_resistencia", fechamento=41.5)
    assert ck("perde_suporte", fechamento=36.9) and ck("cruza_curtas", ema20=37) and ck("muda_tendencia", principal="baixa") and ck("muda_avaliacao", decisao="COMPRA PARCIAL")
    assert "Não existe confirmação de entrada" in ck("estrategia", A="EM FORMAÇÃO")
    assert alerts.check("rompe_resistencia", None, row(fechamento=99), None) is None


def test_stop_da_carteira_avisa():
    seed()
    wallet.add("PETR4", "COMPRA", "2025-01-10", 10, 45, stop=41)
    assert alerts.evaluate([row()]) == 1 and "não envia ordens" in alerts.history(1)[0]["mensagem"]


def test_toast_escapa_conteudo():
    x = notify.toast_xml('<b>"x"', "a & b </text>")
    assert "<b>" not in x and "&amp;" in x and not notify.send("a", "b")


# ------------------------------------------------------------------ agendador
def test_quando_rodar():
    ut = lambda *a: datetime(*a, tzinfo=timezone.utc)  # noqa: E731
    d = scheduler.due_market
    assert d("Brasil", ut(2026, 12, 29, 14), 30, ut(2026, 12, 29, 14, 40)) and not d("Brasil", ut(2026, 12, 29, 14), 30, ut(2026, 12, 29, 14, 10))
    assert d("Brasil", ut(2026, 12, 29, 20, 50), 30, ut(2026, 12, 29, 22)) and not d("Brasil", ut(2026, 12, 29, 21, 40), 30, ut(2026, 12, 30, 3))
    assert not d("Brasil", ut(2026, 12, 25, 22), 30, ut(2026, 12, 27, 15)) and d("Cripto", ut(2026, 12, 27, 10), 60, ut(2026, 12, 27, 12))


def test_trava_impede_execucao_dupla():
    assert scheduler.acquire("t", 60, "a") and not scheduler.acquire("t", 60, "b") and scheduler.acquire("t", 60, "a")
    scheduler.release("t", "a")
    assert scheduler.acquire("t", 60, "b")


def test_varredura_com_fontes_fora_nao_quebra():
    seed()
    ok, msg = scheduler.run("radar_Brasil")
    assert ok and msg.startswith("1 de 19")
    r = monitor.results()
    assert len(r) == 1 and r[0]["simbolo"] == "PETR4"
    assert scheduler.run("manutencao")[0]


# ------------------------------------------------------------------ carteira e IA
def test_carteira_valida_antes_de_gravar():
    seed()
    wallet.add("PETR4", "COMPRA", "2025-01-10", 10, 40)
    with pytest.raises(Exception, match="maior que a posição"):
        wallet.add("PETR4", "VENDA", "2025-02-10", 11, 45)
    with pytest.raises(Exception, match="futuro"):
        wallet.add("PETR4", "COMPRA", (pd.Timestamp.today() + timedelta(days=3)).date(), 1, 1)
    wallet.add("PETR4", "VENDA", "2025-02-10", 10, 45)
    with pytest.raises(Exception, match="maior que a posição"):
        wallet.remove(1)
    assert len(wallet.operations()) == 2


def test_desdobramento_da_fonte_ajusta_a_posicao():
    d = seed()
    d.iloc[-5, d.columns.get_loc("Splits")] = 2.0
    history.store("PETR4", "1d", d, "yahoo", {}, True)
    wallet.add("PETR4", "COMPRA", f"{d.index[-50]:%Y-%m-%d}", 10, 40)
    assert wallet.open_positions()["PETR4"]["q"] == 20
    wallet.add("PETR4", "DESDOBRAMENTO", f"{d.index[-5]:%Y-%m-%d}", 2, 0)
    assert wallet.open_positions()["PETR4"]["q"] == 20  # lançado à mão não conta duas vezes


def test_ia_numero_inventado_e_apontado_e_carteira_nao_vaza():
    seed()
    wallet.add("PETR4", "COMPRA", "2025-01-10", 777, 41.23, stop=33.21)
    d = analysis.analyze("PETR4").data
    p = explain.payload(d)
    assert "777" not in str(p) and "33.21" not in str(p) and "33,21" not in str(p)
    assert explain.invented(f"Preço {num(d['preco'])}, RSI {d['indicadores']['rsi']:.0f}.", p) == []
    assert explain.invented("chance de 87,3% de subir até 1.234,56", p) == ["87,3", "1.234,56"]
    assert explain.options() == []


def test_painel_de_saude_com_tudo_fora():
    r = health.test_all()
    assert len(r) == 13 and "ok" not in r.values() and all(x["erro"] for x in health.panel() if x["estado"] == "falha")


# ------------------------------------------------------------------ telas
def page(name, state=None):
    from streamlit.testing.v1 import AppTest
    src = (f"import sys\nsys.path.insert(0,{str(ROOT)!r})\nfrom pwass.ui import theme\ntheme.inject()\n"
           f"exec(compile(open({str(ROOT / 'paginas' / name)!r},encoding='utf-8').read(),{name!r},'exec'))")
    at = AppTest.from_string(src, default_timeout=120)
    for k, v in (state or {}).items():
        at.session_state[k] = v
    return at.run()


PAGES = ["painel.py", "plano.py", "analisar.py", "oportunidades.py", "laboratorio.py", "carteira.py", "calculadora.py", "historico.py", "configuracoes.py"]


@pytest.mark.parametrize("name", PAGES)
def test_tela_abre_sem_internet_e_sem_dados(name):
    at = page(name)
    assert not at.exception, [e.value for e in at.exception]


@pytest.mark.parametrize("name", PAGES)
def test_tela_abre_sem_internet_com_copia_local(name):
    d = seed()
    seed("IVVB11", "etf", seed=9)
    wallet.add("PETR4", "COMPRA", f"{d.index[-300]:%Y-%m-%d}", 100, 40, stop=30)
    wallet.add("IVVB11", "COMPRA", f"{d.index[-200]:%Y-%m-%d}", 10, 50)
    monitor.scan(["PETR4", "IVVB11"])
    at = page(name)
    assert not at.exception, [e.value for e in at.exception]


def test_calculadora_na_tela():
    at = page("calculadora.py", {"calc": {"ativo": "", "entrada": 50.0, "stop": 45.0, "alvo": 65.0}})
    ni = {n.label: n for n in at.number_input}
    ni["Patrimônio total"].set_value(100000.0)
    ni["Capital disponível agora"].set_value(50000.0)
    at.run()
    assert not at.exception and any("Quantidade" in h.proto.body for h in at.get("html"))
