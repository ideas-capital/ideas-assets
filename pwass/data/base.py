"""Base dos provedores: limite de requisições, repetição, pausa automática e registro de saúde.

Todo provedor de cotação herda de Provider. Quem usa não precisa tratar rede:
`call()` cuida de limite, tentativa extra, disjuntor (pausa após falhas) e log.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

from pwass.core import db, log

UA = {"User-Agent": "Mozilla/5.0 (compatible; IdeasCapitalAssets/6.0; uso pessoal)"}
COLS = ["Open", "High", "Low", "Close", "Volume", "Dividends", "Splits"]


class ProviderError(RuntimeError):
    """Falha de um provedor (rede, limite, resposta inválida)."""


class NotFound(ProviderError):
    """O provedor funciona, mas não tem este ativo. Não conta como falha."""


class NeedsKey(ProviderError):
    """Este dado exige credencial que o usuário ainda não configurou."""


class RateLimited(ProviderError):
    def __init__(self, msg: str, wait: float = 60):
        super().__init__(msg)
        self.wait = wait


class Provider:
    id = "base"
    name = "Base"
    provides = ""
    limit = "não documentado"      # texto mostrado no painel
    delay = "desconhecido"         # atraso declarado das cotações
    terms = ""
    min_interval = 0.0             # segundos entre chamadas
    timeout = 25
    key_name: str | None = None

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last = 0.0
        self._fails = 0

    # ---------------------------------------------------------------- chamada protegida
    def paused_until(self) -> datetime | None:
        r = db.one("SELECT pausa_ate FROM provedores WHERE id=?", (self.id,))
        if r and r["pausa_ate"]:
            t = datetime.fromisoformat(r["pausa_ate"])
            if t > datetime.now(timezone.utc):
                return t
        return None

    def available(self) -> bool:
        return self.paused_until() is None

    def call(self, fn, *a, retries: int = 1, **k):
        """Executa `fn` com limite, repetição e registro de saúde."""
        p = self.paused_until()
        if p:
            raise ProviderError(f"{self.name} em pausa até {p.astimezone():%H:%M} após falhas seguidas.")
        err: Exception | None = None
        for attempt in range(retries + 1):
            with self._lock:  # respeita o intervalo mínimo entre chamadas
                wait = self._last + self.min_interval - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            t0 = time.monotonic()
            try:
                out = fn(*a, **k)
                self._ok(int((time.monotonic() - t0) * 1000))
                return out
            except (NotFound, NeedsKey):
                self._ok(int((time.monotonic() - t0) * 1000))
                raise
            except RateLimited as e:
                self._fail(e, pause=e.wait)
                raise
            except Exception as e:  # noqa: BLE001 — bibliotecas de terceiros falham de formas variadas
                err = e
                if attempt < retries:
                    time.sleep(1.0 * (attempt + 1))
        self._fail(err)
        raise err if isinstance(err, ProviderError) else ProviderError(f"{self.name}: {log.redact(err)[:200]}") from err

    def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> requests.Response:
        try:
            r = requests.get(url, params=params, headers={**UA, **(headers or {})}, timeout=self.timeout)
        except requests.RequestException as e:
            raise ProviderError(f"{self.name}: sem conexão ({type(e).__name__})") from e
        if r.status_code in (429, 418):
            try:
                wait = float(r.headers.get("Retry-After", 60))
            except ValueError:
                wait = 60
            raise RateLimited(f"{self.name}: limite de requisições atingido", min(max(wait, 30), 900))
        if r.status_code in (401, 403) and self.key_name:
            raise NeedsKey(f"{self.name}: este ativo exige a chave {self.key_name} (gratuita).")
        if r.status_code == 404:
            raise NotFound(f"{self.name}: não encontrado")
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: resposta HTTP {r.status_code}")
        return r

    # ---------------------------------------------------------------- saúde
    def _ok(self, ms: int) -> None:
        self._fails = 0
        db.execute("INSERT INTO provedores(id,status,ultimo_ok,chamadas,latencia_ms) VALUES(?,?,?,1,?) "
                   "ON CONFLICT(id) DO UPDATE SET status='ok', ultimo_ok=excluded.ultimo_ok, pausa_ate=NULL, "
                   "chamadas=chamadas+1, latencia_ms=excluded.latencia_ms", (self.id, "ok", db.now(), ms))

    def _fail(self, e: Exception | None, pause: float | None = None) -> None:
        self._fails += 1
        if pause is None and self._fails >= 3:
            pause = min(60 * 2 ** (self._fails - 3), 900)  # disjuntor: 1, 2, 4... até 15 min
        until = (datetime.now(timezone.utc) + timedelta(seconds=pause)).isoformat(timespec="seconds") if pause else None
        msg = log.redact(e)[:300]
        db.execute("INSERT INTO provedores(id,status,ultimo_erro,erro,chamadas,falhas,pausa_ate) VALUES(?,?,?,?,1,1,?) "
                   "ON CONFLICT(id) DO UPDATE SET status='falha', ultimo_erro=excluded.ultimo_erro, erro=excluded.erro, "
                   "chamadas=chamadas+1, falhas=falhas+1, pausa_ate=excluded.pausa_ate",
                   (self.id, "falha", db.now(), msg, until))
        log.error(self.id, msg)

    # ---------------------------------------------------------------- interface de cotação
    def supports(self, asset, tf: str) -> bool:
        return False

    def bars(self, asset, tf: str, start: pd.Timestamp | None = None) -> tuple[pd.DataFrame, dict]:
        """(candles, metadados). Índice sem fuso: data do pregão no diário; UTC no intradiário."""
        raise NotImplementedError

    def ping(self) -> None:
        """Teste leve usado no painel de integrações."""
        raise NotImplementedError


def frame(rows, columns=("ts", "Open", "High", "Low", "Close", "Volume"), unit="s") -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=list(columns))
    df.index = pd.DatetimeIndex(pd.to_datetime(pd.to_numeric(df.pop("ts")), unit=unit))
    df = df.apply(pd.to_numeric, errors="coerce")
    for c in ("Dividends", "Splits"):
        if c not in df:
            df[c] = 0.0
    return df[COLS].sort_index()
