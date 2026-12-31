"""v6.3: resumo sob pedido. Curto, com fonte e hora, e sem nada da carteira."""
from datetime import date, timedelta

from pwass.core import db
from pwass.services import briefing, monitor, wallet
from tests.test_v6_servicos import seed


def _lista(*s):
    monitor.watchlist()
    db.execute("DELETE FROM monitor")
    for x in s:
        db.execute("INSERT INTO monitor VALUES(?,?,?)", (x, "Brasil", "x"))


def test_resumo_mostra_leitura_data_e_o_que_falhou():
    seed("PETR4")
    _lista("PETR4", "VALE3")
    t = briefing.build(["Brasil"])
    assert "PETR4" in t and "VALE3" in t.split("Falharam")[1] and "Gerado em" in t
    assert "Taxas" in t and "sem dado" in t  # sem rede: ausente aparece como ausente
    assert len(t) < 6000


def test_resumo_nunca_leva_a_carteira():
    d = seed("PETR4")
    seed("WEGE3", seed=5)
    _lista("PETR4")
    wallet.add("WEGE3", "COMPRA", f"{d.index[-50]:%Y-%m-%d}", 777, 40)
    t = briefing.build(["Brasil"])
    assert "WEGE3" not in t and "777" not in t


def test_ativo_pedido_traz_detalhe_e_nao_varre_a_lista():
    seed("PETR4")
    _lista("VALE3")
    t = briefing.build([], ["petr4", "NAOEXISTE9"])
    assert "Stop" in t and "Riscos" in t and "NAOEXISTE9" in t and "VALE3" not in t


def test_balanco_proximo_entra(monkeypatch):
    from pwass.data import earnings
    seed("PETR4")
    _lista("PETR4")
    d = date.today() + timedelta(days=2)
    monkeypatch.setattr(earnings, "_yahoo", lambda a: {"datas": [str(d)], "estimada": False, "fonte": "x"})
    assert f"{d:%d/%m/%Y}" in briefing.build(["Brasil"]).split("Próximos balanços")[1]
