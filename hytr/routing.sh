# Explain the installed domain-only HTTPS policy, using sing-box's own SRS matcher.
# No DNS/network request; does not claim to observe the route of a live connection.
hytr_ru_explain() {
  local domain=${1:-}
  [[ -n $domain ]] || { warn "Использование: hytr ru explain ДОМЕН"; return 1; }
  domain=$(norm_dom "$domain") || return 1
  [[ -s $HY_CONFIG && -x $SB_BIN ]] || { warn "Конфигурация sing-box недоступна"; return 1; }
  python3 - "$HY_CONFIG" "$SB_BIN" "$domain" <<'PY'
import json, subprocess, sys
config, sb, domain = sys.argv[1:]
with open(config) as stream:
    c = json.load(stream)
sets = {x["tag"]: x["path"] for x in c["route"].get("rule_set", []) if x.get("type") == "local"}
cache = {}
def seq(value):
    return value if isinstance(value, list) else [value]
def native(tag):
    if tag not in cache:
        if tag not in sets:
            raise RuntimeError("Unknown rule-set: " + tag)
        p = subprocess.run([sb, "rule-set", "match", "--format", "binary", sets[tag], domain],
                           capture_output=True, text=True, timeout=30)
        if p.returncode != 0:
            raise RuntimeError("Cannot check rule-set " + tag + ": " + p.stderr.strip())
        cache[tag] = any(x.startswith("match rules.[") for x in (p.stdout + "\n" + p.stderr).splitlines())
    return cache[tag]
def matches(rule):
    # The generated policy uses simple domain-only selectors here.
    # Exclude port/protocol/IP/inbound/logic-specific rules from this estimate.
    if rule.get("type", "default") != "default" or rule.get("invert") or any(k in rule for k in ("inbound", "protocol", "ip_cidr", "domain_regex", "port", "port_range")):
        return []
    if "network" in rule and "tcp" not in seq(rule["network"]):
        return []
    result = []
    for suffix in seq(rule.get("domain_suffix", [])):
        suffix = suffix.lstrip(".")
        if domain == suffix or domain.endswith("." + suffix):
            result.append("suffix:" + suffix)
    for tag in seq(rule.get("rule_set", [])):
        if native(tag):
            result.append("SRS:" + tag)
    return result
def explain(block, key, label):
    result = []
    for i, rule in enumerate(block.get("rules", []), 1):
        if key not in rule:
            continue
        hits = matches(rule)
        if hits:
            result.append((i, rule[key], hits))
    if result:
        first = result[0]
        print(f"{label}: {first[1]} (правило {first[0]}; {', '.join(first[2])})")
        for i, target, hits in result[1:]:
            print(f"  ниже по приоритету: {target} (правило {i}; {', '.join(hits)})")
    else:
        print(f"{label}: {block.get('final', 'не указан')} (по умолчанию)")
try:
    print("Домен:", domain)
    explain(c["route"], "outbound", "Маршрут TCP")
    explain(c["dns"], "server", "DNS")
    print("Оценка доменной политики установленного конфига; не live-трассировка. IP-only, служебные, портовые и протокольные правила не учитываются.")
except (RuntimeError, subprocess.TimeoutExpired, OSError, KeyError) as e:
    print("Диагностика не завершена:", e, file=sys.stderr)
    sys.exit(1)
PY
}
