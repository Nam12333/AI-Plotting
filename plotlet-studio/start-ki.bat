@echo off
rem Startet Plotlet Studio MIT KI-Server (rechnet auf der Grafikkarte) auf http://localhost:8000
rem Optionen werden durchgereicht, z. B.:  start-ki.bat --port 8080   oder   start-ki.bat --host 0.0.0.0
cd /d "%~dp0"
set "PYV=ki\.venv\Scripts\python.exe"

if exist "ki\.venv\installiert-v2.txt" goto :run
if exist "ki\.venv\installiert.txt" (
  echo  Update: installiere neue KI-Pakete ^(Bild-KI^) ...
  "%PYV%" -m pip install -r ki\requirements.txt
  if errorlevel 1 goto :fail
  echo ok> "ki\.venv\installiert-v2.txt"
  goto :run
)

echo.
echo  Erster Start: KI-Umgebung wird eingerichtet (einmalig, ca. 3-4 GB Download).
echo.
if not exist "%PYV%" (
  where py >nul 2>nul
  if not errorlevel 1 (py -3 -m venv ki\.venv) else (python -m venv ki\.venv)
)
if not exist "%PYV%" goto :fail
"%PYV%" -m pip install --upgrade pip
where nvidia-smi >nul 2>nul
if not errorlevel 1 (
  echo  NVIDIA-Grafikkarte gefunden - installiere PyTorch mit CUDA ...
  "%PYV%" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
) else (
  echo  Keine NVIDIA-Grafikkarte gefunden - installiere PyTorch fuer die CPU ^(langsam^) ...
  "%PYV%" -m pip install torch torchvision
)
if errorlevel 1 goto :fail
"%PYV%" -m pip install -r ki\requirements.txt
if errorlevel 1 goto :fail
echo ok> "ki\.venv\installiert.txt"
echo ok> "ki\.venv\installiert-v2.txt"

:run
"%PYV%" ki\server.py --open %*
pause
exit /b

:fail
echo.
echo  Einrichtung fehlgeschlagen. Ist Python 3.10 bis 3.12 installiert (python.org, "Add to PATH")?
echo  Danach den Ordner ki\.venv loeschen und start-ki.bat erneut starten.
pause
