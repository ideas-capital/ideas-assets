"""Banco, qualidade, provedores, fallback, offline, CVM e identificação de ativos."""
import sqlite3
import threading
from datetime import datetime, timezone

import pandas as pd
import pytest

from pwass.core import db, log, secrets
from pwass.data import assets as A
from pwass.data import base, calendar, cvm, history, macro, quality, quotes
from tests.conftest import candles

CAT = {"PETR4": {"nome": "Petrobras", "tipo": "stock"}, "HGLG11": {"tipo": "fii"}, "IVVB11": {"tipo": "etf"}, "TAEE11": {"tipo": "unit"}, "AAPL34": {"tipo": "bdr"}}


# ------------------------------------------------------------------ banco
def test_migracao_idempotente_e_chave_unica():
    assert db.migrate() == db.migrate() == len(db.MIGRATIONS)
    history.store("X", "1d", candles(5), "yahoo", {}, False)
    history.store("X", "1d", candles(5), "yahoo", {}, False)
    assert db.one("SELECT COUNT(*) n FROM precos")["n"] == 5


def test_backup_e_restauracao(tmp_path):
    db.set_config("a", 1)
    f = db.backup()
    db.set_config("a", 2)
    safety = db.restore(f)
    assert db.get_config("a") == 1 and safety.exists()
    db.restore(safety)
    assert db.get_config("a") == 2


def test_restauracao_recusa_arquivo_errado(tmp_path):
    bad = tmp_path / "x.db"
    bad.write_bytes(b"nao sou um banco" * 100)
    with pytest.raises(db.BancoInvalido):
        db.restore(bad)
    other = tmp_path / "y.db"
    sqlite3.connect(other).execute("CREATE TABLE t(a)").connection.commit()
    with pytest.raises(db.BancoInvalido):
        db.restore(other)


def test_erro_desfaz_transacao():
    with pytest.raises(RuntimeError), db.connect() as con:
        con.execute("INSERT INTO config VALUES('k','1')")
        raise RuntimeError
    assert db.get_config("k") is None


def test_chaves_nao_aparecem_no_log():
    for s in ("url?token=abc123&x=1", "Authorization: Bearer abc123", "sk-or-v1-abc123abc", '{"api_key": "abc123"}', "AIzaabc123abc123"):
        assert "abc123" not in log.redact(s)


def test_credencial_salva_so_em_arquivo_local():
    secrets.save("BRAPI_TOKEN", 'a"b\\c')
    assert secrets.get("BRAPI_TOKEN") == 'a"b\\c'
    secrets.save("BRAPI_TOKEN", "")
    assert secrets.get("BRAPI_TOKEN") is None
    with pytest.raises(ValueError):
        secrets.save("OUTRA", "x")


# ------------------------------------------------------------------ ativos
@pytest.mark.parametrize("txt,sym,cls,mk", [("petr4", "PETR4", "acao", "B3"), ("PETR4.SA", "PETR4", "acao", "B3"), ("BTC", "BTC", "cripto", "CRIPTO"), ("eth-usd", "ETH", "cripto", "CRIPTO"), ("BTCUSDT", "BTC", "cripto", "CRIPTO"),
                                            ("HGLG11", "HGLG11", "fii", "B3"), ("IVVB11", "IVVB11", "etf", "B3"), ("TAEE11", "TAEE11", "acao", "B3"), ("AAPL34", "AAPL34", "bdr", "B3"), ("AAPL", "AAPL", "acao", "EUA"),
                                            ("BRK-B", "BRK-B", "acao", "EUA"), ("US:BTC", "US:BTC", "acao", "EUA"), ("^BVSP", "^BVSP", "indice", "B3")])
def test_identifica_ativo(txt, sym, cls, mk):
    a = A.resolve(txt, CAT)
    assert (a.symbol, a.cls, a.market) == (sym, cls, mk)


@pytest.mark.parametrize("bad", ["", "  ", "<script>", "PETR4;DROP", "../x", "A" * 30])
def test_recusa_ticker_invalido(bad):
    with pytest.raises(A.InvalidTicker):
        A.resolve(bad, CAT)


# ------------------------------------------------------------------ qualidade
def test_limpa_duplicado_futuro_e_incoerente():
    d = candles(300)
    bad = pd.concat([d, d.iloc[[10]], d.iloc[[5]].set_axis([pd.Timestamp.today() + pd.Timedelta(days=30)])])
    bad.iloc[20, bad.columns.get_loc("High")] = 0.01
    bad.iloc[30, bad.columns.get_loc("Close")] = float("nan")
    out, fixed = quality.clean(bad)
    assert len(fixed) == 4 and len(out) == 299 and out.index.is_unique and out.index.is_monotonic_increasing
    assert (out["High"] >= out[["Open", "Close"]].max(axis=1)).all() and (out["Low"] <= out[["Open", "Close"]].min(axis=1)).all()


def test_nota_cai_com_problemas():
    a = A.resolve("PETR4", CAT)
    ok = quality.assess(candles(900), a)
    assert ok.score == 100
    assert quality.assess(candles(100), a).score <= 65
    old = quality.assess(candles(900, end=pd.Timestamp.today().normalize() - pd.Timedelta(days=30)), a)
    assert old.stale_days >= 5 and old.score < 60
    thin = candles(900)
    thin["Volume"] = 100.0
    assert quality.assess(thin, a).low_liquidity
    jump = candles(900)
    jump.iloc[-50:, :4] *= 0.5
    assert any("salto" in i for i in quality.assess(jump, a).issues)
    jump.iloc[-50, jump.columns.get_loc("Splits")] = 2.0
    assert not any("salto" in i for i in quality.assess(jump, a).issues)


# ------------------------------------------------------------------ provedores e fallback
class Fake(base.Provider):
    def __init__(self, pid, df=None, err=None, meta=None):
        self.id = self.name = pid
        super().__init__()
        self.df, self.err, self.meta, self.calls = df, err, meta or {}, 0

    def supports(self, a, tf):
        return True

    def bars(self, a, tf, start=None):
        def run():
            self.calls += 1
            if self.err:
                raise self.err
            return self.df if start is None else self.df[self.df.index >= start]
        return self.call(run), {"moeda": "BRL", "fuso": "America/Sao_Paulo", "nome": "Teste", **self.meta}


@pytest.fixture
def fonte(monkeypatch):
    def use(*ps):
        monkeypatch.setattr(history, "providers_for", lambda a, tf: list(ps))
        for p in ps:
            monkeypatch.setitem(quotes.QUOTE, p.id, p)
        monkeypatch.setattr(A, "resolve", lambda t, catalog=None: A.Asset(t.upper(), "acao", "B3", "BRL", t))
    return use


def test_usa_banco_sem_repetir_requisicao(fonte):
    p = Fake("p1", candles(400))
    fonte(p)
    h = history.get("TEST3")
    assert history.get("TEST3").price == h.price and p.calls == 1 and h.quality.score == 90


def test_requisicoes_simultaneas_viram_uma(fonte):
    p = Fake("p1", candles(400))
    fonte(p)
    ts = [threading.Thread(target=history.get, args=("TEST3",)) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert p.calls == 1


def test_fallback_quando_principal_cai(fonte):
    a, b = Fake("p1", err=base.ProviderError("fora")), Fake("p2", candles(400))
    fonte(a, b)
    h = history.get("TEST3")
    assert h.source == "p2" and "indisponível" in h.notes[0]


def test_reserva_completa_o_fim_e_avisa(fonte):
    d = candles(400)
    a, b = Fake("p1", d.iloc[:-3]), Fake("p2", d.iloc[-60:], meta={"curto": True})
    fonte(a, b)
    history.get("TEST3")
    a.err = base.ProviderError("fora")
    h = history.get("TEST3", force=True)
    assert len(h.df) == 400 and "3 candle" in h.notes[0]
    assert set(history.load("TEST3", "1d")["Fonte"].iloc[-4:]) == {"p1", "p2"}  # a origem de cada candle fica gravada


def test_nao_mistura_fontes_com_escala_diferente(fonte):
    d = candles(400)
    other = d.iloc[-60:].copy()
    other[["Open", "High", "Low", "Close"]] *= 1.10
    a, b = Fake("p1", d.iloc[:-3]), Fake("p2", other, meta={"curto": True})
    fonte(a, b)
    history.get("TEST3")
    a.err = base.ProviderError("fora")
    h = history.get("TEST3", force=True)
    assert h.offline and len(h.df) == 397 and "não foram misturados" in h.notes[0]


def test_desdobramento_refaz_o_historico(fonte):
    d = candles(400)
    p = Fake("p1", d)
    fonte(p)
    before = history.get("TEST3").df["Close"].iloc[0]
    n = d.copy()
    n[["Open", "High", "Low", "Close"]] /= 2
    n.iloc[-2, n.columns.get_loc("Splits")] = 2.0
    p.df = n
    assert history.get("TEST3", force=True).df["Close"].iloc[0] == pytest.approx(before / 2)


def test_offline_usa_copia_local_e_sem_copia_explica(fonte):
    p = Fake("p1", candles(400))
    fonte(p)
    history.get("TEST3")
    p.err = base.ProviderError("sem conexão")
    h = history.get("TEST3", force=True)
    assert h.offline and h.freshness[0].startswith("Offline")
    with pytest.raises(history.DataUnavailable):
        history.get("NOVO3")


def test_disjuntor_pausa_depois_de_tres_falhas():
    p = Fake("p1", err=base.ProviderError("fora"))
    a = A.Asset("X", "acao", "B3", "BRL", "X")
    for _ in range(3):
        with pytest.raises(base.ProviderError):
            p.bars(a, "1d")
    n = p.calls
    with pytest.raises(base.ProviderError, match="pausa"):
        p.bars(a, "1d")
    assert p.calls == n and not p.available()


def test_ativo_inexistente_nao_conta_como_falha():
    p = Fake("p1", err=base.NotFound("não existe"))
    with pytest.raises(base.NotFound):
        p.bars(None, "1d")
    assert db.one("SELECT falhas FROM provedores")["falhas"] == 0


def test_divergencia_registrada(monkeypatch, fonte):
    d = candles(400, end=quotes.recent_session())
    fonte(Fake("p1", d))
    h = history.get("PETR4")
    c = float(d["Close"].iloc[-1])
    monkeypatch.setattr(quotes.B3P, "day", lambda x: {"PETR4": [c, c, c, c * 1.02, 1]})
    r = history.crosscheck(h)
    assert r[0]["ok"] is False and db.one("SELECT COUNT(*) n FROM divergencias")["n"] == 1


def test_candle_provisorio_do_yahoo_e_detectado():
    d = candles(60)
    day = d.index[-1]
    assert not quotes.needs_rebuild(d, day)
    d.loc[day, ["Open", "High", "Low", "Close", "Volume"]] = [10, 10, 10, 10, 0]
    assert quotes.needs_rebuild(d, day) and quotes.needs_rebuild(d.iloc[:-1], day)


def test_dado_atrasado_nao_e_tempo_real(monkeypatch, fonte):
    fonte(Fake("yahoo", candles(400)))
    h = history.get("TEST3")
    monkeypatch.setattr(calendar, "is_open", lambda *a: True)
    assert "Atrasado" in h.freshness[0]


def test_calendario():
    ut = lambda *a: datetime(*a, tzinfo=timezone.utc)  # noqa: E731
    assert calendar.is_open("B3", ut(2026, 12, 29, 15)) and not calendar.is_open("B3", ut(2026, 12, 27, 15)) and calendar.is_open("CRIPTO")
    day = pd.Timestamp("2026-12-29")
    assert calendar.last_bar_partial("B3", "America/Sao_Paulo", day, ut(2026, 12, 29, 20))
    assert not calendar.last_bar_partial("B3", "America/Sao_Paulo", day, ut(2026, 12, 29, 22))


def test_semana_fecha_so_na_virada():
    assert history._period_open(pd.Timestamp("2020-01-08"), "W-FRI", False) is False
    assert history._period_open(pd.Timestamp.now().normalize(), "ME", True) is True


def test_cotahist_layout_oficial():
    p = lambda v: f"{round(v * 100):013d}"  # noqa: E731
    ln = "01" + "20261228" + "02" + f"{'PETR4':<12}" + "010" + " " * 29
    ln += p(41.04) + p(41.69) + p(40.91) + p(41.30) + p(41.63) + " " * 26 + "0" * 5 + f"{48807000:018d}" + "0" * 18 + "0" * 13 + "0" + "0" * 8
    ln = ln.ljust(210) + f"{1:07d}"
    assert quotes.parse_cotahist(ln)["PETR4"] == [41.04, 41.69, 40.91, 41.63, 48807000]


# ------------------------------------------------------------------ CVM
def _row(ini, fim, conta, v):
    return {"ini": ini, "fim": fim, "conta": conta, "valor": v}


def test_ultimos_12_meses():
    rows = [_row("2025-01-01", "2025-12-31", "receita", 400), _row("2025-01-01", "2025-12-31", "lucro", 40),
            _row("2026-01-01", "2026-09-30", "receita", 330), _row("2026-01-01", "2026-09-30", "lucro", 36), _row("2026-07-01", "2026-09-30", "receita", 110),
            _row("2025-01-01", "2025-09-30", "receita", 300), _row("2025-01-01", "2025-09-30", "lucro", 30), _row("", "2026-09-30", "ativo", 999), _row("", "2025-12-31", "ativo", 900)]
    o = cvm.organize(rows)
    assert o["ttm"] == {"receita": 430, "lucro": 46} and o["balanco"]["ativo"] == 999 and f"{o['ref']:%Y-%m-%d}" == "2026-09-30"


def test_acoes_em_milhares_sao_corrigidas():
    assert cvm._shares({"acoes": 4_072_366, "pl": 188.9e9}) == 4_072_366_000
    assert cvm._shares({"acoes": 12_888_732_761, "pl": 417.6e9}) == 12_888_732_761


def test_unit_e_lucro_incoerente():
    assert cvm.unit_factor("1 ON / 2 PN") == 3 and cvm.unit_factor("") == 0
    assert cvm.net_income({"lucro": 100, "lucro_ctrl": 95}) == 95 and cvm.net_income({"lucro": 100, "lucro_ctrl": 10}) == 100


def test_bcb_304_vazio_e_contornado(monkeypatch):
    from pwass.data import brasil

    class R:
        def __init__(s, code, js):
            s.status_code, s.content, s._j = code, b"x" if js else b"", js

        def json(s):
            return s._j
    monkeypatch.setattr(brasil, "_get", lambda url, *a, **k: R(304, None) if url.endswith("/1") else R(200, [{"data": "01/12/2026", "valor": "13.5"}, {"data": "02/12/2026", "valor": "13.75"}]))
    s = brasil.sgs(432, last=1)
    assert len(s) == 1 and s.iloc[0] == 13.75


def test_macro_usa_copia_vencida_quando_cai():
    db.cache_put("k", {"v": 1}, "x")
    db.execute("UPDATE cache SET criado='2020-01-01T00:00:00+00:00'")
    v, _, old = macro.cached("k", 1, lambda: 1 / 0, "x")
    assert v == {"v": 1} and old
