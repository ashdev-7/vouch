#!/bin/sh
# SonarQube looks at the code and its numbers are saved to sonar-*.json. Needs Docker and coverage.xml. Nothing leaves this computer.
set -e
url=http://localhost:9000
docker run -d --name sonar -p 9000:9000 -e SONAR_ES_BOOTSTRAP_CHECKS_DISABLE=true sonarqube:26.12.0.136340-community > /dev/null
for _ in $(seq 90); do curl -s "$url/api/system/status" | grep -q '"UP"' && break; sleep 2; done
password="Aa1!$(openssl rand -hex 12)"
curl -sSf -u admin:admin -X POST "$url/api/users/change_password" \
  --data-urlencode login=admin --data-urlencode previousPassword=admin --data-urlencode "password=$password"
token=$(curl -sSf -u "admin:$password" -X POST "$url/api/user_tokens/generate" -d name=ci -d type=GLOBAL_ANALYSIS_TOKEN \
  | python -c "import json, sys; print(json.load(sys.stdin)['token'])")
docker run --rm --network host -e SONAR_HOST_URL="$url" -e SONAR_TOKEN="$token" -v "$PWD:/usr/src" \
  sonarsource/sonar-scanner-cli:12.5.0.4351_8.5.0 -Dsonar.working.directory=/tmp/work -Dsonar.scm.disabled=true \
  -Dsonar.qualitygate.wait=true || echo "::warning::The quality gate did not pass"
numbers=bugs,vulnerabilities,security_hotspots,code_smells,coverage,duplicated_lines_density,ncloc,cognitive_complexity,reliability_rating,security_rating,sqale_rating,sqale_index,alert_status
curl -sSf -u "admin:$password" "$url/api/measures/component?component=vouch&metricKeys=$numbers" > sonar-numbers.json
curl -sSf -u "admin:$password" "$url/api/issues/search?components=vouch&resolved=false&ps=500" > sonar-issues.json
curl -sSf -u "admin:$password" "$url/api/hotspots/search?project=vouch&ps=500" > sonar-hotspots.json
python - <<'P'
import json
from collections import Counter
found = {m["metric"]: m.get("value") for m in json.load(open("sonar-numbers.json"))["component"]["measures"]}
print("::notice::SonarQube: " + ", ".join(f"{name} {value}" for name, value in sorted(found.items())))
issues = json.load(open("sonar-issues.json"))["issues"]
print("::notice::Most frequent: " + "; ".join(f"{n}x {rule}" for rule, n in Counter(i["rule"] for i in issues).most_common(12)))
places = [f"{i['severity']} {i['rule']} {i['component'].split(':')[-1]}:{i.get('line', '')} {i['message'][:140]}" for i in issues]
for start in range(0, len(places), 12):  # GitHub shows ten notes for each step, so one note holds many findings
    print("::warning::" + "%0A".join(places[start : start + 12]))
P
