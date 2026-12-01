@echo off
REM Envoltorio de build_windows.ps1 (no requiere cambiar la política de ejecución).
cd /d "%~dp0\.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
exit /b %ERRORLEVEL%
