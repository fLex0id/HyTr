#!/usr/bin/env bash
# Verify actual TP config generator and HYTR site config writer together.
set -euo pipefail
tp=$(realpath "$1")
d=$(mktemp -d)
trap 'rm -rf "$d"; rm -f "${live:-}"' EXIT
python3 - "$tp/tp.sh" "$d" <<'PY'
from pathlib import Path
import json,re,subprocess,sys
tp=Path(sys.argv[1]).read_text()
p=Path(sys.argv[2])
(p/"dynamic").mkdir()
(p/"consumers.d").mkdir()
g=tp.split("<<'TP_GATEWAY_CONFIG' || return 1\n",1)[1].split("\nTP_GATEWAY_CONFIG",1)[0]
subprocess.run(["python3","-c",g,"tp-ci.test","a@example.com",str(p)],check=True)
m=p/"managed"
m.write_text("tp-ci.test - a@example.com\n")
source=Path("hytr/traefik.sh").read_text()
g=source.split("<<'PY_SITE'\n",1)[1].split("\nPY_SITE",1)[0]
config=p/"dynamic/teleport.yml"
before=config.read_bytes()
subprocess.run(["python3","-c",g,"tp-ci.test","8008",str(m),str(p/"dynamic")],check=True)
assert config.read_bytes()==before
a=json.loads(before)["http"]["routers"]["tp-web"]
b=json.loads((p/"dynamic/hytr-website.yml").read_text())["http"]["routers"]["hytr-website"]
assert a["priority"]>b["priority"]
assert b["rule"]=="Host("+chr(96)+"tp-ci.test"+chr(96)+")"
assert b["tls"]=={}
assert not re.search(a["rule"].split("PathRegexp("+chr(96),1)[1].split(chr(96)+")",1)[0],"/")
assert "http3" not in json.loads((p/"traefik.yml").read_text())["entryPoints"]["websecure"]
config.write_text('{"tcp":{"routers":{"tp":{}}}}')
assert subprocess.run(["python3","-c",g,"tp-ci.test","8008",str(m),str(p/"dynamic")]).returncode != 0
assert json.loads((p/"dynamic/hytr-website.yml").read_text())["http"]["routers"]["hytr-website"]==b
print("PASS: TP 2.3.3 route priority, HYTR root, preserved TP config, legacy collision rejection.")
PY

# Reuse the pinned TP real-binary integration test. Extend it only with the
# generated HYTR dynamic route and a local test site; the public CA is not used.
live=$(mktemp "$tp/tests/gateway-routing-hytr.XXXXXX.sh")
cp "$tp/tests/gateway-routing.sh" "$live"
cat >>"$live" <<'HYTR_REAL'
(
set -euo pipefail
mkdir -p "$tmp/hytr-site"
printf 'hytr-site-ci\n' >"$tmp/hytr-site/index.html"
python3 -m http.server 8008 --bind 127.0.0.1 --directory "$tmp/hytr-site" >"$tmp/site.log" 2>&1 &
site_pid=$!
trap 'kill "$site_pid" 2>/dev/null || :; wait "$site_pid" 2>/dev/null || :' EXIT
cp "$HYTR_SITE_ROUTE" "$tmp/dynamic/.hytr-site.next"
mv "$tmp/dynamic/.hytr-site.next" "$tmp/dynamic/hytr-website.yml"
for n in {1..30}; do
  if "${req[@]}" -fsS "https://$host/" >"$tmp/site-result" && grep -Fxq hytr-site-ci "$tmp/site-result"; then break; fi
  sleep 1
done
grep -Fx hytr-site-ci "$tmp/site-result"
"${req[@]}" -fsS "https://$host/webapi/ping" >"$tmp/ping-after.json"
python3 - "$tmp/ping-after.json" <<'PY'
import json,sys
assert json.load(open(sys.argv[1]))["server_version"].startswith("19.")
PY
"${req[@]}" -fsSL "https://$host/web/" -o "$tmp/web-after.html"
test -s "$tmp/web-after.html"
# Both protocols use the same numeric port, with distinct kernel sockets.
python3 - <<'PY'
import socket
with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
    s.bind(("127.0.0.1",443))
PY
rm "$tmp/dynamic/hytr-website.yml"
for n in {1..30}; do
  if [[ $("${req[@]}" -s -o /dev/null -w '%{http_code}' "https://$host/") == 404 ]]; then break; fi
  sleep 1
done
test "$("${req[@]}" -s -o /dev/null -w '%{http_code}' "https://$host/")" = 404
"${req[@]}" -fsS "https://$host/webapi/ping" >/dev/null
echo 'PASS: actual Traefik + Teleport + HYTR site on same hostname; removal preserves Teleport; UDP/443 independent.'
)
HYTR_REAL
sudo env HYTR_SITE_ROUTE="$d/dynamic/hytr-website.yml" bash "$live"
