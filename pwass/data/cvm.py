"""Fundamentos oficiais brasileiros: CVM (dados.cvm.gov.br), gratuitos e sem chave.

- DFP (anual) e ITR (trimestral): receita, EBIT, lucro, caixa, dívida, patrimônio, FCO e capex.
- FCA: qual ticker pertence a qual empresa e a composição das units.
- FII informe mensal e trimestral: valor patrimonial, rendimento, carteira, vacância, inquilinos.

Por que não usar os balanços do Yahoo para empresas brasileiras: em várias delas (ex.: PETR4)
o Yahoo traz os números em DÓLAR rotulados como real, o que distorce qualquer preço justo.
Os valores são gravados em unidades de real no banco local; cada arquivo é baixado uma vez.
"""
from __future__ import annotations

import io
import re
import threading
import zipfile
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from pwass.core import db, log
from pwass.data.base import NotFound, Provider, ProviderError

BASE = "https://dados.cvm.gov.br/dados/"


class CVM(Provider):
    id, name = "cvm", "CVM Dados Abertos"
    provides = "Balanços oficiais (DFP/ITR) de companhias abertas e informes de FIIs"
    limit = "arquivos em lote; app baixa cada um no máximo 1×/semana"
    delay = "conforme a entrega de cada empresa/fundo"
    terms = "Dados abertos (ODbL)"
    min_interval = 0.5
    timeout = 240

    def file(self, path: str) -> zipfile.ZipFile:
        def run():
            r = self.get(BASE + path)
            if not r.content.startswith(b"PK"):
                raise ProviderError("CVM devolveu um arquivo inválido")
            return zipfile.ZipFile(io.BytesIO(r.content))
        return self.call(run)

    def ping(self):
        self.call(lambda: self.get(BASE + "CIA_ABERTA/CAD/META/meta_cad_cia_aberta.txt"), retries=0)


P = CVM()
_lock = threading.Lock()

# (arquivo, chave interna, regex do código, regex da descrição). A descrição é o que diferencia
# empresa comum de banco: os códigos mudam de significado entre os dois planos de contas.
RULES = [
    ("DRE", "receita", r"3\.01$", r""),
    ("DRE", "bruto", r"3\.03$", r"resultado bruto"),
    ("DRE", "ebit", r"3\.0\d$", r"antes do resultado financeiro"),
    ("DRE", "lair", r"3\.\d\d$", r"antes dos? tributos sobre o lucro|antes da tributa"),
    ("DRE", "ir", r"3\.\d\d$", r"^imposto de renda e contribui"),
    ("DRE", "lucro", r"3\.\d\d$", r"lucro.*(?:consolidado do per|l[ií]quido.*per[ií]odo)"),
    ("DRE", "lucro_ctrl", r"3\.\d\d\.01$", r"atribu[ií]do a s[óo]cios da empresa controladora"),
    ("BPA", "ativo", r"1$", r""),
    ("BPA", "ativo_circ", r"1\.01$", r"ativo circulante"),
    ("BPA", "caixa", r"1\.01\.01$", r"caixa"),
    ("BPA", "aplic", r"1\.01\.02$", r"aplica"),
    ("BPP", "passivo_circ", r"2\.01$", r"passivo circulante"),
    ("BPP", "div_cp", r"2\.01\.04$", r"empr[ée]stimos"),
    ("BPP", "div_lp", r"2\.02\.01$", r"empr[ée]stimos"),
    ("BPP", "pl", r"2\.0\d$", r"patrim[ôo]nio l[ií]quido"),
    ("BPP", "minor", r"2\.0\d\.09$", r"n[ãa]o controladores"),
    ("DFC_MI", "cfo", r"6\.01$", r""),
    ("DFC_MD", "cfo", r"6\.01$", r""),
    ("DVA", "da", r"7\.04\.01$", r"deprecia"),
]
_CAPEX = re.compile(r"imobilizado|intang[ií]vel|ativo de contrato|ativos? biol[óo]gico|propriedades? para investimento", re.I)
_CAPEX_BUY = re.compile(r"aquisi|adi[çc]|compra|investimento|aplica|dispend|^imobilizado|^intang[ií]vel|pagamento", re.I)
_CAPEX_NOT = re.compile(r"venda|aliena|baixa|recebiment|desinvest|controlada|participa", re.I)


def digits(cnpj: str) -> str:
    return re.sub(r"\D", "", cnpj or "")


def parse_statements(z: zipfile.ZipFile) -> list[tuple]:
    """Extrai só as contas úteis. Consolidado tem prioridade; individual entra se não houver consolidado."""
    out: dict[tuple, float] = {}
    has_con: set[str] = set()
    for scope in ("con", "ind"):
        for kind in ("DRE", "BPA", "BPP", "DFC_MI", "DFC_MD", "DVA"):
            name = next((n for n in z.namelist() if f"_{kind}_{scope}_" in n), None)
            if not name:
                continue
            df = pd.read_csv(z.open(name), sep=";", encoding="latin-1", dtype=str, quoting=3,
                             usecols=lambda c: c in {"CNPJ_CIA", "VERSAO", "ESCALA_MOEDA", "MOEDA", "DT_INI_EXERC", "DT_FIM_EXERC",
                                                     "CD_CONTA", "DS_CONTA", "VL_CONTA"})
            df["E"] = df["CNPJ_CIA"].map(digits)
            if scope == "ind":
                df = df[~df["E"].isin(has_con)]
            elif kind == "DRE":
                has_con |= set(df["E"])
            df = df[df["MOEDA"].str.upper().str.startswith("REAL", na=False)]
            df["V"] = pd.to_numeric(df["VL_CONTA"], errors="coerce") * df["ESCALA_MOEDA"].str.upper().map({"MIL": 1000.0}).fillna(1.0)
            df["INI"] = df["DT_INI_EXERC"].fillna("") if "DT_INI_EXERC" in df else ""
            df["VERSAO"] = pd.to_numeric(df["VERSAO"], errors="coerce").fillna(0)
            df = df.dropna(subset=["V", "CD_CONTA"]).sort_values("VERSAO", kind="stable")
            ds = df["DS_CONTA"].fillna("").str.strip()
            for k, key, cod, desc in RULES:
                if k != kind:
                    continue
                m = df["CD_CONTA"].str.match(cod) & (ds.str.contains(desc, case=False, regex=True) if desc else True)
                sel = df[m]
                if key == "lucro":  # pode haver mais de uma linha: fica a de código maior (lucro final)
                    sel = sel.sort_values(["VERSAO", "CD_CONTA"], kind="stable")
                for r in sel[["E", "INI", "DT_FIM_EXERC", "V"]].itertuples(index=False):
                    out[(r.E, r.INI, r.DT_FIM_EXERC, key)] = r.V
            if kind.startswith("DFC"):
                m = (df["CD_CONTA"].str.match(r"6\.02\.\d\d$") & ds.str.contains(_CAPEX) & ds.str.contains(_CAPEX_BUY)
                     & ~ds.str.contains(_CAPEX_NOT) & (df["V"] < 0))
                c = df[m]
                c = c[c["VERSAO"] == c.groupby(["E", "INI", "DT_FIM_EXERC"])["VERSAO"].transform("max")]
                c = c.drop_duplicates(["E", "INI", "DT_FIM_EXERC", "CD_CONTA"], keep="last")
                for (e, i, f), v in c.groupby(["E", "INI", "DT_FIM_EXERC"])["V"].sum().items():
                    out[(e, i, f, "capex")] = v
    cap = next((n for n in z.namelist() if "composicao_capital" in n), None)
    if cap:
        df = pd.read_csv(z.open(cap), sep=";", encoding="latin-1", dtype=str, quoting=3)
        for r in df.sort_values("VERSAO").to_dict("records"):
            tot = pd.to_numeric(r.get("QT_ACAO_TOTAL_CAP_INTEGR"), errors="coerce")
            tes = pd.to_numeric(r.get("QT_ACAO_TOTAL_TESOURO"), errors="coerce")
            if pd.notna(tot) and tot > 0:
                out[(digits(r["CNPJ_CIA"]), "", r["DT_REFER"], "acoes")] = float(tot - (0 if pd.isna(tes) else tes))
    return [("cvm", *k, v) for k, v in out.items()]


def _loaded(name: str, days: float) -> bool:
    r = db.one("SELECT carregado FROM cargas WHERE arquivo=?", (name,))
    return bool(r) and datetime.now(timezone.utc) - datetime.fromisoformat(r["carregado"]) < timedelta(days=days)


def _save(rows: list[tuple], name: str) -> None:
    with db.connect() as con:
        con.executemany("INSERT OR REPLACE INTO fundamentos VALUES(?,?,?,?,?,?)", rows)
        con.execute("INSERT OR REPLACE INTO cargas VALUES(?,?,?)", (name, db.now(), len(rows)))
    log.info("cvm", f"{name}: {len(rows)} valores gravados")


def ensure_companies(years: int = 6, progress=None) -> None:
    """Garante DFPs dos últimos anos, ITR do ano corrente/anterior e o cadastro de tickers."""
    y = date.today().year
    jobs = [(f"CIA_ABERTA/DOC/DFP/DADOS/dfp_cia_aberta_{a}.zip", 7 if a >= y - 1 else 3650) for a in range(y - years, y + 1)]
    jobs += [(f"CIA_ABERTA/DOC/ITR/DADOS/itr_cia_aberta_{a}.zip", 7 if a == y or date.today().month < 6 else 3650) for a in (y - 1, y)]
    if progress and not all(_loaded(p.rsplit("/", 1)[-1], 3650) for p, _ in jobs[-4:-3]):
        progress(0.0, "Primeira carga dos balanços oficiais da CVM: cerca de 1 minuto, uma vez só")
    with _lock:
        for i, (path, days) in enumerate(jobs):
            name = path.rsplit("/", 1)[-1]
            if _loaded(name, days):
                continue
            if progress:
                progress(i / len(jobs), f"CVM: baixando {name}")
            try:
                _save(parse_statements(P.file(path)), name)
            except NotFound:
                continue  # início de ano: arquivo ainda não publicado
        _ensure_tickers(y)


def _ensure_tickers(y: int) -> None:
    if _loaded("fca", 15):
        return
    rows = {}
    for a in (y - 1, y):
        try:
            z = P.file(f"CIA_ABERTA/DOC/FCA/DADOS/fca_cia_aberta_{a}.zip")
        except NotFound:
            continue
        n = next(n for n in z.namelist() if "valor_mobiliario" in n)
        df = pd.read_csv(z.open(n), sep=";", encoding="latin-1", dtype=str, quoting=3)
        for r in df.sort_values("Versao").to_dict("records"):
            t = str(r.get("Codigo_Negociacao") or "").strip().upper()
            if re.fullmatch(r"[A-Z][A-Z0-9]{3}\d{1,2}", t):
                unit = "unit" in str(r.get("Valor_Mobiliario", "")).lower()
                f = unit_factor(str(r.get("Composicao_BDR_Unit") or "")) if unit else 1.0
                rows[t] = (t, digits(r["CNPJ_Companhia"]), r.get("Nome_Empresarial"), "cia", f, None)
    with db.connect() as con:
        con.executemany("INSERT OR REPLACE INTO cadastro VALUES(?,?,?,?,?,?)", rows.values())
        con.execute("INSERT OR REPLACE INTO cargas VALUES('fca',?,?)", (db.now(), len(rows)))


def unit_factor(text: str) -> float:
    """'1 ON / 2 PN' -> 3 ações por unit. Sem composição legível, 0 (= desconhecido, não calcula)."""
    nums = [int(x) for x in re.findall(r"(\d+)\s*(?:a[çc][õo]es\s*)?(?:ON|PN|ordin|prefer)", text, re.I)]
    return float(sum(nums)) if nums else 0.0


def entity(ticker: str, kind: str = "cia") -> dict | None:
    r = db.one("SELECT * FROM cadastro WHERE ticker=? AND tipo=?", (ticker, kind))
    if not r and kind == "cia":  # o formulário às vezes traz só outra classe da mesma empresa
        r = db.one("SELECT * FROM cadastro WHERE substr(ticker,1,4)=? AND tipo='cia' AND fator=1", (ticker[:4],))
        if r and ticker.endswith("11"):
            r["fator"] = 0.0
    return r


def company(ticker: str) -> dict | None:
    """{'nome', 'fator', 'anual': DataFrame(ano × conta), 'ttm': dict, 'balanco': dict, 'ref': data}."""
    e = entity(ticker)
    if not e:
        return None
    rows = db.query("SELECT ini,fim,conta,valor FROM fundamentos WHERE doc='cvm' AND entidade=?", (e["entidade"],))
    if not rows:
        return None
    return {"nome": e["nome"], "fator": e["fator"], **organize(rows)}


def organize(rows: list[dict]) -> dict:
    """Monta anos completos, últimos 12 meses e balanço mais recente."""
    df = pd.DataFrame(rows)
    df["fim_d"] = pd.to_datetime(df["fim"])
    df["ini_d"] = pd.to_datetime(df["ini"].replace("", None))
    df["dias"] = (df["fim_d"] - df["ini_d"]).dt.days
    flow = df[df["ini_d"].notna()]
    stock = df[df["ini_d"].isna()].pivot_table(index="fim_d", columns="conta", values="valor", aggfunc="last")
    year = flow[flow["dias"].between(350, 380)].pivot_table(index="fim_d", columns="conta", values="valor", aggfunc="last")
    annual = year.join(stock, how="left").sort_index()
    ttm, ref = {}, None
    if not annual.empty:
        last_fy = annual.index[-1]
        ttm = year.loc[last_fy].dropna().to_dict()
        ref = last_fy
        after = flow[(flow["ini_d"] == last_fy + pd.Timedelta(days=1)) & (flow["dias"] < 300)]
        if not after.empty:
            end = after["fim_d"].max()
            cur = after[after["fim_d"] == end].set_index("conta")["valor"]
            pi, pe = after["ini_d"].iloc[0] - pd.DateOffset(years=1), end - pd.DateOffset(years=1)
            prev = flow[(flow["ini_d"] == pi) & ((flow["fim_d"] - pe).dt.days.abs() <= 3)].drop_duplicates("conta", keep="last").set_index("conta")["valor"]
            both = [k for k in ttm if k in cur and k in prev]
            if "lucro" in both and ("receita" in both):
                ttm = {k: float(ttm[k] + cur[k] - prev[k]) for k in both}
                ref = end
    bal = {}
    if not stock.empty:
        for k in stock.columns:
            s = stock[k].dropna()
            if len(s):
                bal[k] = float(s.iloc[-1])
    return {"anual": annual, "ttm": ttm, "ref": ref, "balanco": bal,
            "acoes": _shares(bal),
            "ref_balanco": stock["ativo"].dropna().index[-1] if "ativo" in stock else None}


def _shares(bal: dict) -> float | None:
    """Total de ações. Algumas empresas informam em milhares à CVM (VALE3, ITUB4, TAEE11):
    patrimônio por ação acima de R$ 2.000 denuncia o erro de escala."""
    n, pl = bal.get("acoes"), bal.get("pl")
    if not n:
        return None
    return n * 1000 if pl and pl / n > 2000 else n


def net_income(row: dict) -> float | None:
    """Lucro atribuível aos controladores, com proteção contra linha incoerente."""
    tot, ctrl = row.get("lucro"), row.get("lucro_ctrl")
    if ctrl is None or pd.isna(ctrl):
        return tot
    if tot and abs(ctrl - tot) > 0.5 * abs(tot):
        return tot
    return ctrl


# ------------------------------------------------------------------ FIIs
def ensure_fiis(progress=None) -> None:
    y = date.today().year
    with _lock:
        for a in (y - 1, y):
            name = f"inf_mensal_fii_{a}.zip"
            if not _loaded(name, 5 if a == y or date.today().month <= 3 else 3650):
                if progress:
                    progress(0.3, f"CVM: baixando {name}")
                try:
                    z = P.file(f"FII/DOC/INF_MENSAL/DADOS/{name}")
                except NotFound:
                    continue
                rows, cad = parse_fii_monthly(z)
                with db.connect() as con:
                    con.executemany("INSERT OR REPLACE INTO cadastro VALUES(?,?,?,?,?,?)", cad)
                _save(rows, name)
        for a in (y - 1, y):
            name = f"inf_trimestral_fii_{a}.zip"
            if not _loaded(name, 10 if a == y or date.today().month <= 4 else 3650):
                if progress:
                    progress(0.7, f"CVM: baixando {name}")
                try:
                    z = P.file(f"FII/DOC/INF_TRIMESTRAL/DADOS/{name}")
                except NotFound:
                    continue
                _save(parse_fii_quarterly(z), name)


def _csv(z: zipfile.ZipFile, part: str) -> pd.DataFrame:
    n = next(n for n in z.namelist() if re.search(rf"_fii_{part}_\d{{4}}\.csv$", n))
    df = pd.read_csv(z.open(n), sep=";", encoding="latin-1", dtype=str, quoting=3, on_bad_lines="skip")
    df["E"] = df[[c for c in df.columns if c.startswith("CNPJ_Fundo")][0]].map(digits)
    df["Versao"] = pd.to_numeric(df["Versao"], errors="coerce").fillna(0)
    return df.sort_values("Versao", kind="stable")


def _n(x) -> float | None:
    v = pd.to_numeric(x, errors="coerce")
    return None if pd.isna(v) else float(v)


def parse_fii_monthly(z) -> tuple[list[tuple], list[tuple]]:
    out, cad = {}, {}
    g = _csv(z, "geral")
    for r in g.to_dict("records"):
        isin = str(r.get("Codigo_ISIN") or "")
        if re.fullmatch(r"BR[A-Z0-9]{4}CTF\d{3}", isin):
            meta = {"segmento": r.get("Segmento_Atuacao"), "gestao": r.get("Tipo_Gestao"), "adm": r.get("Nome_Administrador")}
            cad[isin[2:6] + "11"] = (isin[2:6] + "11", r["E"], r.get("Nome_Fundo_Classe") or r.get("Nome_Fundo"), "fii", 1.0, db.dumps(meta))
    c = _csv(z, "complemento")
    cols = {"pl": "Patrimonio_Liquido", "cotas": "Cotas_Emitidas", "vpc": "Valor_Patrimonial_Cotas", "ativo": "Valor_Ativo",
            "cotistas": "Total_Numero_Cotistas", "dy_mes": next((x for x in c.columns if "Dividend_Yield" in x), "")}
    for r in c.to_dict("records"):
        for k, col in cols.items():
            v = _n(r.get(col))
            if v is not None:
                out[(r["E"], "", r["Data_Referencia"], k)] = v
    a = _csv(z, "ativo_passivo")
    acols = {"imoveis": "Direitos_Bens_Imoveis", "investido": "Total_Investido", "cri": "CRI", "cri2": "CRI_CRA", "lci": "LCI",
             "fii": "FII", "obrig1": "Obrigacoes_Aquisicao_Imoveis", "obrig2": "Obrigacoes_Securitizacao_Recebiveis"}
    for r in a.to_dict("records"):
        for k, col in acols.items():
            v = _n(r.get(col))
            if v:
                out[(r["E"], "", r["Data_Referencia"], k)] = v
    return [("fii", *k, v) for k, v in out.items()], list(cad.values())


def parse_fii_quarterly(z) -> list[tuple]:
    out = {}
    d = _csv(z, "imovel")
    d = d[d["Classe"].fillna("").str.contains("renda", case=False)]
    d = d[d["Versao"] == d.groupby(["E", "Data_Referencia"])["Versao"].transform("max")]
    for c in ("Percentual_Vacancia", "Percentual_Receitas_FII", "Area"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    for (e, ref), g in d.groupby(["E", "Data_Referencia"]):
        g2 = g.dropna(subset=["Percentual_Vacancia"])
        area = g2["Area"].fillna(0)
        if len(g2) and area.sum() > 0 and g2["Percentual_Vacancia"].between(0, 1).all():
            out[(e, "", ref, "vacancia")] = float((g2["Percentual_Vacancia"] * area).sum() / area.sum())
        out[(e, "", ref, "n_imoveis")] = float(len(g))
        if g["Percentual_Receitas_FII"].notna().any():
            out[(e, "", ref, "maior_imovel")] = float(g["Percentual_Receitas_FII"].max())
    return [("fii", *k, v) for k, v in out.items()]


def fund(ticker: str) -> dict | None:
    """Série mensal e última fotografia de um FII."""
    import json
    e = entity(ticker, "fii")
    if not e:
        return None
    rows = db.query("SELECT fim,conta,valor FROM fundamentos WHERE doc='fii' AND entidade=?", (e["entidade"],))
    if not rows:
        return None
    t = pd.DataFrame(rows).pivot_table(index="fim", columns="conta", values="valor", aggfunc="last").sort_index()
    t.index = pd.to_datetime(t.index)
    last = {k: float(t[k].dropna().iloc[-1]) for k in t.columns if t[k].notna().any()}
    m = t[t["vpc"].notna()] if "vpc" in t else t.iloc[0:0]
    return {"nome": e["nome"], "meta": json.loads(e["meta"] or "{}"), "serie": t, "ultimo": last,
            "ref": m.index[-1] if len(m) else None}
