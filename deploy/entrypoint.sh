#!/bin/sh
# web runs migrations; worker does not (set MIGRATE=1 on web only).
set -e
mkdir -p /data/backups /data/home
[ "${MIGRATE:-}" = 1 ] && python manage.py migrate --noinput
exec "$@"
