#!/usr/bin/env bash
# Actual installed CLI, systemd lifecycle and persistent outbox; disposable CI only.
(
set -euo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true ]]
grep -Fxq 'EDITION="hytr"' /etc/tt/tt.conf
for path in /etc/tt/telegram.conf /etc/tt/phm-period /var/lib/tt/phm /etc/systemd/system/hytr-phm.service /etc/systemd/system/hytr-phm.timer /etc/systemd/system/hytr-phm.service.d; do
  [[ ! -e $path && ! -L $path ]]
done
before=$(sha256sum /etc/tt/tt.conf)
# This token is synthetic; isolate the service and all manual test invocations.
install -d -m 755 /etc/systemd/system/hytr-phm.service.d
printf '[Service]\nPrivateNetwork=true\n' >/etc/systemd/system/hytr-phm.service.d/ci-offline.conf
trap 'rm -rf /etc/systemd/system/hytr-phm.service.d; systemctl daemon-reload' EXIT
(umask 077; printf 'TOKEN=123456:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\nCHAT=12345678\n' >/etc/tt/telegram.conf)
hytr monitor enable
systemctl is-active --quiet hytr-phm.timer
systemd-analyze verify /etc/systemd/system/hytr-phm.service /etc/systemd/system/hytr-phm.timer
hytr monitor period 2
grep -Fx 'OnCalendar=*-*-* *:00/2:00' /etc/systemd/system/hytr-phm.timer
hytr monitor period 5
grep -Fx 'OnCalendar=*-*-* *:00/5:00' /etc/systemd/system/hytr-phm.timer
hytr monitor reference 15
systemctl start hytr-phm.service
test -s /var/lib/tt/phm/state.json
test "$(stat -c '%a' /var/lib/tt/phm/state.json)" = 600
hytr monitor status | grep -F 'Мониторинг сети'
unshare -n bash -c 'ip link set lo up; hytr monitor test'
python3 - <<'PY'
import json
from pathlib import Path
p = json.loads(Path("/var/lib/tt/phm/state.json").read_text())
assert p["queue"] and p["last_delivery"] == "PENDING", p
assert p["reference_period"] == 900
assert all("AAAAAAAA" not in msg for msg in p["queue"])
PY
hytr monitor disable
! systemctl is-active --quiet hytr-phm.timer
hytr monitor enable
systemctl is-active --quiet hytr-phm.timer
hytr monitor reference 0
test "$(sha256sum /etc/tt/tt.conf)" = "$before"
# Leave owned units and state for the real uninstall assertion. Disable before
# removing the test-only network isolation so that no dummy token goes online.
hytr monitor disable
echo 'PASS actual PHM systemd timer, CLI, offline outbox, reference interval and unchanged configuration'
)
