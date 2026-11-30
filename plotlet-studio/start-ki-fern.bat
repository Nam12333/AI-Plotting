@echo off
rem Startet den KI-Server so, dass der Laptop am Stand ihn erreicht (z. B. ueber Tailscale).
rem Der Zugangsschluessel wird beim Start angezeigt und steht in ki\zugang.txt.
call "%~dp0start-ki.bat" --host 0.0.0.0 %*
