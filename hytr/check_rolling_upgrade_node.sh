#!/usr/bin/env bash
# This script is executed only inside the two fresh systemd CI containers.
set -euo pipefail
[[ $EUID == 0 && -f /.dockerenv && ${GITHUB_ACTIONS:-} == true ]]
mode=${1:?}
if [[ $mode == update ]]; then
    # The actual installed updater, actual candidate, actual apply and real
    # systemd services. Only discovery/download of the unpublished release is replaced.
    source <(sed '$d' /usr/local/sbin/hytr)
    conf_load
    version=$(sed -n 's/^SELF_VERSION=//p' /ci/candidate.sh)
    gh_latest() { printf 'v%s\n' "$version"; }
    fetch() {
        case "$1" in
            */v"$version"/hytr.sh) cp /ci/candidate.sh "$2" ;;
            */v"$version"/hytr.sh.sha256) printf '%s  hytr.sh\n' "$(sha256sum /ci/candidate.sh | cut -d' ' -f1)" >"$2" ;;
            *) return 1 ;;
        esac
    }
    exec 9>/run/hytr.lock
    flock -n 9
    self_update
    test "$(hytr version)" = "hytr $version"
    cmp /usr/local/sbin/hytr /ci/candidate.sh
    exit
fi
if [[ $mode == initialize ]]; then
    role_name=${2:?}
    test ! -e /etc/tt
    install -d -m 700 /etc/tt
    install -d -m 755 /var/lib/tt /usr/local/lib/tt
    case ${3:-baseline} in
        baseline|candidate) install -m 755 "/ci/${3:-baseline}.sh" /usr/local/sbin/hytr ;;
        *) exit 2 ;;
    esac
    touch /var/log/tt.log
    source <(sed '$d' /usr/local/sbin/hytr)
    os_detect
    conf_set EDITION hytr ROLE "$role_name" LINK_SCHEMA 2 LINK_MODE reverse-hy2 LINK_TT_PORT 18443 LINK_PUBLIC_TT 0
    py_install
    getent group hytr-link >/dev/null || groupadd -r hytr-link
    id hytr-link >/dev/null 2>&1 || useradd -r -M -g hytr-link -s /usr/sbin/nologin hytr-link
    test -d /ci/0.4.7
    install -m 755 /ci/curl.py /usr/local/bin/curl
    exec 9>/run/hytr.lock
    flock -n 9
    hytr_components_bootstrap
    if [[ $role_name == gateway ]]; then
        for user in ttclient sing-box; do
            getent group "$user" >/dev/null || groupadd -r "$user"
            id "$user" >/dev/null 2>&1 || useradd -r -M -g "$user" -s /usr/sbin/nologin "$user"
        done
        install -d -m 755 /opt/trusttunnel_client /etc/sing-box /var/lib/sing-box
        chown sing-box:sing-box /var/lib/sing-box
        python3 -c "$(hytr_link_python)" listen reverse-hy2 gecko 2606:4700:abcd::1 443 18443
    else
        install -d -m 755 /opt/trusttunnel
        python3 -c "$(hytr_link_python)" join
    fi
    hytr_link_apply
    exit
fi
source <(sed '$d' /usr/local/sbin/hytr)
conf_load
os_detect
case "$mode" in
    server)
        conf_set DOMAIN vpn-ci.test DECOY_DOMAIN '' PORT 18443 APP_DNS cloudflare THEME studio AUTH_CODE 404 IPV6_EGRESS 0 EGRESS_IP 93.184.216.36 TT_VERSION "$TT_PINNED" CERT_CLIENT self
        cert_self
        creds add ci >/dev/null
        srv_apply
        systemctl is-active --quiet trusttunnel
        ;;
    gateway)
        # Private endpoint and credentials are imported exactly as in the installer.
        py ep import -
        py ep pin
        mkdir -p /etc/tt/fixture
        openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 2 -subj /CN=gw-ci.test -addext subjectAltName=DNS:gw-ci.test -keyout /etc/tt/fixture/key.pem -out /etc/tt/fixture/cert.pem >/dev/null 2>&1
        if [[ -f /etc/rocky-release ]]; then
            anchors=/etc/pki/ca-trust/source/anchors
            trust=(update-ca-trust extract)
        else
            anchors=/usr/local/share/ca-certificates
            trust=(update-ca-certificates)
        fi
        install -m 644 /etc/tt/fixture/cert.pem "$anchors/hytr-ci.crt"
        install -m 644 /ci/doh-ca.crt "$anchors/hytr-ci-doh.crt"
        "${trust[@]}" >/dev/null
        conf_set HY_HOST gw-ci.test HY_PORT 18446 HY_MODE salamander HY_LISTEN 8.8.8.10 HY_CERT /etc/tt/fixture/cert.pem HY_KEY /etc/tt/fixture/key.pem HY_CERT_MODE external PIN_MODE pin DOH custom DOH_URL https://93.184.216.34:18444/dns-query RU_DIRECT 0 UDP_MODE tunnel
        py hy init ci
        printf '# retained direct\nlocal-only.example\n' >/etc/tt/ru-direct.list
        printf '// retained tunnel\nremote-only.example\n' >/etc/tt/ru-proxy.list
        # Setup only: isolated lab has no public api.ipify.org. Independent
        # authenticated TCP+UDP probes enforce end-to-end availability below.
        gw_exit_ip() { echo 93.184.216.34; }
        gw_apply
        systemctl is-active --quiet sing-box trusttunnel-client
        ;;
    monitor)
        # Synthetic token; neither namespace has a route to the Internet.
        (umask 077; printf 'TOKEN=123456:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\nCHAT=12345678\n' >/etc/tt/telegram.conf)
        hytr monitor enable
        hytr monitor period 2
        systemctl is-active --quiet hytr-phm.timer
        ;;
    *) exit 2 ;;
esac
