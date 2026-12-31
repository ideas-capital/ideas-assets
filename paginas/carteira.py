"""Carteira: posições, desempenho, risco, simulação de aportes, lançamentos e imposto."""
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from pwass.core import db
from pwass.data import assets, history, macro
from pwass.engine import portfolio as P
from pwass.engine.risk import DEFAULT_LIMITS
from pwass.services import fiscal, wallet
from pwass.ui import charts, kit, theme
from pwass.ui.kit import esc, money, num, pct

kit.header("Carteira", "Seus lançamentos ficam só neste computador")
nova = st.session_state.pop("nova_op", None)
if nova:
    st.session_state["_op"] = nova
pre = st.session_state.get("_op", {})
with st.spinner("Atualizando posições..."):
    S = wallet.snapshot()
df, T = S["tabela"], S["totais"]
for k, e in S["erros"].items():
    st.warning(f"{k}: {e}")
names = ["Posições", "Desempenho", "Risco", "Simular aportes", "Lançamentos", "Imposto"]
tabs = st.tabs(names, default="Lançamentos" if pre or not S["ops"] else "Posições")
lim = {**DEFAULT_LIMITS, **db.get_config("limites", {})}


def donut(s: pd.Series, title: str):
    t = theme.tokens()
    f = go.Figure(go.Bar(x=s.values, y=s.index, orientation="h", marker_color=t["accent"], text=[pct(v, 0, False) for v in s.values], textposition="outside", cliponaxis=False))
    f.update_layout(**{**charts.layout(), "height": 60 + 34 * len(s), "hovermode": "closest", "margin": dict(l=8, r=46, t=30, b=8)}, title=dict(text=title, font=dict(size=13)))
    f.update_xaxes(visible=False)
    f.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    return f


with tabs[0]:
    if df.empty:
        kit.empty("Nenhuma posição aberta. Registre sua primeira compra na aba Lançamentos." if not S["ops"] else "Todas as posições foram encerradas.")
    if S["ops"]:
        kit.grid([("Valor de mercado", money(T["valor"]), ""), ("Investido", money(T["investido"]), "custo das posições abertas"), ("Não realizado", theme.colored_pct(T["nao_realizado"] / T["investido"] if T["investido"] else None), money(T["nao_realizado"])),
                  ("Realizado", money(T["realizado"]), "vendas"), ("Proventos", money(T["proventos"]), "lançados"), ("Rentabilidade total", theme.colored_pct(T["rentabilidade"]), "inclui vendas e proventos")])
    if not df.empty:
        kit.source("Câmbio: " + "; ".join(f"{c} {num(v[0], 4)} ({v[1]})" for c, v in S["cambio"].items() if c != "BRL") + ". " if any(c != "BRL" for c in S["cambio"]) else "Preços: " + ", ".join(sorted({h.source_name for h in S["hist"].values()})) + ".")
        body = [[f"<b>{esc(r.simbolo)}</b> <span style='color:var(--muted)'>{esc(r.classe)}</span>", num(r.quantidade, 6 if r.quantidade % 1 else 0), money(r.preco_medio, r.moeda), money(r.preco, r.moeda), money(r.valor_brl), pct(r.peso, 1, False),
                 theme.colored_pct(r.resultado_pct), money(r.resultado_brl), money(r.proventos_brl), money(r.stop, r.moeda) if r.stop else "—"] for r in df.itertuples()]
        kit.html(theme.table([("Ativo", ""), ("Quantidade", "r"), ("Preço médio", "r"), ("Preço", "r"), ("Valor em R$", "r"), ("Peso", "r"), ("Resultado", "r"), ("Em R$", "r"), ("Proventos", "r"), ("Stop", "r")], body))
        c1, c2 = st.columns(2, gap="large")
        c1.plotly_chart(donut(df.set_index("simbolo")["peso"].head(12), "Por ativo"), width="stretch")
        c2.plotly_chart(donut(df.groupby("classe")["peso"].sum().sort_values(ascending=False), "Por classe"), width="stretch")
        warn = [f"{r.simbolo} é {pct(r.peso, 0, False)} da carteira; seu limite é {pct(lim['max_cripto'] if r.classe == 'Criptomoeda' else lim['max_ativo'], 0, False)}." for r in df.itertuples() if r.peso > (lim["max_cripto"] if r.classe == "Criptomoeda" else lim["max_ativo"])]
        kit.rows([("Exposição cambial", pct(T["exterior"], 0, False)), ("Concentração (HHI)", f"{num(T['hhi'])} · equivale a {num(1 / T['hhi'], 1)} posições iguais")])
        if warn:
            kit.section("Acima dos limites")
            kit.bullets(warn, "warn")
    xr = wallet.xray(S)
    if xr:
        kit.section("O que você tem dentro de ETFs", "direto + por dentro dos fundos")
        if xr["linhas"]:
            kit.html(theme.table([("Empresa", ""), ("Direto", "r"), ("Via ETFs", "r"), ("Total da carteira", "r"), ("Onde", "w")],
                                 [[f"<b>{esc(r['simbolo'])}</b>", pct(r["direto"], 1, False), pct(r["via"], 1, False), pct(r["total"], 1, False), esc(", ".join(r["etfs"]))] for r in xr["linhas"][:12]], scroll=False))
            over = [f"{r['simbolo']} soma {pct(r['total'], 0, False)} da carteira contando os ETFs, acima do seu limite de {pct(lim['max_ativo'], 0, False)}." for r in xr["linhas"] if r["direto"] <= lim["max_ativo"] < r["total"]]
            if over:
                kit.bullets(over, "warn")
        same = [f"{a} e {b} têm pelo menos {pct(v, 0, False)} em comum." for a, b, v in xr["pares"]]
        if same:
            kit.bullets(same)
        kit.source("Valores mínimos: só as ~10 maiores posições de cada ETF são públicas de graça." + (f" Sem composição: {', '.join(xr['sem'])}." if xr["sem"] else ""))
    pend = wallet.received_dividends(S["ops"]) if S["ops"] else []
    if pend:
        with st.expander(f"{len(pend)} provento(s) encontrado(s) e ainda não lançado(s)"):
            kit.html(theme.table([("Ativo", ""), ("Data-com", ""), ("Quantidade", "r"), ("Por unidade", "r"), ("Total", "r")], [[esc(x["simbolo"]), f"{x['data'][8:]}/{x['data'][5:7]}/{x['data'][:4]}", num(x["quantidade"], 0), num(x["por_unidade"], 4), num(x["total"])] for x in pend[:60]]))
            kit.source("Valores brutos do Yahoo, na moeda do ativo. JCP tem imposto na fonte: confira com o extrato da corretora.")
            pick = st.multiselect("Lançar", range(len(pend)), format_func=lambda i: f"{pend[i]['simbolo']} {pend[i]['data']}")
            if pick and st.button("Lançar selecionados"):
                for i in pick:
                    x = pend[i]
                    a_ = assets.known(x["simbolo"]) or assets.get(x["simbolo"])
                    fxv = None
                    if a_.currency != "BRL":
                        sfx = wallet._fx_series(a_.currency, None)
                        fxv = float(sfx[:x["data"]].iloc[-1])
                    wallet.add(x["simbolo"], "PROVENTO", x["data"], 0, round(x["total"], 2), cambio=fxv, nota="importado do histórico de proventos")
                st.rerun()

with tabs[1]:
    c = wallet.curves(S) if S["ops"] else pd.DataFrame()
    if len(c) < 3:
        kit.empty("A evolução aparece depois de alguns pregões da primeira compra.")
    else:
        t = theme.tokens()
        f = go.Figure()
        f.add_scatter(x=c.index, y=c["valor"], name="Patrimônio", line=dict(color=t["accent"], width=1.8))
        f.add_scatter(x=c.index, y=c["aportes"], name="Aportes líquidos", line=dict(color=t["muted"], width=1.3, dash="dot"))
        f.update_layout(height=330, **charts.layout())
        st.plotly_chart(f, width="stretch")
        f = go.Figure()
        f.add_scatter(x=c.index, y=c["cota"] - 1, name="Carteira", line=dict(color=t["accent"], width=1.8))
        for s, n, col in (("^BVSP", "Ibovespa", t["muted"]), ("^GSPC", "S&P 500 em US$", t["warn"])):
            try:
                b = history.get(s).df["Close"][c.index[0]:]
                f.add_scatter(x=b.index, y=b / b.iloc[0] - 1, name=n, line=dict(color=col, width=1.2))
            except (history.DataUnavailable, IndexError):
                pass
        f.update_layout(height=300, title=dict(text="Rentabilidade da cota (desconta aportes e resgates)", font=dict(size=13)), **charts.layout())
        f.update_yaxes(tickformat=".0%")
        st.plotly_chart(f, width="stretch")
        kit.grid([("Rentabilidade da cota", theme.colored_pct(c["cota"].iloc[-1] - 1), "desde o início"), ("Queda atual", pct(c["drawdown"].iloc[-1]), ""), ("Pior queda", pct(c["drawdown"].min()), "")])
        fl = wallet.flows(S["ops"])
        dias = (pd.Timestamp.today().normalize() - pd.Timestamp(fl[0][0])).days
        r = P.xirr([*fl, (str(date.today()), T["valor"])])
        if r is not None and not T["sem_preco"]:
            kit.section("Rendimento do seu dinheiro", "considera quando você aportou")
            it = [("Seu dinheiro rendeu", theme.colored_pct(r if dias >= 365 else (1 + r) ** (dias / 365) - 1), "ao ano" if dias >= 365 else f"em {dias} dias"), ("Carteira hoje", money(T["valor"]), "")]
            try:
                cdi = P.same_flows(fl, macro.cash_index("BRL"))
                it.append(("Os mesmos aportes no CDI", money(cdi), f"{money(abs(T['valor'] - cdi))} a {'menos' if cdi < T['valor'] else 'mais'} que a carteira, antes de imposto"))
            except Exception:  # noqa: BLE001 — sem o CDI, o resto da aba continua valendo
                it.append(("Os mesmos aportes no CDI", "—", "Banco Central indisponível"))
            kit.grid(it)
        kit.source("A cota mostra como os ativos foram; o rendimento do seu dinheiro também pesa a hora de cada aporte. Curva reconstruída com os fechamentos diários e os seus lançamentos.")

with tabs[2]:
    if len(df) < 2:
        kit.empty("Com duas ou mais posições, aqui aparecem correlação, volatilidade e de onde vem o risco.")
    else:
        cb = wallet.closes_brl(S)
        w = dict(zip(df["simbolo"], df["peso"]))
        rs = P.risk_stats(w, cb)
        if rs:
            kit.grid([("Volatilidade anual", pct(rs["vol"], 0, False), "composição atual"), ("Pior queda simulada", pct(rs["drawdown"], 0), f"últimas {rs['semanas']} semanas")])
            kit.section("De onde vem o risco")
            kit.html(theme.table([("Ativo", ""), ("Peso", "r"), ("Parte do risco", "r")], [[esc(k), pct(w[k], 0, False), pct(v, 0, False)] for k, v in sorted(rs["contribuicao"].items(), key=lambda x: -x[1])], scroll=False))
        op = df[df["stop"].notna()]
        if len(op):
            fxm = {k: v[0] for k, v in S["cambio"].items()}
            tot = sum(max(r.preco - r.stop, 0) * r.quantidade * fxm[r.moeda] for r in op.itertuples())
            kit.source(f"Risco aberto até os stops: {money(tot)}, {pct(tot / T['valor'], 1, False)} da carteira (limite configurado: {pct(lim['risco_aberto'], 0, False)}). {len(df) - len(op)} posição(ões) sem stop.")
        co = P.correlation({s: cb[s] for s in df["simbolo"] if s in cb})
        if not co.empty:
            t = theme.tokens()
            f = go.Figure(go.Heatmap(z=co.values, x=co.columns, y=co.index, zmin=-1, zmax=1, colorscale=[[0, t["accent"]], [0.5, t["panel2"]], [1, t["down"]]], text=[[num(v) for v in r] for r in co.values], texttemplate="%{text}", showscale=False))
            f.update_layout(**{**charts.layout(), "height": 120 + 38 * len(co), "hovermode": "closest"}, title=dict(text="Correlação dos retornos semanais em reais, 1 ano", font=dict(size=13)))
            st.plotly_chart(f, width="stretch")

with tabs[3]:
    st.write("Veja como aportes mudariam a composição e o risco. Nada é gravado.")
    n = st.number_input("Quantos ativos", 1, 8, 2)
    buys, extra = {}, {}
    for i in range(int(n)):
        a, b = st.columns([2, 1])
        s = a.text_input("Ativo", key=f"sim{i}", placeholder="Ex.: IVVB11")
        v = b.number_input("Aporte em R$", min_value=0.0, step=500.0, key=f"simv{i}")
        if s.strip() and v:
            try:
                h = history.get(s)
                old = buys.get(h.asset.symbol, (0,))[0]
                buys[h.asset.symbol] = (old + v, h.asset.cls_label, wallet.is_foreign(h.asset))
                extra[h.asset.symbol] = h
            except (assets.InvalidTicker, history.DataUnavailable) as e:
                a.error(str(e))
    if buys:
        sim = P.simulate(df, buys)
        kit.html(theme.table([("Ativo", ""), ("Classe", ""), ("Antes", "r"), ("Depois", "r"), ("Peso antes", "r"), ("Peso depois", "r")],
                             [[esc(r.simbolo), esc(r.classe), money(r.valor_brl), money(r.depois), pct(r.peso_antes, 1, False), pct(r.peso_depois, 1, False)] for r in sim.sort_values("depois", ascending=False).itertuples()], scroll=False))
        cb = wallet.closes_brl({"hist": {**S["hist"], **extra}})
        r0, r1 = P.risk_stats(dict(zip(sim["simbolo"], sim["peso_antes"])), cb), P.risk_stats(dict(zip(sim["simbolo"], sim["peso_depois"])), cb)
        ext = lambda c: float(sim.loc[sim["exterior"].astype(bool), c].sum())  # noqa: E731
        z = lambda x, k: pct(x.get(k), 0, False) if x else "—"  # noqa: E731
        kit.html(theme.table([("Medida", ""), ("Antes", "r"), ("Depois", "r")], [["Volatilidade anual", z(r0, "vol"), z(r1, "vol")], ["Pior queda simulada", z(r0, "drawdown"), z(r1, "drawdown")], ["Exposição cambial", pct(ext("peso_antes"), 0, False), pct(ext("peso_depois"), 0, False)],
                             ["Maior posição", pct(sim["peso_antes"].max(), 0, False), pct(sim["peso_depois"].max(), 0, False)]], scroll=False))
        over = [f"{r.simbolo} ficaria com {pct(r.peso_depois, 0, False)}, acima do limite de {pct(lim['max_ativo'], 0, False)} por ativo." for r in sim.itertuples() if r.peso_depois > lim["max_ativo"] and r.simbolo in buys]
        if over:
            kit.bullets(over, "warn")

with tabs[4]:
    kit.section("Novo lançamento")
    tp = st.segmented_control("Tipo", list(wallet.TIPOS), format_func=wallet.TIPOS.get, default="COMPRA") or "COMPRA"
    a, b, c = st.columns(3)
    s = a.text_input("Ativo", pre.get("simbolo", ""), placeholder="PETR4", key="op_s")
    dt = b.date_input("Data", date.today(), max_value=date.today(), min_value=date(1995, 1, 1), format="DD/MM/YYYY")
    asset = None
    if s.strip():
        try:
            asset = assets.get(s)
        except assets.InvalidTicker as e:
            st.error(str(e))
    cur = asset.currency if asset else "BRL"
    if tp == "DESDOBRAMENTO":
        q = c.number_input("Fator", min_value=0.0, value=2.0, help="2 = cada ação vira 2. Grupamento de 10 para 1 = 0,1. Desdobramentos conhecidos pela fonte já entram sozinhos.")
        px = tx = 0.0
        stp = alv = None
    elif tp == "PROVENTO":
        q, px = 0.0, c.number_input(f"Valor total recebido ({cur})", min_value=0.0, step=1.0)
        tx = a.number_input("Imposto retido", min_value=0.0, step=1.0)
        stp = alv = None
    else:
        q = c.number_input("Quantidade", min_value=0.0, value=float(pre.get("quantidade", 0.0)), format="%.8g", step=1.0)
        px = a.number_input(f"Preço ({cur})", min_value=0.0, value=float(pre.get("preco", 0.0)), format="%.6g", step=0.01)
        tx = b.number_input(f"Taxas ({cur})", min_value=0.0, step=1.0)
        stp = c.number_input("Stop (opcional)", min_value=0.0, value=float(pre.get("stop") or 0.0), format="%.6g") if tp == "COMPRA" else None
        alv = a.number_input("Alvo (opcional)", min_value=0.0, value=float(pre.get("alvo") or 0.0), format="%.6g") if tp == "COMPRA" else None
    fx = None
    if cur != "BRL" and tp != "DESDOBRAMENTO":
        sug = 0.0
        try:
            x = wallet._fx_series(cur, None)[: pd.Timestamp(dt)]
            sug = float(x.iloc[-1]) if len(x) else 0.0
        except Exception:  # noqa: BLE001 — sem câmbio sugerido, o usuário digita
            pass
        fx = b.number_input(f"Câmbio {cur}/BRL do dia", min_value=0.0, value=round(sug, 4), format="%.4f", help="Sugerido pelo fechamento do dia. Troque pelo câmbio efetivo da remessa.", key=f"fx{cur}{dt}")
    nota = st.text_input("Anotação (opcional)", max_chars=300)
    if st.button("Gravar lançamento", type="primary"):
        try:
            if not asset:
                raise P.InvalidOperation("Informe o ativo.")
            history.get(asset)
            wallet.add(s, tp, dt, q, px, tx, fx, stp, alv, nota)
            st.session_state.pop("_op", None)
            st.session_state.pop("op_s", None)
            st.rerun()
        except (P.InvalidOperation, history.DataUnavailable, assets.InvalidTicker) as e:
            st.error(str(e))
    if S["ops"]:
        kit.section("Lançamentos gravados")
        kit.html(theme.table([("Nº", ""), ("Data", ""), ("Tipo", ""), ("Ativo", ""), ("Quantidade", "r"), ("Preço/valor", "r"), ("Taxas", "r"), ("Câmbio", "r"), ("Anotação", "w")],
                             [[str(o["id"]), f"{o['data'][8:]}/{o['data'][5:7]}/{o['data'][:4]}", wallet.TIPOS[o["tipo"]], esc(o["simbolo"]), num(o["quantidade"], 6 if o["quantidade"] % 1 else 0), num(o["preco"]), num(o["taxas"]), num(o["cambio"], 4), esc(o["nota"] or "")] for o in reversed(S["ops"])]))
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        i = a.selectbox("Apagar lançamento", [o["id"] for o in reversed(S["ops"])], format_func=lambda i: next(f"{o['id']}: {wallet.TIPOS[o['tipo']].lower()} de {o['simbolo']} em {o['data']}" for o in S["ops"] if o["id"] == i), index=None, placeholder="Escolha")
        if b.button("Apagar", disabled=i is None, width="stretch"):
            try:
                wallet.remove(i)
                st.rerun()
            except P.InvalidOperation as e:
                st.error(f"Não dá para apagar: {e}")
        st.download_button("Exportar lançamentos (CSV)", pd.DataFrame(S["ops"]).to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"), "lancamentos.csv", "text/csv")

with tabs[5]:
    if not S["ops"]:
        kit.empty("Com lançamentos na carteira, aqui aparecem a isenção do mês, o imposto estimado e os avisos.")
    else:
        X, R = fiscal.report(S), fiscal.rules()
        lim_m = R["b3"]["isencao_acoes_mes"]
        mes = f"{date.today():%Y-%m}"
        m = next((x for x in X["b3"] if x["mes"] == mes), None)
        sold = m["vendas_acoes"] if m else 0.0
        kit.html(kit.meter(f"Isenção do mês · vendas de ações na B3 até {money(lim_m, d=0)}", int(min(sold / lim_m, 1) * 100), f"{money(sold)} vendidos em {date.today():%m/%Y}"))
        kit.source("Passou do limite, o imposto vale para o lucro do mês inteiro. A isenção é só para ações: ETF, BDR e FII pagam sempre que há lucro. Some as vendas de outras corretoras.")
        if X["b3"]:
            kit.section("Vendas na B3", "imposto estimado por mês")
            kit.html(theme.table([("Mês", ""), ("Vendas de ações", "r"), ("Lucro", "r"), ("Isento", "r"), ("Imposto", "r"), ("Prejuízo a compensar", "r")],
                                 [[f"{x['mes'][5:]}/{x['mes'][:4]}", money(x["vendas_acoes"]), money(x["ganho"]), money(x["isento"]), f"<b>{money(x['imposto'])}</b>", money(x["prejuizo"] + x["prejuizo_fii"])] for x in reversed(X["b3"])], scroll=False))
            kit.source(f"DARF código {R['b3']['darf']}, até o último dia útil do mês seguinte ao da venda. O imposto já retido pela corretora não foi descontado.")
            out = sorted({s for x in X["b3"] for s in x["day_trade"]})
            if out:
                kit.bullets([f"Compra e venda no mesmo dia em {', '.join(out)}: se for day trade, a alíquota é 20%, sem isenção. Ficou fora da conta."], "warn")
            out = sorted({s for x in X["b3"] for s in x["fora"]})
            if out:
                kit.bullets([f"{', '.join(out)}: regra de imposto própria, fora da conta."], "warn")
        if X["exterior"]:
            kit.section("Exterior", "apuração anual, na declaração")
            kit.html(theme.table([("Ano", ""), ("Lucro das vendas", "r"), ("Proventos", "r"), ("Retido lá fora", "r"), ("Imposto", "r")],
                                 [[y, money(x["ganhos"]), money(x["proventos"]), money(x["retido"]), f"<b>{money(x['imposto'])}</b>"] for y, x in sorted(X["exterior"].items(), reverse=True)], scroll=False))
            kit.source("15% sobre o lucro em reais, com a alta do dólar dentro dele. O câmbio usado é o que você lançou; o oficial é o PTAX.")
        h = X["heranca"]
        if h:
            kit.section("Imposto de herança americano")
            kit.rows([("Ações e ETFs guardados nos EUA", money(h["valor"], "USD")), ("Limite para quem não mora lá", money(h["limite"], "USD", 0))])
            if h["nivel"] != "ok":
                kit.bullets(["Acima do limite, a família pode ter de pagar até 40% aos EUA sobre o que você tem lá." if h["nivel"] == "acima" else "Você está perto do limite a partir do qual a família pode ter de pagar imposto aos EUA.",
                             "BDRs e ETFs brasileiros como o IVVB11 não ficam guardados nos EUA. Confirme o caminho com um contador ou advogado."], "warn")
        kit.source(f"Estimativa para você se organizar, não é apuração oficial. Regras conferidas em {date.fromisoformat(R['conferido_em']):%d/%m/%Y}." + (" Cripto tem regra própria e ficou fora." if X["cripto"] else ""))
