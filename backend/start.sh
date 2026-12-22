#!/bin/sh
set -eu
export APP_ENV=production
python -m app.cli check
# Render terminates HTTPS; trust its X-Forwarded-Proto so redirects and HSTS work.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
    --proxy-headers --forwarded-allow-ips='*' --no-server-header
