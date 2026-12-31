"""Tela do comparador de renda fixa (dentro da Calculadora)."""
from datetime import date

import streamlit as st

from pwass.data import macro
from pwass.data.base import ProviderError
from pwass.engine import rendafixa as R
from pwass.ui import kit, theme
from pwass.ui.kit import esc, money, num, pct

TIPOS = {"% do CDI": ("cdi", 1.0), "Prefixado": ("pre", 0.13), "IPCA +": ("ipca", 0.07)}


def _try(fn):
    try:
        return fn()
    except (ProviderError, ValueError, KeyError, OSError):
        return None


def _oferta(nome: str, pct_cdi: float) -> tuple[str, float]:
    t = st.selectbox(f"{nome}: como rende", list(TIPOS), key=f"rf_t_{nome}")
    k, d = TIPOS[t]
    return k, st.number_input(f"{nome}: taxa (%)", 0.0, 300.0, (pct_cdi if k == "cdi" else d) * 100, 1.0 if k == "cdi" else 0.1, key=f"rf_x_{nome}_{k}") / 100


def render() -> None:
    with st.spinner("Buscando as taxas de hoje"):
        br, td, us = _try(macro.brazil), _try(macro.rates_br), _try(macro.us_yields)
    v = lambda k: ((br[0].get(k) or {}).get("valor") if br else None) or 0.0  # noqa: E731
    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        kit.section("Seu dinheiro")
        valor = st.number_input("Valor a aplicar (R$)", 0.0, None, 10000.0, 1000.0)
        meses = int(st.number_input("Por quantos meses", 1, 480, 24, 1))
    with c2:
        kit.section("Ofertas que você tem", "copie do seu banco")
        cdb = _oferta("CDB", 1.0)
        lci = _oferta("LCI/LCA", 0.9)
        old = st.checkbox("LCI/LCA emitida até 31/12/2026", False, help="Emitida e paga até essa data: isenta até vencer. Depois: 5% de IR.")
    with c3:
        kit.section("Cenário médio no prazo", "hipótese sua, não previsão")
        cdi = st.number_input("CDI (% ao ano)", 0.0, 100.0, float(v("cdi")), 0.25) / 100
        ipca = st.number_input("Inflação (% ao ano)", 0.0, 100.0, float(v("focus_ipca")), 0.25) / 100
        dol = st.number_input("Dólar (% ao ano)", -50.0, 100.0, 0.0, 1.0, help="0 = dólar parado. O resultado do Treasury depende quase todo deste número.") / 100
        spr = st.number_input("Custo do câmbio na corretora (%)", 0.0, 10.0, 1.0, 0.1) / 100
    if not (cdi and valor):
        kit.empty("Preencha o valor e o CDI para comparar. As taxas de hoje não puderam ser buscadas." if not cdi else "Preencha o valor para comparar.")
        return
    cen, tit = R.Cenario(cdi, ipca, dol, spr), td[0]["titulos"] if td else []
    y = min(us[0]["taxas"], key=lambda t: abs(float(t) - meses / 12)) if us else None
    usr = us[0]["taxas"][y] / 100 if us else None
    go = lambda c: R.comparar(valor, meses, c, cdb, lci, tit, usr, date.today(), old)  # noqa: E731
    rows = go(cen)
    kit.section("Quanto sobra no bolso", f"{money(valor)} por {meses} meses, já sem imposto e custos")
    kit.html(theme.table([("Opção", ""), ("Você recebe", "r"), ("Ganho líquido", "r"), ("Ao ano", "r"), ("Acima da inflação", "r"), ("Imposto", "r"), ("Custos", "r"), ("Garantia", ""), ("Resgate", "w")],
                         [[f"<b>{esc(r['nome'])}</b><br><span style='color:var(--muted);font-size:.78rem'>{esc(r['oferta'])}</span>"]
                          + ([money(r["liquido"]), money(r["ganho"]), pct(r["ano"], 2, False), theme.colored_pct(r["real"], 2), money(r["imposto"]), money(r["custos"])] if r["liquido"] is not None else ["—"] * 6)
                          + [esc(r["garantia"]), esc(r["liquidez"])] for r in rows]))
    kit.source("Ordem pelo valor final neste cenário. Não é ordem de recomendação: garantia, resgate e risco são diferentes.")
    warn = [f"{r['nome']}: {r['aviso'][0].lower() + r['aviso'][1:]}" for r in rows if r["aviso"]]
    if warn:
        kit.bullets(warn, "warn")
    N = {r["nome"]: r for r in rows}
    eq = []
    if N["LCI/LCA"]["liquido"] is not None and (p := R.cdb_equivalente(meses, cen, N["LCI/LCA"]["liquido"] / valor)) is not None:
        eq.append(("Para empatar com esta LCI/LCA, o CDB precisa pagar", f"{num(p * 100, 1)}% do CDI"))
    if usr is not None and (d := R.dolar_empate(valor, meses, cen, usr, N["CDB"]["liquido"])) is not None:
        eq.append(("Para o Treasury empatar com este CDB, o dólar precisa variar", f"{pct(d, 1)} ao ano"))
    if eq:
        kit.section("Pontos de empate")
        kit.rows(eq)
    kit.section("E se o cenário mudar", "valor final líquido, levando até o fim do prazo")
    S = [("CDI 3 pontos menor", R.Cenario(max(cdi - 0.03, 0), ipca, dol, spr)), ("CDI 2 pontos maior", R.Cenario(cdi + 0.02, ipca, dol, spr)),
         ("Inflação 3 pontos maior", R.Cenario(cdi, ipca + 0.03, dol, spr)), ("Dólar +10% ao ano", R.Cenario(cdi, ipca, 0.10, spr)), ("Dólar −10% ao ano", R.Cenario(cdi, ipca, -0.10, spr))]
    T = [{r["nome"]: r["liquido"] for r in go(c)} for _, c in S]
    kit.html(theme.table([("Opção", ""), ("Seu cenário", "r")] + [(n, "r") for n, _ in S],
                         [[f"<b>{esc(r['nome'])}</b>", money(r["liquido"], d=0)] + [money(t[r["nome"]], d=0) for t in T] for r in rows if r["liquido"] is not None]))
    miss = [n for n, x in (("Tesouro Direto", tit), ("Treasury", us)) if not x]
    dt = lambda s: f"{s[8:]}/{s[5:7]}/{s[:4]}"  # noqa: E731
    src = ([f"CDI de {dt(br[0]['cdi']['data'])} (Banco Central)"] if br and br[0].get("cdi") else []) + ([f"Tesouro Direto de {dt(td[0]['data'])}"] if td else []) \
        + ([f"Treasury de {num(float(y), 0) + ' ano(s)' if float(y) >= 1 else '3 meses'} de {dt(us[0]['data'])} (FRED)"] if us else [])
    kit.source("Taxas: " + (" · ".join(src) or "digitadas por você") + "." + (f" Sem taxa agora: {', '.join(miss)}." if miss else ""))
    kit.source("Regras conferidas em 31/12/2026: IR regressivo de 22,5% a 15%; LCI/LCA nova paga 5%; Tesouro paga 0,20% ao ano de custódia (Selic isento até R$ 10 mil); exterior paga 15% sobre o ganho, câmbio incluído, "
               "mais IOF de 1,1% na ida e 0,38% na volta. Simplificado: o imposto do exterior é cobrado no fim, não ano a ano, e ETF de Treasury pode ter retenção nos EUA. Confirme com um contador.")
