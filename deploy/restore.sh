#!/bin/bash
# Yedekten geri yükler: mevcut veritabanının TÜM içeriği silinir. Kullanım: RESTORE_YES=1 restore.sh /backups/vetri-....sql.gz
# Ortam: DATABASE_URL (zorunlu). Önce uygulamayı durdur: docker compose -f docker-compose.prod.yml stop app
set -euo pipefail
: "${DATABASE_URL:?DATABASE_URL gerekli}"
file=${1:?kullanım: restore.sh <yedek.sql.gz>}
[ -f "$file" ] || { echo "dosya yok: $file" >&2; exit 1; }
gzip -t "$file"   # bozuk arşivde veritabanı silinmeden önce dur
if [ "${RESTORE_YES:-}" != 1 ]; then
  echo "Bu işlem veritabanındaki tüm veriyi silip $file ile değiştirir. Onay için RESTORE_YES=1 ile çalıştır." >&2
  exit 1
fi
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -q -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
gunzip -c "$file" | psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -q
echo "geri yüklendi: $file"
