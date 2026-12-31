"""Dashboard: o plano primeiro; depois mercados, juros, radar, carteira e alertas."""
from datetime import date

import streamlit as st

from pwass.data import calendar, history, macro
from pwass.services import alerts, monitor, plano, scheduler, wallet
from pwass.ui import kit, theme
from pwass.ui.kit import badge, esc, money, num, pct

MERC = {"Brasil": ("B3", [("^BVSP", "Ibovespa", 0), ("SMAL11", "Small caps", 2), ("PETR4", "Petrobras", 2), ("VALE3", "Vale", 2), ("BRL=X", "Dólar", 4)]),
        "Estados Unidos": ("EUA", [("^GSPC", "S&P 500", 0), ("^NDX", "Nasdaq", 0), ("^RUT", "Russell", 0), ("^VIX", "VIX", 2), ("GC=F", "Ouro", 0)]),
        "Cripto": ("CRIPTO", [("BTC", "Bitcoin", 0), ("ETH", "Ethereum", 2), ("SOL", "Solana", 2)])}

kit.header("Dashboard", "Seu plano, a carteira e os mercados")

# ------------------------------------------------------------------ plano
kit.section("Seu plano")
if not plano.current():
    kit.empty("Você ainda não definiu o plano: quanto em cada classe, o tamanho da reserva e o aporte mensal. É ele que diz para onde vai o dinheiro novo.")
else:
    S = plano.situation()
    P_ = S["plano"]
    it = [("Investido hoje", money(S["total"]), f"mais {money(S['reserva'])} de reserva")]
    if P_["reserva_meta"]:
        it.append(("Reserva", pct(min(S["reserva"] / P_["reserva_meta"], 1), 0, False), f"de {money(P_['reserva_meta'])}"))
    if S["total"]:
        w = max(S["classes"], key=lambda x: abs(x["desvio"]))
        it.append(("Maior desvio", esc(w["classe"]), f"{pct(w['peso'], 0, False)} para um alvo de {pct(w['alvo'], 0, False)}"))
    if P_["aporte_mensal"]:
        r = plano.contribution(P_["aporte_mensal"], S)
        d = r["destinos"][0] if r["destinos"] else None
        it.append(("Próximo aporte", "Reserva" if r["reserva"] else esc(d["ativo"] or d["classe"]) if d else "—", money(r["reserva"] or (d["valor"] if d else 0)) + (f", de {money(P_['aporte_mensal'])}" if not d or r["reserva"] or d["valor"] < P_["aporte_mensal"] else "")))
    kit.grid(it)
if st.button("Abrir o plano" if plano.current() else "Definir o plano"):
    st.switch_page("paginas/plano.py")


@st.cache_data(ttl=120, show_spinner="Atualizando mercados...")
def quotes() -> dict:
    from concurrent.futures import ThreadPoolExecutor

    def one(t):
        try:
            h = history.get(t)
            c = h.df["Close"]
            return t, {"p": h.price, "d": h.price / float(c.iloc[-2]) - 1, "s": c.iloc[-60:].tolist(), "e": h.freshness, "f": h.source_name,
                       "h": (h.quote_time or h.updated).isoformat()}
        except Exception:  # noqa: BLE001 — um índice fora do ar não derruba o painel
            return t, None
    with ThreadPoolExecutor(4) as ex:
        return dict(ex.map(one, [t for _, l in MERC.values() for t, _, _ in l]))


q = quotes()
cols = st.columns(3)
for col, (name, (mk, items)) in zip(cols, MERC.items()):
    state = "24 h" if mk == "CRIPTO" else "aberto" if calendar.is_open(mk) else "fechado"
    kit.section(name, state, col)
    out = []
    for t, label, d in items:
        x = q.get(t)
        out.append(f'<div class="ix-mk"><span>{esc(label)}</span>' + (
            f'{theme.spark_img(x["s"])}<span class="r">{num(x["p"], d)}</span><span class="r">{theme.colored_pct(x["d"], 2)}</span>'
            if x else '<span></span><span class="r">—</span><span class="r">indisponível</span>') + "</div>")
    kit.html(f'<div class="ic-panel">{"".join(out)}</div>', col)
ok = [x for x in q.values() if x]
if ok:
    kit.source(f"Fontes: {', '.join(sorted({x['f'] for x in ok}))}. Bolsas com atraso de ~15 min no pregão; cripto quase em tempo real. "
               f"Último dado: {kit.when(max(x['h'] for x in ok))}. A linha mostra 60 candles diários.")
else:
    kit.empty("Sem conexão com as fontes e sem cópia salva. Verifique a internet; o resto do app continua funcionando com o que já foi baixado.")

# ------------------------------------------------------------------ juros e inflação
kit.section("Juros e inflação")
it, src = [], []
try:
    b, when, old = macro.brazil()
    it += [("Selic", f"{num(b['selic']['valor'])}%", "meta ao ano"), ("IPCA 12 meses", f"{num(b['ipca_12m']['valor'])}%", f"até {b['ipca_12m']['data'][5:7]}/{b['ipca_12m']['data'][:4]}"),
           ("IPCA esperado", f"{num(b['focus_ipca']['valor'])}%", "próximos 12 meses, Focus")]
    src.append("Banco Central" + (" (última cópia)" if old else ""))
except Exception:  # noqa: BLE001
    it.append(("Selic e IPCA", "—", "Banco Central indisponível"))
try:
    t, when, old = macro.rates_br()
    it += [("Tesouro Prefixado", f"{num(t['pre']['taxa'])}%", f"vence em {t['pre']['vencimento'][:4]}"), ("Tesouro IPCA+", f"{num(t['ipca']['taxa'])}%", f"juro real, vence em {t['ipca']['vencimento'][:4]}")]
    src.append(f"Tesouro Direto de {t['data'][8:]}/{t['data'][5:7]}")
except Exception:  # noqa: BLE001
    it.append(("Tesouro Direto", "—", "indisponível"))
try:
    y, when, old = macro.us_yield10()
    it.append(("Treasury 10 anos", f"{num(y['valor'])}%", f"{y['data'][8:]}/{y['data'][5:7]}"))
    src.append(y["fonte"])
except Exception:  # noqa: BLE001
    it.append(("Treasury 10 anos", "—", "indisponível"))
kit.grid(it)
if src:
    kit.source("Fontes: " + ", ".join(src) + ".")

left, right = st.columns([1.7, 1], gap="large")
# ------------------------------------------------------------------ radar
with left:
    kit.section("Radar", "melhores leituras da sua lista")
    rs = monitor.results()
    if not rs:
        kit.empty("O radar ainda não rodou. Ele começa sozinho poucos segundos depois de abrir o app e leva cerca de um minuto na primeira vez.")
    else:
        good = [r for r in rs if r["decisao"] in ("COMPRA", "COMPRA PARCIAL")]
        obs = [r for r in rs if r["decisao"] == "AGUARDAR" and "SINAL" in (r["A"], r["B"])]
        if not good:
            st.write(f"Nenhum dos {len(rs)} ativos atende aos critérios de compra agora" + (f"; {len(obs)} com sinal em observação" if obs else "") + ". Os mais próximos:")
        body = [[f"<b>{esc(r['simbolo'])}</b>", badge(r["decisao"], kit.DEC_BADGE[r["decisao"]]), str(r["nota"]), esc(r["motivo"])] for r in rs[:6]]
        kit.html(theme.table([("Ativo", ""), ("Avaliação", ""), ("Qualidade", "r"), ("Motivo", "w")], body, scroll=False))
        c1, c2 = st.columns([1, 1])
        s = c1.selectbox("Abrir análise", [r["simbolo"] for r in rs], label_visibility="collapsed")
        if c2.button("Abrir análise", width="stretch"):
            kit.open_asset(s)
        kit.source(f"Última varredura: {kit.when(max(r['varrido'] for r in rs))}.")
    prox = sorted((r for r in rs if (r.get("evento") or {}).get("data") and r["evento"]["data"] >= str(date.today())), key=lambda r: r["evento"]["data"])[:5]
    if prox:
        kit.section("Próximos balanços", "da sua lista")
        kit.rows([(esc(r["simbolo"]), f"{date.fromisoformat(r['evento']['data']):%d/%m/%Y}" + (" (estimada)" if r["evento"]["estimada"] else "")) for r in prox])
# ------------------------------------------------------------------ carteira e alertas
with right:
    kit.section("Carteira")
    if not wallet.operations():
        kit.empty("Nenhuma operação cadastrada. Registre a primeira compra na tela Carteira.")
    else:
        t = wallet.snapshot(refresh=False)["totais"]
        kit.rows([("Valor de mercado", f"<b>{money(t['valor'])}</b>"), ("Resultado não realizado", theme.colored_pct(t["nao_realizado"] / t["investido"] if t["investido"] else None)),
                  ("Proventos recebidos", money(t["proventos"])), ("Exposição cambial", pct(t["exterior"], 0, False))])
    kit.section("Alertas")
    hs = alerts.history(5)
    if not hs:
        kit.empty("Nenhum alerta disparado. Crie os seus na tela Radar.")
    for a in hs:
        kit.html(f'<div class="ic-alert"><b>{esc(a["simbolo"])}</b> <span style="color:var(--muted)">{kit.when(a["criado"], short=True)}</span><br>{esc(a["mensagem"])}</div>')
cfg = scheduler.settings()
kit.source("Atualização automática " + ("ligada" if cfg["ativo"] else "desligada") + " enquanto o app está aberto. Ajuste os intervalos em Configurações.")
