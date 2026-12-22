@echo off
setlocal DisableDelayedExpansion
title Rundenzeit
echo Rundenzeit - Bitte dieses Fenster waehrend der Fahrt minimieren.
if not exist "%~dp0Rundenzeit.py" goto missing
:runagain
py -3 -c "import tkinter, sqlite3, sys; assert sys.version_info >= (3,9)" >nul 2>&1
if not errorlevel 1 goto runpy
python -c "import tkinter, sqlite3, sys; assert sys.version_info >= (3,9)" >nul 2>&1
if not errorlevel 1 goto runpython
echo Python 3.9 oder neuer mit Tcl/Tk und SQLite fehlt.
goto failure
:missing
echo Rundenzeit.py fehlt. Bitte die gesamte ZIP-Datei entpacken.
goto failure
:runpy
py -3 -u "%~dp0Rundenzeit.py" --cmd
goto result
:runpython
python -u "%~dp0Rundenzeit.py" --cmd
:result
if "%errorlevel%"=="42" goto runagain
if not errorlevel 1 exit /b 0
:failure
echo Start fehlgeschlagen. Die Meldung oben kann fotografiert werden.
echo Diagnose.cmd erstellt einen separaten Bericht.
pause
exit /b 1
