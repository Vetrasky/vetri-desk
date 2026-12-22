#!/bin/bash
# PostgreSQL yedeği (sıkıştırılmış SQL). Kullanım: backup.sh [loop]
# Ortam: DATABASE_URL (zorunlu), BACKUP_DIR (/backups), KEEP_DAYS (14), EVERY (86400 sn, yalnızca loop)
set -euo pipefail
: "${DATABASE_URL:?DATABASE_URL gerekli}"
dir=${BACKUP_DIR:-/backups}
keep=${KEEP_DAYS:-14}

run() {
  local f
  f="$dir/vetri-$(date -u +%Y%m%d-%H%M%S).sql.gz"
  if ! pg_dump --no-owner "$DATABASE_URL" | gzip > "$f.tmp"; then
    rm -f "$f.tmp"; echo "pg_dump başarısız" >&2; return 1
  fi
  mv "$f.tmp" "$f"
  find "$dir" -name 'vetri-*.sql.gz' -mtime +"$keep" -delete
  echo "yedek alındı: $f ($(du -h "$f" | cut -f1))"
}

mkdir -p "$dir"
if [ "${1:-}" = loop ]; then
  while true; do
    run || echo "YEDEK BAŞARISIZ" >&2
    sleep "${EVERY:-86400}"
  done
else
  run
fi
