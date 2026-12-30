"""Credenciais locais. Ordem: variável de ambiente > .streamlit/secrets.toml.

Nenhuma chave é obrigatória e nenhuma fica no banco (logo, nem no backup).
"""
from __future__ import annotations

import os
import tomllib

from pwass.core.paths import ROOT

FILE = ROOT / ".streamlit" / "secrets.toml"

KNOWN = {
    "BRAPI_TOKEN": ("brapi.dev", "https://brapi.dev/dashboard", "Libera todos os tickers da B3 como fonte reserva."),
    "COINGECKO_API_KEY": ("CoinGecko (Demo)", "https://www.coingecko.com/en/api/pricing", "Aumenta o limite de dominância e capitalização."),
    "SEC_USER_AGENT": ("SEC EDGAR", "https://www.sec.gov/os/accessing-edgar-data", "Seu nome e e-mail; a SEC exige para liberar relatórios."),
    "OPENROUTER_API_KEY": ("OpenRouter", "https://openrouter.ai/keys", "IA paga por uso (opcional)."),
    "GEMINI_API_KEY": ("Google AI Studio", "https://aistudio.google.com/apikey", "IA com camada grátis (opcional)."),
}


def _file() -> dict:
    try:
        return tomllib.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def get(name: str) -> str | None:
    v = os.getenv(name) or _file().get(name)
    return str(v).strip() or None if v is not None else None


def save(name: str, value: str) -> None:
    """Grava/atualiza uma chave em secrets.toml (arquivo local, fora do git)."""
    if name not in KNOWN:
        raise ValueError(f"Credencial desconhecida: {name}")
    if any(ord(c) < 32 for c in value):
        raise ValueError("A chave contém caracteres inválidos.")
    data = _file()
    if FILE.exists() and not data and FILE.read_text(encoding="utf-8").strip():
        raise ValueError("secrets.toml tem um erro de formato; corrija o arquivo antes de salvar por aqui.")
    if any(isinstance(v, (dict, list)) for v in data.values()):
        raise ValueError("secrets.toml tem seções próprias; edite a chave direto no arquivo.")
    if value.strip():
        data[name] = value.strip()
    else:
        data.pop(name, None)
    esc = lambda s: str(s).replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
    lines = ["# Chaves locais do IDEAS CAPITAL assets. Este arquivo NAO vai para o git."]
    for k, v in data.items():
        lines.append(f"{k} = {str(v).lower() if isinstance(v, bool) else v if isinstance(v, (int, float)) else chr(34) + esc(v) + chr(34)}")
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
