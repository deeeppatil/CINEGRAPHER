#!/bin/sh
set -eu
export DJANGO_SETTINGS_MODULE=config.production
python manage.py check --deploy --fail-level WARNING
python manage.py collectstatic --noinput
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" \
    --workers 1 --threads 4 --timeout 60 --error-logfile -
