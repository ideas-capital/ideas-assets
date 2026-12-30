"""Notificação local do Windows (toast), sem instalar nada e sem serviço externo.

Usa o PowerShell que já vem no Windows. O texto vai por variável de ambiente e é escapado
como XML, então o conteúdo de um alerta nunca vira comando.
"""
from __future__ import annotations

import os
import subprocess
import sys
from xml.sax.saxutils import escape

from pwass.core import log

_PS = r"""
$ErrorActionPreference='Stop'
[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]
$x=New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($env:IDEAS_TOAST)
$id='{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show((New-Object Windows.UI.Notifications.ToastNotification $x))
"""


def supported() -> bool:
    return sys.platform == "win32"


def toast_xml(title: str, body: str) -> str:
    safe = lambda s, n: escape("".join(c for c in s if c >= " ")[:n])  # noqa: E731
    return ('<toast><visual><binding template="ToastGeneric">'
            f"<text>{safe(title, 100)}</text><text>{safe(body, 280)}</text></binding></visual></toast>")


def send(title: str, body: str) -> bool:
    """True se o Windows aceitou. Fora do Windows só registra no histórico do app."""
    if not supported():
        return False
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS],
                           env={**os.environ, "IDEAS_TOAST": toast_xml(title, body)}, capture_output=True, text=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            log.error("notificação", r.stderr.strip()[:300])
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError) as e:
        log.error("notificação", e)
        return False
