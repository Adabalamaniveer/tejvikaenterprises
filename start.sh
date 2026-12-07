#!/usr/bin/env bash
# Render start step: runs every time the service starts, with the persistent disk mounted.
set -o errexit
mkdir -p "$DATA_DIR/media"
python manage.py migrate --noinput
python manage.py seed_products --if-empty
# Creates the admin login from DJANGO_SUPERUSER_* variables the first time; ignored once it exists.
if [ -n "$DJANGO_SUPERUSER_USERNAME" ]; then
  python manage.py createsuperuser --noinput 2>/dev/null || true
fi
exec gunicorn tejvika_site.wsgi --bind "0.0.0.0:$PORT" --workers 2 --access-logfile -
