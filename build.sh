#!/usr/bin/env bash
# Render build step. The persistent disk isn't mounted during the build, so database
# work happens in start.sh instead.
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --noinput
