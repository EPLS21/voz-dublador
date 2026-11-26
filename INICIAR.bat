@echo off
cd /d "%~dp0"
set "PY="
where pyw >nul 2>nul && set "PY=pyw -3"
if not defined PY (
  where pythonw >nul 2>nul && set "PY=pythonw"
)
if not defined PY (
  where py >nul 2>nul && set "PY=py -3"
)
if not defined PY set "PY=python"
start "" %PY% voz_dublador.py
