"""Resumo do mercado sob pedido, em texto curto: para ler no terminal ou entregar a uma IA.

Usa só fontes públicas e a lista do radar. Nunca lê nem cita a carteira.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from pwass.data import macro
from pwass.services import analysis, monitor

MAX_ITENS = 8


def _try(fn):
    try:
        return fn()
    except Exception:  # noqa: BLE001 — taxa que falta aparece como "sem dado"
        return None


def _n(x, d: int = 2) -> str:
    return "sem dado" if x is None else f"{x:,.{d}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _d(iso: str | None) -> str:
    return date.fromisoformat(iso[:10]).strftime("%d/%m/%Y") if iso else "sem data"


def rates() -> list[str]:
    br, td, us, fx = _try(macro.brazil), _try(macro.rates_br), _try(macro.us_yields), _try(macro.usdbrl)
    out = []
    for k, n in (("selic", "Selic"), ("cdi", "CDI"), ("ipca_12m", "IPCA 12 meses")):
        x = (br[0].get(k) if br else None) or {}
        out.append(f"- {n}: {_n(x.get('valor'))}%" + (f" ({'vale até ' if x['data'] > str(date.today()) else ''}{_d(x['data'])}, Banco Central)" if x.get("data") else "") if x else f"- {n}: sem dado")
    out.append(f"- Dólar: R$ {_n(fx[0], 4)} ({fx[1]})" if fx else "- Dólar: sem dado")
    for k, n in (("pre", "Tesouro Prefixado"), ("ipca", "Tesouro IPCA+")):
        x = td[0].get(k) if td else None
        out.append(f"- {n} {x['vencimento'][:4]}: {'IPCA + ' if k == 'ipca' else ''}{_n(x['taxa'])}% ({_d(td[0]['data'])})" if x else f"- {n}: sem dado")
    out.append("- Treasuries: " + ", ".join(f"{t} ano(s) {_n(us[0]['taxas'][t])}%" for t in ("1", "2", "10")) + f" ({_d(us[0]['data'])}, FRED)" if us else "- Treasuries: sem dado")
    return out


def _line(r: dict) -> str:
    return (f"- {r['simbolo']}: {r['decisao']}, qualidade {r['nota']}/100, preço {_n(r['preco'])} {r['moeda']}, entrada {_n(r['entrada'])}, stop {_n(r['stop'])}, alvo {_n(r['alvo1'])}. "
            f"{r['motivo']} (fechamento de {_d(r['candle'])})")


def _detail(d: dict) -> list[str]:
    p, f, e = d["plano"] or {}, d.get("justo") or {}, d.get("expectativas")
    v = f.get("valores") or {}
    out = [f"## {d['simbolo']} ({d['nome']}): {d['decisao']}", d["motivo"], "",
           f"- Preço {_n(d['preco'])} {d['moeda']} · {d['dados']['fonte']} · {d['dados']['hora']} · {d['dados']['estado']}",
           f"- Entrada {_n(p.get('entrada'))} · Stop {_n(p.get('stop'))} · Alvo {_n(p.get('alvo1'))}" + (f" · {p['nota']}" if p.get("nota") else ""),
           f"- Tendência semanal {d['mtf']['principal']}, diária {d['mtf']['intermediaria']} · qualidade {d['pontuacao']['nota']}/100 · confiabilidade {d['confiabilidade']['nota']}/100",
           f"- Estratégia A: {d['A']['texto']}", f"- Estratégia B: {d['B']['texto']}",
           f"- Valor justo {_n(v.get('Base'))} (de {_n(v.get('Conservador'))} a {_n(v.get('Otimista'))}), {f['veredito']}, confiança {f['confianca']} · {f.get('fonte')}" if f.get("disponivel") else f"- Valor justo: {f.get('motivo') or 'sem dado'}",
           f"- Quem já tem: {d['saida']}"]
    if d.get("evento"):
        out.append(f"- {d['evento']['texto']}")
    if e:
        out.append(f"- Estimativas dos analistas: {e['direcao']} (contexto, fora da decisão)")
    return out + ["- Riscos: " + " ".join(d["riscos"])] + ([f"- Avisos: {' '.join(d['dados']['avisos'])}"] if d["dados"]["avisos"] else []) + [""]


def build(groups: list[str], tickers: list[str] | None = None, progress=None) -> str:
    """`groups`: Brasil, EUA, Cripto. `tickers`: análise detalhada só desses."""
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    out = ["# Resumo do mercado", f"Gerado em {now:%d/%m/%Y %H:%M} (Brasília). Regras do app; só estratégia validada gera compra; as demais ficam em observação.", "", "## Taxas", *rates(), ""]
    errs: dict[str, str] = {}
    if groups:
        syms = [s for s, g in monitor.watchlist().items() if g in groups]
        errs = monitor.scan(syms, progress=progress)
        rows = [r for r in monitor.results() if r["simbolo"] in syms and r["simbolo"] not in errs]
        buy = [r for r in rows if r["decisao"].startswith("COMPRA")]
        near = [r for r in rows if r["decisao"] == "AGUARDAR" and "EM FORMAÇÃO" in (r["A"], r["B"])]
        obs = [r for r in rows if r["decisao"] == "AGUARDAR" and "SINAL" in (r["A"], r["B"])]
        near = [r for r in near if r not in obs]
        rest = [r for r in rows if r not in buy + near + obs]
        out += [f"## Radar: {len(rows)} ativos", f"### Compra ({len(buy)})", *([_line(r) for r in buy[:MAX_ITENS]] or ["- Nenhum."]),
                f"### Sinal em observação, sem valer como compra ({len(obs)})", *([_line(r) for r in obs[:MAX_ITENS]] or ["- Nenhum."]),
                f"### Em formação ({len(near)})", *([_line(r) for r in near[:MAX_ITENS]] or ["- Nenhum."]),
                *([f"- Também: {', '.join(r['simbolo'] for r in near[MAX_ITENS:])}"] if len(near) > MAX_ITENS else [])]
        for d in ("AGUARDAR", "NÃO COMPRAR"):
            if s := [r["simbolo"] for r in rest if r["decisao"] == d]:
                out.append(f"### {d}: {', '.join(s)}")
        ev = sorted((r for r in rows if (r.get("evento") or {}).get("data", "") and r["evento"]["data"] >= str(now.date())), key=lambda r: r["evento"]["data"])[:MAX_ITENS]
        out += ["", "## Próximos balanços", *([f"- {r['simbolo']}: {_d(r['evento']['data'])}{' (estimada)' if r['evento']['estimada'] else ''}" for r in ev] or ["- Sem data."]), ""]
    for t in tickers or []:
        try:
            out += _detail(analysis.analyze(t, intraday=False, save=False).data)
        except Exception as e:  # noqa: BLE001 — um ativo com erro não derruba o resumo
            errs[t.upper()] = str(e)
    if errs:
        out.append("## Falharam\n" + "\n".join(f"- {s}: {e}" for s, e in errs.items()))
    return "\n".join(out)
