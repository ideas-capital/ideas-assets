"""Motor de decisão: consolida técnica, estratégias e fundamentos SEM esconder divergência.

- Recomendação de ENTRADA e de SAÍDA são separadas (perguntas diferentes).
- Só estratégia VALIDADA gera compra. O sinal das outras fica em observação, como operação de papel.
- Estratégia reprovada fora da amostra não gera compra nenhuma.
- Qualquer bloqueio de risco vence todos os sinais: preservar capital vem primeiro.
"""
from __future__ import annotations

import math

from pwass.engine.fmt import br, pc

COMPRA, PARCIAL, AGUARDAR, NAO = "COMPRA", "COMPRA PARCIAL", "AGUARDAR", "NÃO COMPRAR"
VENDER, REALIZAR, MANTER = "VENDER", "REALIZAR PARCIALMENTE", "MANTER"
RR_MIN = 1.5


def structural_plan(price: float, atr: float, levels: list[dict]) -> dict | None:
    """Plano a partir do suporte mais relevante: entrada no suporte, stop abaixo dele, alvos nas resistências."""
    sup = [x for x in levels if x["tipo"] == "suporte"]
    if not sup or not atr > 0:
        return None
    s = sup[0]
    entry = min(price, s["max"])
    stop = min(s["min"] - 0.5 * atr, entry - 0.75 * atr)
    if stop <= 0:
        return None
    r = entry - stop
    res = sorted(x["preco"] for x in levels if x["preco"] > entry + 0.5 * r)
    t1 = res[0] if res else entry + 1.5 * r
    t2 = next((x for x in res if x > t1 + 0.5 * r), max(entry + 3 * r, t1 + 1.5 * r))
    return {"origem": "Suporte da estrutura", "entrada": entry, "zona": [s["min"], s["max"]], "stop": stop, "alvo1": t1, "alvo2": t2,
            "rr1": (t1 - entry) / r, "rr2": (t2 - entry) / r, "alvo_por": "resistência" if res else "múltiplo do risco", "suporte": s}


def _strategy_plan(st: dict, levels: list[dict]) -> dict:
    p = dict(st["plano"])
    p["origem"] = f"Estratégia {st['id']}"
    r = p["entrada"] - p["stop"]
    res = sorted(x["min"] for x in levels if x["tipo"] == "resistencia" and x["preco"] > p["entrada"] + 0.1 * r)
    if res:
        p["resistencia"] = res[0]
        p["rr_resistencia"] = max(res[0] - p["entrada"], 0.0) / r
    p["alvo_por"] = "múltiplo do risco"
    return p


def decide(x: dict) -> dict:
    """x: preco, atr, rsi, ema20, mm200, qualidade(score,stale,low_liq), mtf, estrutura, niveis, candles, vol,
    evento (events.balanco ou None), A, B (quant.today), validacao {'A','B'}, justo (fairvalue ou None), posicao (carteira ou None)."""
    p, a = x["preco"], x["atr"]
    A, B, val = x["A"], x["B"], x["validacao"]
    mtf, est, fv = x["mtf"], x["estrutura"], x.get("justo") or {}
    ev = x.get("evento") or {}
    ext = (p - x["ema20"]) / a if a and a > 0 and x["ema20"] == x["ema20"] else 0.0
    below200 = x["mm200"] == x["mm200"] and p < x["mm200"]

    block, caveat, risks, conflict = [], [], [], []
    # ------------------------------------------------ bloqueios
    q = x["qualidade"]
    if q["score"] < 55:
        block.append("Qualidade dos dados baixa: " + "; ".join(q["issues"][:2]) + ".")
    if mtf["alinhamento"] == "alinhado_baixa":
        block.append("Tendência de baixa no semanal e no diário.")
    elif below200 and est["tipo"] in ("baixa", "quebra_baixa"):
        block.append("Preço abaixo da MM200 com topos e fundos descendentes.")
    if x["rsi"] >= 75 or ext >= 3:
        block.append(f"Preço esticado: RSI {x['rsi']:.0f}, {br(ext, 1)} ATR acima da EMA20. Comprar aqui é perseguir a alta.")

    # ------------------------------------------------ estratégias
    live, watch, plan = [], [], None
    for s in (A, B):
        v = val.get(s["id"], "NÃO TESTADA")
        s["validacao"] = v
        if s["situacao"] == "SINAL":
            if v == "REPROVADA":
                conflict.append(f"A Estratégia {s['id']} deu sinal, mas foi reprovada fora da amostra neste tipo de ativo: sinal ignorado.")
            else:
                (live if v == "VALIDADA" else watch).append(s)
    if len({s["situacao"] in ("SINAL", "EM FORMAÇÃO") for s in (A, B)}) == 2:
        on, off = (A, B) if A["situacao"] in ("SINAL", "EM FORMAÇÃO") else (B, A)
        conflict.append(f"Estratégias divergem: {on['id']} está em “{on['situacao'].lower()}”, {off['id']} em “{off['situacao'].lower()}”.")
    if fv.get("disponivel"):
        exp = fv["veredito"] in ("CARO", "MUITO CARO")
        if exp and (live or watch):
            conflict.append("Técnica favorável, mas preço acima do valor justo por fundamentos.")
        if fv["veredito"] == "ATRATIVO" and block:
            conflict.append("Fundamentos atrativos, mas o momento técnico é desfavorável: barato pode ficar mais barato.")
    if mtf["alinhamento"] == "conflito":
        conflict.append(mtf["texto"])

    form = [s for s in (A, B) if s["situacao"] == "EM FORMAÇÃO" and s["plano"] and s["validacao"] != "REPROVADA"]
    src = next((s for s in live + watch if s["plano"]), None) or next(iter(form), None)
    plan = _strategy_plan(src, x["niveis"]) if src else structural_plan(p, a, x["niveis"])

    # ------------------------------------------------ ressalvas
    if live or watch:
        if mtf["principal"] != "alta":
            caveat.append(f"Tendência semanal: {mtf['principal']}.")
        if fv.get("disponivel") and fv["veredito"] in ("CARO", "MUITO CARO"):
            caveat.append(f"Fundamentos: {fv['veredito'].lower()}.")
        rr = plan.get("rr_resistencia")
        if rr is not None and rr < 1:
            block.append(f"Resistência a só {br(rr, 1)}× o risco da entrada: relação risco/retorno desfavorável.")
        elif rr is not None and rr < RR_MIN:
            caveat.append(f"Resistência próxima: {br(rr, 1)}× o risco.")
        if q["low_liquidity"]:
            caveat.append("Baixa liquidez.")
        if q["score"] < 80:
            caveat.append("Qualidade dos dados apenas média.")
        if x["vol"].get("regime") == "elevada":
            caveat.append("Volatilidade elevada.")
        if ev.get("nivel") == "aviso":
            caveat.append(ev["texto"])

    wait = bool(live or watch) and ev.get("nivel") == "trava"
    if block:
        dec, why = NAO, block[0]
    elif wait:
        dec, why = AGUARDAR, f"Há sinal, mas é melhor esperar o resultado. {ev['texto']}"
    elif live and not caveat:
        dec, why = COMPRA, f"Critérios da Estratégia {live[0]['id']} atendidos, tendência alinhada e risco controlado."
    elif live and len(caveat) <= 3:
        dec, why = PARCIAL, f"Critérios da Estratégia {live[0]['id']} atendidos, com ressalvas."
    elif live:
        dec, why = AGUARDAR, "Há sinal, mas com ressalvas demais ao mesmo tempo."
    elif watch:
        w = watch[0]
        dec, why = AGUARDAR, f"Sinal da Estratégia {w['id']} em observação: ela ainda é {w['validacao'].lower()} e não provou vantagem, então não vale como compra."
    elif form:
        dec, why = AGUARDAR, f"Setup da Estratégia {form[0]['id']} em formação. {form[0]['texto']}"
    elif mtf["principal"] == "alta" or mtf["intermediaria"] == "alta":
        dec, why = AGUARDAR, "Tendência favorável, mas nenhum gatilho de entrada foi acionado."
    else:
        dec, why = AGUARDAR, "Sem tendência definida e sem gatilho: não há vantagem em entrar agora."

    # ------------------------------------------------ saída (para quem já tem)
    pos, out, why_out = x.get("posicao"), MANTER, "Nenhum critério de saída atendido."
    bear = [c for c in x["candles"] if c["vies"] < 0]
    res = [r for r in x["niveis"] if r["tipo"] == "resistencia"]
    if pos and pos.get("stop") and p <= pos["stop"]:
        out, why_out = VENDER, f"Preço no stop registrado na sua carteira ({br(pos['stop'])})."
    elif below200 and est["tipo"] in ("baixa", "quebra_baixa"):
        out, why_out = VENDER, "Perdeu a MM200 e a estrutura é de topos e fundos descendentes."
    elif pos and pos.get("alvo") and p >= pos["alvo"]:
        out, why_out = REALIZAR, f"Alvo registrado na sua carteira atingido ({br(pos['alvo'])})."
    elif x["rsi"] >= 75 or ext >= 3:
        out, why_out = REALIZAR, "Preço esticado acima da média: bom momento para reduzir parte e proteger lucro."
    elif bear and res and p >= res[0]["min"] - 0.5 * a:
        out, why_out = REALIZAR, f"Rejeição ({bear[-1]['nome'].split(' (')[0].lower()}) junto de resistência relevante."

    # ------------------------------------------------ riscos e invalidação
    if x["vol"].get("regime") == "elevada":
        risks.append(f"Volatilidade elevada ({pc(x['vol']['vol'])} ao ano): stops mais longos e posição menor.")
    if q["low_liquidity"]:
        risks.append("Baixa liquidez: a ordem pode ser executada longe do stop.")
    if below200:
        risks.append("Preço abaixo da média de 200 dias.")
    if res and a:
        risks.append(f"Resistência em {br(res[0]['min'])} a {br(res[0]['max'])} ({pc(res[0]['dist'], 1, True)}).")
    if fv.get("disponivel") and fv["veredito"] in ("CARO", "MUITO CARO"):
        risks.append("Preço acima do valor justo estimado.")
    if ev.get("nivel") in ("trava", "aviso"):
        risks.append(f"{ev['texto']} O resultado pode abrir um gap que passa direto pelo stop.")
    elif ev.get("nivel") == "sem_data":
        risks.append(ev["texto"])
    if x.get("cripto"):
        risks.append("Cripto negocia 24 h: gaps de liquidez e movimentos fortes no fim de semana.")
    if not risks:
        risks.append("Risco de mercado comum: notícia ou resultado pode abrir o preço abaixo do stop.")
    inval = []
    if plan:
        inval.append(f"Fechamento abaixo de {br(plan['stop'])} (stop técnico).")
    if est.get("ultimo_fundo") and est["tipo"] in ("alta", "lateral") and (not plan or abs(est["ultimo_fundo"] - plan["stop"]) > 0.3 * a) and est["ultimo_fundo"] < p:
        inval.append(f"Perda do último fundo relevante em {br(est['ultimo_fundo'])}.")
    if dec in (NAO, AGUARDAR) and (block or mtf["intermediaria"] != "alta"):
        up = [v for v in (est.get("ultimo_topo"), x["mm200"]) if v and v == v and v > p]
        if up:
            inval.append(f"A leitura melhora se fechar acima de {br(min(up))}" + (f" e depois de {br(max(up))}." if len(up) > 1 and max(up) > min(up) * 1.005 else "."))

    if plan:
        r = plan["entrada"] - plan["stop"]
        plan["risco_pct"] = r / plan["entrada"]
        plan["dist_stop"] = plan["stop"] / p - 1
        plan["dist_entrada"] = plan["entrada"] / p - 1
        plan["valido"] = dec in (COMPRA, PARCIAL)
        plan["nota"] = ("Plano ativo." if plan["valido"] else
                        "Plano suspenso até sair o balanço; depois, refaça a análise." if wait and not block else
                        "Plano hipotético, contra a tendência: só faz sentido se a leitura mudar." if block else
                        "Operação de papel: serve para medir a estratégia, não para comprar." if watch and not live else
                        "Plano condicional: só vale se o preço chegar à região E houver confirmação.")
    return {"decisao": dec, "motivo": why, "observacao": [s["id"] for s in watch], "bloqueios": block, "ressalvas": caveat, "conflitos": conflict, "saida": out, "motivo_saida": why_out,
            "riscos": risks, "invalidacao": inval, "plano": plan, "extensao_atr": ext,
            "pontuacao": opportunity(x, plan, live or watch or form, ext), "confiabilidade": reliability(x)}


def _total(items: list[tuple]) -> dict:
    """items: (critério, pontos, máximo, explicação). Critério sem dado (pontos None) sai da conta."""
    v = [i for i in items if i[1] is not None]
    tot = sum(i[2] for i in v)
    return {"nota": round(100 * sum(i[1] for i in v) / tot) if tot else 0,
            "itens": [{"criterio": c, "pontos": None if p is None else round(p, 1), "maximo": m, "porque": w} for c, p, m, w in items]}


def opportunity(x, plan, active, ext) -> dict:
    """Quanto dos critérios mensuráveis está atendido. NÃO é probabilidade de lucro."""
    mtf = x["mtf"]
    tr = {"alinhado_alta": 25, "alta_com_pausa": 20, "conflito": 9, "misto": 10, "alinhado_baixa": 0}.get(mtf["alinhamento"])
    best = max((x["A"], x["B"]), key=lambda s: (s["situacao"] == "SINAL", s.get("atendidos", 0) / max(s.get("total", 1), 1)))
    conf = 25 * best["atendidos"] / best["total"] if best.get("total") else None
    if conf is not None and best["situacao"] == "FORA":
        conf *= 0.4
    rv = x.get("vol_rel")
    vol = None if rv is None else 10 * min(max(rv - 0.5, 0), 1)
    rr = (plan.get("rr_resistencia") if plan.get("rr_resistencia") is not None else plan["rr1"]) if plan else None
    rrp = 0 if rr is None else 15 * min(rr / 2.5, 1)
    v = [x["validacao"].get(s["id"]) for s in (active or (x["A"], x["B"]))]
    vp = 10 if "VALIDADA" in v else 0 if set(v) == {"REPROVADA"} else 4
    fv = x.get("justo") or {}
    fp = {"ATRATIVO": 10, "RAZOÁVEL": 6, "CARO": 2, "MUITO CARO": 0}.get(fv.get("veredito")) if fv.get("disponivel") else None
    return _total([
        ("Alinhamento das tendências", tr, 25, mtf["texto"]), ("Confirmação técnica", conf, 25, f"Estratégia {best['id']}: {best.get('atendidos', 0)} de {best.get('total', 0)} critérios"),
        ("Volume", vol, 10, f"{br(rv, 1)}× a média de 20 dias" if rv is not None else "sem volume disponível"),
        ("Risco/retorno", rrp, 15, f"{br(rr, 1)}× o risco até o primeiro obstáculo" if rr is not None else "sem plano calculável"),
        ("Validação histórica", vp, 10, ", ".join(f"{s['id']}: {x['validacao'].get(s['id'], 'não testada').lower()}" for s in (x["A"], x["B"]))),
        ("Fundamentos", fp, 10, fv.get("texto") if fp is not None else "não aplicável ou sem dados"),
        ("Qualidade dos dados", x["qualidade"]["score"] / 20, 5, f"nota {x['qualidade']['score']}/100")])


def reliability(x) -> dict:
    """Quanto dá para confiar nesta análise, independente de ela ser boa ou ruim para comprar."""
    q, fv = x["qualidade"], x.get("justo") or {}
    c = x.get("conferencia")
    cp = None if c is None else 15 if c else 0
    v = [x["validacao"].get(k) for k in ("A", "B")]
    vp = 20 * sum({"VALIDADA": 1, "REPROVADA": 1}.get(s, 0.4 if s == "EXPERIMENTAL" else 0) for s in v) / 2
    fp = None if not fv or fv.get("tipo") == "cripto" else 15 * {"boa": 1, "média": 0.65, "baixa": 0.3}.get(fv.get("confianca"), 0)
    n = q["n"]
    out = _total([("Qualidade dos candles", q["score"] * 0.4, 40, "; ".join(q["issues"]) or "sem problemas encontrados"),
                  ("Confere com segunda fonte", cp, 15, "preços batem" if c else "divergência registrada" if c is False else "não verificado"),
                  ("Profundidade do histórico", 10 * min(n / 1250, 1), 10, f"{n} candles diários"),
                  ("Estratégias testadas neste mercado", vp, 20, "fora da amostra, walk-forward e Monte Carlo"),
                  ("Base fundamentalista", fp, 15, f"confiança {fv.get('confianca')}" if fv.get("confianca") else fv.get("motivo", "não aplicável"))])
    out["rotulo"] = "Alta" if out["nota"] >= 75 else "Média" if out["nota"] >= 55 else "Baixa"
    return out


def nan_none(x):
    return None if isinstance(x, float) and (math.isnan(x) or math.isinf(x)) else x
