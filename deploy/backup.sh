#!/bin/sh
# Daily SQLite backup; keeps the newest 14.
set -eu
D="${DATA_DIR:-/data}"
mkdir -p "$D/backups"
sqlite3 "$D/db.sqlite3" ".backup $D/backups/db-$(date +%F).sqlite3"
ls -1 "$D"/backups/db-*.sqlite3 | sort -r | tail -n +15 | while read -r f; do rm -f "$f"; done
