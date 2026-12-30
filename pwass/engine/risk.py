"""Calculadora de posição: quanto comprar dado o risco que você aceita perder."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

DEFAULT_LIMITS = {"risco_operacao": 0.01, "max_ativo": 0.10, "max_classe": 0.40, "max_cripto": 0.05, "risco_aberto": 0.06}


@dataclass
class Position:
    quantidade: float
    valor: float
    risco: float
    perda_pct_patrimonio: float
    ganho: float | None
    rr: float | None
    exposicao_ativo: float
    exposicao_classe: float
    limitante: str
    avisos: list[str] = field(default_factory=list)
    limites: dict[str, float] = field(default_factory=dict)


def size(*, entrada: float, stop: float, alvo: float | None, capital: float, patrimonio: float, aporte: float | None = None,
         risco_max: float = 0.01, expo_ativo: float = 0.0, expo_classe: float = 0.0, max_ativo: float = 0.10,
         max_classe: float = 0.40, custo: float = 0.001, passo: float = 1.0, estresse: float = 0.0) -> Position:
    """Tudo na MESMA moeda. `estresse` piora o stop (gap) em fração do preço de entrada.

    A quantidade é a menor entre: risco máximo, capital disponível, aporte pretendido,
    limite por ativo e limite por classe. Volatilidade maior -> stop mais longe -> posição MENOR.
    """
    if not all(math.isfinite(x) for x in (entrada, stop, capital, patrimonio)):
        raise ValueError("Preencha entrada, stop, capital e patrimônio com números válidos.")
    if entrada <= 0 or stop <= 0:
        raise ValueError("Entrada e stop precisam ser maiores que zero.")
    if stop >= entrada:
        raise ValueError("Em uma compra, o stop precisa ficar abaixo da entrada.")
    if alvo is not None and alvo <= entrada:
        raise ValueError("Em uma compra, o alvo precisa ficar acima da entrada.")
    if patrimonio <= 0 or capital < 0:
        raise ValueError("O patrimônio precisa ser maior que zero e o capital não pode ser negativo.")
    out = max(stop - estresse * entrada, 0)
    unit_risk = entrada * (1 + custo) - out * (1 - custo)
    pay = entrada * (1 + custo)
    lim = {"risco máximo por operação": patrimonio * risco_max / unit_risk, "capital disponível": capital / pay,
           "limite por ativo": max(patrimonio * max_ativo - expo_ativo, 0) / entrada,
           "limite por classe": max(patrimonio * max_classe - expo_classe, 0) / entrada}
    if aporte is not None:
        lim["aporte pretendido"] = max(aporte, 0) / pay
    who = min(lim, key=lim.get)
    q = math.floor(lim[who] / passo + 1e-9) * passo
    q = round(q, 8)
    val = q * entrada
    risk = q * unit_risk
    gain = q * (alvo * (1 - custo) - pay) if alvo else None
    warn = []
    if q <= 0:
        warn.append(f"Nenhuma unidade cabe nos limites (travou em: {who}).")
    elif aporte is not None and who != "aporte pretendido" and val < 0.98 * aporte:
        warn.append(f"O aporte pretendido passa do limite: {who}. O tamanho foi reduzido.")
    rr = gain / risk if gain is not None and risk > 0 else (alvo * (1 - custo) - pay) / unit_risk if alvo else None
    if rr is not None and rr < 1.5:
        warn.append(f"Relação risco/retorno de {rr:.2f} depois dos custos: abaixo de 1,5.")
    if (entrada - stop) / entrada > 0.15:
        warn.append("Stop a mais de 15% da entrada: ativo volátil ou entrada longe da estrutura.")
    return Position(q, val, risk, risk / patrimonio, gain, rr, (expo_ativo + val) / patrimonio, (expo_classe + val) / patrimonio, who, warn, lim)
