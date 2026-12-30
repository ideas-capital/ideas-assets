#!/usr/bin/env bash
# Abre o app no Mac/Linux:  ./rodar.sh
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
if ! cmp -s requirements.txt .venv/requirements.ok; then
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q -r requirements.txt
  cp requirements.txt .venv/requirements.ok
fi
exec .venv/bin/python iniciar.py
