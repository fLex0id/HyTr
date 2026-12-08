#!/usr/bin/env bash
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
SB_BIN=$1/sing-box
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
HY_CONFIG=$d/config.json
# Use actual sing-box binary and SRS; only the test input domain is pre-normalized.
norm_dom(){ printf '%s\n' "$1"; }
printf '%s\n' '{"version":3,"rules":[{"domain_suffix":["blocked.test","direct.test"]}]}' >"$d/direct.json"
printf '%s\n' '{"version":3,"rules":[{"domain_suffix":["blocked.test"]}]}' >"$d/guard.json"
for t in direct guard; do "$SB_BIN" rule-set compile --output "$d/$t.srs" "$d/$t.json"; done
python3 - "$HY_CONFIG" "$d" <<'PY'
import json, sys
path, d = sys.argv[1:]
rules = [
    {"domain_suffix":["force.test"],"action":"route","outbound":"proxy"},
    {"rule_set":["guard"],"action":"route","outbound":"proxy"},
    {"rule_set":["direct"],"action":"route","outbound":"direct"}
]
dns = [{"domain_suffix":["force.test"],"server":"dns-remote"}] + [
    {"rule_set":[tag], "server": server} for tag, server in (("guard","dns-remote"),("direct","dns-ru"))]
json.dump({"route":{"rules":rules,"final":"proxy","rule_set":[{"type":"local","tag":t,"path":f"{d}/{t}.srs"} for t in ("direct","guard")]},
           "dns":{"rules":dns,"final":"dns-remote"}},open(path,"w"))
PY
hytr_ru_explain blocked.test >"$d/blocked"
grep -F 'Маршрут TCP: proxy' "$d/blocked"
grep -F 'SRS:guard' "$d/blocked"
grep -F 'ниже по приоритету: direct' "$d/blocked"
grep -F 'DNS: dns-remote' "$d/blocked"
hytr_ru_explain sub.direct.test >"$d/direct"
grep -F 'Маршрут TCP: direct' "$d/direct"
grep -F 'DNS: dns-ru' "$d/direct"
hytr_ru_explain foreign.test >"$d/foreign"
grep -F 'Маршрут TCP: proxy (по умолчанию)' "$d/foreign"
echo 'PASS native SRS domain matcher, priority, DNS and fallback'
