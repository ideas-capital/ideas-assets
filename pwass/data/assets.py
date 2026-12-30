"""Identificação de ativos: do que você digita para um Asset com mercado, moeda e classe."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

import yaml

from pwass.core import db
from pwass.core.paths import ROOT

CLASSES = {"acao": "Ação", "fii": "Fundo imobiliário", "etf": "ETF", "bdr": "BDR", "cripto": "Criptomoeda",
           "indice": "Índice", "cambio": "Câmbio", "fundo": "Outro fundo listado"}
MARKETS = {"B3": ("B3", "America/Sao_Paulo"), "EUA": ("Bolsas dos EUA", "America/New_York"),
           "CRIPTO": ("Mercado cripto 24/7", "UTC"), "OUTRO": ("Outra bolsa", "UTC")}

_B3 = re.compile(r"^[A-Z][A-Z0-9]{3}\d{1,2}B?$")
_VALID = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^]{0,14}$")
_TYPE = {"stock": "acao", "unit": "acao", "fii": "fii", "etf": "etf", "bdr": "bdr", "fi-agro": "fundo",
         "fi-infra": "fundo", "fip": "fundo", "fidc": "fundo", "fund": "fundo"}


class InvalidTicker(ValueError):
    pass


@dataclass
class Asset:
    symbol: str            # como o app mostra e guarda: PETR4, AAPL, BTC
    cls: str
    market: str
    currency: str
    yahoo: str
    name: str = ""
    base: str = ""         # só cripto: BTC
    sector: str = ""
    meta: dict = field(default_factory=dict)

    @property
    def tz(self) -> str:
        return self.meta.get("fuso") or MARKETS[self.market][1]

    @property
    def cls_label(self) -> str:
        return CLASSES[self.cls]

    @property
    def is_crypto(self) -> bool:
        return self.cls == "cripto"

    @property
    def ppy(self) -> int:
        """Dias de negociação por ano, para anualizar."""
        return 365 if self.is_crypto else 252

    def dict(self) -> dict:
        return asdict(self)


def config() -> dict:
    return yaml.safe_load((ROOT / "config" / "ativos.yaml").read_text(encoding="utf-8"))


def resolve(text: str, catalog: dict | None = None) -> Asset:
    """Classifica sem baixar cotação. A existência é confirmada quando o histórico chega."""
    raw = (text or "").strip().upper().lstrip("$")
    force_us = raw.startswith("US:")
    raw = raw.removeprefix("US:").strip()
    if not _VALID.match(raw):
        raise InvalidTicker("Digite um ticker válido, por exemplo PETR4, AAPL ou BTC.")
    cryptos = config()["cripto"]
    if not force_us:
        m = re.match(r"^([A-Z0-9]{2,10}?)[-/]?(USDT|USD)$", raw)
        base = m.group(1) if m and (m.group(1) in cryptos or "-" in raw or raw.endswith("USDT")) else None
        if raw in cryptos or base:
            b = base or raw
            return Asset(b, "cripto", "CRIPTO", "USD", f"{b}-USD", cryptos.get(b, b), b)
    if raw.startswith("^"):
        br = raw in ("^BVSP", "^IFIX")
        return Asset(raw, "indice", "B3" if br else "EUA", "BRL" if br else "USD", raw)
    if raw.endswith("=X"):
        return Asset(raw, "cambio", "OUTRO", "BRL" if raw in ("BRL=X", "USDBRL=X") else "", raw)
    b3 = raw.removesuffix(".SA")
    if not force_us and (raw.endswith(".SA") or _B3.match(raw)):
        if catalog is None:
            from pwass.data.quotes import BRAPI
            catalog = BRAPI.catalog()
        info = (catalog or {}).get(b3, {})
        cls = _TYPE.get(info.get("tipo") or "", _guess_b3(b3))
        return Asset(b3, cls, "B3", "BRL", f"{b3}.SA", info.get("nome") or "", sector=info.get("setor") or "")
    if "." in raw or "=" in raw:
        return Asset(raw, "acao", "OUTRO", "", raw)
    return Asset(f"US:{raw}" if force_us and raw in cryptos else raw, "acao", "EUA", "USD", raw)


def _guess_b3(t: str) -> str:
    """Sem catálogo (offline na 1ª vez): regra da numeração da B3."""
    if t.endswith(("31", "32", "33", "34", "35", "39")):
        return "bdr"
    if t.endswith("11"):
        c = config()
        if t in c["etf_exterior"] or t in ("BOVA11", "SMAL11", "DIVO11", "BOVV11"):
            return "etf"
        return "acao" if any(t in g for g in c["pares"].values()) else "fii"
    return "acao"


def enrich(a: Asset, meta: dict) -> Asset:
    """Completa nome, moeda, fuso e classe com o que a fonte informou."""
    a.name = a.name or meta.get("nome") or a.symbol
    if a.market == "OUTRO" or not a.currency:
        a.currency = meta.get("moeda") or a.currency or "USD"
    for k in ("fuso", "bolsa"):
        if meta.get(k):
            a.meta[k] = meta[k]
    if a.market in ("EUA", "OUTRO"):
        a.cls = {"ETF": "etf", "INDEX": "indice", "CURRENCY": "cambio", "MUTUALFUND": "fundo"}.get(meta.get("tipo") or "", a.cls)
    save(a)
    return a


def save(a: Asset) -> None:
    db.execute("INSERT INTO ativos VALUES(?,?,?,?,?,?,?) ON CONFLICT(simbolo) DO UPDATE SET nome=excluded.nome, "
               "classe=excluded.classe, mercado=excluded.mercado, moeda=excluded.moeda, meta=excluded.meta, "
               "atualizado=excluded.atualizado",
               (a.symbol, a.name, a.cls, a.market, a.currency, db.dumps(a.dict()), db.now()))


def known(symbol: str) -> Asset | None:
    r = db.one("SELECT meta FROM ativos WHERE simbolo=?", (symbol,))
    return Asset(**json.loads(r["meta"])) if r else None


def get(text: str) -> Asset:
    """Ativo já conhecido (rápido, sem rede) ou resolvido agora."""
    a = resolve(text, catalog={})
    k = known(a.symbol)
    if k and k.market == a.market:
        return k
    return resolve(text) if a.market == "B3" and a.cls != "indice" else a


def ref_group(a: Asset) -> str:
    """Grupo de validação das estratégias a que o ativo pertence."""
    if a.is_crypto:
        return "cripto"
    return "acoes_br" if a.market == "B3" else "acoes_eua"
