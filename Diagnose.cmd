@echo off
setlocal DisableDelayedExpansion
title Rundenzeit - Fehlerbericht
set "OUT=%TEMP%\Rundenzeit-Diagnose.txt"
echo Rundenzeit 0.7 - Diagnose > "%OUT%"
if errorlevel 1 goto fallback
echo Erstellt am %DATE% um %TIME% >> "%OUT%"
if exist "%~dp0Rundenzeit.py" echo Programmdatei gefunden >> "%OUT%"
if not exist "%~dp0Rundenzeit.py" echo Rundenzeit.py fehlt. ZIP vollstaendig entpacken. >> "%OUT%"
echo --- Letzter Start 0.7 --- >> "%OUT%"
if exist "%LOCALAPPDATA%\Rundenzeit\Start07.txt" type "%LOCALAPPDATA%\Rundenzeit\Start07.txt" >> "%OUT%"
if exist "%TEMP%\Rundenzeit-Start07.txt" type "%TEMP%\Rundenzeit-Start07.txt" >> "%OUT%"
echo --- Bisheriger Start 0.5 --- >> "%OUT%"
if exist "%LOCALAPPDATA%\Rundenzeit\Start.log" type "%LOCALAPPDATA%\Rundenzeit\Start.log" >> "%OUT%"
echo --- Python-Test --- >> "%OUT%"
echo Bericht wird erstellt. Die App und iRacing werden nicht gestartet.
py -3 -c "import sys; print(sys.version); import tkinter,sqlite3,ctypes; print('Tk',tkinter.TkVersion,'SQLite',sqlite3.sqlite_version)" >> "%OUT%" 2>&1
if not errorlevel 1 goto show
python -c "import sys; print(sys.version); import tkinter,sqlite3,ctypes; print('Tk',tkinter.TkVersion,'SQLite',sqlite3.sqlite_version)" >> "%OUT%" 2>&1
:show
type "%OUT%"
echo.
echo Bericht: "%OUT%"
start "" notepad.exe "%OUT%"
pause
exit /b
:fallback
echo Bericht konnte nicht in TEMP gespeichert werden.
if exist "%LOCALAPPDATA%\Rundenzeit\Start.log" type "%LOCALAPPDATA%\Rundenzeit\Start.log"
pause
