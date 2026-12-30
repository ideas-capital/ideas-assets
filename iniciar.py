"""Prepara e abre o app. Chamado pelo START.bat (Windows) e pelo rodar.sh (Mac/Linux)."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(os.getenv("IDEAS_PORTA", "8501"))
URL = f"http://localhost:{PORT}"


def alive() -> bool:
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return op.open(f"http://127.0.0.1:{PORT}/_stcore/health", timeout=2).read() == b"ok"
    except OSError:
        return False


def port_busy() -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def fail(msg: str) -> int:
    print(f"\n  ERRO: {msg}\n")
    return 1


def open_when_ready() -> None:
    for _ in range(120):
        if alive():
            if not os.getenv("IDEAS_SEM_NAVEGADOR"):
                webbrowser.open(URL)
            print(f"\n  Pronto. Se o navegador nao abrir, acesse {URL}\n  Deixe esta janela aberta enquanto usa o app. Para sair, feche a janela.\n", flush=True)
            return
        time.sleep(0.5)


def main() -> int:
    os.chdir(ROOT)
    if sys.version_info < (3, 12):
        return fail("Este app precisa do Python 3.12 ou mais novo. Baixe em https://www.python.org/downloads/ e rode de novo.")
    if alive():
        print("  O app ja esta aberto. Abrindo no navegador...")
        webbrowser.open(URL)
        return 0
    if port_busy():
        return fail(f"A porta {PORT} esta em uso por outro programa. Feche-o ou defina a variavel IDEAS_PORTA com outro numero.")
    try:
        import streamlit  # noqa: F401

        from pwass.core import db
        db.migrate()
    except ModuleNotFoundError as e:
        return fail(f"Falta a biblioteca {e.name}. Apague a pasta .venv e abra o START.bat de novo, com internet.")
    except Exception as e:  # noqa: BLE001 — a pessoa precisa de uma frase, nao de um traceback
        return fail(f"Nao consegui preparar o banco de dados: {e}\n  Os backups ficam em dados\\backups. Nada foi apagado.")
    threading.Thread(target=open_when_ready, daemon=True).start()
    print("  Abrindo o app...", flush=True)
    # headless evita a pergunta de e-mail do Streamlit na primeira vez; quem abre o navegador somos nos
    return subprocess.call([sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true", "--server.port", str(PORT)])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
