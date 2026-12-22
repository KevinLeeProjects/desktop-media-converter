@echo off
if not exist "%LOCALAPPDATA%\BipoConverter\venv\Scripts\pythonw.exe" (
  powershell -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
)
start "" "%LOCALAPPDATA%\BipoConverter\venv\Scripts\pythonw.exe" "%~dp0app.py" %*
