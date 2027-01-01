#!/usr/bin/env bash
# Real installed Direct server, disposable CI only; no production test hooks.
(
set -euo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true ]]
source <(sed '$d' dist/hytr.sh)
conf_load
[[ $(role) == server && $(srv_domain) == hy-server.test ]]
bash hytr/ci_secure_component_paths.sh
stat -c 'D2b managed directory %n uid=%u gid=%g mode=%a' /opt/trusttunnel /var/lib/tt
# Metadata only; do not dump configuration, credentials or file contents.
for path in /opt/trusttunnel/trusttunnel_endpoint /opt/trusttunnel/trusttunnel_endpoint.sig /opt/trusttunnel/VERSION; do
  if [[ -e $path || -L $path ]]; then
    stat -c 'D2b managed file %n uid=%u gid=%g mode=%a type=%F links=%h bytes=%s' "$path"
  else
    printf 'D2b managed file absent %s\n' "$path"
  fi
done
exec 9>/run/hytr.lock
flock -w 120 9
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
umask 077
# All original credential/config/TLS files must remain unchanged.
find /etc/tt /opt/trusttunnel -type f ! -name trusttunnel_endpoint ! -name trusttunnel_endpoint.sig ! -name VERSION -print0 | sort -z | xargs -0 sha256sum >"$fixture/before"
pid=$(systemctl show -p MainPID --value trusttunnel.service)
# Historical writable VERSION is descriptive only. Reproduce the actual old
# mode and deliberately false text before the first accepted journal.
if [[ ! -e /var/lib/tt/component-transactions/index.json ]]; then
  printf 'untrusted historical version\n' >/opt/trusttunnel/VERSION
  chmod 0666 /opt/trusttunnel/VERSION
  old_inode=$(stat -c %i /opt/trusttunnel/VERSION)
  hytr_components_update trusttunnel-server
  [[ $(stat -c %a /opt/trusttunnel/VERSION) == 644 ]]
  [[ $(cat /opt/trusttunnel/VERSION) == hytr-server-v1.3.1-r1 ]]
  [[ $(stat -c %i /opt/trusttunnel/VERSION) != "$old_inode" ]]
  [[ $(systemctl show -p MainPID --value trusttunnel.service) == "$pid" ]]
  echo "PASS D3 actual historical VERSION regeneration; trusted executable unchanged, no restart"
else
  [[ $(stat -c %a /opt/trusttunnel/VERSION) == 644 ]]
  [[ $(cat /opt/trusttunnel/VERSION) == hytr-server-v1.3.1-r1 ]]
  python3 - <<'PY'
import json
from pathlib import Path
base=Path("/var/lib/tt/component-transactions")
index=json.loads((base/"index.json").read_text())
assert index["pending"] is None and index["accepted"]
record=json.loads((base/index["accepted"]/"manifest.json").read_text())
assert all(e["old"] is None for e in record["entries"])
assert record["units"] == {"trusttunnel.service":{"active":False,"enabled":False}}
PY
  echo "PASS D3 actual Direct bootstrap via durable transaction before first service start"
fi
# Exercise real public dispatch under its own global lock.
exec 9>&-
hytr components update trusttunnel-server
hytr components
hytr components help >/dev/null
! hytr components update invalid-component
exec 9>/run/hytr.lock
flock -w 120 9
hytr_components_update trusttunnel-server
[[ $(systemctl show -p MainPID --value trusttunnel.service) == "$pid" ]]
# Force a real atomic executable replacement without introducing unapproved bytes.
chmod 700 /opt/trusttunnel/trusttunnel_endpoint
hytr_components_update trusttunnel-server
[[ $(stat -c %a /opt/trusttunnel/trusttunnel_endpoint) == 755 ]]
[[ $(systemctl show -p MainPID --value trusttunnel.service) != "$pid" ]]
srv_health
sha256sum -c "$fixture/before" >/dev/null
# Run real backend and existing health through the actual embedded manager.
# Inject post-activation failure from the test, not a production command option.
hytr_component_python >"$fixture/manager.py"
python3 -I - "$fixture/manager.py" <<'PY'
import base64, importlib.util, os, pathlib, sys
p=sys.argv[1]
spec=importlib.util.spec_from_file_location("hytr_ci_components",p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
lock=m.approved_lock(base64.b64decode(m.EMBEDDED_LOCK),m.EMBEDDED_LOCK_SHA256)
files,units=m.component_role_manifest(lock,"server","direct-tt",m.platform.machine())
svc=m.SystemdComponentServices(units)
path=files["trusttunnel-server"][0]
path.chmod(0o700)
before=path.stat().st_mtime_ns
calls=[0]
def health():
    calls[0]+=1
    ok=m.component_role_health("server","direct-tt",svc)
    return ok and calls[0]!=2
try:
    m.component_update(lock,"server","direct-tt",m.platform.machine(),"trusttunnel-server",services=svc,health=health)
    raise AssertionError("post-activation failure did not roll back")
except m.ComponentTransactionError as e:
    assert "previous state restored" in str(e), str(e)
assert calls[0]==3
assert path.stat().st_mode & 0o777==0o700 and path.stat().st_mtime_ns==before
assert svc.verify_running()
assert m.component_role_health("server","direct-tt",svc)
print("PASS D2b real systemd restart and verified rollback")
PY
hytr_components_update trusttunnel-server
sha256sum -c "$fixture/before" >/dev/null
srv_health
echo "PASS D2b actual installed server update/no-op/rollback with TLS and user data unchanged"
)
