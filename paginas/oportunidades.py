"""Radar de oportunidades, lista monitorada e alertas."""
import streamlit as st

from pwass.data.assets import InvalidTicker
from pwass.data.history import DataUnavailable
from pwass.services import alerts, defensivos, monitor, scheduler
from pwass.ui import kit, theme
from pwass.ui.kit import badge, esc, num, pct

kit.header("Radar", "Procura setups na sua lista e ordena pelos critérios atendidos, não pela alta do dia")
t1, td, t2, t3 = st.tabs(["Oportunidades", "Defensivos EUA", "Lista monitorada", f"Alertas ({alerts.unread()})" if alerts.unread() else "Alertas"])
wl = monitor.watchlist()
stack = lambda *x: f'<div class="ix-st">{"".join(x)}</div>'  # noqa: E731

with t1:
    c1, c2, c3, c4 = st.columns([1.3, 2.4, 1, 1], vertical_alignment="bottom")
    grp = c1.multiselect("Mercados", monitor.GRUPOS[:3] + (("Outros",) if "Outros" in wl.values() else ()), placeholder="Todos")
    fl = c2.multiselect("Critérios mínimos", list(monitor.FILTROS), format_func=monitor.FILTROS.get, placeholder="Qualquer um")
    mn = c3.number_input("Qualidade mínima", 0, 100, 0, 5)
    if c4.button("Atualizar agora", type="primary", width="stretch"):
        with kit.progress("Varrendo a lista") as p:
            for g in grp or ["Brasil", "EUA", "Cripto"]:
                if g in scheduler.MERCADO and g != "Outros":
                    ok, msg = scheduler.run(f"radar_{g}", progress=p)
                    if not ok:
                        st.warning(f"{g}: {msg}")
    rs = [r for r in monitor.results() if (not grp or r["grupo"] in grp) and all(f in r["tags"] for f in fl) and r["nota"] >= mn]
    if not rs:
        kit.empty("Nenhum ativo atende a esses filtros. Afrouxe um critério ou toque em Atualizar agora." if monitor.results() else
                  "O radar ainda não rodou. Toque em Atualizar agora ou espere: ele começa sozinho logo depois de abrir o app.")
    else:
        body = [[f"<b>{esc(r['simbolo'])}</b><br><span style='color:var(--muted);font-size:.78rem'>{esc(r['nome'][:28])}</span>", f"{num(r['preco'])}<br>{theme.colored_pct(r['variacao'], 1)}",
                 badge(r["decisao"], kit.DEC_BADGE[r["decisao"]]), str(r["nota"]), stack(badge(r["principal"], kit.TREND_BADGE[r["principal"]]), badge(r["intermediaria"], kit.TREND_BADGE[r["intermediaria"]])),
                 stack(badge("A: " + r["A"].lower(), kit.STATE_BADGE[r["A"]]), badge("B: " + r["B"].lower(), kit.STATE_BADGE[r["B"]])),
                 f"{num(r['rr'], 1)}×" if r["rr"] is not None else "—", badge(r["veredito"].lower(), kit.FAIR_BADGE[r["veredito"]]) if r["veredito"] else "—",
                 esc(", ".join(monitor.FILTROS[t].lower() for t in r["tags"]) or "nenhum critério") + f"<br>{esc(r['motivo'])}"] for r in rs]
        kit.html(theme.table([("Ativo", ""), ("Preço e dia", "r"), ("Avaliação", ""), ("Qualidade", "r"), ("Semanal e diário", ""), ("Estratégias", ""), ("Risco/ret.", "r"), ("Fundamentos", ""), ("Critérios e motivo", "w")], body))
        kit.source(f"{len(rs)} ativos. Varredura mais recente: {kit.when(max(r['varrido'] for r in rs))}. Sinais no diário, com candles fechados; 4 h e 1 h aparecem na análise individual.")
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        s = a.selectbox("Abrir análise completa", [r["simbolo"] for r in rs])
        if b.button("Abrir", width="stretch"):
            kit.open_asset(s)

with td:
    st.write("Ativos americanos que oscilam menos que o S&P 500 e, na mesma janela, nunca caíram mais que ele. Defensivo não quer dizer sem risco.")
    D = defensivos.last()
    if st.button("Medir agora" if not D else "Medir de novo"):
        try:
            with kit.progress("Medindo") as p:
                D = defensivos.refresh(p)
        except DataUnavailable as e:
            st.error(str(e))
    if not D:
        kit.empty("Ainda não medido. Isso acontece sozinho na primeira varredura dos EUA, ou toque em Medir agora.")
    else:
        body = [[f"<b>{esc(x['simbolo'])}</b><br><span style='color:var(--muted);font-size:.78rem'>{esc(x['nome'][:34])}</span>", esc(x["grupo"]), pct(x["queda"], 1, False), num(round(x["beta"], 2) + 0.0), pct(x["vol"], 0 if x["vol"] > 0.02 else 1, False),
                 pct(x["dy"], 1, False), theme.colored_pct(x["retorno_ano"]), badge("atende", "ok") if x["atende"] else badge("deixou de atender", "warn")] for x in D["itens"]]
        kit.html(theme.table([("Ativo", ""), ("Grupo", ""), ("Pior queda", "r"), ("Beta", "r"), ("Oscilação ao ano", "r"), ("Proventos 12 m", "r"), ("Retorno ao ano", "r"), ("Critério", "")], body))
        if D["itens"]:
            z = max(D["itens"], key=lambda x: x["anos"])
            kit.source(f"Até {num(z['anos'], 0)} anos de dados, com proventos, em dólar e antes de imposto. Pior queda do S&P 500 no período: {pct(z['queda_mercado'], 0)}. Medido em {kit.when(D['criado'])}."
                       + (f" Sem dados: {', '.join(D['faltam'])}." if D["faltam"] else ""))
        kit.bullets(["Em reais, o dólar pesa mais que o ativo: até o caixa em dólar oscila com o câmbio.", "Dividendos de ações americanas chegam com 30% de imposto já retido nos EUA.",
                     "Acima de US$ 60 mil em ativos nos EUA pode haver imposto de herança americano. Confirme com um contador.",
                     "A lista foi escolhida olhando o passado: quem se saiu mal ficou de fora, e isso embeleza os números."], "warn")

with t2:
    with st.form("add", clear_on_submit=True, border=False):
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        novo = a.text_input("Adicionar ativos", placeholder="Separe por vírgula: TAEE11, MSFT, LINK")
        if b.form_submit_button("Adicionar", width="stretch"):
            for t in [x for x in novo.replace(";", ",").split(",") if x.strip()]:
                try:
                    st.success(f"{monitor.add(t).symbol} entrou na lista.")
                except (InvalidTicker, DataUnavailable, ValueError) as e:
                    st.error(f"{t.strip().upper()}: {e}")
            wl = monitor.watchlist()
    for g in monitor.GRUPOS:
        it = [s for s, x in wl.items() if x == g]
        if it:
            keep = st.pills(f"{g} ({len(it)})", it, selection_mode="multi", default=[], key=f"rm_{g}", help="Selecione para remover")
            if keep and st.button(f"Remover {', '.join(keep)}", key=f"b_{g}"):
                for s in keep:
                    monitor.remove(s)
                st.rerun()
    kit.source(f"{len(wl)} de {monitor.MAX_LISTA} ativos. O limite evita bloqueio das fontes gratuitas. Os intervalos ficam em Configurações.")

with t3:
    c1, c2 = st.columns([1, 1.6], gap="large")
    with c1:
        kit.section("Novo alerta")
        s = st.selectbox("Ativo", sorted(wl), key="al_s", accept_new_options=True)
        tp = st.selectbox("Avisar quando", list(alerts.TIPOS), format_func=lambda t: alerts.TIPOS[t][0], key="al_t")
        v = st.number_input("RSI" if tp.startswith("rsi") else "Preço", min_value=0.0, value=70.0 if tp == "rsi_acima" else 30.0 if tp == "rsi_abaixo" else 0.0, step=0.01, key=f"al_v{tp}") if alerts.TIPOS[tp][1] else None
        rp = st.checkbox("Repetir sempre que acontecer de novo")
        if st.button("Criar alerta", type="primary"):
            try:
                from pwass.data import assets, history
                a = assets.get(s or "")
                history.get(a)
                alerts.create(a.symbol, tp, v, rp)
                st.rerun()
            except (InvalidTicker, DataUnavailable, ValueError) as e:
                st.error(str(e))
        kit.section("Ativos")
        for a in alerts.listing(active=True):
            x, y = st.columns([4, 1], vertical_alignment="center")
            x.write(f"**{a['simbolo']}** · {alerts.TIPOS[a['tipo']][0].lower()}" + (f" {num(a['parametro'])}" if a["parametro"] else ""))
            if y.button("Apagar", key=f"d{a['id']}"):
                alerts.delete(a["id"])
                st.rerun()
        kit.source("Além destes, o app avisa sozinho quando a avaliação muda, quando uma estratégia entra em formação ou dá sinal e quando uma posição da carteira toca o stop ou o alvo.")
    with c2:
        kit.section("Histórico")
        h = alerts.history()
        if not h:
            kit.empty("Nenhum alerta disparado ainda.")
        for a in h:
            kit.html(f'<div class="ic-alert"><b>{esc(a["simbolo"])}</b> <span style="color:var(--muted)">{kit.when(a["criado"], short=True)}</span>{"" if a["lido"] else " " + badge("novo", "info")}<br>{esc(a["mensagem"])}</div>')
        if alerts.unread() and st.button("Marcar como lidos"):
            alerts.mark_read()
            st.rerun()
