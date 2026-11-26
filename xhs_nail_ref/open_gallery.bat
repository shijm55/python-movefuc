@echo off
cd /d "%~dp0"
if not exist "data\gallery.html" ".venv\Scripts\python.exe" -m nailref gallery
start "" "data\gallery.html"
