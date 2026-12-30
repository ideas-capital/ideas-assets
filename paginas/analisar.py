"""Analisar ativo: digite o ticker e receba a análise completa."""
import pandas as pd
import plotly.graph_objects as pgo
import streamlit as st

from pwass.ai.openrouter import OpenRouterError
from pwass.data.assets import InvalidTicker, ref_group
from pwass.data.history import TFS, DataUnavailable
from pwass.data.history import get as history_get
from pwass.data import insiders
from pwass.data.base import ProviderError
from pwass.services import alerts, analysis, explain, monitor
from pwass.ui import chart, charts, kit, theme
from pwass.ui.kit import badge, big, esc, money, num, pct

if (t := st.query_params.get("t")) and st.session_state.get("_qp") != t:
    st.session_state["_qp"] = st.session_state["ativo"] = t
st.session_state.setdefault("ativo", "PETR4")
with st.form("busca", border=False):
    a, b, c = st.columns([3, 1, 1], vertical_alignment="bottom")
    txt = a.text_input("Ativo", value=st.session_state["ativo"], placeholder="PETR4, BTC, IVVB11, HGLG11, AAPL...",
                       help="B3: PETR4. Estados Unidos: AAPL. Cripto: BTC. Outras bolsas: sufixo do Yahoo, como VWRA.L.")
    go = b.form_submit_button("Analisar", type="primary", width="stretch")
    fresh = c.form_submit_button("Atualizar dados", width="stretch")
if go or fresh:
    st.session_state["ativo"] = txt.strip().upper()
    st.query_params["t"] = st.session_state["ativo"]
    st.session_state["_qp"] = st.session_state["ativo"]
    if fresh:
        st.session_state.pop("_an", None)
        try:
            with st.spinner("Buscando dados novos..."):
                history_get(st.session_state["ativo"], force=True)
        except (InvalidTicker, DataUnavailable):
            pass  # a análise abaixo mostra o motivo
sym = st.session_state["ativo"]
if not sym:
    kit.empty("Digite um ticker para começar.")
    st.stop()

cache = st.session_state.get("_an")
slot = st.container()  # sempre no mesmo lugar: sem isto, o primeiro clique depois da análise devolvia para a aba Leitura
if not cache or cache[0] != sym or (pd.Timestamp.now() - cache[1]).total_seconds() > 300:
    try:
        with slot, kit.progress(f"Analisando {sym}") as p:
            an = analysis.analyze(sym, progress=p)
        st.session_state["_an"] = (sym, pd.Timestamp.now(), an)
    except (InvalidTicker, DataUnavailable) as e:
        st.error(str(e))
        st.stop()
else:
    an = cache[2]
d = an.data
cur, ind, plan, fv = d["moeda"], d["indicadores"], d["plano"], d.get("justo") or {}
m = lambda v: money(v, cur)  # noqa: E731

# ------------------------------------------------------------------ cabeçalho
kit.html(f'<div class="ix-asset"><div><div class="tk">{esc(d["simbolo"])}</div><div class="nm">{esc(d["nome"])} · {esc(d["classe_nome"])} · '
         f'{esc({"B3": "B3", "EUA": "Bolsas dos EUA", "CRIPTO": "Mercado 24 h"}.get(d["mercado"], "Outra bolsa"))}</div></div>'
         f'<div><div class="px">{m(d["preco"])}</div><div class="ch">{theme.colored_pct(d["variacao"], 2)} no dia · {badge(d["dados"]["estado"], d["dados"]["estado_tipo"])}</div></div></div>')
k = kit.DEC_COLOR[d["decisao"]]
rel = d["confiabilidade"]
kit.html(f'<div class="ix-dec" style="--k:var(--{k})"><div><div class="ix-lab">Entrada</div><div class="big">{esc(d["decisao"])}</div><div class="why">{esc(d["motivo"])}</div></div>'
         + kit.meter("Qualidade da oportunidade", d["pontuacao"]["nota"], "não é chance de lucro") + kit.meter("Confiabilidade da análise", rel["nota"], rel["rotulo"].lower()) + "</div>")
kit.source(kit.data_line(d))
if ev := d.get("evento"):
    kit.html(f'<div style="margin:.3rem 0 .6rem;font-size:.9rem">{badge("Balanço", {"trava": "bad", "aviso": "warn"}.get(ev["nivel"], "mute"))} {esc(ev["texto"])}'
             + (f' <span style="color:var(--muted)">Fonte: {esc(ev["fonte"])}.</span>' if ev["fonte"] else "") + "</div>")
for w in d["dados"]["avisos"]:
    theme.note(esc(w), warn=True)

# ------------------------------------------------------------------ plano
if plan:
    kit.section("Plano de operação" if plan["valido"] else "Níveis de referência", plan["nota"])
    z = sorted(plan["zona"]) if plan.get("zona") else [plan["entrada"]] * 2
    rr2 = f"até o alvo 2: {num(plan['rr2'], 1)}×"
    kit.grid([("Região de entrada", f"{m(z[0])} a {m(z[1])}", plan["origem"]), ("Stop técnico", m(plan["stop"]), f"{pct(plan['dist_stop'])} do preço atual"),
              ("Alvo 1", m(plan["alvo1"]), f"por {plan['alvo_por']}"), ("Alvo 2", m(plan["alvo2"]), ""), ("Risco/retorno", f"{num(plan['rr1'], 1)}×", rr2),
              ("Risco por unidade", pct(plan["risco_pct"], 1, False), "da entrada ao stop")])
    if plan.get("rr_resistencia") is not None and plan["rr_resistencia"] < 1.5:
        kit.source(f"Atenção: há resistência em {m(plan['resistencia'])}, a {num(plan['rr_resistencia'], 1)}× o risco, antes do alvo 1.")

chart.render(an)
kit.source("Gráfico: TradingView Lightweight Charts. As faixas vêm do motor quantitativo; preços ajustados por desdobramento, sem ajuste por proventos.")

names = ["Leitura", "Técnica", "Estratégias", "Preço justo", "Pontuação", "Dados"] + (["Expectativas"] if an.asset.cls == "acao" else [])
tabs = st.tabs(names)
# ------------------------------------------------------------------ leitura
with tabs[0]:
    if d.get("resumo"):
        kit.section("Resumo em cinco frentes", "testes simples que passaram; não entra na decisão")
        C_ = {"forte": "up", "médio": "warn", "fraco": "down", "sem dado": "muted"}
        kit.html('<div class="ix-grid">' + "".join(
            f'<div class="ix-meter"><div class="ix-lab">{esc(x["nome"])}</div><div class="n">{f"""{x["ok"]}<small> de {x["de"]} · {esc(x["rotulo"])}</small>""" if x["de"] else "<small>não se aplica</small>" if x["nota"] else "<small>sem dado</small>"}</div>'
            f'<div class="ix-bar"><i style="width:{round(100 * x["ok"] / x["de"]) if x["de"] else 0}%;background:var(--{C_[x["rotulo"]]})"></i></div></div>' for x in d["resumo"]) + "</div>")
        with st.expander("Ver os testes"):
            for col, x in zip(st.columns(2, gap="large") * 3, d["resumo"]):
                kit.section(x["nome"], box=col)
                if x["nota"]:
                    kit.source(x["nota"], col)
                if x["testes"]:
                    kit.rows([(t["teste"], "sem dado" if t["ok"] is None else "sim" if t["ok"] else "não") for t in x["testes"]], col)
                elif not x["nota"]:
                    kit.source("Sem dado.", col)
    c1, c2 = st.columns([1.7, 1], gap="large")
    with c1:
        kit.html("".join(f'<div class="ix-qa"><b>{esc(a)}</b><div>{esc(b)}</div></div>' for a, b in explain.narrative(d, num, pct)))
    with c2:
        kit.section("Para quem já tem")
        kit.html(f'{badge(d["saida"], kit.DEC_BADGE[d["saida"]])}<div style="margin-top:.4rem;font-size:.9rem">{esc(d["motivo_saida"])}</div>')
        if d["conflitos"]:
            kit.section("Divergências")
            kit.bullets(d["conflitos"], "warn")
        kit.section("Principais riscos")
        kit.bullets(d["riscos"], "down")
        x = d["contexto"]
        if x:
            kit.section("Situações parecidas no passado")
            kit.rows([("Distância da MM200", f"{pct(x['dist'])} (percentil {x['percentil']:.0f})"), ("Mediana 21 candles depois", theme.colored_pct(x["mediana"])),
                      ("Terminou em alta", f"{pct(x['positivos'], 0, False)} (normal: {pct(x['positivos_geral'], 0, False)})"), ("8 em cada 10 casos", f"{pct(x['p10'])} a {pct(x['p90'])}")])
            kit.source(f"{x['n']} dias em {x['episodios']} episódios distintos. Descreve o passado; não prevê.")
    kit.section("Explicação por IA", "opcional; interpreta, não calcula")
    if st.session_state.get("_ia_ops") is None:
        st.session_state["_ia_ops"] = explain.options()
    ops = st.session_state["_ia_ops"]
    if not ops:
        kit.empty("Nenhuma IA disponível. Para usar de graça e em privado, instale o Ollama e baixe um modelo (veja o Guia). A leitura acima não depende de IA.")
        if st.button("Procurar IA de novo"):
            st.session_state["_ia_ops"] = None
            st.rerun()
    else:
        i1, i2, i3 = st.columns([2, 1.4, 1], vertical_alignment="bottom")
        mod = i1.selectbox("Modelo", [o[0] for o in ops], format_func=dict(ops).get)
        kind = i2.selectbox("O que explicar", list(explain.PEDIDOS), format_func={"resumo": "A análise toda", "divergencias": "As divergências", "fundamentos": "Os fundamentos"}.get)
        if i3.button("Explicar", width="stretch"):
            try:
                with st.spinner("A IA está escrevendo..."):
                    r = explain.ask(mod, d, kind)
                if r["inventados"]:
                    st.warning("A IA citou números que não estão nos dados calculados: " + ", ".join(r["inventados"][:12]) + ". Desconsidere esses trechos.")
                st.markdown(r["texto"].replace("$", "\\$"))
                kit.source(f"Texto de {r['modelo']}. Os números oficiais são os das outras abas.")
            except OpenRouterError as e:
                st.error(str(e))

# ------------------------------------------------------------------ técnica
with tabs[1]:
    c1, c2 = st.columns(2, gap="large")
    with c1:
        kit.section("Tendência por período")
        rows = []
        for tf in ("1M", "1w", "1d", "4h", "1h"):
            x = d["mtf"]["tfs"][tf]
            rows.append([TFS[tf], badge(x["tendencia"], kit.TREND_BADGE[x["tendencia"]]), num(x.get("rsi"), 0), esc(x["texto"])])
        kit.html(theme.table([("Período", ""), ("Leitura", ""), ("RSI", "r"), ("Por quê", "w")], rows, scroll=False))
        st.write(d["mtf"]["texto"])
        kit.section("Suportes e resistências")
        rows = [[badge("Suporte", "ok") if x["tipo"] == "suporte" else badge("Resistência", "bad"), f"{num(x['min'])} a {num(x['max'])}", pct(x["dist"]), str(x["forca"]), esc(x["porque"])]
                for x in sorted(d["niveis"], key=lambda x: -x["preco"])]
        if rows:
            kit.html(theme.table([("Tipo", ""), ("Faixa", "r"), ("Distância", "r"), ("Força", "r"), ("Fundamento", "w")], rows, scroll=False))
        else:
            kit.empty("Nenhuma região com recorrência suficiente para ser chamada de suporte ou resistência.")
    with c2:
        kit.section("Price action")
        kit.html(f'<p style="font-size:.93rem;margin:.2rem 0 .6rem">{esc(d["estrutura"]["texto"])} {esc(d["vol"]["texto"])}</p>')
        ev = [f"{b['data']:%d/%m}: {b['estado']} {'para cima' if b['lado'] == 1 else 'para baixo'} em {num(b['nivel'])}" + (f", volume {num(b['volume'], 1)}×" if b["volume"] else "") for b in d["rompimentos"][-5:]]
        ev += [f"{c['data']:%d/%m}: {c['nome']}" for c in d["candles"]]
        ev += [f"Liquidez provável {'acima' if z['lado'] == 1 else 'abaixo'} de {num(z['preco'])}: {z['n']} {'topos' if z['lado'] == 1 else 'fundos'} no mesmo nível, ainda não varridos" for z in d["liquidez"]]
        kit.bullets(ev or ["Nenhum rompimento, reteste ou padrão de candle relevante nos últimos candles."])
        kit.section("Indicadores", "diário, último candle fechado")
        kit.rows([("RSI 14", num(ind["rsi"], 0)), ("MACD (histograma)", num(ind["macd_hist"], 3)), ("ADX 14", f"{num(ind['adx'], 0)} · {'tendência definida' if (ind['adx'] or 0) >= 25 else 'sem força direcional'}"),
                  ("ATR 14", f"{num(ind['atr'])} ({pct(ind['atr_pct'], 1, False)} do preço)"), ("Volatilidade anual", pct(ind["vol_hist"], 0, False)),
                  ("Volume relativo", f"{num(ind['vol_rel'], 1)}×" if ind["vol_rel"] else "sem volume"), ("OBV, 20 dias", esc(ind["obv_20d"] or "sem volume")),
                  ("Bollinger", f"{num(ind['bb_inf'])} a {num(ind['bb_sup'])}"), ("Máx. e mín. de 20 dias", f"{num(ind['max_20d'])} e {num(ind['min_20d'])}")])
        with st.expander("Médias móveis"):
            kit.html(theme.table([("Média", ""), ("Valor", "r"), ("Preço vs média", "r")],
                                 [[f"{'MM' if k[0] == 's' else 'EMA'} {k[3:]}", num(ind[k]), theme.colored_pct(d["preco"] / ind[k] - 1)] for k in
                                  ("sma9", "sma20", "sma50", "sma100", "sma200", "ema9", "ema20", "ema21", "ema50", "ema200") if ind[k]], scroll=False))

# ------------------------------------------------------------------ estratégias
with tabs[2]:
    grp = ref_group(an.asset)
    for sid, col in zip("AB", st.columns(2, gap="large")):
        s, o = d[sid], d["backtest_ativo"].get(sid)
        v = d["validacao"].get(sid, "NÃO TESTADA")
        kit.section(f"{sid}. {s['nome']}", box=col)
        kit.html(f'{badge(s["situacao"], kit.STATE_BADGE[s["situacao"]])} {badge(v.capitalize(), kit.VAL_BADGE[v])}<p style="font-size:.92rem;margin:.5rem 0">{esc(s["texto"])}</p>', col)
        if s["criterios"]:
            kit.html("".join(f'<div class="ix-row"><span style="color:var(--text)">{esc(c["nome"])}</span><span style="color:var(--{"up" if c["ok"] else "muted"})">'
                             f'{"atendido" if c["ok"] else "não atendido"}</span></div>' for c in s["criterios"]), col)
        if o and o["operacoes"]:
            col.caption(f"Histórico desta regra só em {d['simbolo']} desde 2010, com custos")
            kit.rows([("Operações", str(o["operacoes"])), ("Taxa de acerto", pct(o["acerto"], 0, False)), ("Profit factor", num(o["profit_factor"])), ("Expectativa", f"{num(o['expectativa_r'])} R por operação"),
                      ("Retorno ao ano", f"{pct(o['cagr'])} · posicionado {pct(o['exposicao'], 0, False)} do tempo"), ("Comprar e segurar", f"{pct(o['bh_cagr'])} ao ano"),
                      ("Pior queda", f"{pct(o['drawdown'], 0)} · comprar e segurar {pct(o['bh_drawdown'], 0)}")], col)
            if o["operacoes"] < 30:
                kit.source("Menos de 30 operações: amostra pequena demais para concluir algo só deste ativo.", col)
        elif o:
            kit.source("Nenhuma operação fechada desta regra neste ativo.", col)
    kit.source(f"A classificação vem da bateria de validação em {kit.GRUPO[grp].lower()}, na tela Estratégias. R = distância entre a entrada e o stop.")

# ------------------------------------------------------------------ preço justo
with tabs[3]:
    fi = fv.get("indicadores") or {}
    if fv.get("disponivel"):
        kit.html(f'<div style="margin:.4rem 0 .8rem">{badge(fv["veredito"], kit.FAIR_BADGE[fv["veredito"]])} <span style="font-size:.95rem">{esc(fv["texto"])}</span></div>')
        kit.grid([("Valor justo (base)", m(fv["valores"]["Base"]), "mediana dos métodos"), ("Conservador", m(fv["valores"]["Conservador"]), ""), ("Otimista", m(fv["valores"]["Otimista"]), ""),
                  ("Zona de compra", f"{m(fv['zona'][0])} a {m(fv['zona'][1])}", f"exige {pct(fv['margem_exigida'], 0, False)} de margem"), ("Margem hoje", pct(fv["margem"]), "preço contra o valor base"),
                  ("Confiança", fv["confianca"], f"dispersão de {pct(fv['dispersao'], 0, False)}")])
        kit.source(f"Fonte: {fv['fonte']}, dados até {fv['ref'][8:]}/{fv['ref'][5:7]}/{fv['ref'][:4]}. Preço justo não é preço de entrada: são duas análises diferentes.")
        c1, c2 = st.columns(2, gap="large")
        with c1:
            kit.section("Valor por método")
            kit.html(theme.table([("Método", ""), ("Conservador", "r"), ("Base", "r"), ("Otimista", "r")],
                                 [[esc(k), *[num(v[s]) for s in ("Conservador", "Base", "Otimista")]] for k, v in fv["metodos"].items()], scroll=False))
            if fv.get("sensibilidade"):
                s = fv["sensibilidade"]
                kit.section("Sensibilidade do DCF", "crescimento perpétuo × WACC")
                kit.html(theme.table([("", "")] + [(pct(w, 1, False), "r") for w in s["wacc"]], [[pct(g, 1, False), *[num(v) for v in r]] for g, r in zip(s["g"], s["valores"])], scroll=False))
                kit.source(f"{pct(fv['peso_terminal'], 0, False)} do valor vem da perpetuidade.")
        with c2:
            kit.section("Premissas")
            f_ = lambda v: num(v) if abs(v) > 0.6 else pct(v, 1, False)  # noqa: E731
            kit.html(theme.table([("Premissa", ""), ("Valor", "r"), ("Origem", "w")], [[esc(p["nome"]), num(p["valor"]) if p["nome"] == "Beta" else f_(p["valor"]), esc(p["nota"])] for p in fv["premissas"]], scroll=False))
            keys = list(fv["por_cenario"]["Base"])
            if keys:
                kit.section("Por cenário")
                kit.html(theme.table([("", "")] + [(s, "r") for s in ("Conservador", "Base", "Otimista")],
                                     [[esc(x), *[f_(fv["por_cenario"][s][x]) for s in ("Conservador", "Base", "Otimista")]] for x in keys], scroll=False))
    elif fv:
        kit.empty(fv.get("motivo", "Sem dados fundamentais."))
        if fv.get("leitura"):
            kit.html(f'<p style="font-size:.95rem">{badge("Experimental", "warn")} Pelo próprio ciclo, o preço está em nível <b>{esc(fv["leitura"])}</b> (percentil médio {fv["percentil_ciclo"]:.0f}). {esc(" ".join(fv["notas"]))}</p>')
    if fv.get("tipo") == "cripto":
        kit.grid([("Queda desde o topo", pct(fi["queda_do_topo"], 0), f"topo de {m(fi['topo_historico'])}"), ("Pior queda histórica", pct(fi["pior_queda"], 0), ""), ("Múltiplo de Mayer", num(fi["mayer"]), "preço ÷ MM200"),
                  ("MM de 200 semanas", m(fi["mm200_semanas"]), pct(fi["vs_mm200s"], 0) if fi["vs_mm200s"] else ""), ("MVRV", num(fi.get("mvrv")), "on-chain, CoinMetrics"),
                  ("Preço realizado", m(fi.get("preco_realizado")), "custo médio da rede"), ("Endereços ativos", pct(fi.get("enderecos_30d"), 0), "30 dias contra 1 ano antes"),
                  ("Dominância BTC", pct(fi.get("dominancia_btc"), 0, False), "CoinGecko"), ("Volume diário médio", big(fi["volume_medio"], "USD"), "30 dias, Binance")])
    elif fv.get("tipo") == "etf":
        x = fv.get("raiox")
        if not x:
            kit.empty(fv.get("raiox_motivo", "Composição indisponível."))
        else:
            if x["espelho"]:
                theme.note(f"Composição do {esc(x['espelho'])}, fundo americano que segue o mesmo índice. A taxa do {esc(d['simbolo'])} não está na fonte: veja a lâmina.")
            if x["alavancado"]:
                theme.note("ETF alavancado ou inverso: o ajuste diário corrói o retorno quando o mercado oscila. A carteira abaixo não mostra os derivativos.", warn=True)
            top = sum(p["peso"] for p in x["posicoes"])
            kit.grid([("Taxa anual", pct(x["taxa"], 2, False), f"{m(x['taxa'] * 10000)} por ano a cada {m(10000)}" if x["taxa"] else "não informada"),
                      ("Média da categoria", pct(x["taxa_categoria"], 2, False), x["categoria"] or ""), (f"{len(x['posicoes'])} maiores", pct(top, 0, False) if top else "—", "do patrimônio")])
            c1, c2 = st.columns(2, gap="large")
            for col, t, rows in ((c1, "Maiores posições", [[f"<b>{esc(p['simbolo'])}</b>", esc(p["nome"]), pct(p["peso"], 1, False)] for p in x["posicoes"]]),
                                 (c2, "Setores" if x["setores"] else "Classes", [["", esc(k), pct(v, 1, False)] for k, v in (x["setores"] or x["classes"]).items()])):
                kit.section(t, box=col)
                if rows:
                    kit.html(theme.table([("", ""), ("Nome", "w"), ("Peso", "r")], rows, scroll=False), col)
                else:
                    kit.empty("A fonte não publica as posições deste fundo.", col)
            kit.source(f"Fonte: Yahoo Finance, consultado em {kit.when(x['criado'])}" + (" (última cópia)" if x["vencido"] else "") + ". Só as maiores posições são públicas de graça.")
    elif fv.get("tipo") == "fii":
        kit.section("Indicadores do fundo")
        kit.grid([("P/VP", num(fi["pvp"]), f"cota patrimonial {m(fi['vpc'])}"), ("Dividend yield", pct(fi["dy"], 1, False), "12 meses"), ("Tipo", esc(fi["tipo"]), fv.get("segmento") or ""),
                  ("Vacância física", pct(fi["vacancia"], 1, False), "ponderada por área"), ("Alavancagem", pct(fi["alavancagem"], 0, False), "obrigações ÷ ativo"),
                  ("Imóveis", num(fi["n_imoveis"], 0), f"maior: {pct(fi['maior_imovel'], 0, False)} da receita"), ("Cotistas", num(fi["cotistas"], 0), ""), ("Patrimônio", big(fi["pl"]), "")])
    elif fi and "pl" in fi:
        kit.section("Múltiplos e qualidade")
        x = lambda v: f"{num(v, 1)}×" if v is not None else "—"  # noqa: E731
        kit.grid([("P/L", x(fi["pl"]), ""), ("P/VP", x(fi["pvp"]), ""), ("EV/EBITDA", x(fi["ev_ebitda"]), ""), ("ROE", pct(fi["roe"], 0, False), ""), ("ROIC", pct(fi["roic"], 0, False), ""),
                  ("Dív. líq./EBITDA", x(fi["dl_ebitda"]), ""), ("Margem EBIT", pct(fi["margem_ebit"], 0, False), ""), ("Margem líquida", pct(fi["margem_liquida"], 0, False), ""),
                  ("Crescimento da receita", pct(fi["cresc_receita"], 0), "ao ano, até 5 anos"), ("Caixa livre", big(fi["fcf"], cur), "12 meses"), ("Dividend yield", pct(fi["dy"], 1, False), "12 meses"), ("Valor de mercado", big(fi["valor_mercado"], cur), "")])
        c1, c2 = st.columns(2, gap="large")
        with c1:
            kit.section("Resultado por ano")
            kit.html(theme.table([("Ano", "")] + [(x, "r") for x in ("Receita", "EBIT", "Lucro", "Caixa livre", "Dividendos")],
                                 [[str(y["ano"]), *[big(v, "").strip() for v in (y["receita"], y["ebit"], y["lucro"], (y["cfo"] - y["capex"]) if y.get("cfo") is not None and y.get("capex") is not None else None)],
                                   num(fv["div_anual"].get(str(y["ano"])))] for y in fv["anual"]], scroll=False))
            kit.source("Valores totais em " + {"BRL": "reais", "USD": "dólares"}.get(cur, cur) + "; dividendos por ação, ajustados por desdobramento.")
        with c2:
            h = fv["saude"]
            kit.section("Saúde financeira", f"Piotroski: {h['pontos']} de {h['de']} testes")
            kit.html("".join(f'<div class="ix-row"><span style="color:var(--text)">{esc(t["teste"])}</span><span>{"sem dado" if t["ok"] is None else "sim" if t["ok"] else "não"}</span></div>' for t in h["testes"]))
        if (fv.get("pares") or {}).get("itens"):
            with st.expander("Empresas usadas na comparação"):
                kit.html(theme.table([("Empresa", ""), ("P/L", "r"), ("P/VP", "r"), ("EV/EBITDA", "r")], [[esc(k), num(v["pl"], 1), num(v["pvp"], 1), num(v["ev_ebitda"], 1)] for k, v in fv["pares"]["itens"].items()], scroll=False))
    if len(fv.get("historico") or []) >= 3:
        kit.section("Evolução", f"{fv['historico'][0]['ano']} a {fv['historico'][-1]['ano']}")
        M = {"Receita": lambda y: y["receita"], "Lucro": lambda y: y["lucro"], "Caixa livre": lambda y: y["cfo"] - y["capex"] if None not in (y["cfo"], y["capex"]) else None,
             "Margem líquida": lambda y: y["lucro"] / y["receita"] if y["lucro"] is not None and y["receita"] else None}
        k_ = st.segmented_control("Medida", list(M), default="Receita", label_visibility="collapsed") or "Receita"
        v_ = [M[k_](y) for y in fv["historico"]]
        t_ = theme.tokens()
        f = pgo.Figure(pgo.Bar(x=[str(y["ano"]) for y in fv["historico"]], y=v_, marker_color=t_["accent"], text=["" if v is None else pct(v, 0, False) if k_ == "Margem líquida" else big(v, "").strip() for v in v_], textposition="outside", cliponaxis=False))
        f.update_layout(**{**charts.layout(), "height": 260, "hovermode": "closest"})
        f.update_yaxes(visible=False)
        f.update_xaxes(type="category")
        st.plotly_chart(f, width="stretch")
    if fv.get("limitacoes"):
        kit.section("Limitações desta estimativa")
        kit.bullets(fv["limitacoes"], "warn")

# ------------------------------------------------------------------ pontuação
with tabs[4]:
    for col, (t, x) in zip(st.columns(2, gap="large"), (("Qualidade da oportunidade", d["pontuacao"]), ("Confiabilidade da análise", d["confiabilidade"]))):
        kit.section(t, f"{x['nota']} de 100", col)
        kit.html(theme.table([("Critério", ""), ("Pontos", "r"), ("Por quê", "w")],
                             [[esc(i["criterio"]), "fora da conta" if i["pontos"] is None else f"{num(i['pontos'], 0)} de {i['maximo']}", esc(i["porque"])] for i in x["itens"]], scroll=False), col)
    kit.source("A primeira nota mede quantos critérios estão atendidos; a segunda, o quanto os dados sustentam a leitura. Nenhuma é probabilidade de lucro. Critério sem dado sai da conta.")

# ------------------------------------------------------------------ dados
with tabs[5]:
    q = d["qualidade"]
    c1, c2 = st.columns(2, gap="large")
    with c1:
        kit.section("Procedência")
        x = d["dados"]
        kit.rows([("Fonte da cotação", esc(x["fonte"])), ("Hora do dado", esc(kit.when(x["hora"], x["fuso"]))), ("Situação", esc(x["estado"])), ("Cotado em", esc(x["cotado_em"])),
                  ("Último candle", f"{x['ultimo_candle'][8:]}/{x['ultimo_candle'][5:7]}/{x['ultimo_candle'][:4]}"), ("Candles diários", num(q["n"], 0)), ("Nota dos dados", f"{q['score']} de 100"),
                  ("Volume financeiro médio", big(an.hist.quality.liquidity, cur))])
        kit.section("Conferência com outra fonte")
        kit.bullets([c["texto"] for c in x["conferencia"]] or ["Não há segunda fonte gratuita para este ativo."], "down" if any(c["ok"] is False for c in x["conferencia"]) else "up")
    with c2:
        kit.section("Problemas encontrados")
        kit.bullets(q["issues"] + an.hist.quality.fixed or ["Nenhum problema nos candles."], "warn" if q["issues"] else "up")
        kit.section("Ações rápidas")
        wl = monitor.watchlist()
        if d["simbolo"] in wl:
            if st.button("Tirar do radar"):
                monitor.remove(d["simbolo"])
                st.rerun()
        elif st.button("Acompanhar no radar"):
            try:
                monitor.add(d["simbolo"])
                st.rerun()
            except ValueError as e:
                st.error(str(e))
        with st.form("al", border=False):
            tp = st.selectbox("Criar alerta", list(alerts.TIPOS), format_func=lambda t: alerts.TIPOS[t][0])
            v = st.number_input("Valor (preço ou RSI)", min_value=0.0, value=float(round(plan["entrada"] if plan else d["preco"], 2)), step=0.01, help="Só é usado nos alertas de preço e de RSI.")
            if st.form_submit_button("Criar alerta"):
                try:
                    alerts.create(d["simbolo"], tp, v if alerts.TIPOS[tp][1] else None)
                    st.success("Alerta criado. Ele é conferido a cada varredura do radar.")
                except ValueError as e:
                    st.error(str(e))
# ------------------------------------------------------------------ expectativas e executivos
if len(tabs) > 6:
    with tabs[6]:
        e = d.get("expectativas")
        kit.source("Contexto, não sinal: nada desta aba muda a decisão nem as notas.")
        c1, c2 = st.columns(2, gap="large")
        with c1:
            kit.section("Estimativas de lucro", "consenso dos analistas")
            if not e:
                kit.empty("Sem estimativas para este ativo agora.")
            else:
                B_ = {"subindo": "ok", "caindo": "bad"}
                kit.html(f'<div style="margin:.2rem 0 .6rem;font-size:.92rem">{badge("Estimativas " + e["direcao"] if e["direcao"] in ("subindo", "caindo", "estáveis") else e["direcao"].capitalize(), B_.get(e["direcao"], "mute"))} '
                         + (f'{pct(e["mudanca_90d"])} em 90 dias no lucro do ano fiscal atual.' if e["mudanca_90d"] is not None else "") + "</div>")
                kit.html(theme.table([("", ""), ("Lucro por ação", "r"), ("Faixa", "r"), ("Contra o ano anterior", "r"), ("P/L", "r"), ("Analistas", "r")],
                                     [[esc(y["nome"]), num(y["lpa"]), f"{num(y['min'])} a {num(y['max'])}", theme.colored_pct(y["cresc"], 0), f"{num(d['preco'] / y['lpa'], 1)}×" if y["lpa"] and y["lpa"] > 0 and e["moeda"] == cur else "—", str(y["analistas"])] for y in e["anos"]], scroll=False))
                it = []
                if e["revisoes"]:
                    it.append(("Revisões em 30 dias", f"{e['revisoes']['sobe']} para cima, {e['revisoes']['desce']} para baixo"))
                if e["recomendacoes"]:
                    it.append(("Recomendações", f"{e['recomendacoes']['compra']} compra, {e['recomendacoes']['neutro']} neutro, {e['recomendacoes']['venda']} venda"))
                if e["alvo"]:
                    it.append(("Preço-alvo, só referência", f"{m(e['alvo']['min'])} a {m(e['alvo']['max'])}; mediana {m(e['alvo']['mediana'])} ({pct(e['alvo']['mediana'] / d['preco'] - 1, 0)})"))
                if it:
                    kit.rows(it)
                kit.source(f"Fonte: Yahoo Finance, {kit.when(e['criado'])}" + (" (última cópia)" if e["vencido"] else "") + ". Analistas costumam ser otimistas; a direção das revisões diz mais que o alvo.")
        with c2:
            kit.section("Compras de executivos", "formulário 4 da SEC")
            if an.asset.market != "EUA":
                kit.empty("Só para empresas americanas.")
            else:
                key = f"_ins_{d['simbolo']}"
                if st.button("Consultar a SEC", key="ins"):
                    try:
                        with kit.progress("Lendo formulários") as p:
                            st.session_state[key] = insiders.get(an.asset, p)
                    except ProviderError as x:
                        st.error(str(x))
                r = st.session_state.get(key)
                if not r:
                    kit.empty("A primeira consulta lê até 60 formulários e leva alguns segundos.")
                else:
                    st.write(r["texto"])
                    if r["compras"]:
                        kit.html(theme.table([("Data", ""), ("Quem", "w"), ("Preço", "r"), ("Valor", "r")], [[f"{b['data'][8:]}/{b['data'][5:7]}/{b['data'][:4]}", f"{esc(b['nome'])}<br><span style='color:var(--muted);font-size:.78rem'>{esc(b['cargo'])}</span>", num(b["preco"]), big(b["valor"], "USD")] for b in r["compras"][:12]], scroll=False))
                    kit.source(f"{r['formularios']} formulários em {r['dias']} dias" + (" (só os mais recentes)" if r["cortado"] else "") + f"; {r['vendas']} venda(s), que dizem pouco: muitas são programadas ou para pagar imposto.")
if plan and st.button("Levar este plano para a calculadora", icon=":material/calculate:"):
    st.session_state["calc"] = {"ativo": d["simbolo"], "entrada": plan["entrada"], "stop": plan["stop"], "alvo": plan["alvo1"]}
    st.switch_page("paginas/calculadora.py")
