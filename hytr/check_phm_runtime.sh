#!/usr/bin/env bash
# Actual systemd lifecycle and persistent outbox; disposable CI only.
(
set -euo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true ]]
grep -Fxq 'EDITION="hytr"' /etc/tt/tt.conf
for path in /etc/tt/telegram.conf /etc/tt/phm-period /var/lib/tt/phm /etc/systemd/system/hytr-phm.service /etc/systemd/system/hytr-phm.timer /etc/systemd/system/hytr-phm-hub.service /etc/systemd/system/hytr-phm.service.d /etc/systemd/system/hytr-phm-hub.service.d; do
  [[ ! -e $path && ! -L $path ]]
done
before=$(sha256sum /etc/tt/tt.conf)
role=$(sed -n 's/^ROLE="\(.*\)"$/\1/p' /etc/tt/tt.conf)
# Isolate every real process that could contact the Internet. Old gateway
# credentials are deliberately retained to prove the new role never uses them.
for service in hytr-phm.service hytr-phm-hub.service; do
  install -d -m 755 "/etc/systemd/system/$service.d"
  printf '[Service]\nPrivateNetwork=true\n' >"/etc/systemd/system/$service.d/ci-offline.conf"
done
trap 'systemctl stop hytr-phm.timer hytr-phm.service hytr-phm-hub.service 2>/dev/null || true; rm -rf /etc/systemd/system/hytr-phm.service.d /etc/systemd/system/hytr-phm-hub.service.d; systemctl daemon-reload' EXIT
(umask 077; printf 'TOKEN=123456:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\nCHAT=12345678\n' >/etc/tt/telegram.conf)
# Start the exact released 0.4.5 timer with existing settings, then exercise
# new apply's migration hook without changing transport credentials/config.
if [[ -n ${HYTR_PHM_BASELINE:-} ]]; then
  test "$(sha256sum "$HYTR_PHM_BASELINE" | cut -d' ' -f1)" = f729cb5a140db37182b4518f2b7be3bdea6a06a1fde92bb6ea27200fa72ce613
  install -m 755 "$HYTR_PHM_BASELINE" /usr/local/sbin/hytr
  hytr monitor enable
  systemctl is-active --quiet hytr-phm.timer
  # Exercise the actual old updater with the new exact candidate. Only
  # release discovery/download are substituted, as in the Direct upgrade gate.
  (
    source <(sed '$d' "$HYTR_PHM_BASELINE")
    conf_load
    candidate=$(realpath dist/hytr.sh)
    version=$(cat hytr/VERSION)
    gh_latest(){ echo "v$version"; }
    fetch(){
      case "$1" in
        */v"$version"/hytr.sh) cp "$candidate" "$2" ;;
        */v"$version"/hytr.sh.sha256) printf '%s  hytr.sh\n' "$(sha256sum "$candidate" | cut -d' ' -f1)" >"$2" ;;
        *) return 1 ;;
      esac
    }
    exec 9>/run/hytr.lock
    flock -n 9
    self_update
  )
  test "$(hytr version)" = "hytr $(cat hytr/VERSION)"
else
  hytr monitor enable
fi
systemctl is-active --quiet hytr-phm.timer
systemd-analyze verify /etc/systemd/system/hytr-phm.service /etc/systemd/system/hytr-phm.timer
if [[ $role == server ]]; then
  systemctl is-active --quiet hytr-phm-hub.service
  systemd-analyze verify /etc/systemd/system/hytr-phm-hub.service
else
  ! systemctl is-active --quiet hytr-phm-hub.service
  test ! -f /etc/systemd/system/hytr-phm-hub.service
fi
hytr monitor period 2
grep -Fx 'OnCalendar=*-*-* *:00/2:00' /etc/systemd/system/hytr-phm.timer
hytr monitor period 5
grep -Fx 'OnCalendar=*-*-* *:00/5:00' /etc/systemd/system/hytr-phm.timer
hytr monitor reference 15
systemctl start hytr-phm.service
test -s /var/lib/tt/phm/state.json
test "$(stat -c '%a' /var/lib/tt/phm/state.json)" = 600
hytr monitor status | grep -F 'HYTR · VPS-'
if [[ $role == server ]]; then
  unshare -n bash -c 'ip link set lo up; hytr monitor test'
else
  ! unshare -n bash -c 'ip link set lo up; hytr monitor test'
fi
python3 - "$role" <<'PY'
import json,sys
from pathlib import Path
p=json.loads(Path('/var/lib/tt/phm/state.json').read_text())
if sys.argv[1]=='server':
    assert p['queue'] and p['reference_period']==900,p
else:
    assert not p.get('reference_period'),p
assert all('AAAAAAAA' not in msg for msg in p['queue'])
PY
hytr monitor disable
! systemctl is-active --quiet hytr-phm.timer
! systemctl is-active --quiet hytr-phm-hub.service
hytr monitor enable
systemctl is-active --quiet hytr-phm.timer
if [[ $role == server ]]; then systemctl is-active --quiet hytr-phm-hub.service; fi
hytr monitor reference 0
test "$(sha256sum /etc/tt/tt.conf)" = "$before"
hytr monitor disable
echo 'PASS actual 0.4.5 monitor migration hook, systemd lifecycle, central role isolation, offline outbox, reference interval and unchanged configuration'
)
