"""Preço justo por fundamentos. Separado da análise técnica de propósito.

- Empresas: DCF do fluxo de caixa livre da firma (FCFF) + múltiplos (pares e histórico próprio).
- Bancos: P/VP justificado pelo ROE + P/L. DCF e EV/EBITDA não se aplicam.
- FIIs: rendimento exigido sobre o IPCA+ longo + valor patrimonial.
- Cripto: sem preço justo. Só medidas de ciclo, marcadas como EXPERIMENTAIS.

O valor de cada cenário é a MEDIANA dos métodos disponíveis; todos aparecem na tela.
Sem dois métodos independentes, não há preço justo.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import yaml

from pwass.core.paths import ROOT
from pwass.engine.fmt import br

SCENARIOS = ("Conservador", "Base", "Otimista")


def config() -> dict:
    return yaml.safe_load((ROOT / "config" / "valor_justo.yaml").read_text(encoding="utf-8"))


def _clip(x, a, b):
    return max(a, min(b, x))


def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def cagr(vals: list[float]) -> float | None:
    v = [x for x in vals if x is not None]
    return (v[-1] / v[0]) ** (1 / (len(v) - 1)) - 1 if len(v) >= 3 and v[0] > 0 and v[-1] > 0 else None


def beta(asset: pd.Series, bench: pd.Series, lo: float, hi: float) -> dict:
    """Beta semanal de 3 anos com ajuste de Blume (2/3 do observado + 1/3 de 1,0), limitado."""
    j = pd.concat([asset.resample("W-FRI").last(), bench.resample("W-FRI").last()], axis=1).dropna().pct_change().dropna().iloc[-156:]
    if len(j) < 60:
        return {"beta": 1.0, "obs": len(j), "nota": "histórico curto: usado 1,0"}
    raw = float(j.cov().iloc[0, 1] / j.iloc[:, 1].var())
    adj = 0.67 * raw + 0.33
    return {"beta": _clip(adj, lo, hi), "bruto": raw, "obs": len(j), "nota": "" if lo <= adj <= hi else "limitado à faixa permitida"}


# ------------------------------------------------------------------ indicadores
def ratios(f: dict, price: float, div12: float | None = None) -> dict:
    """Múltiplos e qualidade a partir dos demonstrativos normalizados."""
    t, b, n = f["ttm"], f["balanco"], f["acoes"]
    debt = b.get("divida") if b.get("divida") is not None else _sum(b.get("div_cp"), b.get("div_lp"))
    cash = _sum(b.get("caixa"), b.get("aplic"))
    ebitda = _sum(t.get("ebit"), t.get("da")) if t.get("ebit") is not None and t.get("da") is not None else None
    cap = price * n if n else None
    nd = debt - (cash or 0) if debt is not None else None
    minor = b.get("minor") or 0
    ev = cap + nd + minor if cap and nd is not None else None
    eps, bvps = _div(t.get("lucro"), n), _div((b.get("pl") or 0) - (minor if f["moeda"] == "BRL" else 0) or None, n)
    fcf = t["cfo"] - t["capex"] if t.get("cfo") is not None and t.get("capex") is not None else None
    inv = (b.get("pl") or 0) + (minor if f["moeda"] != "BRL" else 0) + (nd or 0)
    tax = 0.34 if f["moeda"] == "BRL" else 0.25
    yrs = f["anual"]
    ok = lambda x: x if x is not None and x > 0 else None  # noqa: E731
    return {
        "lpa": eps, "vpa": bvps, "pl": _div(price, ok(eps)), "pvp": _div(price, ok(bvps)),
        "ev_ebitda": _div(ev, ok(ebitda)) if not f["financeira"] else None, "ebitda": ebitda, "ev": ev, "valor_mercado": cap,
        "roe": _div(t.get("lucro"), ok(b.get("pl"))), "roic": _div(t["ebit"] * (1 - tax), ok(inv)) if t.get("ebit") is not None and not f["financeira"] else None,
        "divida": debt, "caixa": cash, "divida_liquida": nd,
        "dl_ebitda": _div(nd, ok(ebitda)) if not f["financeira"] else None,
        "margem_bruta": _div(t.get("bruto"), t.get("receita")) if not f["financeira"] else None,
        "margem_ebit": _div(t.get("ebit"), t.get("receita")) if not f["financeira"] else None, "margem_liquida": _div(t.get("lucro"), t.get("receita")),
        "fcf": fcf if not f["financeira"] else None, "fcf_yield": _div(fcf, cap) if not f["financeira"] else None,
        "cresc_receita": cagr([y.get("receita") for y in yrs[-6:]]), "cresc_lucro": cagr([y.get("lucro") for y in yrs[-6:]]),
        "liquidez": _div(b.get("ativo_circ"), b.get("passivo_circ")) if not f["financeira"] else None,
        "dy": _div(div12, price) if div12 is not None else None, "div12": div12,
        "payout": _div(div12 * n if div12 is not None and n else None, ok(t.get("lucro"))),
    }


def _sum(*x):
    v = [i for i in x if i is not None]
    return sum(v) if v else None


def quality(f: dict) -> dict:
    """Piotroski (2000) com os dados normalizados: último ano contra o anterior. Só testes com dado."""
    ys = f["anual"]
    if len(ys) < 2:
        return {"pontos": 0, "de": 0, "testes": []}
    a, b = ys[-1], ys[-2]
    r = lambda y, x, z: _div(y.get(x), y.get(z))  # noqa: E731
    cmp = lambda p, q, op: None if p is None or q is None else bool(op(p, q))  # noqa: E731
    gt, le = (lambda p, q: p > q), (lambda p, q: p <= q)
    ts = [("Lucro positivo", cmp(a.get("lucro"), 0, gt)), ("Caixa operacional positivo", cmp(a.get("cfo"), 0, gt)),
          ("Retorno sobre ativos melhorou", cmp(r(a, "lucro", "ativo"), r(b, "lucro", "ativo"), gt)),
          ("Caixa operacional maior que o lucro", cmp(a.get("cfo"), a.get("lucro"), gt)),
          ("Dívida longa ÷ ativos caiu", cmp(r(a, "div_lp", "ativo"), r(b, "div_lp", "ativo"), le)),
          ("Liquidez corrente melhorou", cmp(r(a, "ativo_circ", "passivo_circ"), r(b, "ativo_circ", "passivo_circ"), gt)),
          ("Não emitiu ações", cmp(a.get("acoes"), (b.get("acoes") or 0) * 1.005 or None, le)),
          ("Margem bruta melhorou", cmp(r(a, "bruto", "receita"), r(b, "bruto", "receita"), gt)),
          ("Giro do ativo melhorou", cmp(r(a, "receita", "ativo"), r(b, "receita", "ativo"), gt))]
    if f["financeira"]:
        ts = [t for t in ts if t[0] in ("Lucro positivo", "Retorno sobre ativos melhorou", "Não emitiu ações")]
    v = [t for t in ts if t[1] is not None]
    return {"pontos": sum(t[1] for t in v), "de": len(v), "testes": [{"teste": n, "ok": k} for n, k in ts], "ano": a["ano"]}


# ------------------------------------------------------------------ DCF
def dcf(rev: float, margin: float, tax: float, roic: float, g: float, gt: float, wacc: float, net_debt: float, minor: float,
        shares: float, years: int = 10) -> dict:
    """FCFF = NOPAT × (1 − g/ROIC). Crescimento constante por 5 anos e queda linear até `gt` no ano 10.
    Na perpetuidade, o retorno do capital novo converge para no máximo WACC + 3 p.p."""
    if wacc - gt < 0.02:
        raise ValueError("Taxa de desconto muito próxima do crescimento terminal")
    pv, r, flows = 0.0, rev, []
    for y in range(1, years + 1):
        gy = g if y <= 5 else g + (gt - g) * (y - 5) / (years - 5)
        r *= 1 + gy
        nopat = r * margin * (1 - tax)
        fcff = nopat * (1 - _clip(gy / roic, 0, 0.85))
        flows.append(fcff)
        pv += fcff / (1 + wacc) ** y
    rt = max(min(roic, wacc + 0.03), gt + 0.02)
    nopat = r * (1 + gt) * margin * (1 - tax)
    tv = nopat * (1 - gt / rt) / (wacc - gt)
    pvt = tv / (1 + wacc) ** years
    eq = pv + pvt - net_debt - minor
    return {"valor": eq / shares, "ev": pv + pvt, "peso_terminal": pvt / (pv + pvt) if pv + pvt else math.nan, "fluxos": flows}


# ------------------------------------------------------------------ ações
def stock(f: dict, price: float, rates: dict, beta_: dict, peers: dict | None, own_pl: list[float], cfg: dict | None = None,
          div12: float | None = None) -> dict:
    """`rates`: {'rf': nominal, 'inflacao': esperada longa, 'texto': origem}."""
    cfg = cfg or config()
    c = cfg.get(f["moeda"])
    out = {"tipo": "acao", "moeda": f["moeda"], "indicadores": ratios(f, price, div12), "saude": quality(f), "fonte": f["fonte"], "ref": f["ref"],
           "limitacoes": list(f["avisos"]), "disponivel": False, "preco": price}
    if not c:
        return _no(out, f"Sem premissas de juros para {f['moeda']}.")
    if not f["acoes"]:
        return _no(out, "Número de ações desconhecido: não dá para calcular valor por ação.")
    if f["idade_dias"] > 450:
        return _no(out, "Balanço com mais de 15 meses: desatualizado demais para um preço justo.")
    x, t, n = out["indicadores"], f["ttm"], f["acoes"]
    ys = [y for y in f["anual"] if y.get("receita")][-5:]
    if len(ys) < 3:
        return _no(out, "Menos de 3 anos de demonstrativos.")
    infl, rf = rates["inflacao"], rates["rf"]
    ke = rf + beta_["beta"] * c["premio_acoes"]
    methods: dict[str, dict[str, float]] = {}
    prem = [("Juro livre de risco", rf, rates["texto"]), ("Prêmio de risco de ações", c["premio_acoes"], "config/valor_justo.yaml"),
            ("Beta", beta_["beta"], "semanal, 3 anos, ajuste de Blume" + (f"; {beta_['nota']}" if beta_.get("nota") else "")),
            ("Custo do capital próprio", ke, "juro + beta × prêmio"), ("Inflação de longo prazo", infl, rates.get("texto_infl", ""))]
    per: dict[str, dict] = {s: {} for s in SCENARIOS}
    eps_hist = [y["lucro"] / n for y in ys[-3:] if y.get("lucro") is not None]
    eps_now = x["lpa"] or 0
    eps_norm = float(np.mean([eps_now, float(np.mean([*eps_hist, eps_now]))])) if eps_hist else eps_now
    eps = {"Conservador": min(eps_now, eps_norm), "Base": eps_norm, "Otimista": max(eps_now, eps_norm)}
    if eps_norm > 0 and not 0.4 <= eps_now / eps_norm <= 2.5:
        # lucro de 12 meses atípico (baixa contábil, venda de ativo): não serve de cenário sozinho
        eps = {"Conservador": 0.75 * eps_norm, "Base": eps_norm, "Otimista": 1.25 * eps_norm}
        out["limitacoes"].append(f"Lucro dos últimos 12 meses atípico ({br(eps_now)} por ação contra {br(eps_norm)} normalizado): P/L usa o normalizado.")

    if f["financeira"]:
        roes = [_div(y.get("lucro"), y.get("pl")) for y in ys]
        roes = [r for r in roes if r is not None]
        now = x["roe"] or 0
        avg = float(np.mean(roes))
        r_s = {"Conservador": min(now, avg), "Base": (now + avg) / 2, "Otimista": max(now, avg)}
        prem += [("ROE atual (12 meses)", now, ""), ("ROE médio de 5 anos", avg, "")]
        m = {}
        for s, a in cfg["cenarios"].items():
            k, g = ke + a["wacc"], infl + a["real_terminal"]
            g = min(g, max(r_s[s] * 0.6, 0))        # não cresce mais do que o lucro retido permite
            m[s] = max((r_s[s] - g) / (k - g), 0) * x["vpa"] if x["vpa"] else math.nan
            per[s].update({"Custo do capital próprio": k, "ROE sustentável": r_s[s], "Crescimento perpétuo": g})
        if all(v > 0 for v in m.values()):
            methods["P/VP justificado pelo ROE"] = m
        else:
            out["limitacoes"].append("ROE sustentável abaixo do crescimento: método de P/VP não se aplica.")
        out["sensibilidade"] = None
    else:
        margins = [y["ebit"] / y["receita"] for y in ys if y.get("ebit") is not None]
        if t.get("ebit") is not None and len(margins) >= 3 and x["divida_liquida"] is not None:
            m_now, m_avg = t["ebit"] / t["receita"], float(np.mean(margins))
            mg = {"Conservador": min(m_now, m_avg), "Base": (m_now + m_avg) / 2, "Otimista": max(m_now, m_avg)}
            hist = x["cresc_receita"] if x["cresc_receita"] is not None else infl
            g0 = _clip(0.5 * hist + 0.5 * infl, 0.5 * infl, c["g_max"])
            minor = f["balanco"].get("minor") or 0
            nd = x["divida_liquida"]
            inv = max((f["balanco"].get("pl") or 0) + (minor if f["moeda"] != "BRL" else 0) + nd, 0.05 * t["receita"])
            e, d = price * n, max(x["divida"] or 0, 0)
            kd = (rf + cfg["spread_divida"]) * (1 - c["imposto"])
            wacc = ke * e / (e + d) + kd * d / (e + d)
            prem += [("Custo da dívida após impostos", kd, "juro + 2 p.p., menos imposto"), ("WACC", wacc, f"{e / (e + d):.0%} capital próprio, {d / (e + d):.0%} dívida"),
                     ("Margem EBIT atual", m_now, ""), ("Margem EBIT média de 5 anos", m_avg, ""), ("Crescimento histórico da receita", hist, "a.a.")]
            m, term = {}, {}
            for s, a in cfg["cenarios"].items():
                k, g, gt = wacc + a["wacc"], _clip(g0 * a["g"], 0, c["g_max"]), infl + a["real_terminal"]
                roic = _clip(t["receita"] * mg[s] * (1 - c["imposto"]) / inv, 0.02, 0.60)
                per[s].update({"WACC": k, "Crescimento anos 1–5": g, "Crescimento perpétuo": gt, "Margem EBIT": mg[s], "ROIC": roic})
                try:
                    r = dcf(t["receita"], mg[s], c["imposto"], roic, g, gt, k, nd, minor, n)
                    m[s], term[s] = r["valor"], r["peso_terminal"]
                except ValueError:
                    m[s] = math.nan
            if m["Base"] == m["Base"] and m["Base"] > 0 and mg["Base"] > 0:
                if not m["Conservador"] > 0:
                    out["limitacoes"].append("No cenário conservador o caixa projetado não cobre a dívida: DCF conservador igual a zero.")
                m = {k: max(v, 0.0) if v == v else 0.0 for k, v in m.items()}
                methods["DCF (fluxo de caixa da firma)"] = m
                out["peso_terminal"] = term["Base"]
                b = per["Base"]
                ws, gs = [b["WACC"] + i for i in (-0.02, -0.01, 0, 0.01, 0.02)], [b["Crescimento perpétuo"] + i for i in (-0.01, 0, 0.01)]
                grid = [[_try(lambda: dcf(t["receita"], b["Margem EBIT"], c["imposto"], b["ROIC"], b["Crescimento anos 1–5"], gg, w, nd, minor, n)["valor"])
                         for w in ws] for gg in gs]
                out["sensibilidade"] = {"wacc": ws, "g": gs, "valores": grid}
            else:
                out["limitacoes"].append("DCF descartado: resultado negativo ou margem operacional negativa no cenário base.")
            fcfs = [y["cfo"] - y["capex"] for y in ys if y.get("cfo") is not None and y.get("capex") is not None]
            if len(fcfs) >= 3:
                nop = float(np.mean([y["ebit"] for y in ys if y.get("ebit") is not None])) * (1 - c["imposto"])
                conv = float(np.mean(fcfs)) / nop if nop > 0 else math.nan
                out["conversao_caixa"] = conv
                if conv == conv and conv < 0.4:
                    out["limitacoes"].append(f"O caixa livre observado foi só {conv:.0%} do lucro operacional após impostos: o DCF pode estar otimista.")
        else:
            out["limitacoes"].append("Sem margem operacional ou dívida suficientes para o DCF.")
        if peers and peers.get("ev_ebitda") and x["ebitda"] and x["ebitda"] > 0 and x["divida_liquida"] is not None:
            minor = f["balanco"].get("minor") or 0
            v = {s: (x["ebitda"] * peers["ev_ebitda"] * a["multiplo"] - x["divida_liquida"] - minor) / n for s, a in cfg["cenarios"].items()}
            if all(k > 0 for k in v.values()):
                methods[f"EV/EBITDA dos pares ({br(peers['ev_ebitda'], 1)}×)"] = v
    if eps["Conservador"] > 0:
        if peers and peers.get("pl"):
            methods[f"P/L dos pares ({br(peers['pl'], 1)}×)"] = {s: eps[s] * peers["pl"] * a["multiplo"] for s, a in cfg["cenarios"].items()}
        own = [p for p in own_pl if 0 < p < 80]
        if len(own) >= 3:
            med = float(np.median(own))
            methods[f"P/L histórico próprio ({br(med, 1)}×)"] = {s: eps[s] * med * a["multiplo"] for s, a in cfg["cenarios"].items()}
    else:
        out["limitacoes"].append("Lucro negativo ou irregular: métodos por P/L não se aplicam.")
    out["premissas"] = [{"nome": a, "valor": b, "nota": d} for a, b, d in prem]
    out["por_cenario"] = per
    out["pares"] = {k: v for k, v in (peers or {}).items() if k != "itens"} | ({"itens": peers["itens"]} if peers else {})
    return _close(out, methods, price, cfg)


def _try(fn):
    try:
        v = fn()
        return v if v > 0 else None
    except ValueError:
        return None


def _no(out: dict, why: str) -> dict:
    out["motivo"] = why
    return out


def _close(out: dict, methods: dict, price: float, cfg: dict) -> dict:
    """Mediana dos métodos, margem de segurança e veredito fundamentalista."""
    out["metodos"] = methods
    if len(methods) < 2:
        return _no(out, "Só há um método aplicável com os dados disponíveis: insuficiente para afirmar um preço justo."
                   if methods else "Nenhum método aplicável com os dados disponíveis.")
    val = {s: float(np.median([m[s] for m in methods.values()])) for s in SCENARIOS}
    base = [m["Base"] for m in methods.values()]
    disp = (max(base) - min(base)) / val["Base"]
    mg = cfg["margem_dispersao"] if disp > cfg["dispersao_alta"] else cfg["margem_seguranca"]
    zmax = val["Base"] * (1 - mg)
    zone = [zmax * (1 - cfg["largura_zona"]), zmax]
    margin = 1 - price / val["Base"]
    if price <= zmax:
        v, txt = "ATRATIVO", "Preço dentro ou abaixo da zona de compra fundamentalista."
    elif price <= val["Base"]:
        v, txt = "RAZOÁVEL", "Abaixo do valor justo, mas sem a margem de segurança exigida: aguardar."
    elif price <= val["Otimista"]:
        v, txt = "CARO", "Acima do valor justo base: o preço já embute um cenário melhor que o central."
    else:
        v, txt = "MUITO CARO", "Acima até do cenário otimista."
    conf = "baixa" if disp > 1.0 or len(methods) < 2 else "média" if disp > cfg["dispersao_alta"] or len(methods) == 2 else "boa"
    if disp > cfg["dispersao_alta"]:
        out["limitacoes"].append(f"Os métodos discordam bastante (dispersão de {disp:.0%}); a margem exigida subiu para {mg:.0%}.")
    out.update({"disponivel": True, "valores": val, "dispersao": disp, "margem_exigida": mg, "zona": zone, "margem": margin,
                "veredito": v, "texto": txt, "confianca": conf})
    return out


# ------------------------------------------------------------------ FIIs
def fii(d: dict, price: float, div12: float, n_div: int, real_rate: float, cfg: dict | None = None) -> dict:
    """`d`: cvm.fund(). `real_rate`: taxa do Tesouro IPCA+ longo (fração)."""
    cfg = cfg or config()
    u, s = d["ultimo"], d["serie"]
    inv = u.get("investido") or u.get("ativo") or 0
    share = lambda k: (u.get(k) or 0) / inv if inv else 0  # noqa: E731
    paper, funds, brick = share("cri2") + share("cri") + share("lci"), share("fii"), share("imoveis")
    kind = "papel" if paper > 0.5 else "fundo de fundos" if funds > 0.5 else "tijolo" if brick > 0.5 else "híbrido"
    lev = ((u.get("obrig1") or 0) + (u.get("obrig2") or 0)) / u["ativo"] if u.get("ativo") else None
    age = (pd.Timestamp.now() - d["ref"]).days if d["ref"] is not None else 999
    ind = {"vpc": u.get("vpc"), "pvp": _div(price, u.get("vpc")), "dy": _div(div12, price), "div12": div12, "vacancia": u.get("vacancia"),
           "alavancagem": lev, "cotistas": u.get("cotistas"), "n_imoveis": u.get("n_imoveis"), "maior_imovel": u.get("maior_imovel"),
           "pl": u.get("pl"), "tipo": kind, "papel": paper, "tijolo": brick, "fundos": funds}
    out = {"tipo": "fii", "moeda": "BRL", "indicadores": ind, "fonte": "CVM (informes de FII)", "ref": f"{d['ref']:%Y-%m-%d}" if d["ref"] is not None else None,
           "limitacoes": [], "disponivel": False, "preco": price, "nome": d["nome"], "segmento": d["meta"].get("segmento"),
           "sensibilidade": None, "por_cenario": {k: {} for k in SCENARIOS},
           "vpc_serie": {f"{i:%Y-%m}": float(v) for i, v in s["vpc"].dropna().items()} if "vpc" in s else {}}
    if not u.get("vpc") or age > 150:
        return _no(out, "Informe mensal da CVM ausente ou antigo.")
    if n_div < 10:
        out["limitacoes"].append(f"Só {n_div} rendimentos em 12 meses: histórico de distribuição curto ou irregular.")
    if u.get("vacancia") is None and kind == "tijolo":
        out["limitacoes"].append("Vacância não informada no último informe trimestral.")
    if (u.get("vacancia") or 0) > 0.15:
        out["limitacoes"].append(f"Vacância física alta: {u['vacancia']:.0%} da área.")
    if (lev or 0) > 0.20:
        out["limitacoes"].append(f"Alavancagem de {lev:.0%} do ativo: resultado mais sensível a juros.")
    if (u.get("maior_imovel") or 0) > 0.25:
        out["limitacoes"].append(f"Um único imóvel responde por {u['maior_imovel']:.0%} da receita.")
    m = {"Valor patrimonial da cota": {k: u["vpc"] * v for k, v in cfg["fii"]["pvp"].items()}}
    prem = [("Tesouro IPCA+ longo (juro real)", real_rate, "Tesouro Transparente"), ("Rendimentos em 12 meses (R$/cota)", div12, "histórico de proventos")]
    if kind in ("tijolo", "híbrido") and n_div >= 10 and div12 > 0:
        r = {k: real_rate + v for k, v in cfg["fii"]["spread_tijolo"].items()}
        m["Rendimento exigido (IPCA+ mais prêmio)"] = {k: div12 / v for k, v in r.items()}
        for k, v in r.items():
            out["por_cenario"][k]["Rendimento exigido"] = v
    elif n_div >= 10:
        out["limitacoes"].append("Em fundo de papel ou de fundos o rendimento inclui correção monetária: não dá para capitalizá-lo como renda real.")
    for k, v in cfg["fii"]["pvp"].items():
        out["por_cenario"][k]["P/VP de referência"] = v
    out["premissas"] = [{"nome": a, "valor": b, "nota": c} for a, b, c in prem]
    return _close(out, m, price, cfg)


# ------------------------------------------------------------------ cripto
def crypto(df: pd.DataFrame, onchain: pd.DataFrame | None, glob: dict | None) -> dict:
    """Medidas de ciclo. NÃO é preço justo: modelos experimentais, poucos ciclos históricos."""
    c = df["Close"]
    p = float(c.iloc[-1])
    ath = float(df["High"].max())
    ma200 = c.rolling(200).mean()
    wk = c.resample("W").last()
    w200 = float(wk.rolling(200).mean().iloc[-1]) if len(wk) >= 200 else None
    may = (c / ma200).dropna()
    dd = c / c.cummax() - 1
    ind = {"topo_historico": ath, "queda_do_topo": p / ath - 1, "pior_queda": float(dd.min()),
           "dias_abaixo_do_topo": int((df.index[-1] - df["High"].idxmax()).days),
           "mayer": float(may.iloc[-1]) if len(may) else None, "mayer_pct": float((may <= may.iloc[-1]).mean() * 100) if len(may) > 365 else None,
           "mm200_semanas": w200, "vs_mm200s": p / w200 - 1 if w200 else None,
           "volume_medio": float((c * df["Volume"]).iloc[-30:].mean())}
    votes, notes = [], []
    if ind["mayer_pct"] is not None:
        votes.append(ind["mayer_pct"])
        notes.append(f"Múltiplo de Mayer em {br(ind['mayer'])} (percentil {ind['mayer_pct']:.0f} do histórico).")
    if onchain is not None and "CapMVRVCur" in onchain:
        m = onchain["CapMVRVCur"].dropna()
        m = m[m.index >= "2015-01-01"]
        if len(m) > 700:
            v = float(m.iloc[-1])
            ind.update({"mvrv": v, "mvrv_pct": float((m <= v).mean() * 100), "preco_realizado": p / v, "onchain_data": f"{m.index[-1]:%Y-%m-%d}"})
            votes.append(ind["mvrv_pct"])
            notes.append(f"MVRV em {br(v)} (percentil {ind['mvrv_pct']:.0f}): " + ("mercado, na média, no prejuízo." if v < 1 else "mercado, na média, no lucro."))
        a = onchain.get("AdrActCnt")
        if a is not None and a.dropna().shape[0] > 400:
            ind["enderecos_30d"] = float(a.dropna().iloc[-30:].mean() / a.dropna().iloc[-395:-365].mean() - 1)
    if glob:
        ind.update({"dominancia_btc": glob["btc_dom"] / 100, "dominancia_eth": glob["eth_dom"] / 100})
    pct = float(np.mean(votes)) if votes else None
    label = None if pct is None else "historicamente barato" if pct <= 25 else "historicamente caro" if pct >= 80 else "faixa intermediária do histórico"
    return {"tipo": "cripto", "moeda": "USD", "indicadores": ind, "disponivel": False, "experimental": True, "preco": p, "percentil_ciclo": pct,
            "leitura": label, "notas": notes, "fonte": "Binance/Yahoo, CoinMetrics e CoinGecko",
            "motivo": "Criptomoedas não geram fluxo de caixa: não existe preço justo tradicional. As medidas abaixo só situam o preço no próprio ciclo.",
            "limitacoes": ["Modelos experimentais: há só 3 a 4 ciclos completos na história, amostra pequena demais para prever.",
                           "Percentil baixo não impede novas quedas."]}
