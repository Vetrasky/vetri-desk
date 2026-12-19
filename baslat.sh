#!/bin/sh
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
if [ "$1" = paylas ]; then  # ./baslat.sh paylas -> internete ac
  command -v cloudflared >/dev/null || { echo "cloudflared kurulu degil: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"; exit 1; }
  grep -q '^INVITE_CODE=.' .env || { echo ".env icinde INVITE_CODE= satirini doldur (yoksa herkes kayit olabilir)"; exit 1; }
  export PROXY_HOPS=1
  .venv/bin/python -m uvicorn backend.main:app --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1 &
  trap 'kill $!' EXIT INT TERM
  echo "trycloudflare.com ile biten adresi bul; panele ve musterilere o adresten gir."
  cloudflared tunnel --url http://127.0.0.1:8000
  exit 0
fi
echo "http://127.0.0.1:8000  (GROQ_API_KEY .env dosyasinda olmali)"
exec .venv/bin/python -m uvicorn backend.main:app --port 8000
