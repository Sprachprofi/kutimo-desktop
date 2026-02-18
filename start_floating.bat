@echo off
taskkill /f /im pythonw.exe >nul 2>&1
start "" pythonw "%~dp0overlay.py" --theme dark
