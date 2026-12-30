"""Resumo visual em cinco frentes. Cada barra é "quantos testes simples passaram", com os testes à vista.

Não é nota de compra e não entra na decisão. Teste sem dado sai da conta; nada é presumido.
"""
from __future__ import annotations

from datetime import date


def _t(name: str, ok: bool | None) -> dict:
    return {"teste": name, "ok": None if ok is None else bool(ok)}


def _cmp(a, b, fn) -> bool | None:
    return None if a is None or b is None else fn(a, b)


def _gt(a, b):
    return a > b


def _lt(a, b):
    return a < b


def _pack(name: str, tests: list[dict], note: str = "") -> dict:
    v = [t for t in tests if t["ok"] is not None]
    ok = sum(t["ok"] for t in v)
    lab = "sem dado" if not v else "forte" if ok / len(v) >= 0.67 else "médio" if ok / len(v) >= 0.34 else "fraco"
    return {"nome": name, "ok": ok, "de": len(v), "rotulo": lab, "nota": note, "testes": tests}


def build(d: dict) -> list[dict]:
    """`d`: dados de uma análise de empresa (services.analysis)."""
    f, i = d.get("justo") or {}, d["indicadores"]
    x, e = f.get("indicadores") or {}, d.get("expectativas") or {}
    pr = {p["nome"]: p["valor"] for p in f.get("premissas") or []}
    rf, infl, pl = pr.get("Juro livre de risco"), pr.get("Inflação de longo prazo"), x.get("pl")
    years = e.get("anos") or [{}, {}]
    value = [_t("Preço abaixo do valor justo base", _cmp(f.get("margem"), 0, _gt)), _t("P/L menor que o dos pares", _cmp(pl, (f.get("pares") or {}).get("pl"), _lt)),
             _t("Lucro ÷ preço rende mais que o juro livre de risco", _cmp(1 / pl if pl else None, rf, _gt))]
    few = e.get("direcao") in (None, "sem dado", "poucos analistas")
    grow = [_t("Receita cresceu acima da inflação (5 anos)", _cmp(x.get("cresc_receita"), infl, _gt)), _t("Lucro cresceu acima da inflação (5 anos)", _cmp(x.get("cresc_lucro"), infl, _gt)),
            _t("Analistas esperam lucro maior no próximo ano", None if few else _cmp(years[1].get("lpa"), years[0].get("lpa"), _gt)),
            _t("Estimativas não estão sendo cortadas", None if few else e["direcao"] != "caindo")]
    s = f.get("saude") or {}
    health = [_t("Passa em 2/3 dos testes de Piotroski", s["pontos"] / s["de"] >= 2 / 3 if s.get("de") else None), _t("Retorno sobre o patrimônio acima de 10%", _cmp(x.get("roe"), 0.10, _gt))]
    if not f.get("financeira"):
        health += [_t("Dívida líquida menor que 3× o EBITDA", _cmp(x.get("dl_ebitda"), 3, _lt)), _t("Gera caixa livre", _cmp(x.get("fcf"), 0, _gt)),
                   _t("Ativo circulante cobre o passivo circulante", _cmp(x.get("liquidez"), 1, _gt))]
    div, note, y = f.get("div_anual"), "", date.today().year
    pays = [] if div is None else [div.get(str(y - k), 0) for k in range(1, 6)]
    if any(pays):
        dv = [_t("Pagou em todos os últimos 5 anos", all(p > 0 for p in pays)), _t("Não cortou no último ano completo", pays[0] >= pays[1] * 0.98), _t("Paga menos de 80% do lucro", _cmp(x.get("payout"), 0.8, _lt))]
    else:
        dv, note = [], "" if div is None else "Não paga dividendos. Não é defeito: muita empresa reinveste o lucro."
    mom = [_t("Tendência semanal de alta", d["mtf"]["principal"] == "alta"), _t("Tendência diária de alta", d["mtf"]["intermediaria"] == "alta"),
           _t("Acima da média de 200 dias", _cmp(d["preco"], i.get("sma200"), _gt)), _t("Subiu em 12 meses", _cmp(d["retornos"].get("12 meses"), 0, _gt))]
    return [_pack("Valor", value), _pack("Crescimento", grow), _pack("Saúde", health), _pack("Dividendos", dv, note), _pack("Momento", mom)]
