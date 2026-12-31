"""Estratégias A e B: regras, validação fora da amostra e backtest por ativo."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from pwass.data import history
from pwass.data.assets import InvalidTicker, ref_group
from pwass.engine import quant as Q
from pwass.services import analysis, scheduler
from pwass.ui import charts, kit, theme
from pwass.ui.kit import badge, esc, num, pct

kit.header("Estratégias", "Duas estratégias, regras fixas e testes fora da amostra")
cfg = Q.config()
t1, t2, t3 = st.tabs(["Validação", "Testar em um ativo", "Regras e parâmetros"])


def fig(series: dict, h=320, pct_axis=False, log=False):
    t, f = theme.tokens(), go.Figure()
    for (n, s), c in zip(series.items(), (t["accent"], t["muted"], t["warn"])):
        f.add_scatter(x=s.index, y=s.values, name=n, line=dict(color=c, width=1.7))
    f.update_layout(height=h, **charts.layout())
    f.update_yaxes(tickformat=".0%" if pct_axis else None, type="log" if log else None)
    return f


with t1:
    st.write("Cada estratégia é julgada pelos 40% mais recentes do histórico, que não participaram da escolha das regras. Para ser chamada de validada, precisa passar em **todos** os testes.")
    res = {g: analysis.validation_status(g) for g in kit.GRUPO}
    body = []
    for g, r in res.items():
        for sid in "AB":
            v = r.get(sid)
            if v and "fora" in v:
                f = v["fora"]
                body.append([esc(kit.GRUPO[g]), f"{sid}. {esc(cfg[sid]['nome'])}", badge(v["situacao"].capitalize(), kit.VAL_BADGE[v["situacao"]]), str(f["operacoes"]), pct(f["acerto"], 0, False),
                             num(f["profit_factor"]), f"{num(f['expectativa_r'])} R", f"{sum(t['ok'] for t in v['testes'])} de {len(v['testes'])}"])
            else:
                body.append([esc(kit.GRUPO[g]), f"{sid}. {esc(cfg[sid]['nome'])}", badge("Não testada", "mute"), *["—"] * 5])
    kit.html(theme.table([("Mercado", ""), ("Estratégia", ""), ("Situação", ""), ("Operações", "r"), ("Acerto", "r"), ("Profit factor", "r"), ("Expectativa", "r"), ("Testes aprovados", "r")], body, scroll=False))
    kit.source("Números fora da amostra, já com custos. Só estratégia validada gera compra. O sinal das outras fica em observação, como operação de papel, e o resultado aparece em Histórico.")
    if st.button("Refazer a validação completa", help="Baixa o histórico do universo e leva de 2 a 5 minutos."):
        with kit.progress("Preparando") as p:
            ok, msg = scheduler.run("validacao", progress=p)
        (st.success if ok else st.error)(msg)
        if ok:
            st.rerun()
    c1, c2 = st.columns(2)
    g = c1.selectbox("Mercado", list(kit.GRUPO), format_func=kit.GRUPO.get)
    sid = c2.selectbox("Estratégia", ["A", "B"], format_func=lambda s: f"{s}. {cfg[s]['nome']}")
    v = res[g].get(sid)
    if not v or "fora" not in v:
        kit.empty("Esta combinação ainda não foi testada com os parâmetros atuais. Rode a validação completa.")
    else:
        a, b = st.columns([1.1, 1], gap="large")
        with a:
            kit.section("Testes")
            kit.html(theme.table([("Teste", ""), ("Resultado", ""), ("Medido", "")], [[esc(t["teste"]), badge("passou", "ok") if t["ok"] else badge("não passou", "bad"), esc(t["valor"].replace(".", ","))] for t in v["testes"]], scroll=False))
            kit.section("Treino contra fora da amostra")
            L = [("Operações", "operacoes", lambda x: num(x, 0)), ("Taxa de acerto", "acerto", lambda x: pct(x, 0, False)), ("Profit factor", "profit_factor", num), ("Expectativa (R)", "expectativa_r", num),
                 ("Ganho médio ÷ perda média", "payoff", num), ("Duração média (dias)", "dias", lambda x: num(x, 0))]
            kit.html(theme.table([("", ""), ("Treino", "r"), ("Fora da amostra", "r")], [[n, f(v["treino"][k]), f(v["fora"][k])] for n, k, f in L], scroll=False))
        with b:
            kit.section("Carteira com todos os ativos", "fora da amostra")
            M = [("Retorno acumulado", "retorno"), ("Retorno ao ano", "cagr"), ("Sharpe", "sharpe"), ("Sortino", "sortino"), ("Pior queda", "drawdown")]
            kit.html(theme.table([("", ""), ("Estratégia", "r"), ("Mesma exposição", "r"), ("Comprar e segurar", "r")], [[n, *[(num if k in ("sharpe", "sortino") else pct)(v[w][k]) for w in ("carteira_fora", "mesma_exposicao", "bh_fora")]] for n, k in M], scroll=False))
            kit.source(f"Fatias iguais em {len(v['ativos'])} ativos; posicionada {pct(v['exposicao_fora'], 0, False)} do tempo, com o resto rendendo juro ({pct(v['juro_fora'], 1, False)} ao ano no período). “Mesma exposição” deixa essa parte sempre investida nos mesmos ativos, sem escolher a hora.")
            x = v["extras"]
            kit.section("Risco das operações")
            kit.rows([("Média das 5% piores", f"{num(x['cvar_r'])} R"), ("Maior sequência de perdas", str(x["seq_perdas"])), ("Ganho que vem das 10% melhores", pct(x["concentracao"], 0, False)),
                      ("Expectativa provável (90%)", f"{num(v['faixa_expectativa'][0])} a {num(v['faixa_expectativa'][1])} R")])
            m = v["monte_carlo"]
            if m.get("n"):
                kit.section("Monte Carlo", f"{m['n']} sorteios, 1% de risco por operação")
                kit.rows([("Retorno mediano", pct(m["ret_p50"])), ("Pior cenário de 5%", pct(m["ret_p5"])), ("Queda máxima mediana", pct(m["dd_p50"])), ("Queda máxima no pior 5%", pct(m["dd_p5"])), ("Chance de terminar no prejuízo", pct(m["prob_perda"], 0, False))])
        cv = v["curva"]
        ix = pd.to_datetime(cv["d"])
        kit.section("Curva desde 2010", "escala logarítmica; a linha vertical separa treino e teste")
        f = fig({"Estratégia": pd.Series(cv["e"], ix), "Comprar e segurar": pd.Series(cv["b"], ix)}, log=True)
        f.add_vline(x=pd.Timestamp(v["corte"]), line=dict(color=theme.tokens()["warn"], dash="dot"))
        st.plotly_chart(f, width="stretch")
        a, b = st.columns(2, gap="large")
        with a:
            kit.section("Walk-forward", "escolhe no passado, mede no futuro")
            kit.html(theme.table([("Janela", ""), ("Ops", "r"), ("Expectativa", "r"), ("Profit factor", "r"), ("Parâmetros escolhidos", "w")],
                                 [[f"{pd.Timestamp(x['inicio']):%m/%y} a {pd.Timestamp(x['fim']):%m/%y}", str(x["ops"]), f"{num(x['expectativa_r'])} R", num(x["profit_factor"]), esc(", ".join(f"{k} {str(w).replace('.', ',')}" for k, w in x["parametros"].items()))] for x in v["walk_forward"]], scroll=False))
        with b:
            kit.section("Sensibilidade", "todas as combinações testadas")
            s = v["sensibilidade"]
            ks = [k for k in s[0] if k not in ("exp_treino", "exp_fora", "pf_fora", "ops_fora")]
            kit.html(theme.table([(k, "r") for k in ks] + [("Treino (R)", "r"), ("Fora (R)", "r"), ("Ops", "r")], [[*[str(x[k]).replace(".", ",") for k in ks], num(x["exp_treino"]), num(x["exp_fora"]), str(x["ops_fora"])] for x in s]))
        theme.note(esc(v["aviso"]), warn=True)
        kit.source(f"Rodado em {kit.when(v.get('criado'))}. Custo de {pct(v['custo_lado'], 2, False)} por lado. Ativos: {', '.join(v['ativos'])}.")

with t2:
    with st.form("bt", border=False):
        a, b, c, d, e = st.columns([1.2, 1.6, 1, 1, 1], vertical_alignment="bottom")
        tk = a.text_input("Ativo", st.session_state.get("ativo", "PETR4"))
        sid = b.selectbox("Estratégia", ["A", "B"], format_func=lambda s: f"{s}. {cfg[s]['nome']}")
        ini = c.number_input("Desde", 2000, 2030, 2010)
        modo = d.selectbox("Entrada da B", ["rompimento", "reteste"])
        run = e.form_submit_button("Testar", type="primary", width="stretch")
    if run:
        st.session_state["bt"] = (tk, sid, ini, modo)
    if bt := st.session_state.get("bt"):
        tk, sid, ini, modo = bt
        try:
            h = history.get(tk)
        except (InvalidTicker, history.DataUnavailable) as e:
            st.error(str(e))
            st.stop()
        grp = ref_group(h.asset)
        p = {**cfg[sid], **({"entrada": modo} if sid == "B" else {})}
        cost = Q.cost_side(cfg, grp)
        r = Q.backtest(h.closed, sid, p, cfg, cost, f"{ini}-01-01")
        s = Q.summary(r, h.asset.ppy, 0.0, cfg["imposto"][grp])
        if not s["operacoes"]:
            kit.empty("Nenhuma operação no período. As regras não foram atendidas, e o app não força entradas.")
        else:
            kit.grid([("Retorno acumulado", pct(s["retorno"]), f"comprar e segurar: {pct(s['bh_retorno'])}"), ("Retorno ao ano", pct(s["cagr"]), f"comprar e segurar: {pct(s['bh_cagr'])}"), ("Depois do imposto", pct(s["cagr_liquido"]), "ao ano, estimativa"),
                      ("Sharpe", num(s["sharpe"]), f"comprar e segurar: {num(s['bh_sharpe'])}"), ("Sortino", num(s["sortino"]), ""), ("Pior queda", pct(s["drawdown"]), f"comprar e segurar: {pct(s['bh_drawdown'])}"),
                      ("Operações", str(s["operacoes"]), f"{num(s['dias'], 0)} dias em média"), ("Taxa de acerto", pct(s["acerto"], 0, False), ""), ("Profit factor", num(s["profit_factor"]), ""), ("Expectativa", f"{num(s['expectativa_r'])} R", "por operação"),
                      ("Ganho ÷ perda", num(s["payoff"]), "médios"), ("Exposição", pct(s["exposicao"], 0, False), "do tempo")])
            eq = pd.DataFrame({"Estratégia": (1 + r.daily).cumprod(), "Comprar e segurar": (1 + r.bh).cumprod()})
            st.plotly_chart(fig(eq, log=True), width="stretch")
            st.plotly_chart(fig({n: x / x.cummax() - 1 for n, x in eq.items()}, 200, True), width="stretch")
            kit.section("Operações", "mais recentes primeiro")
            kit.html(theme.table([("Entrada", ""), ("Preço", "r"), ("Stop", "r"), ("Alvo 1", "r"), ("Saída", ""), ("Preço", "r"), ("Motivo", ""), ("Dias", "r"), ("R", "r"), ("Resultado", "r")],
                                 [[f"{x['Entrada']:%d/%m/%y}", num(x["Preço entrada"]), num(x["Stop"]), num(x["Alvo 1"]), f"{x['Saída']:%d/%m/%y}", num(x["Preço saída"]), esc(x["Motivo"]), str(x["Dias"]), num(x["R"], 1), theme.colored_pct(x["Retorno"])]
                                  for x in r.trades.iloc[::-1].head(80).to_dict("records")]))
            kit.source(f"{h.source_name}, até {h.closed.index[-1]:%d/%m/%Y}. Sinal no fechamento, execução na abertura seguinte, custo de {pct(cost, 2, False)} por lado, 100% do capital por operação. Simulação do passado: não é resultado real."
                       + (" Amostra pequena (menos de 30 operações)." if s["operacoes"] < 30 else ""))

with t3:
    a, b = st.columns(2, gap="large")
    A, B = cfg["A"], cfg["B"]
    kit.section(f"A. {A['nome']}", box=a)
    kit.bullets([f"MM{A['mm_rapida']} acima da MM{A['mm_lenta']} e preço acima da MM{A['mm_lenta']}.", f"EMA{A['ema_curta']} acima da EMA{A['ema_media']}.", f"Nos últimos {A['janela_pullback']} candles o preço recuou até a região EMA{A['ema_curta']}–EMA{A['ema_media']} sem perdê-la.",
                 f"RSI 14 entre {A['rsi_min']} e {A['rsi_max']}: filtro, não sinal.", "Retomada: fechamento acima da máxima anterior e da EMA20, em candle de alta.", f"Stop {num(A['stop_atr'], 1)} ATR abaixo da mínima do recuo. Alvos em {num(A['alvo1_r'], 1)}× e {num(A['alvo2_r'], 1)}× o risco.", f"Sai por tempo depois de {A['max_dias']} candles."], "accent", a)
    kit.section(f"B. {B['nome']}", box=b)
    kit.bullets([f"{B['janela']} candles em faixa de no máximo {num(B['largura_atr'], 0)} ATR, sem deslocamento líquido: consolidação.", "Fechamento acima do topo da faixa, na metade de cima do candle.", f"Volume de pelo menos {num(B['volume_min'], 1)}× a média de 20 dias.", f"Preço acima da MM{B['mm_tendencia']}.",
                 f"Volatilidade abaixo do percentil {B['vol_percentil_max']} e preço a no máximo {num(B['extensao_max_atr'], 0)} ATR do rompimento.", f"Entrada no rompimento ou no reteste. Stop {num(B['stop_atr'], 1)} ATR abaixo da resistência rompida.", f"Alvos em {num(B['alvo1_r'], 1)}× e {num(B['alvo2_r'], 1)}×; sai por tempo depois de {B['max_dias']} candles."], "accent", b)
    kit.section("Nas duas")
    kit.bullets([f"No alvo 1 vende {pct(cfg['parcial_no_alvo1'], 0, False)} e sobe o stop do restante para o preço de entrada.", f"Operação com stop a mais de {num(cfg['risco_max_atr'], 1)} ATR é descartada.", "Se stop e alvo cabem no mesmo candle, conta o stop."])
    kit.source("Para mudar parâmetros, custos ou imposto, edite config/estrategias_ab.yaml. Ao mudar, a estratégia volta a “não testada” até a validação rodar de novo.")
