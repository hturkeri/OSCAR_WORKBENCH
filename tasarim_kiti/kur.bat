@echo off
setlocal
chcp 65001 >nul
rem ===================================================================
rem  Yanma odasi tasarimci kiti kurulumu (opencode skill/ajan/hook/RAG + arac kodlari)
rem  Model kurulmaz: kurumdaki vLLM (ya da baska OpenAI uyumlu) sunucusuna baglanilir.
rem
rem  Kullanim:
rem    kur.bat <saglayici/model> <url> [anahtar_ortam_degiskeni] [workbench_klasoru]
rem    opencode'un kendi saglayicisi (openai/..., anthropic/...) icin url yerine: yok   ve anahtar yerine: ""
rem  Ornek:
rem    kur.bat vllm/Qwen/Qwen3-32B http://llm.kurum.local:8000/v1 VLLM_API_KEY D:\ANSYS_WORKBENCH
rem  Model adini sunucudan ogrenmek icin:  curl http://llm.kurum.local:8000/v1/models
rem ===================================================================
cd /d "%~dp0"
set MODEL=%~1
set URL=%~2
set ANAHTAR=%~3
set WB=%~4
if "%MODEL%"=="" (echo HATA: model adi gerekli. Ornek: kur.bat vllm/Qwen/Qwen3-32B http://sunucu:8000/v1 & exit /b 1)
if "%URL%"=="" (echo HATA: sunucu adresi gerekli. Ornek: http://sunucu:8000/v1 & exit /b 1)
if "%WB%"=="" set WB=C:\ANSYS_WORKBENCH

echo [1/5] Python denetleniyor
where python >nul 2>nul || (echo HATA: Python 3.10+ bulunamadi. & exit /b 1)
python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" || (echo HATA: Python 3.10 ya da ustu gerekli. & exit /b 1)

echo [2/5] Sanal ortam ve paketler (mcp, numpy, scipy, matplotlib)
if not exist .venv\Scripts\python.exe python -m venv .venv || (echo HATA: venv olusturulamadi. & exit /b 1)
if exist paketler (
  .venv\Scripts\python.exe -m pip install --quiet --no-index --find-links paketler -r araclar\gereksinimler.txt || echo UYARI: paketler klasorunden kurulum eksik kaldi.
) else (
  .venv\Scripts\python.exe -m pip install --quiet -r araclar\gereksinimler.txt || echo UYARI: paketler kurulamadi. Intranet pip aynasi ya da 'paketler' klasoru icin README'ye bakin.
)

echo [3/5] opencode ve model sunucusu denetleniyor
where opencode >nul 2>nul || echo UYARI: opencode bulunamadi. https://opencode.ai
if /i "%URL%"=="yok" (echo      yerlesik opencode saglayicisi: %MODEL% ^(opencode auth login ile oturum acik olmali^)) else .venv\Scripts\python.exe -c "import json,os,sys,urllib.request as u; r=u.Request(sys.argv[1].rstrip('/')+'/models'); k=os.environ.get(sys.argv[2]) if sys.argv[2] else None; k and r.add_header('Authorization','Bearer '+k); d=json.load(u.urlopen(r,timeout=10)); print('     sunucudaki modeller:', ', '.join(m['id'] for m in d.get('data',[])))" "%URL%" "%ANAHTAR%" || echo UYARI: %URL%/models okunamadi. Adresi ve anahtari denetleyin.

echo [4/5] Kit kuruluyor (skill, ajan, hook, RAG, arac sunuculari, opencode.json)
set EK=
if not "%ANAHTAR%"=="" set EK=--anahtar_ortam %ANAHTAR%
.venv\Scripts\python.exe kur.py --hedef "%~dp0calisma" --model %MODEL% --url %URL% %EK% --workbench "%WB%" --python "%~dp0.venv\Scripts\python.exe" || (echo HATA: kur.py basarisiz. & exit /b 1)

echo [5/5] Arac sinamasi (ajanlarin sayi aldigi araclar bu makinede calisiyor mu)
.venv\Scripts\python.exe araclar\sina.py --workbench "%WB%"
if errorlevel 1 (
  echo HATA: Hesap araclari calismiyor. Bu durumda ajanlar sayi uretemez; yukaridaki satirlari duzeltip kur.bat dosyasini yeniden calistirin.
  exit /b 1
)
echo Tamam
echo Model: %MODEL%  @  %URL%
if not "%ANAHTAR%"=="" echo Anahtar calisirken %ANAHTAR% ortam degiskeninden okunur; dosyaya yazilmadi.
echo Baslatmak icin: calisma\baslat.bat
endlocal
