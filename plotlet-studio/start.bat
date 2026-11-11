@echo off
rem Startet Plotlet Studio auf http://localhost:8000 (fuer Web Serial / Web Bluetooth noetig)
cd /d "%~dp0"
where python >nul 2>nul && (set PY=python) || (set PY=py)
start "" http://localhost:8000/
%PY% -m http.server 8000 --bind 127.0.0.1
