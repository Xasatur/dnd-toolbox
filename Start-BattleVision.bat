@echo off
set "PROJECT_ROOT=%~dp0"
start "DM Toolbox (API + UI)" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%PROJECT_ROOT%scripts\start_toolbox.ps1"
start "Owlbear Extension" powershell.exe -NoExit -ExecutionPolicy Bypass -File "%PROJECT_ROOT%scripts\start_owlbear_extension.ps1"
