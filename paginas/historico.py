"""Histórico de análises: o que o app disse antes e o que aconteceu depois."""
import json

import streamlit as st

from pwass.core import db
from pwass.data import history
from pwass.engine import track
from pwass.services import acertos
from pwass.ui import kit, theme
from pwass.ui.kit import badge, esc, money, num, pct

kit.header("Histórico de análises", "O que o app disse antes e o que o preço fez depois")
syms = [r["simbolo"] for r in db.query("SELECT DISTINCT simbolo FROM analises ORDER BY simbolo")]
if not syms:
    kit.empty("Nenhuma análise salva ainda. Toda análise feita em Analisar ativo ou no radar aparece aqui.")
    st.stop()
t1, t2 = st.tabs(["Acertos do app", "Análise por análise"])
with t1:
    n = st.segmented_control("Prazo", list(acertos.PRAZOS), format_func=acertos.PRAZOS.get, default=20) or 20
    A = acertos.report(n)
    if not A["grupos"]:
        kit.empty(f"Nenhuma avaliação completou {acertos.PRAZOS[n]} ainda. {A['abertas']} em aberto; o placar se preenche sozinho com o uso.")
    else:
        kit.html(theme.table([("O que o app disse", ""), ("Casos", "r"), ("Retorno mediano", "r"), ("Subiram", "r"), ("Contra o índice", "r"), ("Bateram o índice", "r"), ("Amostra", "")],
                             [[esc(g.capitalize() if g.isupper() else g), str(x["n"]), theme.colored_pct(x["mediana"]), pct(x["subiu"], 0, False), theme.colored_pct(x["excesso"]), pct(x["bateu"], 0, False) if x["bateu"] is not None else "—",
                               badge("suficiente", "ok") if x["suficiente"] else badge("pequena", "mute")] for g, x in A["grupos"].items()], scroll=False))
        kit.source(f"{A['abertas']} caso(s) ainda em aberto. Compra na abertura seguinte à avaliação, com proventos e sem custos. Um caso por ativo e semana. Índices: BOVA11, SPY e Bitcoin. Abaixo de {track.MINIMO} casos, não conclua nada.")
        kit.bullets(["O app acerta quando “Não comprar” fica atrás do índice e os sinais ficam na frente. Se não for assim depois de muitos casos, o sinal não tem valor."])
with t2:
    c1, c2 = st.columns([1, 2])
    s = c1.selectbox("Ativo", ["Todos", *syms])
    dec = c2.multiselect("Avaliação", ["COMPRA", "COMPRA PARCIAL", "AGUARDAR", "NÃO COMPRAR"], placeholder="Todas")
    q, args = "SELECT id,criado,simbolo,preco,moeda,decisao,qualidade,confiabilidade FROM analises WHERE 1=1", []
    if s != "Todos":
        q, args = q + " AND simbolo=?", [s]
    if dec:
        q, args = q + f" AND decisao IN ({','.join('?' * len(dec))})", args + dec
    rows = db.query(q + " ORDER BY id DESC LIMIT 300", args)
    last = {r["simbolo"]: r["c"] for r in db.query("SELECT simbolo, c FROM precos p WHERE tf='1d' AND ts=(SELECT MAX(ts) FROM precos WHERE simbolo=p.simbolo AND tf='1d')")}
    if not rows:
        kit.empty("Nenhuma análise com esses filtros.")
        st.stop()
    kit.html(theme.table([("Quando", ""), ("Ativo", ""), ("Avaliação", ""), ("Preço na época", "r"), ("Último preço", "r"), ("Desde então", "r"), ("Qualidade", "r"), ("Confiabilidade", "r")],
                         [[kit.when(r["criado"], short=True), f"<b>{esc(r['simbolo'])}</b>", badge(r["decisao"], kit.DEC_BADGE[r["decisao"]]), money(r["preco"], r["moeda"]), money(last.get(r["simbolo"]), r["moeda"]),
                           theme.colored_pct(last[r["simbolo"]] / r["preco"] - 1) if r["simbolo"] in last else "—", num(r["qualidade"], 0), num(r["confiabilidade"], 0)] for r in rows]))
    kit.source("“Desde então” não desconta proventos nem desdobramentos posteriores. O último preço é o da cópia local.")
    kit.section("Comparar duas análises")
    o = {r["id"]: f"{r['simbolo']} em {kit.when(r['criado'], short=True)}: {r['decisao'].lower()}" for r in rows}
    a, b = st.columns(2)
    i = a.selectbox("Primeira", list(o), format_func=o.get, index=min(1, len(o) - 1))
    j = b.selectbox("Segunda", list(o), format_func=o.get)
    X = [json.loads(db.one("SELECT dados FROM analises WHERE id=?", (k,))["dados"]) for k in (i, j)]

    def line(d):
        f, p = d.get("justo") or {}, d["plano"] or {}
        return [money(d["preco"], d["moeda"]), d["decisao"].capitalize(), d["motivo"], str(d["pontuacao"]["nota"]), f"{d['mtf']['principal']} / {d['mtf']['intermediaria']}", d["estrutura"]["texto"], d["A"]["situacao"].capitalize(), d["B"]["situacao"].capitalize(),
                num(d["indicadores"]["rsi"], 0), money(p.get("entrada"), d["moeda"]), money(p.get("stop"), d["moeda"]), money(f["valores"]["Base"], d["moeda"]) if f.get("disponivel") else "—", (f.get("veredito") or "—").capitalize()]

    L = ["Preço", "Avaliação", "Motivo", "Qualidade", "Semanal / diário", "Estrutura", "Estratégia A", "Estratégia B", "RSI", "Entrada", "Stop", "Valor justo", "Fundamentos"]
    kit.html(theme.table([("", ""), (o[i], "w"), (o[j], "w")], [[n, esc(x), f"<b style='color:var(--text)'>{esc(y)}</b>" if x != y else esc(y)] for n, x, y in zip(L, line(X[0]), line(X[1]))], scroll=False))
