#!/bin/sh
# Volumes created by earlier versions are owned by root: hand them to the app user, then drop root.
set -e
if [ "$(id -u)" = "0" ]; then
    dir="${REPORT_STORAGE_DIR:-/data/reports}"
    mkdir -p "$dir"
    chown -R app:app "$dir"
    export HOME=/home/app
    exec setpriv --reuid=app --regid=app --init-groups "$@"
fi
exec "$@"
