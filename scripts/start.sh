#!/bin/sh
# Start the site: test database, updates, recorded run, then serve.
set -e
if [ -z "$ORACLE_DSN" ]; then
  sh scripts/test_database.sh start
  export SANDBOX_URL="postgresql:///sandbox?host=/tmp"
fi
python scripts/migrate.py
python scripts/record_run.py load
# The host's proxy passes on the visitor's address. Nothing else can reach this port.
export FORWARDED_ALLOW_IPS="*"
exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --no-access-log
