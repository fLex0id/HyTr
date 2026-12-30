#!/usr/bin/env bash
# Run only inside the disposable Rocky systemd container without an uplink.
set -euo pipefail
[[ -e /.dockerenv && -e /etc/rocky-release && $EUID == 0 ]]
cat /etc/rocky-release
uname -rm
source <(sed '$d' /ci/hytr.sh)
os_detect
test "$OS_ID:$OS_VER" = rocky:10
dnf() { echo "unexpected DNF call $*" >&2; return 1; }
hytr_dependencies server reverse-hy2
hytr_dependencies gateway reverse-hy2
echo 'PASS Rocky prepared RPM inventory, both Link roles, no DNF calls'
for name in trusttunnel_endpoint trusttunnel_endpoint.sig; do
    install -m 755 "/ci/official/$name" /usr/local/bin/
done
sha256sum /usr/local/bin/trusttunnel_endpoint{,.sig} >/tmp/foreign.sha256
env ASSUME_YES=1 PORT=8443 DOMAIN=hy-server.test CERT_SELF_SIGNED=1 USERS='gw phone' APP_DNS=cloudflare TT_VERSION=v1.3.1 \
    bash /ci/hytr.sh install server </dev/null || { tail -n 40 /var/log/hytr/install/*.log; exit 1; }
systemctl is-active --quiet trusttunnel nginx
pid=$(systemctl show -p MainPID --value trusttunnel)
cmp "/proc/$pid/exe" /usr/local/bin/trusttunnel_endpoint
sha256sum "/proc/$pid/exe"
curl -q -fsS --noproxy '*' --cacert /etc/tt/certs/hy-server.test/fullchain.pem --resolve hy-server.test:8443:127.0.0.1 https://hy-server.test:8443/ -o /dev/null
test -n "$(ss -H -lun 'sport = :8443')"
hytr components update
test "$(systemctl show -p MainPID --value trusttunnel)" = "$pid"
hytr uninstall --check
hytr uninstall --yes
test ! -e /opt/trusttunnel
test ! -e /usr/local/sbin/hytr
sha256sum -c /tmp/foreign.sha256
rpm -q wireguard-tools nginx
echo 'PASS Rocky native Direct TT clean install, signed reuse, HTTPS, UDP listener, no-op and removal'
