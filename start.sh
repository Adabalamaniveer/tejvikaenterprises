#!/usr/bin/env bash
# Render start step: runs every time the service starts.
set -o errexit
mkdir -p "${DATA_DIR:-.}/media"
echo "Connecting to database host: $(python -c 'import os,urllib.parse as u; print(u.urlparse(os.environ.get("DATABASE_URL","")).hostname or "none (SQLite)")')"
python manage.py migrate --noinput
python manage.py seed_products --if-empty
# Creates the admin login from DJANGO_SUPERUSER_* variables the first time; ignored once it exists.
if [ -n "$DJANGO_SUPERUSER_USERNAME" ]; then
  python manage.py createsuperuser --noinput 2>/dev/null || true
fi
exec gunicorn tejvika_site.wsgi --bind "0.0.0.0:$PORT" --workers 2 --access-logfile -
