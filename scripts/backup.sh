#!/bin/sh
# Back up the application database and generated reports. Usage: scripts/backup.sh [target-dir]
# The dump holds password hashes and encrypted secrets: protect it, and keep ENCRYPTION_KEY
# and AUDIT_HMAC_KEY separately, because a restore is unusable without them.
set -eu
out="${1:-./backups}/$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$out"
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$out/bankflow.dump"
docker compose exec -T backend sh -c 'tar -C "${REPORT_STORAGE_DIR:?}" -cf - .' > "$out/reports.tar"
(cd "$out" && sha256sum bankflow.dump reports.tar > SHA256SUMS)
echo "Backup written to $out"
