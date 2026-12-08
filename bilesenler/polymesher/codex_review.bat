@echo off
rem polyMesher v33.2 - Codex ile bagimsiz kod incelemesi (yalniz okuma; rapor: CODEX_REVIEW_RAPORU.md)
rem Model: GPT-6.2 Astra (Codex'te karmasik kod isleri icin en yetenekli model).
rem Akil yurutme seviyesini en yuksege almak icin Codex icinde /model -> "More reasoning..." -> Max/Ultra secin.
cd /d "%~dp0"
where codex >nul 2>&1 || (echo [HATA] codex bulunamadi. Codex CLI'yi kurun ve ChatGPT hesabinizla giris yapin. & pause & exit /b 1)
codex --model gpt-6.2-astra "CODEX_REVIEW_PROMPT_TR.txt dosyasindaki talimatlari eksiksiz uygula. Kod degistirme; yalniz CODEX_REVIEW_RAPORU.md yaz."
pause
