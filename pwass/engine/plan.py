"""Plano de alocação: desvio de cada classe, destino do próximo aporte e estresse. Contas puras, sem sinal técnico."""
from __future__ import annotations

CLASSES = ("Renda fixa no Brasil", "Renda fixa em dólar", "Ações brasileiras", "FIIs", "Exterior", "Cripto")
EM_DOLAR = ("Renda fixa em dólar", "Exterior", "Cripto")


def check(targets: dict[str, float]) -> None:
    if bad := [c for c in targets if c not in CLASSES]:
        raise ValueError(f"Classe desconhecida: {', '.join(bad)}.")
    if any(v < 0 for v in targets.values()):
        raise ValueError("Percentual não pode ser negativo.")
    t = sum(targets.values())
    if abs(t - 1) > 0.001:
        raise ValueError(f"Os percentuais somam {t * 100:.0f}%. Precisam somar 100%.")


def to_reserve(amount: float, saved: float, goal: float) -> float:
    """Quanto do aporte vai primeiro para a reserva de emergência."""
    return min(amount, max(goal - saved, 0.0))


def distribute(values: dict[str, float], targets: dict[str, float], amount: float, minimo: float = 0.0) -> dict[str, float]:
    """Divide o aporte entre as classes abaixo do alvo, na proporção do que falta. Nunca vende.
    `minimo`: valor que não vale a pena quebrar; a classe com a menor parte sai e o resto se redistribui."""
    total = sum(values.values()) + amount
    gap = {c: g for c, t in targets.items() if (g := t * total - values.get(c, 0.0)) > 1e-6}
    while gap:
        s = sum(gap.values())
        out = {c: amount * g / s for c, g in gap.items()}
        low = min(out, key=out.get)
        if out[low] >= minimo or len(out) == 1:
            return out
        del gap[low]
    return {}


def status(values: dict[str, float], targets: dict[str, float], band: float) -> list[dict]:
    total = sum(values.values())
    out = []
    for c in CLASSES:
        v, t = values.get(c, 0.0), targets.get(c, 0.0)
        if not v and not t:
            continue
        w = v / total if total else 0.0
        out.append({"classe": c, "valor": v, "peso": w, "alvo": t, "desvio": w - t,
                    "estado": "acima" if w - t > band + 1e-9 else "abaixo" if t - w > band + 1e-9 else "na faixa"})
    return out


def stress(values: dict[str, float], shock: dict[str, float]) -> dict:
    fx = shock.get("dolar", 0.0)
    loss = sum(v * ((1 + shock.get(c, 0.0)) * (1 + fx if c in EM_DOLAR else 1) - 1) for c, v in values.items())
    t = sum(values.values())
    return {"perda": loss, "pct": loss / t if t else 0.0}
