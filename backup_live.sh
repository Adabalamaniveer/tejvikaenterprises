#!/usr/bin/env bash
# Copies the live website's data to this computer (backups/ and db.sqlite3). Run it on your Mac, not on Render.
# The live database address is read from ~/.tejvika_live_db (one line, kept outside the project so it is never pushed).
set -o errexit
cd "$(dirname "$0")"
LIVE_DATABASE_URL="$(tr -d '[:space:]' < ~/.tejvika_live_db)"
export LIVE_DATABASE_URL
unset DATABASE_URL CLOUDINARY_URL
.venv/bin/python manage.py backup_live "$@"
