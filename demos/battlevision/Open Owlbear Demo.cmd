@echo off
cd /d "%~dp0\..\.."
".venv\Scripts\python.exe" -B "demos\battlevision\owlbear_demo.py"
if errorlevel 1 pause
