#!/bin/sh
# Restore a backup made by backup.sh. THIS REPLACES the current database and report files.
# Usage: scripts/restore.sh <backup-dir> --yes
set -eu
src="${1:?backup directory required}"
[ "${2:-}" = "--yes" ] || { echo "Refusing to overwrite data without --yes"; exit 1; }
(cd "$src" && sha256sum -c SHA256SUMS)
docker compose stop backend worker scheduler
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --exit-on-error' < "$src/bankflow.dump"
docker compose start backend
docker compose exec -T backend sh -c 'tar -C "${REPORT_STORAGE_DIR:?}" -xf -' < "$src/reports.tar"
docker compose start worker scheduler
echo "Restore complete"
