#!/usr/bin/env bash
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
ETC=$d/etc; CONF=$ETC/tt.conf; BK_DIR=$d/backup; LOG=$d/log
mkdir -p "$ETC" "$d/stage" "$d/units"
touch "$LOG"
# A real generated module, with synthetic credentials and no network calls.
py_source >"$d/embedded.py"
export TT_ETC=$ETC
printf '%s\n' 'LINK_MODE="reverse-hy2"' 'LINK_TT_PORT="8443"' >"$CONF"
printf '%s\n' '{"hostname":"vpn.test","addresses":["192.0.2.7:8443"],"username":"ci","password":"ci","upstream_protocol":"http2"}' >"$ETC/endpoint.json"
python3 -I "$d/embedded.py" ep pin
grep -Fx '10.77.0.2:8443' "$ETC/endpoint.ip"
python3 -I "$d/embedded.py" render client "$d/stage"
grep -Fx 'bound_if = "wg-hytr"' "$d/stage/trusttunnel_client.toml"
sed -i 's/:8443/:8444/' "$ETC/endpoint.json"
if python3 -I "$d/embedded.py" ep pin; then exit 1; fi
grep -Fx '10.77.0.2:8443' "$ETC/endpoint.ip"
printf '%s\n' 'LINK_MODE="direct-tt"' >"$CONF"
python3 -I "$d/embedded.py" ep pin
grep -Fx '192.0.2.7:8444' "$ETC/endpoint.ip"
python3 -I "$d/embedded.py" render client "$d/stage"
! grep -q '^bound_if =' "$d/stage/trusttunnel_client.toml"
echo 'PASS private pin, mismatch rejection, direct pin'
# Fresh installation rollback must stop new services before removing unit files,
# and never restart a unit which was absent before the transaction.
printf 'unit\n' >"$d/stage/service"
printf 'config\n' >"$d/stage/config"
owner="$(id -un):$(id -gn)"
systemctl(){
  printf '%s\n' "$*" >>"$d/calls"
  case $1 in
    show) if [[ -f $d/units/fixture.service ]]; then echo loaded; else echo not-found; fi;;
    is-active) echo inactive; return 3;;
    is-enabled) if [[ ${2:-} == --quiet ]]; then return 1; fi; echo not-found; return 1;;
    daemon-reload) return 0;;
    enable|restart|stop|disable) [[ -f $d/units/fixture.service ]];;
    *) return 1;;
  esac
}
journalctl(){ echo 'fixture service log'; }
restorecon(){ return 0; }
manifest=$(printf '%s\n' "service|$d/units/fixture.service|644|$owner|daemon" "config|$d/config|600|$owner|restart:fixture.service")
if apply_manifest "$d/stage" "$manifest" false; then exit 1; fi
[[ ! -e $d/units/fixture.service && ! -e $d/config ]]
[[ $(grep -c '^restart fixture.service$' "$d/calls") == 1 ]]
grep -Fx 'stop fixture.service' "$d/calls"
grep -Fx 'disable fixture.service' "$d/calls"
grep -Fx 'fixture service log' "$LOG"
echo 'PASS fresh install rollback removes new units without restarting missing services'

# Both CLI and menu must use the same staged policy update.
CFG=([ROLE]=gateway [RU_DIRECT]=1)
ru_download(){ printf 'download %s\n' "$*" >>"$d/policy"; }
gw_set(){ printf 'apply %s\n' "$*" >>"$d/policy"; }
conf_set(){ printf 'save %s\n' "$*" >>"$d/policy"; }
ru_set_policy RU_GEOIP 1
ru_set_policy RU_GUARD 1
ru_set_policy RU_SUFFIX 1
ru_set_policy RU_GEOIP 0
CFG[RU_DIRECT]=0
ru_set_policy RU_GEOIP 1
cat >"$d/expected-policy" <<'EOF'
download RU_GEOIP 1
download RU_GUARD 1
apply RU_SUFFIX 1
apply RU_GEOIP 0
save RU_GEOIP 1
EOF
cmp "$d/policy" "$d/expected-policy"
echo 'PASS staged GeoIP/guard enable, suffix/disable apply, inactive policy save'

# Test UDP port selection independently of TCP and existing overlay metadata.
(
  hytr_is_link() { return 1; }
  ss() { return 0; }
  [[ $(hytr_default_ingress_port) == 443 ]]
  [[ $(hytr_default_outer_port) == 443 ]]
  [[ $(hytr_default_outer_port reverse-hy2) == 443 ]]
  [[ $(hytr_default_tt_port) == 443 ]]
  hy_valid_port 443
  hytr_outer_port 443
  ss() { if [[ $* == *"sport = :443" ]]; then printf '%s\n' busy; fi; }
  [[ $(hytr_default_ingress_port) == 4433 ]]
  [[ $(hytr_default_outer_port) == 4444 ]]
  [[ $(hytr_default_tt_port) == 8443 ]]
  if hytr_ingress_port_available 443 || hytr_outer_port_available 443; then exit 1; fi
  ss() { return 0; }
  hytr_is_link() { return 0; }
  hytr_link_get() { case $1 in listener) echo True;; port) echo 443;; esac; }
  [[ $(hytr_default_ingress_port) == 4433 ]]
  if hytr_ingress_port_available 443; then exit 1; fi
  hytr_ingress_port_available 4433
  [[ $(hytr_site_url example.test 8443 traefik) == https://example.test/ ]]
  [[ $(hytr_site_url example.test 8443 external) == https://example.test:8443 ]]
)

# Exercise both NAT families in one transaction and remove stale rules on switch.
(
  HY_CONFIG=$d/dual-config.json
  printf '%s\n' '{"dns":{"servers":[]}}' >"$HY_CONFIG"
  id() { echo 990; }
  nft() { cat >"$d/dual-nft"; }
  ss() { return 0; }
  hytr_ipv6_assigned() { [[ $1 == 2606:4700:abce::1 ]]; }
  hytr_ipv4_device() { [[ $1 == 10.99.0.1 ]] && echo eth0; }
  hy_ephemeral() { echo "32768 60999"; }
  CFG=([HY_PORT]=443 [HY_HOP]=20000-20050 [HY_LISTEN]=::)
  hy_guard
  [[ $(grep -c 'fib daddr type local udp dport 20000-20050 counter redirect to :443' "$d/dual-nft") == 2 ]]
  grep -Fx 'table ip hytr_hop {' "$d/dual-nft"
  grep -Fx 'table ip6 hytr_hop {' "$d/dual-nft"
  CFG[HY_LISTEN]=2606:4700:abce::1
  hy_guard
  ! grep -Fxq 'table ip hytr_hop {' "$d/dual-nft"
  grep -F 'dnat to [2606:4700:abce::1]:443' "$d/dual-nft"
  CFG[HY_LISTEN]=0.0.0.0
  hy_guard
  ! grep -Fxq 'table ip6 hytr_hop {' "$d/dual-nft"
  grep -Fx 'table ip hytr_hop {' "$d/dual-nft"
  CFG[HY_LISTEN]=10.99.0.1
  hy_guard
  grep -F 'ip daddr 10.99.0.1 udp dport 20000-20050 counter dnat to 10.99.0.1:443' "$d/dual-nft"
  ! grep -Fxq 'table ip6 hytr_hop {' "$d/dual-nft"
  ! grep -Fq 'counter redirect' "$d/dual-nft"
  [[ $(hytr_ingress_cmd status) == 'ipv4 10.99.0.1' ]]
  if hytr_ingress_cmd dual; then exit 1; fi
  [[ ${CFG[HY_LISTEN]} == 10.99.0.1 ]]
  hytr_ipv4_ready() { return 0; }
  hytr_ipv6_source() { echo 2606:4700:abce::1; }
  CFG[HY_LISTEN]=0.0.0.0
  settings_transaction() { echo "unexpected settings transaction"; return 99; }
  if hytr_ingress_cmd dual 10.99.0.1; then exit 1; fi
  [[ ${CFG[HY_LISTEN]} == 0.0.0.0 ]]
  CFG[HY_HOP]=''
  hy_guard
  ! grep -q 'counter redirect\|counter dnat' "$d/dual-nft"
  echo 'PASS Dual Stack and single-family hopping transactions'
)

# Gateway status must label every systemd unit and preserve failure distinctions.
(
  export NO_COLOR=1
  c_ok= c_warn= c_err= c_dim= c_0=
  CFG=([HY_HOST]=vpn.test [HY_PORT]=4433 [HY_MODE]=salamander [HY_LISTEN]=192.0.2.10)
  hytr_ingress_dedicated() { return 0; }
  hytr_server_dns_check() { echo fixture; }
  ep_info() { echo fixture; }
  ss() { return 0; }
  ru_status() { return 0; }
  gw_exit_ip() { echo 192.0.2.20; }
  systemctl() {
    [[ $# == 2 && $1 == is-active ]] || return 1
    printf '%s\n' "$2" >>"$d/status-units"
    if [[ ${mixed:-0} == 0 ]]; then echo active; return 0; fi
    case $2 in
      sing-box) echo active ;;
      trusttunnel-client) echo failed; return 3 ;;
      tt-watchdog.timer) echo inactive; return 3 ;;
      hytr-cert.timer) return 4 ;;
      *) return 1 ;;
    esac
  }
  gw_status >"$d/gateway-status"
  for unit in sing-box trusttunnel-client tt-watchdog.timer hytr-cert.timer; do
    grep -F "$(pad "$unit" 20) ● активно" "$d/gateway-status"
  done
  printf '%s\n' sing-box trusttunnel-client tt-watchdog.timer hytr-cert.timer >"$d/expected-units"
  cmp "$d/status-units" "$d/expected-units"
  mixed=1
  gw_status >"$d/gateway-status-mixed"
  grep -F "$(pad sing-box 20) ● активно" "$d/gateway-status-mixed"
  grep -F "$(pad trusttunnel-client 20) ● ошибка" "$d/gateway-status-mixed"
  grep -F "$(pad tt-watchdog.timer 20) ● неактивно" "$d/gateway-status-mixed"
  grep -F "$(pad hytr-cert.timer 20) ● состояние неизвестно" "$d/gateway-status-mixed"
  ! grep -Ex '(active|inactive|failed|unknown)' "$d/gateway-status-mixed"
  echo 'PASS gateway status labels active, failed, inactive and unavailable units'
)

# The real Link guard contains the same drop rule in INPUT and FORWARD.
# Telemetry must add exactly one exception to INPUT, never to FORWARD.
(
  HYTR_LINK=$d/link-guard; ETC=$d/link-etc
  mkdir -m 700 "$HYTR_LINK" "$ETC"
  PYTHONPATH=hytr python3 - "$HYTR_LINK/guard.nft" <<'PY'
import pathlib, sys
import link
# Only the guard is under test; public keys are irrelevant to its rendering.
link.pub = lambda _: 'fixture'
token = link.encode('reverse-hy2', 'gecko', '8.8.8.8', 443, b'\x01'*16, b'\x02'*32, 8443)
meta, _, _, guard = link.render(token, False)
assert meta['role'] == 'server'
link.write(pathlib.Path(sys.argv[1]), guard)
PY
  # The preflight runner is unprivileged. Map only this owned fixture's uid
  # to root; keep the actual mode check, and run normally as root in the lab.
  if (( EUID != 0 )); then
    stat() {
      if [[ $# == 3 && $1 == -c && $2 == '%u:%a' && $3 == "$HYTR_LINK/guard.nft" ]]; then
        local actual
        actual=$(command stat "$@") || return 1
        [[ ${actual%%:*} == "$EUID" ]] || return 1
        printf '0:%s\n' "${actual#*:}"
      else command stat "$@"; fi
    }
  fi
  CFG=([ROLE]=server [LINK_PUBLIC_TT]=0 [LINK_TT_PORT]=8443)
  role() { echo "${CFG[ROLE]}"; }
  guard=$HYTR_LINK/guard.nft; out=$HYTR_LINK/guard-active.nft
  touch "$ETC/phm-hub-enabled"
  hytr_link_active_guard "$out"
  python3 - "$guard" "$out" <<'PY'
import pathlib, sys
original, active = (pathlib.Path(p).read_text() for p in sys.argv[1:])
rule = '  iifname "wg-hytr" ip saddr 10.77.0.1 ip daddr 10.77.0.2 tcp dport 18745 accept\n'
drop = '  iifname "wg-hytr" drop\n'
assert active == original.replace(drop, rule + drop, 1)
assert active.split(' chain forward {', 1)[1] == original.split(' chain forward {', 1)[1]
assert active.count(rule) == 1
PY
  CFG[LINK_PUBLIC_TT]=1
  hytr_link_active_guard "$out"
  [[ $(grep -c 'tcp dport 18745 accept' "$out") == 1 ]]
  ! grep -Fq 'iifname != { "lo", "wg-hytr" }' "$out"
  CFG[LINK_PUBLIC_TT]=0
  CFG[ROLE]=gateway
  hytr_link_active_guard "$out"
  cmp "$guard" "$out"
  CFG[ROLE]=server
  CFG[LINK_TT_PORT]=18745
  if hytr_link_active_guard "$out"; then exit 1; fi
  CFG[LINK_TT_PORT]=8443
  chmod 644 "$guard"
  if hytr_link_active_guard "$out"; then exit 1; fi
  chmod 600 "$guard"
  rm "$ETC/phm-hub-enabled"
  hytr_link_active_guard "$out"
  cmp "$guard" "$out"
  echo 'PASS central PHM guard changes only INPUT; forward, disabled, gateway and conflict protections preserved'
)
