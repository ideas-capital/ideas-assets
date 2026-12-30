@echo off
setlocal EnableExtensions
title IDEAS CAPITAL assets
cd /d "%~dp0"
echo.
echo   IDEAS CAPITAL assets
echo   --------------------
set "VPY=.venv\Scripts\python.exe"

rem 1. Ambiente que nao funciona neste computador (ex.: pasta copiada de outro) e refeito
if exist ".venv" (
  "%VPY%" -c "import sys; sys.exit(sys.version_info < (3,12))" >nul 2>&1
  if errorlevel 1 (
    echo   O ambiente existente nao funciona neste computador. Refazendo...
    rmdir /s /q ".venv"
  )
)

rem 2. Cria o ambiente se faltar
if not exist "%VPY%" (
  call :find_python
  if not defined PY goto :no_python
  echo   Criando o ambiente. So acontece na primeira vez...
  call %%PY%% -m venv .venv
  if not exist "%VPY%" goto :no_venv
)

rem 3. Instala ou atualiza bibliotecas so quando requirements.txt muda
fc /b requirements.txt ".venv\requirements.ok" >nul 2>&1
if errorlevel 1 (
  echo   Instalando bibliotecas. Leva alguns minutos e precisa de internet...
  "%VPY%" -m pip install --disable-pip-version-check -q --upgrade pip
  "%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt
  if errorlevel 1 goto :no_deps
  copy /y requirements.txt ".venv\requirements.ok" >nul
)

rem 4. Banco de dados e app
"%VPY%" iniciar.py
if errorlevel 1 goto :stopped
goto :eof

:find_python
set "PY="
for %%V in (3.13 3.12 3.14) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(sys.version_info < (3,12))" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
goto :eof

:no_python
echo.
echo   Nao encontrei o Python 3.12 ou mais novo.
echo   1. Baixe em https://www.python.org/downloads/
echo   2. Na instalacao, marque "Add python.exe to PATH"
echo   3. Abra este arquivo de novo
goto :end

:no_venv
echo.
echo   Nao consegui criar o ambiente. Confira se ha espaco em disco e se a pasta permite gravacao.
goto :end

:no_deps
echo.
echo   A instalacao das bibliotecas falhou. Quase sempre e falta de internet ou bloqueio do antivirus.
echo   A mensagem acima diz o motivo. Abra este arquivo de novo para tentar outra vez.
goto :end

:stopped
echo.
echo   O app foi encerrado. Se nao foi voce que fechou, a mensagem acima diz o motivo.

:end
echo.
pause
