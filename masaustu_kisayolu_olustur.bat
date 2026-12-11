@echo off
rem MiHAD Workbench masaustu kisayolunu yeni logosuyla olusturur (ya da gunceller).
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0kurulum\masaustu_kisayolu.ps1"
if errorlevel 1 pause
