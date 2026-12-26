#!/bin/sh
# Start the image as the free Render plan would run it (512 MB, a tenth of a processor), and measure it.
# Usage: check_container.sh <image> <DATABASE_URL reachable from the host network>
set -e
docker run -d --name vouch-check --network host --memory 512m --memory-swap 512m --cpus 0.1 \
  -e APP_ENV=public -e SECRET_KEY=only-for-this-check-only-for-this-check -e DATABASE_URL="$2" \
  -e DEMO_ENGINEER_PASSWORD=check-engineer -e DEMO_APPROVER_PASSWORD=check-approver "$1" > /dev/null
trap 'docker logs --tail 5 vouch-check 2>&1 | cut -c1-300 | sed "s/^/::notice::/"; docker rm -f vouch-check > /dev/null' EXIT
wait_for() {  # wait_for <path> <seconds> <text>: prints how long it took
  begin=$(date +%s)
  until curl -fs "http://localhost:8000$1" | grep -q "$3"; do
    [ $(($(date +%s) - begin)) -lt "$2" ] || { echo "::error::$1 not ready after $2 seconds" >&2; exit 1; }
    sleep 1
  done
  echo $(($(date +%s) - begin))
}
page=$(wait_for /healthz 300 ok)
tests=$(wait_for /readyz 300 '"test_database":"ok"')
begin=$(date +%s)
docker exec -u root -e TRIAL_POSTGRES_URL="postgresql://vouch@/sandbox?host=/tmp" vouch-check \
  python evals/golden.py postgres > golden.txt || { tail -n 3 golden.txt | sed 's/^/::error::/'; exit 1; }
golden=$(($(date +%s) - begin))
backup=$(docker exec -u root vouch-check sh -c 'sh scripts/backup.sh save /tmp/app.dump > /dev/null && sh scripts/backup.sh check /tmp/app.dump') \
  || { echo "::error::the backup could not be restored"; exit 1; }
memory=$(docker stats --no-stream --format '{{.MemUsage}}' vouch-check)
echo "::notice::Render limits: page after ${page}s, tests after ${tests}s more, golden checks passed in ${golden}s, memory $memory. $backup"
