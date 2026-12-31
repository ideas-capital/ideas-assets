"""Calculadora: tamanho de posição para um risco definido e comparador de renda fixa."""
import streamlit as st

from pwass.data import assets, history
from pwass.core import db
from pwass.engine import risk
from pwass.services import wallet
from pwass.ui import kit, renda_fixa, theme
from pwass.ui.kit import esc, money, num, pct

kit.header("Calculadora", "Tamanho de posição pelo risco e comparação de renda fixa")
if st.segmented_control("O que calcular", ["Posição", "Renda fixa"], default="Posição", label_visibility="collapsed") == "Renda fixa":
    renda_fixa.render()
    st.stop()
kit.source("O tamanho da posição sai do risco que você aceita, não da vontade de ganhar.")
pre = st.session_state.get("calc", {})
lim = {**risk.DEFAULT_LIMITS, **db.get_config("limites", {})}
tk = st.text_input("Ativo (opcional)", pre.get("ativo", ""), help="Preenche preço, moeda e o que você já tem na carteira.")
a = h = None
cur, fx, snap = "BRL", 1.0, None
if tk.strip():
    try:
        h = history.get(tk)
        a = h.asset
        cur = a.currency
        fx, fxs = wallet.fx_to_brl(cur)
        kit.source(f"{a.symbol}: {money(h.price, cur)} · {h.source_name} · {h.freshness[0]}" + (f" · câmbio {num(fx, 4)} ({fxs})" if cur != "BRL" else ""))
    except (assets.InvalidTicker, history.DataUnavailable) as e:
        st.warning(f"{e} Preencha os preços à mão.")
if wallet.operations():
    snap = wallet.snapshot(refresh=False)
tab = snap["tabela"] if snap else None
have = tab is not None and not tab.empty
pat0 = float(snap["totais"]["valor"]) if have else 0.0
ea = float(tab.loc[tab["simbolo"] == a.symbol, "valor_brl"].sum()) if have and a else 0.0
ec = float(tab.loc[tab["classe"] == a.cls_label, "valor_brl"].sum()) if have and a else 0.0
p0 = pre.get("entrada") if pre.get("ativo", "") == (a.symbol if a else "") and pre else (h.price if h else 0.0)
key = f"{a.symbol if a else 'x'}{pre.get('entrada', '')}"

c1, c2, c3 = st.columns(3, gap="large")
fmt = "%.2f" if not p0 or p0 >= 1 else "%.6f"
with c1:
    kit.section(f"Operação em {cur}")
    ent = st.number_input("Preço de entrada", min_value=0.0, value=float(round(p0 or 0, 6)), format=fmt, key="e" + key)
    stp = st.number_input("Stop", min_value=0.0, value=float(round(pre.get("stop", (p0 or 0) * 0.95), 6)) if p0 else 0.0, format=fmt, key="s" + key)
    alv = st.number_input("Alvo (0 = sem alvo)", min_value=0.0, value=float(round(pre.get("alvo", (p0 or 0) * 1.1), 6)) if p0 else 0.0, format=fmt, key="a" + key)
with c2:
    kit.section("Seu dinheiro, em reais")
    pat = st.number_input("Patrimônio total", min_value=0.0, value=round(max(pat0, float(db.get_config("patrimonio_total", 0.0))), 2), step=1000.0, help="Inclua tudo, até o que não está cadastrado na carteira. Fica só neste computador.")
    cap = st.number_input("Capital disponível agora", min_value=0.0, value=float(db.get_config("capital_disponivel", 0.0)), step=500.0)
    apo = st.number_input("Quanto pensa em aportar (0 = calcular)", min_value=0.0, value=0.0, step=500.0)
    xa = st.number_input("Já tenho neste ativo", min_value=0.0, value=round(ea, 2), key="xa" + key)
    xc = st.number_input("Já tenho nesta classe", min_value=0.0, value=round(ec, 2), key="xc" + key)
with c3:
    kit.section("Limites")
    r1 = st.number_input("Risco máximo por operação (% do patrimônio)", 0.05, 10.0, lim["risco_operacao"] * 100, 0.05)
    r2 = st.number_input("Máximo por ativo (%)", 1.0, 100.0, (lim["max_cripto"] if a and a.is_crypto else lim["max_ativo"]) * 100, 1.0, key="r2" + key)
    r3 = st.number_input("Máximo por classe (%)", 1.0, 100.0, (lim["max_cripto"] if a and a.is_crypto else lim["max_classe"]) * 100, 1.0, key="r3" + key)
    cen = st.selectbox("Cenário do stop", ["Normal", "Conservador: stop executado 2% pior", "Severo: stop executado 5% pior"])
    if st.button("Salvar como padrão"):
        n = {**lim, "risco_operacao": r1 / 100}
        n.update({"max_cripto": r2 / 100} if a and a.is_crypto else {"max_ativo": r2 / 100, "max_classe": r3 / 100})
        db.set_config("limites", n)
        db.set_config("patrimonio_total", pat)
        db.set_config("capital_disponivel", cap)
        st.success("Limites e valores salvos neste computador.")

step = 1e-6 if a and a.is_crypto else 1.0
cost = 0.0017 if a and a.is_crypto else 0.0013
if not (ent and stp and pat and cap):
    kit.empty("Preencha entrada, stop, patrimônio e capital disponível para ver o tamanho da posição.")
    st.stop()
kw = dict(entrada=ent, stop=stp, alvo=alv or None, capital=cap / fx, patrimonio=pat / fx, aporte=apo / fx if apo else None, risco_max=r1 / 100,
          expo_ativo=xa / fx, expo_classe=xc / fx, max_ativo=r2 / 100, max_classe=r3 / 100, custo=cost, passo=step)
stress = {"N": 0.0, "C": 0.02, "S": 0.05}
try:
    r = risk.size(**kw, estresse=stress[cen[0]])
except ValueError as e:
    st.error(str(e))
    st.stop()
b = lambda v: money(v * fx) if v is not None else "—"  # noqa: E731
kit.section("Resultado", f"limitado por: {r.limitante}")
kit.grid([("Quantidade", num(r.quantidade, 6 if step < 1 else 0), "unidades"), ("Valor da posição", b(r.valor), money(r.valor, cur) if cur != "BRL" else ""), ("Perda se o stop for acionado", b(-r.risco), f"{pct(r.perda_pct_patrimonio, 2, False)} do patrimônio"),
          ("Ganho no alvo", b(r.ganho), "já com custos"), ("Risco/retorno", f"{num(r.rr)}×" if r.rr is not None else "—", ""), ("Peso do ativo", pct(r.exposicao_ativo, 1, False), "depois da compra"), ("Peso da classe", pct(r.exposicao_classe, 1, False), "depois da compra")])
if r.avisos:
    kit.bullets(r.avisos, "warn")
kit.section("Se der errado", "mesma posição com execução pior do stop")
rows = []
for n, s in (("Stop executado no preço", 0.0), ("2% pior", 0.02), ("5% pior", 0.05), ("10% pior (gap forte)", 0.10)):
    out = max(stp - s * ent, 0)
    loss = r.quantidade * (ent * (1 + cost) - out * (1 - cost))
    x = risk.size(**kw, estresse=s)
    rows.append([n, b(-loss), pct(loss * fx / pat, 2, False), num(x.quantidade, 6 if step < 1 else 0)])
kit.html(theme.table([("Cenário", ""), ("Perda", "r"), ("% do patrimônio", "r"), ("Quantidade que manteria o risco", "r")], rows, scroll=False))
kit.source("Ativo mais volátil tem stop mais longe e, por isso, posição menor. Potencial de alta não aumenta o tamanho. " + f"Custo de {pct(cost, 2, False)} por lado, incluído em tudo.")
if a and st.button("Registrar esta compra na carteira"):
    st.session_state["nova_op"] = {"simbolo": a.symbol, "quantidade": r.quantidade, "preco": ent, "stop": stp, "alvo": alv or None}
    st.switch_page("paginas/carteira.py")
