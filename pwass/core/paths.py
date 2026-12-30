"""Onde ficam os arquivos do app. Tudo local; `dados/` está no .gitignore.

Para guardar os dados em outra pasta, defina a variável de ambiente IDEAS_DADOS.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    d = Path(os.getenv("IDEAS_DADOS") or ROOT / "dados")
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "ideas.db"


def backup_dir() -> Path:
    d = data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d
