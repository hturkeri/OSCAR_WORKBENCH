@echo off
cd /d "%~dp0"
if not exist .claude\skills\tasarla\SKILL.md (echo Once komutlari_kur.bat dosyasini calistirin. & pause & exit /b 1)
where claude >nul 2>nul
if errorlevel 1 (echo Claude Code bulunamadi. Kurulum: https://code.claude.com/docs & pause & exit /b 1)
call claude %*
