"""Componentes da v6. Todo texto externo passa por esc(); cores só por token."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from pwass.ui.theme import badge, esc, num, pct

DEC_COLOR = {"COMPRA": "up", "COMPRA PARCIAL": "up", "AGUARDAR": "warn", "NÃO COMPRAR": "down", "VENDER": "down", "REALIZAR PARCIALMENTE": "warn", "MANTER": "muted"}
DEC_BADGE = {"COMPRA": "solid-ok", "COMPRA PARCIAL": "ok", "AGUARDAR": "warn", "NÃO COMPRAR": "bad", "VENDER": "bad", "REALIZAR PARCIALMENTE": "warn", "MANTER": "mute"}
STATE_BADGE = {"SINAL": "ok", "EM FORMAÇÃO": "warn", "AGUARDAR": "mute", "FORA": "mute", "FORA DO RISCO": "bad", "SEM DADOS": "mute"}
VAL_BADGE = {"VALIDADA": "ok", "EXPERIMENTAL": "warn", "REPROVADA": "bad", "NÃO TESTADA": "mute"}
TREND_BADGE = {"alta": "ok", "baixa": "bad", "lateral": "mute", "sem dados": "mute"}
FAIR_BADGE = {"ATRATIVO": "ok", "RAZOÁVEL": "warn", "CARO": "bad", "MUITO CARO": "bad"}
CUR = {"BRL": "R$ ", "USD": "US$ ", "EUR": "€ ", "GBP": "£ "}
GRUPO = {"acoes_br": "Ações brasileiras", "acoes_eua": "Ações americanas", "cripto": "Criptomoedas"}


def html(x: str, box=st) -> None:
    box.html(x)  # st.html: sem Markdown, então "R$" não vira fórmula


def header(title: str, sub: str = "") -> None:
    html(f'<div class="ix-h"><h1>{esc(title)}</h1><span class="s">{esc(sub)}</span></div>')


def section(title: str, note: str = "", box=st) -> None:
    html(f'<div class="ix-sec">{esc(title)}{f"<small>{esc(note)}</small>" if note else ""}</div>', box)


def source(text: str, box=st) -> None:
    html(f'<div class="ix-src">{esc(text)}</div>', box)


def empty(text: str, box=st) -> None:
    html(f'<div class="ix-empty">{esc(text)}</div>', box)


def money(x, cur: str = "BRL", d: int | None = None) -> str:
    if x is None or x != x:
        return "—"
    d = d if d is not None else 4 if 0 < abs(x) < 0.1 else 2
    s = CUR.get(cur, f"{cur} ") + num(abs(float(x)), d)
    return f"−{s}" if x < 0 else s


def big(x, cur: str = "BRL") -> str:
    """Valores grandes: R$ 542,7 bi."""
    if x is None or x != x:
        return "—"
    for lim, suf in ((1e12, "tri"), (1e9, "bi"), (1e6, "mi"), (1e3, "mil")):
        if abs(x) >= lim:
            return f"{'−' if x < 0 else ''}{CUR.get(cur, cur + ' ')}{num(abs(x) / lim, 1)} {suf}"
    return money(x, cur)


def grid(items: list[tuple], box=st) -> None:
    """[(rótulo, valor em HTML seguro, legenda)] em uma faixa única, sem cartões soltos."""
    html('<div class="ix-grid">' + "".join(
        f'<div><div class="ix-lab">{esc(a)}</div><div class="v">{b}</div>{f"<div class=c>{esc(c)}</div>" if c else ""}</div>' for a, b, c in items) + "</div>", box)


def rows(items: list[tuple], box=st) -> None:
    html("".join(f'<div class="ix-row"><span>{esc(a)}</span><span>{b}</span></div>' for a, b in items), box)


def bullets(items: list[str], color: str = "muted", box=st) -> None:
    html(f'<ul class="ix-list" style="--c:var(--{color})">' + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>", box)


def meter(label: str, value: int, note: str = "") -> str:
    return (f'<div class="ix-meter"><div class="ix-lab">{esc(label)}</div><div class="n">{value}<small> / 100{f" · {esc(note)}" if note else ""}</small></div>'
            f'<div class="ix-bar"><i style="width:{max(0, min(100, value))}%"></i></div></div>')


def when(iso: str | None, tz: str = "America/Sao_Paulo", short: bool = False) -> str:
    if not iso:
        return "nunca"
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ZoneInfo(tz))
    except (ValueError, KeyError):
        return str(iso)
    name = {"America/Sao_Paulo": "Brasília", "America/New_York": "Nova York", "UTC": "UTC"}.get(tz, tz)
    return f"{d:%d/%m %H:%M}" if short else f"{d:%d/%m/%Y %H:%M} ({name})"


def data_line(d: dict) -> str:
    """Linha obrigatória de procedência: fonte, hora, fuso, timeframe e se é atrasado."""
    x = d["dados"]
    s = f"Fonte: {x['fonte']} · {when(x['hora'], x['fuso'])} · candles {x['timeframe'].lower()}s · {x['estado']}"
    if x["em_formacao"]:
        s += f" · candle de hoje em formação; sinais calculados no fechamento de {x['sinal_em'][8:]}/{x['sinal_em'][5:7]}"
    return s


def progress(label: str):
    """Barra de progresso que some no fim. Uso: with progress('...') as p: fn(progress=p)."""
    return _Progress(label)


class _Progress:
    def __init__(self, label):
        self.label = label

    def __enter__(self):
        self.bar = st.progress(0.0, self.label)
        return lambda p, t="": self.bar.progress(max(0.0, min(1.0, p)), t or self.label)

    def __exit__(self, *_):
        self.bar.empty()


def open_asset(symbol: str) -> None:
    st.session_state["ativo"] = symbol
    st.switch_page("paginas/analisar.py")


__all__ = ["badge", "esc", "num", "pct"]
