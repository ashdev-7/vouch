#!/bin/sh
# One load test: sh load/run.sh PEOPLE PROCESSES. Needs JMeter in $JMETER, and DATABASE_URL of an empty database called load.
set -e
people=$1 processes=$2 name="load-$1-people-$2-processes"
export VOUCH_WORKER=off CLIENT_ADDRESS_HEADER=x-visitor WEB_CONCURRENCY="$processes"
export SECRET_KEY="${SECRET_KEY:-only-for-the-load-test}" PYTHONPATH=.
DEMO_ENGINEER_PASSWORD=$(python -c "import secrets; print(secrets.token_hex(12))")
DEMO_APPROVER_PASSWORD=$(python -c "import secrets; print(secrets.token_hex(12))")
export DEMO_ENGINEER_PASSWORD DEMO_APPROVER_PASSWORD
# One step on each line: "set -e" does not stop at a failure inside a chain of "&&".
python scripts/migrate.py
python scripts/record_run.py load
python -m load.seed
python -m uvicorn app.main:create_app --factory --port 8000 --no-access-log --timeout-keep-alive 75 > "$name.log" 2>&1 &
site=$!
trap 'kill $site' EXIT
for _ in $(seq 60); do curl -sf -o /dev/null http://127.0.0.1:8000/healthz && break; sleep 1; done
curl -sSf -o /dev/null http://127.0.0.1:8000/healthz
"$JMETER" -n -t load/plan.jmx -l "$name.jtl" -j "$name-jmeter.log" -Jvisitors=$((people * 7 / 10)) \
  -Jmembers=$((people * 3 / 10)) -Jseconds="${SECONDS_LONG:-80}" -Jjmeter.save.saveservice.output_format=csv
python -m load.report "$name.jtl" "$people" "$processes" "evals/results/$name.json"
curl -sf -o /dev/null -w "::notice::Afterwards the first page takes %{time_total} s\n" http://127.0.0.1:8000/
