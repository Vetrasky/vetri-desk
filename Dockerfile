FROM node:22-slim AS web
WORKDIR /w
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY --from=web /w/dist frontend/dist
ENV DB_PATH=/data/data.db
# Önünde kaç proxy var (Caddy ya da platform = 1; Cloudflare + Caddy = 2). Hız sınırı gerçek IP'ye göre çalışsın diye.
ENV PROXY_HOPS=1
VOLUME /data
EXPOSE 8000
# --proxy-headers: HTTPS ve müşteri IP'si, önündeki proxy'den (Caddy, platform vb.) okunur
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
