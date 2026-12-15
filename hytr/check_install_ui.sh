#!/usr/bin/env bash
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
ETC=$d; CONF=$d/tt.conf; LOG=$d/log
touch "$LOG"
hytr_initial_menu >"$d/menu"
for label in 'Основной режим' 'Reverse Link (рекомендуется)' 'Альтернативные режимы' 'Direct Link' 'Direct TrustTunnel' 'Сопряжение и выход' 'Подключить второй VPS' 'Начните с VPS-1' 'Начните с VPS-2'; do
  grep -F "$label" "$d/menu" >/dev/null
done
! grep -F 'VPS-2 first' "$d/menu"
(
  hytr_link_prepare() { printf '%s\n' "$1"; }
  hytr_manage() { printf '%s\n' "$1"; }
  [[ $(hytr_install_choice "") == reverse-hy2 ]]
  [[ $(hytr_install_choice 1) == reverse-hy2 ]]
  [[ $(hytr_install_choice 2) == direct-hy2 ]]
  [[ $(hytr_install_choice 3) == install ]]
  [[ $(hytr_install_choice 4) == join ]]
  [[ -z $(hytr_install_choice 0) ]]
  # Exercise the actual default-aware read: Enter means 1; EOF remains exit.
  mpick choice 1 "Выберите режим" <<<""
  [[ $choice == 1 ]]
  mpick choice 1 "Выберите режим" </dev/null
  [[ $choice == 0 ]]
)
CFG=([ROLE]=gateway [LINK_MODE]=reverse-hy2)
hytr_install_intro reverse-hy2 'VPS-1 — подготовка транспорта' >"$d/intro"
grep -F '3. VPS-1: выполните hytr install' "$d/intro"
HYTR_INTRO_SHOWN=1
hy_welcome >"$d/welcome"
! grep -F 'Порядок установки' "$d/welcome"
grep -F 'VPS-1' "$d/welcome"
HYTR_INTRO_SHOWN=0
CFG=([ROLE]=gateway [LINK_MODE]=reverse-hy2)
hytr_install_memo pairing >"$d/reverse-first"
grep -F 'ЭТАП 1/3' "$d/reverse-first"
grep -F 'ПЕРЕЙДИТЕ НА VPS-2: bash hytr.sh install' "$d/reverse-first"
grep -F 'ВЕРНИТЕСЬ НА VPS-1 и выполните: hytr install' "$d/reverse-first"
CFG=([ROLE]=server [LINK_MODE]=reverse-hy2)
hytr_install_memo >"$d/reverse-second"
grep -F 'ЭТАП 2/3' "$d/reverse-second"
grep -F 'ВЕРНИТЕСЬ НА VPS-1 и выполните: hytr install' "$d/reverse-second"
CFG=([ROLE]=server [LINK_MODE]=direct-hy2)
hytr_install_memo >"$d/direct-link"
grep -F 'ПЕРЕЙДИТЕ НА VPS-1: bash hytr.sh install → пункт 4' "$d/direct-link"
CFG=([ROLE]=server [LINK_MODE]=direct-tt)
hytr_install_memo >"$d/direct-tt"
grep -F 'ПЕРЕЙДИТЕ НА VPS-1: bash hytr.sh install → пункт 3' "$d/direct-tt"
CFG=()
hy_welcome server >"$d/direct"
grep -F 'VPS-2 — настройка TrustTunnel' "$d/direct"
# Event logging is not a terminal transcript.
HYTR_INSTALL_LOG=$d/session
touch "$HYTR_INSTALL_LOG"
LOG=$HYTR_INSTALL_LOG
section 'Проверка этапа'
printf '%s\n' 'H2-FIXTURE-SECRET' 'ttgw:FIXTURE-SECRET' 'tt://FIXTURE-SECRET' >/dev/null
run 'Операция' true
if run 'Ожидаемая ошибка' false; then exit 1; fi
grep -F '[INFO] Проверка этапа' "$LOG"
grep -F '[OK] Операция' "$LOG"
grep -F '[ERROR] Ожидаемая ошибка' "$LOG"
! grep -F 'FIXTURE-SECRET' "$LOG"
echo 'HYTR grouped initial menu, scenario guide and installation event log: OK'

unset APP_DNS
CFG=()
hytr_app_dns_install >"$d/dns-default"
[[ $APP_DNS == tls://1.1.1.1 ]]
unset APP_DNS
CFG=([APP_DNS]="")
hytr_app_dns_install >"$d/dns-empty"
[[ -z $APP_DNS ]]
unset APP_DNS
CFG=([APP_DNS]="https://dns.example/dns-query")
hytr_app_dns_install >/dev/null
[[ $APP_DNS == https://dns.example/dns-query ]]
APP_DNS=quic://dns.example
hytr_app_dns_install >/dev/null
[[ $APP_DNS == quic://dns.example ]]
grep -F 'Для Hysteria2-шлюза не используется' "$d/dns-default"
dns_explain_app >"$d/dns-app"
grep -F 'DoT (TCP/853)' "$d/dns-app"
dns_explain_tunnel >"$d/dns-tunnel"
grep -F 'DNS-over-HTTPS (DoH' "$d/dns-tunnel"
grep -F 'choose obfs "Межсерверная обфускация" gecko "salamander|Salamander|" "none|Без обфускации|" "gecko|Gecko (экспериментальный)|Требуется совместимый Hysteria2 на обоих VPS"' dist/hytr.sh
grep -F 'choose family "Семейство IP межсерверного транспорта" ipv6' dist/hytr.sh
grep -F 'choose family "Семейство IP клиентского входа"' dist/hytr.sh
grep -F 'choose mode "Обфускация" "$(cf HY_MODE salamander)" "salamander|Salamander|" "none|Без обфускации|" "gecko|Gecko (экспериментальный)|Требуется поддержка клиента"' dist/hytr.sh
echo 'PASS DNS defaults, existing/explicit values, DNS labels, consistent obfuscation order'

# Existing UI fixture: exercise the changed defaults with a real terminal and
# an isolated read-only address inventory, not operating-system changes.
cat >"$d/address-ui.sh" <<'ADDR_UI'
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
CFG=()
hytr_dns_dependencies() { return 0; }
hytr_hosts_prepare() { return 0; }
hytr_ipv4_ready() { return 0; }
hytr_ipv6_source() { return 1; }
hytr_ipv4_device() { [[ $1 == 192.168.10.3 ]] && echo eth0; }
hytr_ipv4_candidates() { echo 192.168.10.3; }
hytr_egress_addresses() { echo 192.168.10.3; }
case $1 in
  ingress) answer=$(hytr_pick_ingress_address 0.0.0.0) ;;
  egress-new) hytr_egress_select answer new ;;
  egress-empty) hytr_egress_addresses() { return 0; }; hytr_egress_select answer new ;;
  egress-saved-off) CFG[EGRESS_IP]=''; hytr_egress_select answer new ;;
  *) exit 1 ;;
esac
printf '\nSELECTED=%s\n' "$answer"
ADDR_UI
printf '\n' | script -qec "bash '$d/address-ui.sh' ingress" /dev/null | grep -F 'SELECTED=0.0.0.0'
printf '2\n1\n' | script -qec "bash '$d/address-ui.sh' ingress" /dev/null | grep -F 'SELECTED=192.168.10.3'
printf '\n\n' | script -qec "bash '$d/address-ui.sh' egress-new" /dev/null | grep -F 'SELECTED=192.168.10.3'
printf '\n' | script -qec "bash '$d/address-ui.sh' egress-empty" /dev/null | tr -d '\r' | grep -Fx 'SELECTED='
printf '\n' | script -qec "bash '$d/address-ui.sh' egress-saved-off" /dev/null | tr -d '\r' | grep -Fx 'SELECTED='
echo 'PASS address selection defaults and saved-off preference'

# Arbitrary names, both formats, all three modes. No real secrets in fixtures.
user_names(){ printf '%s\n' custom gw; }
tt_link(){ printf 'tt://FIXTURE-%s\n' "$1"; }
gw_key(){ printf 'ttgw:FIXTURE-%s\n' "$1"; }
show_user(){ tt_link "$1"; }
for mode in direct-tt reverse-hy2 direct-hy2; do
  CFG=([ROLE]=server [LINK_MODE]="$mode")
  hytr_server_exports >"$d/exports"
  for name in custom gw; do
    grep -Fxq "tt://FIXTURE-$name" "$d/exports"
    grep -Fxq "ttgw:FIXTURE-$name" "$d/exports"
  done
done
! grep -F 'FIXTURE-' "$LOG"
gw_key(){ return 1; }
if hytr_server_exports >"$d/failed" 2>&1; then echo 'Missing export must fail'; exit 1; fi
grep -Fq 'экспорт неполный' "$d/failed"
echo 'PASS both export formats for every user and all modes, no event-log secrets, explicit failure'


# Verify the generated installer using deterministic DNS/interface fixtures.
(
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
hytr_server_dns_records() { printf '%s\n' "$DNS_FIXTURE"; }
hytr_server_nss_records() { printf '%s\n' "$DNS_FIXTURE"; }
hytr_ipv6_assigned() { [[ $1 == 2001:4860:1234::42 ]]; }
DNS_FIXTURE='A 192.0.2.42'
hytr_server_dns_check server.test 192.0.2.42 | grep -Fx 'A=192.0.2.42'
DNS_FIXTURE='AAAA 2001:4860:1234::42'
hytr_server_dns_check server.test '' | grep -Fx 'AAAA=2001:4860:1234::42'
DNS_FIXTURE=$'A 192.0.2.42\nAAAA 2001:4860:1234::42'
hytr_server_dns_check server.test 192.0.2.42
DNS_FIXTURE=$'A 192.0.2.42\nAAAA 2001:4860:1234::43'
if hytr_server_dns_check server.test 192.0.2.42; then exit 1; fi
DNS_FIXTURE=$'A 192.0.2.43\nAAAA 2001:4860:1234::42'
if hytr_server_dns_check server.test 192.0.2.42; then exit 1; fi
DNS_FIXTURE=''
if hytr_server_dns_check server.test 192.0.2.42; then exit 1; fi
hytr_server_dns_records() { return 1; }
if hytr_server_dns_check server.test 192.0.2.42; then exit 1; fi
hytr_server_dns_records() { printf '%s\n' 'AAAA 2001:4860:1234::42'; }
hytr_ipv6_fw_open() { [[ $1 == 2001:4860:1234::42 && $2 == 80/tcp ]]; }
hytr_server_acme_ipv6 server.test ''
hytr_ipv6_fw_open() { return 1; }
if hytr_server_acme_ipv6 server.test ''; then exit 1; fi
hytr_server_dns_records() { printf '%s\n' 'A 192.0.2.42'; }
hytr_server_acme_ipv6 server.test 192.0.2.42
echo 'PASS A-only, AAAA-only, dual-stack, mismatched records, resolution failure and IPv6 HTTP-01 firewall'
)


# F-D01: actual completion predicate, selected client, no service-liveness check.
# Relocate only the literal systemd directory to an isolated filesystem fixture.
(
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
ETC=$work/etc; TTC_DIR=$work/client; SB_BIN=$work/sing-box
HY_CONFIG=$ETC/config.json; units=$work/units
mkdir -p "$ETC" "$TTC_DIR" "$units"
predicate=$(declare -f hy_installed)
[[ $predicate == *'/etc/systemd/system/sing-box.service'* ]]
[[ $predicate == *'/etc/systemd/system/trusttunnel-client.service'* ]]
eval "${predicate//\/etc\/systemd\/system/$units}"
systemctl() { echo 'unexpected service-liveness check' >&2; exit 97; }
for mode in direct-tt reverse-hy2 direct-hy2; do
  CFG=([ROLE]=gateway [LINK_MODE]="$mode")
  rm -f "$TTC_DIR"/*
  for file in "$HY_CONFIG" "$ETC/hy-users.json" "$ETC/endpoint.json" "$ETC/endpoint.ip" \
      "$units/sing-box.service" "$units/trusttunnel-client.service"; do
    printf '%s\n' fixture >"$file"
  done
  printf '%s\n' fixture >"$SB_BIN"; chmod 700 "$SB_BIN"
  if [[ $mode == direct-tt ]]; then
    selected=$TTC_DIR/trusttunnel_client
    other=$TTC_DIR/trusttunnel_client-hytr-1.3.0-r2
  else
    selected=$TTC_DIR/trusttunnel_client-hytr-1.3.0-r2
    other=$TTC_DIR/trusttunnel_client
  fi
  [[ $(hytr_client_path) == "$selected" ]]
  printf '%s\n' fixture >"$selected"; chmod 700 "$selected"
  [[ ! -e $other ]]
  hy_installed || { echo "F-D01 complete $mode rejected"; exit 1; }
  rm "$selected"
  printf '%s\n' fixture >"$other"; chmod 700 "$other"
  if hy_installed; then echo "F-D01 $mode accepted wrong client"; exit 1; fi
  rm "$other"
  printf '%s\n' fixture >"$selected"; chmod 700 "$selected"
  rm "$ETC/hy-users.json"
  if hy_installed; then echo "F-D01 $mode accepted incomplete state"; exit 1; fi
  printf '%s\n' fixture >"$ETC/hy-users.json"
  hy_installed
  echo "PASS F-D01 $mode: complete, wrong client rejected, missing state rejected"
done
)
