#!/usr/bin/env bash
# Render build step. Database work happens in start.sh, which runs with the service's
# environment (and disk, if any) available.
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --noinput
