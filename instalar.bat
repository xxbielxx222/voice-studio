@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Voice Studio - instalacao
echo ==========================================
echo   Voice Studio - instalacao
echo ==========================================

set "PYCMD="
for %%V in (3.12 3.11 3.10) do (
  if not defined PYCMD (
    py -%%V -c "import sys" >nul 2>&1 && set "PYCMD=py -%%V"
  )
)
if not defined PYCMD (
  echo.
  echo Python 3.10, 3.11 ou 3.12 nao foi encontrado.
  echo Instale pelo site https://www.python.org/downloads/ ^(marque "Add python.exe to PATH"^)
  echo e rode este arquivo de novo.
  goto :fim
)

if not exist ".venv\Scripts\python.exe" (
  echo Criando o ambiente em .venv ...
  %PYCMD% -m venv .venv || goto :erro
)
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" instalar.py || goto :erro
goto :fim

:erro
echo.
echo A instalacao nao terminou. Veja a mensagem acima.

:fim
if not defined VS_NO_PAUSE pause
