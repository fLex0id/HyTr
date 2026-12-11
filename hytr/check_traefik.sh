#!/usr/bin/env bash
# Verify actual TP config generator and HYTR site config writer together.
set -euo pipefail
tp=$1
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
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
