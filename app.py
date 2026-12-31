"""IDEAS CAPITAL assets: terminal pessoal de inteligência de investimentos.

Abrir: START.bat (Windows) ou `streamlit run app.py`.
Telas em paginas/; motores em pwass/engine/; dados em pwass/data/; casos de uso em pwass/services/.
"""
import streamlit as st

from pwass.core import db
from pwass.services import alerts, scheduler
from pwass.ui import cache, settings, theme

st.set_page_config(page_title="IDEAS CAPITAL assets", page_icon=":material/candlestick_chart:", layout="wide", initial_sidebar_state="auto")


@st.cache_resource
def boot() -> bool:
    """Uma vez por processo: prepara o banco e liga a atualização automática."""
    db.migrate()
    scheduler.start()
    return True


boot()
theme.apply_theme()
theme.inject()

MENU = {
    "": [
        ("paginas/painel.py", "Dashboard", ":material/dashboard:"),
        ("paginas/plano.py", "Plano", ":material/flag:"),
        ("paginas/carteira.py", "Carteira", ":material/account_balance_wallet:"),
        ("paginas/analisar.py", "Analisar ativo", ":material/query_stats:"),
        ("paginas/oportunidades.py", "Radar", ":material/radar:"),
        ("paginas/calculadora.py", "Calculadora", ":material/calculate:"),
        ("paginas/laboratorio.py", "Estratégias", ":material/science:"),
        ("paginas/historico.py", "Histórico", ":material/history:"),
        ("paginas/guia.py", "Guia", ":material/menu_book:"),
        ("paginas/configuracoes.py", "Configurações", ":material/settings:"),
    ],
    "Ferramentas antigas": [
        ("paginas/terminal.py", "Laboratório de swing (EUA)", ":material/candlestick_chart:"),
        ("paginas/radar_ativos.py", "Semáforo e renda fixa", ":material/traffic:"),
        ("paginas/estrategias.py", "Carteiras-modelo", ":material/pie_chart:"),
        ("paginas/scanner.py", "Ranking de empresas", ":material/leaderboard:"),
        ("paginas/radar.py", "Minhas zonas de preço", ":material/my_location:"),
        ("paginas/ativo.py", "Raio-X com debate de IA", ":material/forum:"),
        ("paginas/analista.py", "Analista de documentos", ":material/description:"),
    ],
}
pages = {sec: [st.Page(f, title=t, icon=i, default=(f == "paginas/painel.py")) for f, t, i in items] for sec, items in MENU.items()}
nav = st.navigation(pages, position="hidden")

with st.sidebar:
    st.html('<div class="ic-brand"><span class="logo">IC</span><span class="name">IDEAS CAPITAL</span></div>')
    n = alerts.unread()
    for p in pages[""]:
        st.page_link(p, label=f"{p.title} · {n} alerta{'s' if n > 1 else ''}" if n and p.title == "Radar" else p.title)
    old = nav.url_path in {p.url_path for p in pages["Ferramentas antigas"]}
    if old or db.get_config("ferramentas_antigas", False):  # ficam guardadas; ligam em Configurações
        with st.expander("Ferramentas antigas", expanded=old):
            for p in pages["Ferramentas antigas"]:
                st.page_link(p)
    if nav.title.startswith("Laboratório"):
        sw = cache.config("swing")
        st.html('<div class="ic-sec">Regra em uso no laboratório</div>')
        st.session_state.setdefault("estrategia_swing", sw.get("padrao", "pullback"))
        for sid, d in sw["estrategias"].items():
            on = st.session_state["estrategia_swing"] == sid
            if st.button(d["curto"], key=f"sw_{sid}", type="primary" if on else "secondary", width="stretch"):
                st.session_state["estrategia_swing"] = sid
                st.session_state.pop("term_tk", None)
                st.rerun()
    if old:
        settings.sidebar()
    dark = st.toggle("Tema escuro", value=theme.mode() == "dark")
    if dark != (theme.mode() == "dark"):
        theme.set_mode("dark" if dark else "light")
        st.rerun()

nav.run()
theme.footer()
