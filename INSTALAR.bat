@echo off
setlocal
cd /d "%~dp0"
title Instalando Voz Dublador
echo ==================================================
echo   VOZ DUBLADOR - instalacao
echo ==================================================
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo [!] Python nao encontrado.
  echo     Instale o Python 3.10 ou mais novo e MARQUE a opcao
  echo     "Add python.exe to PATH" na primeira tela do instalador:
  echo     https://www.python.org/downloads/
  start "" https://www.python.org/downloads/
  echo.
  pause
  exit /b 1
)

echo Usando: %PY%
echo.
echo [1/3] Instalando componentes de audio (numpy, scipy, sounddevice)...
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo [!] Falha ao instalar os componentes. Confira a internet e tente de novo.
  pause
  exit /b 1
)

echo.
echo [2/3] Criando atalho na Area de Trabalho...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\atalho.ps1"

echo.
echo [3/3] Procurando o cabo de audio virtual (VB-Cable)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\checar_cabo.ps1"

echo.
echo ==================================================
echo   Pronto! Abra "Voz Dublador" na Area de Trabalho
echo   (ou de dois cliques em INICIAR.bat).
echo ==================================================
pause
