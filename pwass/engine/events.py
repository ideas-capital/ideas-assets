"""Proximidade do balanço. Resultado abre gap, e gap passa direto pelo stop."""
from __future__ import annotations

from datetime import date

import numpy as np
import yaml

from pwass.core.paths import ROOT

_PRAZOS_BR = ((3, 31), (5, 15), (8, 14), (11, 14))  # DFP: 3 meses; ITR: 45 dias após o trimestre


def config() -> dict:
    return yaml.safe_load((ROOT / "config" / "eventos.yaml").read_text(encoding="utf-8"))


def balanco(info: dict | None, hoje: date, mercado: str = "EUA", cfg: dict | None = None) -> dict:
    """`info`: {'datas': [iso], 'estimada': bool, 'fonte'}. nivel: trava | aviso | longe | sem_data."""
    cfg = cfg or config()
    ds = sorted(d for x in (info or {}).get("datas", []) if (d := date.fromisoformat(x)) >= hoje)
    if not ds:
        t = "Data do próximo balanço não informada pela fonte"
        if mercado == "B3":
            p = next(d for y in (hoje.year, hoje.year + 1) for m, k in _PRAZOS_BR if (d := date(y, m, k)) >= hoje)
            t += f"; o prazo legal vai até {p:%d/%m/%Y}"
        return {"nivel": "sem_data", "data": None, "pregoes": None, "estimada": None, "fonte": None, "texto": t + ". Confira no site de RI antes de comprar."}
    d, est = ds[0], bool(info.get("estimada"))
    n = int(np.busday_count(hoje, d))
    lv = "trava" if n <= cfg["trava_estimada" if est else "trava_pregoes"] else "aviso" if n <= cfg["aviso_pregoes"] else "longe"
    when = "hoje" if d == hoje else f"em {n} dia{'s' if n != 1 else ''} út{'eis' if n != 1 else 'il'}"
    return {"nivel": lv, "data": str(d), "pregoes": n, "estimada": est, "fonte": info.get("fonte"),
            "texto": f"Balanço {when} ({d:%d/%m/%Y}{', data estimada' if est else ''})."}
