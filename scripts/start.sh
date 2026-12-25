#!/bin/sh
# Start the site: update the database, load the recorded run, then serve.
set -e
python scripts/migrate.py
python scripts/record_run.py load
exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips "*" --no-access-log
