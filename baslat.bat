@echo off
cd /d "%~dp0"
if not exist .venv python -m venv .venv || goto hata
.venv\Scripts\python -m pip install -q -r requirements.txt || goto hata
if not exist .env copy .env.example .env >nul
findstr /r /c:"^GROQ_API_KEY=." .env >nul || (echo GROQ_API_KEY= satirina anahtarini yaz, kaydet, kapat. & notepad .env)
if /i "%1"=="paylas" goto paylas
start "" http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn backend.main:app --port 8000
goto :eof

:paylas
where cloudflared >nul 2>nul || (echo cloudflared kurulu degil. Kurmak icin: winget install Cloudflare.cloudflared - sonra bu pencereyi kapatip tekrar ac. & pause & goto :eof)
findstr /r /c:"^INVITE_CODE=." .env >nul || (echo .env icinde INVITE_CODE= satiri bos. Internete acarsan herkes kayit olabilir. Bir kod yaz, kaydet, tekrar calistir. & notepad .env & pause & goto :eof)
set PROXY_HOPS=1
start "VETRI sunucu - kapatma" .venv\Scripts\python -m uvicorn backend.main:app --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1
echo.
echo Asagida trycloudflare.com ile biten adresi bul. Panele ve musterilere o adresten gir.
echo Bu pencere ve VETRI sunucu penceresi acik kaldigi surece site calisir.
cloudflared tunnel --url http://127.0.0.1:8000
goto :eof

:hata
echo Python 3.10+ kurulu mu? https://python.org
pause
