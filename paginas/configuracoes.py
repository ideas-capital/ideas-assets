"""Configurações: integrações, chaves, automação, backup, cache e logs."""
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from pwass.core import db, log, paths, secrets
from pwass.data import fundamentals
from pwass.services import health, notify, scheduler
from pwass.ui import kit, theme
from pwass.ui.kit import badge, esc, num

kit.header("Configurações")
t = st.tabs(["Integrações", "Chaves", "Atualização automática", "Backup", "Manutenção e logs"])

with t[0]:
    if st.button("Testar todas agora", type="primary"):
        with kit.progress("Testando") as p:
            health.test_all(p)
    K = {"ok": ("Funcionando", "ok"), "falha": ("Com falha", "bad"), "pausa": ("Em pausa", "warn"), "sem uso": ("Ainda não usada", "mute")}
    kit.html(theme.table([("Fonte", ""), ("Situação", ""), ("Último sucesso", ""), ("Falhas", "r"), ("Resposta", "r"), ("Atraso e limite", "w"), ("Para que serve", "w")],
                         [[f"<b>{esc(x['nome'])}</b>" + (f"<br><span style='color:var(--muted);font-size:.78rem'>{esc(x['chave'])}</span>" if x["chave"] else ""), badge(*K[x["estado"]]), kit.when(x["ultimo_ok"], short=True), f"{x['falhas']} de {x['chamadas']}",
                           f"{x['latencia']} ms" if x["latencia"] else "—", esc(x["atraso"]) + "<br>" + esc(x["limite"]), esc(x["serve"]) + (f"<br><span style='color:var(--down)'>{esc(x['erro'])}</span>" if x["erro"] and x["estado"] != "ok" else "")] for x in health.panel()]))
    kit.source("Depois de 3 falhas seguidas a fonte entra em pausa de 1 a 15 minutos e o app usa a reserva ou a cópia local.")
    dv = db.query("SELECT * FROM divergencias ORDER BY id DESC LIMIT 30")
    kit.section("Divergências entre fontes", "diferenças acima de 0,5%")
    if dv:
        kit.html(theme.table([("Data", ""), ("Ativo", ""), ("Fonte usada", ""), ("Valor", "r"), ("Outra fonte", ""), ("Valor", "r"), ("Diferença", "r")],
                             [[f"{x['data'][8:]}/{x['data'][5:7]}/{x['data'][:4]}", esc(x["simbolo"]), esc(x["fonte_usada"]), num(x["valor_usado"]), esc(x["fonte_outra"]), num(x["valor_outro"]), theme.colored_pct(x["diferenca"], 2)] for x in dv]))
    else:
        kit.empty("Nenhuma divergência registrada.")

with t[1]:
    st.write("Nenhuma chave é obrigatória. Elas ficam em `.streamlit/secrets.toml`, neste computador, fora do git e fora do backup.")
    for k, (n, url, why) in secrets.KNOWN.items():
        has = secrets.get(k)
        with st.expander(f"{n}: {'configurada' if has else 'não configurada'}"):
            st.write(why)
            st.markdown(f"[Onde obter]({url})")
            v = st.text_input(k, type="default" if k == "SEC_USER_AGENT" else "password", placeholder="Cole a chave" if not has else "Já existe uma; cole outra para trocar", key=f"k_{k}")
            a, b = st.columns(2)
            if a.button("Salvar", key=f"s_{k}", disabled=not v):
                try:
                    secrets.save(k, v)
                    st.session_state["_ia_ops"] = None
                    if k == "SEC_USER_AGENT":
                        fundamentals.clear()
                    st.success("Chave salva.")
                except (ValueError, OSError) as e:
                    st.error(str(e))
            if has and b.button("Apagar", key=f"x_{k}"):
                secrets.save(k, "")
                st.rerun()

with t[2]:
    c = scheduler.settings()
    with st.form("auto"):
        on = st.toggle("Atualizar sozinho enquanto o app estiver aberto", c["ativo"])
        a, b, d, e = st.columns(4)
        br = a.number_input("Brasil (min)", 5, 720, int(c["Brasil"]), 5)
        us = b.number_input("EUA (min)", 5, 720, int(c["EUA"]), 5)
        cr = d.number_input("Cripto (min)", 5, 720, int(c["Cripto"]), 5)
        ca = e.number_input("Carteira (min)", 10, 720, int(c["carteira"]), 5)
        vd = st.number_input("Refazer a validação das estratégias a cada (dias)", 7, 365, int(c["validacao_dias"]))
        nt = st.toggle("Notificações do Windows", db.get_config("notificar", True))
        au = st.toggle("Avisar mudanças de avaliação e setups dos ativos do radar", db.get_config("alertas_auto", True))
        if st.form_submit_button("Salvar", type="primary"):
            db.set_config("automacao", {"ativo": on, "Brasil": br, "EUA": us, "Cripto": cr, "carteira": ca, "validacao_dias": vd})
            db.set_config("notificar", nt)
            db.set_config("alertas_auto", au)
            st.success("Salvo.")
    kit.source("Bolsas são consultadas só no pregão e uma vez depois do fechamento. Cripto, o dia todo. Fechou o app, para; ao abrir, ele recupera o atraso.")
    if st.button("Testar notificação"):
        ok = notify.send("IDEAS CAPITAL", "As notificações estão funcionando.")
        (st.success if ok else st.warning)("Notificação enviada ao Windows." if ok else "O Windows não aceitou a notificação. Veja Configurações do Windows > Sistema > Notificações." if notify.supported() else "Notificações só funcionam no Windows.")
    st_ = scheduler.status()
    if st_:
        N = {"radar_Brasil": "Radar Brasil", "radar_EUA": "Radar EUA", "radar_Cripto": "Radar cripto", "carteira": "Carteira", "manutencao": "Manutenção e backup", "validacao": "Validação das estratégias"}
        kit.html(theme.table([("Tarefa", ""), ("Última vez", ""), ("Situação", ""), ("Duração", "r"), ("Detalhe", "w")], [[N.get(x["nome"], x["nome"]), kit.when(x["ultima"], short=True), badge("ok", "ok") if x["status"] == "ok" else badge("falha", "bad"), f"{num(x['duracao_s'], 0)} s", esc(x["detalhe"])] for x in st_], scroll=False))

with t[3]:
    st.write("O backup leva carteira, alertas, metas, análises, lista do radar e preços. Use para passar tudo do notebook para o desktop. As chaves não vão junto.")
    if st.button("Criar backup agora", type="primary"):
        st.session_state["bk"] = str(db.backup())
    if (f := st.session_state.get("bk")) and Path(f).exists():
        st.download_button("Baixar o backup", Path(f).read_bytes(), Path(f).name, "application/octet-stream")
        kit.source(f"Também está em {f}")
    fs = sorted(paths.backup_dir().glob("*.db"), key=lambda x: x.stat().st_mtime, reverse=True)
    if fs:
        kit.html(theme.table([("Arquivo", ""), ("Data", ""), ("Tamanho", "r")], [[esc(x.name), f"{pd.Timestamp(x.stat().st_mtime, unit='s', tz='America/Sao_Paulo'):%d/%m/%Y %H:%M}", f"{num(x.stat().st_size / 1e6, 1)} MB"] for x in fs[:15]], scroll=False))
    kit.section("Restaurar")
    src = st.radio("De onde", ["Arquivo enviado", "Backup desta pasta"], horizontal=True)
    up = st.file_uploader("Arquivo .db", type="db") if src[0] == "A" else None
    pk = st.selectbox("Backup", fs, format_func=lambda x: x.name) if src[0] == "B" and fs else None
    sure = st.checkbox("Entendo que os dados atuais serão substituídos (uma cópia deles é guardada antes)")
    if st.button("Restaurar", disabled=not sure or not (up or pk)):
        try:
            if up:
                with tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "r.db"
                    p.write_bytes(up.getvalue())
                    s = db.restore(p)
            else:
                s = db.restore(pk)
            st.session_state.pop("_an", None)
            st.success(f"Restaurado. A versão anterior ficou em {s.name}.")
        except db.BancoInvalido as e:
            st.error(str(e))

with t[4]:
    a, b = st.columns(2, gap="large")
    with a:
        kit.section("Armazenamento")
        n = lambda q: num(db.one(q)["n"], 0)  # noqa: E731
        kit.rows([("Banco de dados", f"{num(db.size_mb(), 1)} MB"), ("Candles guardados", n("SELECT COUNT(*) n FROM precos")), ("Ativos conhecidos", n("SELECT COUNT(*) n FROM ativos")), ("Análises", n("SELECT COUNT(*) n FROM analises")),
                  ("Espaço livre no disco", f"{num(db.free_disk_gb(), 0)} GB"), ("Pasta", esc(paths.data_dir()))])
    with b:
        kit.section("Limpeza")
        st.write("Apaga cotações e fundamentos baixados. Carteira, alertas e análises ficam. Os dados voltam na próxima consulta.")
        ok = st.checkbox("Confirmo a limpeza do cache")
        if st.button("Limpar cache", disabled=not ok):
            health.clear_cache()
            st.cache_data.clear()
            st.session_state.pop("_an", None)
            st.success("Cache limpo.")
    kit.section("Ferramentas antigas")
    on = st.toggle("Mostrar no menu", db.get_config("ferramentas_antigas", False), help="Laboratório de swing, semáforo, carteiras-modelo, ranking, zonas de preço, debate de IA e analista de documentos.")
    if on != db.get_config("ferramentas_antigas", False):
        db.set_config("ferramentas_antigas", on)
        st.rerun()
    kit.section("Logs")
    only = st.toggle("Só erros")
    ls = [x for x in log.recent(300) if not only or x["nivel"] == "ERRO"]
    if ls:
        kit.html(theme.table([("Quando", ""), ("Nível", ""), ("Origem", ""), ("Mensagem", "w")], [[kit.when(x["criado"], short=True), badge(x["nivel"].lower(), "bad" if x["nivel"] == "ERRO" else "mute"), esc(x["origem"]), esc(x["mensagem"])] for x in ls]))
    else:
        kit.empty("Nenhum registro.")
