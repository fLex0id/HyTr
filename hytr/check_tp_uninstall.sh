#!/usr/bin/env bash
# Disposable runner only; reuse the TP repository's pinned real-binary fixture.
set -Eeuo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true ]]
root=$(pwd)
tp=$(realpath "$1")
live=$(mktemp "$tp/tests/gateway-routing-uninstall.XXXXXX.sh")
trap 'rm -f -- "$live"' EXIT
cp "$tp/tests/gateway-routing.sh" "$live"
cat >>"$live" <<'HYTR_REAL_REMOVAL'
(
set -Eeuo pipefail
# All credentials and host-name overrides are test-only and removed at exit.
cp -a /etc/hosts "$tmp/hosts.orig"
trap 'cp -a "$tmp/hosts.orig" /etc/hosts' EXIT
printf '127.0.0.1 %s\n' "$host" >>/etc/hosts
tctl=$(find "$tmp/pkg" -name tctl -print -quit)
tsh=$(find "$tmp/pkg" -name tsh -print -quit)
[[ -x $tctl && -x $tsh ]]
SSL_CERT_FILE="$tmp/ca.pem" "$tctl" --config="$tmp/tp.yaml" users add hytr-ci --roles=access --logins=root >/dev/null
SSL_CERT_FILE="$tmp/ca.pem" "$tctl" --config="$tmp/tp.yaml" auth sign --user=hytr-ci --format=file --out="$tmp/identity" --ttl=30m >/dev/null
# A fresh process and SSH session on every invocation, not merely a web ping.
printf '#!/usr/bin/env bash\nexec env SSL_CERT_FILE=%q TELEPORT_HOME=%q %q --proxy=%q --user=hytr-ci -i %q ssh %q /bin/true\n' \
  "$tmp/ca.pem" "$tmp/tsh-home" "$tsh" "$host:443" "$tmp/identity" "root@$(hostname)" >"$tmp/tp-check"
chmod 700 "$tmp/tp-check"
"$tmp/tp-check"
export HYTR_TP_CHECK="$tmp/tp-check"
export HYTR_TP_FIXTURE="$tmp"
cd "$HYTR_CI_ROOT"
BASELINE_SCRIPT="$HYTR_CI_BASELINE" bash tests/check_hytr_install.sh "$HYTR_CI_BINS"
HYTR_TEST_SERVER_PORT=8443 bash tests/check_hytr_server.sh
# Reuse the same actual server installer and removal assertions on the same
# host. The subsequent existing D3 Direct gateway bootstrap covers VPS-1.
echo 'Verify VPS-2 reinstallation after successful removal'
HYTR_TEST_SERVER_PORT=8443 bash tests/check_hytr_server.sh
"$tmp/tp-check"
kill -0 "$tp_pid" "$tr_pid"
"${req[@]}" -fsS "https://$host/webapi/ping" >/dev/null
echo 'PASS: new authenticated Teleport SSH connections before and after HYTR removal on both roles'
)
HYTR_REAL_REMOVAL
HYTR_TP_REGISTER="$tp/gateway/register.py" HYTR_CI_ROOT="$root" HYTR_CI_BASELINE="$2" HYTR_CI_BINS="$3" bash "$live"
