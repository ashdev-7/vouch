#!/bin/sh
# Start the site: test database, updates, recorded run, then serve.
set -e
if [ -z "$ORACLE_DSN" ]; then
  sh scripts/test_database.sh start
  export SANDBOX_URL="postgresql:///sandbox?host=/tmp"
fi
python scripts/migrate.py
# The recorded run is only an example, so a problem with it must not keep the site down.
python scripts/record_run.py load || echo "The recorded run could not be loaded" >&2
# The host's proxy passes on the visitor's address. Nothing else can reach this port.
export FORWARDED_ALLOW_IPS="*"
# Anybody can send a made-up X-Forwarded-For. On Render, Cloudflare always sets this header itself.
if [ -n "$RENDER" ]; then export CLIENT_ADDRESS_HEADER=cf-connecting-ip; fi
# A quiet connection stays open for 75 seconds. After the usual 5, people who read a page first were cut off.
exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --no-access-log \
  --timeout-keep-alive 75
