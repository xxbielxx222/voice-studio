@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo O Voice Studio ainda nao foi instalado nesta pasta. Abrindo o instalador...
  call "%~dp0instalar.bat"
  if not exist ".venv\Scripts\pythonw.exe" exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" main.py
