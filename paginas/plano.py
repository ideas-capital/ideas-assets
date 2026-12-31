"""Plano: alocação-alvo, reserva, próximo aporte, metas e estresse. É a tela que decide para onde vai o dinheiro novo."""
from datetime import date, datetime, timezone

import streamlit as st

from pwass.core import db
from pwass.data import assets
from pwass.engine import plan
from pwass.services import plano
from pwass.ui import kit, theme
from pwass.ui.kit import badge, esc, money, num, pct

EST = {"na faixa": "ok", "acima": "warn", "abaixo": "warn"}
kit.header("Plano", "Para onde vai cada aporte, sem depender de sinal de mercado")
P = plano.current()
with st.spinner("Somando a carteira"):
    S = plano.situation()
tabs = st.tabs(["Próximo aporte", "Meu plano", "Reserva e saldos", "Metas", "E se der errado"], default="Próximo aporte" if P else "Meu plano")


def classes(rows: list[dict], when: str = "Hoje") -> None:
    kit.html(theme.table([("Classe", ""), (when, "r"), ("Alvo", "r"), ("Situação", ""), ("Valor", "r")],
                         [[esc(r["classe"]), pct(r["peso"], 0, False), pct(r["alvo"], 0, False), badge(r["estado"], EST[r["estado"]]), money(r["valor"], d=0)] for r in rows], scroll=False))


with tabs[0]:
    if not P:
        kit.empty("Defina os percentuais na aba Meu plano. Depois disso, esta aba divide cada aporte.")
    else:
        v = st.number_input("Quanto você vai aportar (R$)", min_value=0.0, value=float(P["aporte_mensal"]), step=100.0)
        if S["sem_preco"]:
            st.warning(f"Sem preço agora: {', '.join(S['sem_preco'])}. Esses ativos ficaram fora da conta.")
        if v > 0:
            r = plano.contribution(v, S)
            if r["reserva"]:
                kit.grid([("Primeiro, a reserva", money(r["reserva"]), f"{money(S['reserva'])} guardados de {money(P['reserva_meta'])}")])
            if r["destinos"]:
                kit.section("Depois, os investimentos" if r["reserva"] else "Divisão do aporte")
                kit.html(theme.table([("Classe", ""), ("Aporte", "r"), ("Onde", ""), ("Por quê", "w")],
                                     [[f"<b>{esc(x['classe'])}</b>", f"<b>{money(x['valor'])}</b>", esc(x["ativo"] or ("Compare em Calculadora" if "Renda fixa" in x["classe"] else "Escolha em Meu plano")), esc(x["motivo"])] for x in r["destinos"]], scroll=False))
                if av := [a for x in r["destinos"] for a in x["avisos"]]:
                    kit.bullets(av, "warn")
                kit.section("Como fica depois")
                classes(r["depois"], "Depois")
            kit.source("A conta só compra o que está abaixo do alvo e nunca manda vender, para não gerar imposto. O ativo sugerido é o menor da sua própria lista em cada classe. O app não envia ordens: depois de comprar, lance em Carteira.")
    if P and S["classes"]:
        kit.section("Situação de hoje", f"faixa de {num(P['banda'] * 100, 0)} pontos em torno do alvo")
        classes(S["classes"])
        out = [x for x in S["classes"] if x["estado"] == "acima"]
        if out:
            kit.bullets([f"{x['classe']} passou da faixa. O próximo aporte vai para as outras classes; vender só faz sentido se meses de aporte não resolverem." for x in out], "warn")

with tabs[1]:
    st.write("Os percentuais são decisão sua: o app não sugere uma divisão. O que ele faz é cobrar a regra que você escreveu.")
    a0 = (P or {}).get("alvos", {})
    lst = (P or {}).get("ativos", {})
    with st.form("plano", border=False):
        kit.section("Quanto de cada classe", "em % dos investimentos, sem contar a reserva")
        cs = st.columns(3)
        al = {c: cs[i % 3].number_input(c, 0, 100, int(round(a0.get(c, 0) * 100)), 5, key=f"al_{c}") / 100 for i, c in enumerate(plan.CLASSES)}
        kit.section("Ativos que você aceita comprar", "um ou mais por classe, separados por vírgula")
        cs = st.columns(3)
        tx = {c: cs[i % 3].text_input(c, ", ".join(lst.get(c, [])), key=f"at_{c}") for i, c in enumerate(plan.CLASSES)}
        kit.section("Reserva e aportes")
        a, b, c, d = st.columns(4)
        gasto = a.number_input("Gasto mensal da casa (R$)", 0.0, value=float((P or {}).get("gasto", 0)), step=500.0)
        meses = b.number_input("Meses de reserva", 0, 36, int((P or {}).get("meses", 6)))
        ap = c.number_input("Aporte mensal (R$)", 0.0, value=float((P or {}).get("aporte_mensal", 0)), step=100.0)
        mi = d.number_input("Menor compra que vale a pena (R$)", 0.0, value=float((P or {}).get("minimo", 0)), step=50.0, help="Evita dividir o aporte em pedaços pequenos demais.")
        bd = a.number_input("Faixa em torno do alvo (pontos)", 1, 20, int(round((P or {}).get("banda", 0.05) * 100)), help="Dentro da faixa, nada precisa ser feito.")
        nt = st.text_input("Por que está mudando (opcional)", max_chars=200)
        if st.form_submit_button("Salvar plano", type="primary"):
            try:
                ok = {}
                for c, t in tx.items():
                    for s in (x.strip() for x in t.replace(";", ",").split(",")):
                        if s:
                            z = assets.get(s)
                            if (k := plano.bucket(z)) != c:
                                raise ValueError(f"{z.symbol} pertence à classe {k}, não a {c}.")
                            ok.setdefault(c, []).append(z.symbol)
                plano.save({"alvos": al, "banda": bd / 100, "gasto": gasto, "meses": meses, "reserva_meta": gasto * meses, "aporte_mensal": ap, "minimo": mi, "ativos": ok}, nt)
                st.rerun()
            except (ValueError, assets.InvalidTicker) as e:
                st.error(str(e))
    vs = plano.versions()
    if vs:
        if len(vs) > 1 and (datetime.now(timezone.utc) - datetime.fromisoformat(vs[1]["criado"])).days < 90:
            kit.bullets(["O plano mudou mais de uma vez em 90 dias. Um plano que muda junto com o mercado deixa de proteger você dele."], "warn")
        with st.expander(f"Versões ({len(vs)})"):
            kit.html(theme.table([("Quando", ""), ("Divisão", "w"), ("Reserva", "r"), ("Motivo", "w")], [[kit.when(x["criado"], short=True), esc(", ".join(f"{c} {pct(w, 0, False)}" for c, w in x["alvos"].items())), money(x["reserva_meta"]), esc(x["nota"] or "")] for x in vs]))

with tabs[2]:
    if P and P["reserva_meta"]:
        kit.html(kit.meter(f"Reserva de emergência · {money(P['reserva_meta'])}", int(min(S["reserva"] / P["reserva_meta"], 1) * 100), money(S["reserva"]) + " guardados"))
    st.write("Registre aqui o que está fora da bolsa: CDB, Tesouro, caixinha, conta no exterior. O valor é o que você digitar; atualize quando for aportar.")
    bs = plano.balances()
    if bs:
        kit.html(theme.table([("Nome", ""), ("Classe", ""), ("Valor", "r"), ("Uso", ""), ("Atualizado", "")], [[esc(b["nome"]), esc(b["classe"]), money(b["valor_brl"]), "Reserva" if b["reserva"] else "Investimento", kit.when(b["atualizado"], short=True)] for b in bs], scroll=False))
    with st.form("saldo", clear_on_submit=True, border=False):
        a, b, c, d = st.columns([1.6, 1.4, 1, 1], vertical_alignment="bottom")
        nm, cl, vl = a.text_input("Nome", placeholder="Ex.: CDB liquidez diária"), b.selectbox("Classe", plan.CLASSES), c.number_input("Valor em R$", min_value=0.0, step=100.0)
        rs = d.toggle("É da reserva")
        if st.form_submit_button("Salvar saldo", help="Use o mesmo nome para atualizar um saldo já registrado."):
            try:
                plano.save_balance(nm, cl, vl, rs)
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    if bs:
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        i = a.selectbox("Apagar saldo", [x["id"] for x in bs], format_func=lambda i: next(x["nome"] for x in bs if x["id"] == i), index=None, placeholder="Escolha")
        if b.button("Apagar", disabled=i is None, width="stretch", key="dels"):
            plano.remove_balance(i)
            st.rerun()

with tabs[3]:
    st.write("Metas são suas: o app só acompanha o que você cadastrar.")
    for g in db.query("SELECT * FROM metas ORDER BY prazo"):
        done = min(S["total"] / g["valor_brl"], 1) if g["valor_brl"] else 0
        a, b = st.columns([5, 1], vertical_alignment="center")
        kit.html(kit.meter(f"{g['nome']} · {money(g['valor_brl'])}" + (f" até {date.fromisoformat(g['prazo']):%d/%m/%Y}" if g["prazo"] else ""), int(done * 100), money(S["total"]) + " investidos hoje"), a)
        if b.button("Apagar", key=f"g{g['id']}"):
            db.execute("DELETE FROM metas WHERE id=?", (g["id"],))
            st.rerun()
    with st.form("meta", clear_on_submit=True, border=False):
        a, b, c = st.columns(3)
        nm, vl, pz = a.text_input("Meta"), b.number_input("Valor em R$", min_value=0.0, step=1000.0), c.date_input("Prazo", value=None, format="DD/MM/YYYY")
        if st.form_submit_button("Adicionar meta"):
            if nm.strip() and vl > 0:
                db.execute("INSERT INTO metas(nome,valor_brl,prazo) VALUES(?,?,?)", (nm.strip()[:80], vl, str(pz) if pz else None))
                st.rerun()
            st.error("Informe o nome e um valor maior que zero.")

with tabs[4]:
    real = S["total"] > 0
    base = S["valores"] if real else {c: w * 100000 for c, w in a0.items()}
    if not base:
        kit.empty("Com um plano ou uma carteira, esta aba mostra quanto você perderia em crises parecidas com as do passado.")
    else:
        st.write("Quanto os investimentos mudariam de valor, em reais" + ("." if real else ", para cada R$ 100 mil divididos como no seu plano."))
        kit.html(theme.table([("Cenário", "w"), ("Mudança", "r"), ("Em R$", "r")], [[esc(x["cenario"]), theme.colored_pct(x["pct"], 0), money(x["perda"])] for x in plano.stress(base)], scroll=False))
        kit.source("Choques hipotéticos em números redondos, inspirados em crises passadas; não são previsão. A reserva fica fora. Se a pior linha faria você vender tudo, o plano está arriscado demais para você.")
