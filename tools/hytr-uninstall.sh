#!/usr/bin/env bash
# Canonical removal module. Embedded verbatim in the main installer.
hytr_uninstall_main() (
set -Eeuo pipefail
umask 077
[[ $EUID == 0 ]] || { echo 'Запустите от root'; exit 1; }
case ${1:-} in
  ""|--yes|--check) [[ $# -le 1 ]] || exit 2 ;;
  --interactive-remove) [[ $# == 1 && -t 0 ]] || exit 2 ;;
  -h|--help) echo "Использование: hytr uninstall [--check|--yes|--help] (резерв: bash hytr-uninstall.sh)"; exit 0 ;;
  *) echo "Неизвестный параметр: $1" >&2; exit 2 ;;
esac
# Re-enter a new strict Bash process using the same canonical code. This
# also works after the installed executable has been removed.
uninstall_child() {
  bash -c "$(declare -f hytr_uninstall_main)"
prune_backups() (
  exec 8>/run/hytr-link-setup.lock
  flock -n 8 || { echo "Выполняется сопряжение; повторите позже." >&2; return 1; }
  exec 9>/run/hytr.lock
  flock -n 9 || { echo "HYTR занят; повторите позже." >&2; return 1; }
  local p name stamp latest confirm item
  local -a candidates=() ordered=()
  while IFS= read -r -d '' p; do
    name=${p##*/}
    [[ $name =~ ^hytr-(uninstall|cleanup)-([0-9]{8}-[0-9]{6})-[A-Za-z0-9]{6}$ ]] || continue
    stamp=${BASH_REMATCH[2]}
    if [[ -L $p || ! -d $p || $(stat -c %u -- "$p") != 0 || ! -f $p/files.tar.gz || -L $p/files.tar.gz ]] || mountpoint -q -- "$p"; then
      echo "Пропущено (не подтверждён архив HYTR): $p"
      continue
    fi
    if ! archive_owned "$p"; then echo "Пропущено (архив HYTR не подтверждён): $p"; continue; fi
    candidates+=("$stamp $p")
  done < <(find /root -mindepth 1 -maxdepth 1 -type d -name 'hytr-*' -print0)
  if (( ${#candidates[@]} < 2 )); then echo "Старых подтверждённых резервных копий нет."; return 0; fi
  mapfile -t ordered < <(printf '%s\n' "${candidates[@]}" | LC_ALL=C sort -r)
  latest=${ordered[0]#* }
  if ! tar -tzf "$latest/files.tar.gz" >/dev/null; then
    echo "Последний архив не прошёл проверку. Ничего не удалено." >&2; return 1
  fi
  echo "Сохраняется: $latest"
  echo "К удалению (только резервные копии HYTR):"
  for item in "${ordered[@]:1}"; do printf '  %s\n' "${item#* }"; done
  IFS= read -r -p "Для удаления старых копий введите PRUNE: " confirm || return 0
  [[ $confirm == PRUNE ]] || { echo "Отменено."; return 0; }
  [[ -d $latest && ! -L $latest && -f $latest/files.tar.gz && ! -L $latest/files.tar.gz ]] && tar -tzf "$latest/files.tar.gz" >/dev/null || return 1
  for item in "${ordered[@]:1}"; do
    p=${item#* }
    [[ -d $p && ! -L $p && $(stat -c %u -- "$p") == 0 && -f $p/files.tar.gz && ! -L $p/files.tar.gz ]] || return 1
    if mountpoint -q -- "$p"; then echo "Пропущена точка монтирования: $p"; continue; fi
    archive_owned "$p" || { echo "Архив изменился: $p" >&2; return 1; }
    rm -rf --one-file-system -- "$p" || return 1
    [[ ! -e $p ]] || { echo "Не удалось полностью удалить: $p" >&2; return 1; }
    echo "Удалено: $p"
  done
  echo "Очистка завершена. Последний архив сохранён."
)
if [[ ${1:-} == "" ]]; then
  [[ -t 0 ]] || { echo "Для неинтерактивного удаления укажите --yes." >&2; exit 2; }
  while :; do
    printf '\n=== HYTR — обслуживание и удаление ===\nTeleport, Traefik и сторонние службы сохраняются.\n1. Проверка и план удаления (без изменений)\n2. Полное удаление HYTR с резервным копированием\n3. Удалить старые резервные копии (сохранить последнюю)\n0. Назад\n'
    IFS= read -r -p "Выберите пункт: " choice || exit 0
    case $choice in
      1) uninstall_child --check || true ;;
      # A separate Bash process retains strict error handling and releases
      # both flock descriptors before returning to backup maintenance.
      2) uninstall_child --interactive-remove || echo "Удаление не завершено; проверьте сообщения выше." >&2 ;;
      3) prune_backups || echo "Очистка не завершена; проверьте сообщения выше." >&2 ;;
      0|q|Q|"") echo "Отменено."; exit 0 ;;
      *) echo "Неизвестный пункт." ;;
    esac
  done
fi
validate_context() {
for p in /etc/rp /usr/local/sbin/rp /etc/tt-hy2 /usr/local/sbin/tt-hy2 /usr/local/sbin/tt-ovpn /usr/local/sbin/hyt /usr/local/sbin/tt; do
  if [[ -e $p || -L $p ]]; then echo "Обнаружена другая установка: $p. Удаление запрещено." >&2; exit 1; fi
done
protected_file /etc/tt/tt.conf && [[ $(grep -c '^EDITION=' /etc/tt/tt.conf) == 1 && $(grep -c '^ROLE=' /etc/tt/tt.conf) == 1 && $(grep -c '^LINK_MODE=' /etc/tt/tt.conf || true) -le 1 ]] && grep -Fxq 'EDITION="hytr"' /etc/tt/tt.conf || { echo "Не удалось подтвердить принадлежность конфигурации HYTR. Ничего не удалено." >&2; exit 1; }
role=$(sed -n 's/^ROLE="\(gateway\|server\)"$/\1/p' /etc/tt/tt.conf)
mode=$(sed -n 's/^LINK_MODE="\([^"]*\)"$/\1/p' /etc/tt/tt.conf)
link_owned=0
case $mode in
  ""|direct-tt) mode=direct-tt ;;
  direct-hy2|reverse-hy2) link_owned=1 ;;
  *) echo "Неизвестный режим HYTR; удаление запрещено." >&2; exit 1 ;;
esac
if (( ! link_owned )) && [[ -e /etc/hytr-link ]]; then
  echo "Прямой режим, но найдена конфигурация отдельного транспорта. Требуется ручная проверка." >&2; exit 1
fi
case $role in
  gateway) foreign=(/opt/trusttunnel /etc/systemd/system/trusttunnel.service) ;;
  server) foreign=(/opt/trusttunnel_client /etc/sing-box/config.json /etc/systemd/system/sing-box.service /usr/local/bin/sing-box) ;;
  *) echo "Некорректная роль HYTR; ничего не удалено." >&2; exit 1 ;;
esac
for p in "${foreign[@]}"; do
  if [[ -e $p || -L $p ]]; then echo "Неожиданный компонент другой роли: $p. Требуется ручная проверка." >&2; exit 1; fi
done
if [[ -f /etc/nginx/nginx.conf ]] && grep -q '^# Создано tt\.' /etc/nginx/nginx.conf && [[ ! -f /etc/tt/nginx.conf.orig ]]; then
  echo "Отсутствует исходная конфигурация nginx. Удаление остановлено до её восстановления." >&2; exit 1
fi
journal=/var/lib/tt/component-transactions
if [[ -e $journal || -L $journal ]]; then
  [[ -d $journal && ! -L $journal && $(stat -c '%u:%a' "$journal") == 0:700 ]] &&
    protected_file "$journal/index.json" &&
    [[ $(stat -c %a "$journal/index.json") == 600 ]] &&
    python3 -I - "$journal/index.json" <<'PY_PENDING' || { echo "Транзакция компонентов не разрешена или журнал не подтверждён. Удаление запрещено." >&2; exit 1; }
import json, re, sys
with open(sys.argv[1], encoding="utf-8") as stream:
    data = json.load(stream)
if (set(data) != {"schema", "pending", "accepted"} or type(data["schema"]) is not int
        or data["schema"] != 1 or data["pending"] is not None
        or (data["accepted"] is not None and
            (not isinstance(data["accepted"], str) or not re.fullmatch(r"g-[0-9a-f]{32}", data["accepted"])))):
    sys.exit(1)
PY_PENDING
fi
if [[ $role == gateway ]]; then
  units=(tt-watchdog.timer tt-ru.timer hytr-cert.timer tt-watchdog.service tt-ru.service hytr-cert.service sing-box.service trusttunnel-client.service)
else
  units=(tt-cert.timer tt-cert.service trusttunnel.service)
fi
if (( link_owned )); then units+=(hytr-transport.service wg-quick@wg-hytr.service hytr-link-guard.service); fi
units+=(hytr-ping-guard.service)
for unit in "${units[@]}"; do
  fragment=$(systemctl show -p FragmentPath --value "$unit" 2>/dev/null || true)
  if [[ $unit == wg-quick@wg-hytr.service ]]; then
    if [[ -e /etc/wireguard/wg-hytr.conf || -L /etc/wireguard/wg-hytr.conf ]] || ip link show wg-hytr >/dev/null 2>&1; then
      protected_file /etc/hytr-link/wg.conf && protected_file /etc/wireguard/wg-hytr.conf &&
        cmp -s /etc/hytr-link/wg.conf /etc/wireguard/wg-hytr.conf || { echo "Не подтверждён интерфейс wg-hytr; удаление запрещено." >&2; exit 1; }
    fi
    continue
  fi
  path=/etc/systemd/system/$unit
  if [[ -n $fragment && $fragment != "$path" ]]; then echo "Сторонний unit: $fragment. Удаление запрещено." >&2; exit 1; fi
  if [[ -e $path || -L $path ]]; then
    protected_file "$path" || { echo "Не подтверждён unit $path." >&2; exit 1; }
    case $unit in
      sing-box.service|trusttunnel-client.service|trusttunnel.service|hytr-transport.service|tt-watchdog.service|tt-ru.service|hytr-cert.service)
        grep -Eq '^(ExecStart(Pre)?=\+?(/usr/local/sbin/hytr|/usr/local/bin/hytr-hysteria)( |$)|Description=.*\(hytr\)|Description=HYTR )' "$path" ||
          { echo "Не подтверждена принадлежность $path." >&2; exit 1; } ;;
      hytr-link-guard.service|hytr-ping-guard.service)
        grep -q '^Description=HYTR ' "$path" || { echo "Не подтверждена принадлежность $path." >&2; exit 1; } ;;
    esac
  fi
done
for path in /etc/tt /etc/hytr-link /etc/sing-box /opt/trusttunnel /opt/trusttunnel_client /usr/local/lib/tt /var/lib/tt /var/lib/sing-box /var/log/hytr /var/www/tt-decoy /var/www/tt-acme; do
  if [[ -L $path ]] || { [[ -d $path ]] && mountpoint -q -- "$path"; }; then
    echo "Неоднозначный каталог или точка монтирования: $path. Удаление запрещено." >&2; exit 1
  fi
done
}
validate_context
echo "HYTR: роль $role, режим $mode. Будут остановлены и удалены компоненты HYTR, сохранена резервная копия."
echo "Teleport, его сертификаты, TCP/80, TCP/443, общие пакеты и внешние ACME-хранилища сохраняются."
preview() {
  printf '\n=== План удаления HYTR ===\n'
  printf 'Роль: %s (%s); режим: %s\n' "$role" "$(if [[ $role == gateway ]]; then echo VPS-1; else echo VPS-2; fi)" "$mode"
  echo "Обнаруженные unit-файлы:"
  for unit in "${units[@]}"; do
    [[ -e /etc/systemd/system/$unit ]] && printf '  %s\n' "$unit" || true
  done
  echo "Сетевые записи (только принадлежащие HYTR):"
  for ledger in /etc/tt/hytr-firewall /etc/tt/hyt-firewall /etc/hytr-link/firewall; do
    if protected_file "$ledger"; then printf '  %s\n' "$ledger"; sed 's/^/    /' "$ledger"; fi
  done
  echo "Общие sysctl, DNS, OpenSSH, маршруты и сертификаты без доказанного владельца сохраняются."
  if [[ $role == gateway ]]; then
    echo "Приложение: sing-box, TrustTunnelClient, таймеры шлюза"
  else
    echo "Приложение: TrustTunnel, таймер сертификатов, nginx (если настроен HYTR)"
  fi
  if (( link_owned )); then echo "Транспорт: hytr-transport, wg-hytr, hytr-link-guard"; fi
  echo "Архив: /root/hytr-uninstall-*. Сохраняются Teleport, общие пакеты, TCP/80 и TCP/443."
  echo "Проверка завершена. Изменений нет."
}
if [[ ${1:-} == --check ]]; then preview; exit 0; fi
if [[ ${1:-} != --yes ]]; then
  read -r -p "Для подтверждения введите HYTR: " confirm
  [[ $confirm == HYTR ]] || { echo "Отменено."; exit 0; }
fi
exec 8>/run/hytr-link-setup.lock
flock -n 8 || { echo "Выполняется сопряжение; повторите позже." >&2; exit 1; }
exec 9>/run/hytr.lock
flock -n 9 || { echo "HYTR занят; повторите позже." >&2; exit 1; }
validate_context
backup=$(mktemp -d /root/hytr-uninstall-$(date +%Y%m%d-%H%M%S)-XXXXXX)
trap 'echo "Ошибка на строке $LINENO. Резервная копия: $backup" >&2' ERR
printf "Резервная копия: %s\n" "$backup"
paths=(/etc/hosts /run/hytr-tcp-original /etc/traefik/dynamic/hytr-website.yml /etc/traefik/consumers.d/hytr-ingress.json /etc/traefik/consumers.d/hytr-server.json /etc/traefik/hooks.d/hytr-ingress /etc/traefik/hooks.d/hytr-server /etc/tt /etc/hytr-link /etc/sing-box /etc/wireguard/wg-hytr.conf /etc/systemd/system /etc/firewalld /etc/ufw /etc/nftables.conf /etc/sysconfig/nftables.conf /etc/nftables /etc/nginx /opt/trusttunnel /opt/trusttunnel_client /usr/local/lib/tt /usr/local/sbin/hytr /usr/local/sbin/hyt /usr/local/sbin/tt /usr/local/bin/hytr-hysteria /usr/local/bin/sing-box /var/lib/tt /var/lib/sing-box /var/www/tt-decoy /var/www/tt-acme /var/log/tt.log /var/log/hytr)
existing=()
for p in "${paths[@]}"; do [[ ! -e $p && ! -L $p ]] || existing+=("${p#/}"); done
if ((${#existing[@]})); then tar -C / -czf "$backup/files.tar.gz" "${existing[@]}"; tar -tzf "$backup/files.tar.gz" >/dev/null; fi
if command -v nft >/dev/null; then nft list ruleset >"$backup/nftables.txt"; fi
for c in iptables-save ip6tables-save iptables-legacy-save ip6tables-legacy-save; do
  if command -v "$c" >/dev/null; then "$c" >"$backup/$c.txt" || echo "ВНИМАНИЕ: не удалось сохранить $c" >&2; fi
done
ss -lntup >"$backup/listeners.txt"
ip -4 rule show >"$backup/ip-rules.txt"
ip -6 rule show >"$backup/ip6-rules.txt"
ip -4 route show table all >"$backup/ip-routes.txt"
ip -6 route show table all >"$backup/ip6-routes.txt" || true

# Timers first, then application, then the private transport.
limitations=0
preserve() { echo "ВНИМАНИЕ: $*" >&2; limitations=1; }
for u in "${units[@]}"; do
  state=$(systemctl show -p LoadState --value "$u" 2>/dev/null || true)
  if [[ -n $state && $state != not-found ]]; then
    echo "Остановка: $u"
    systemctl stop "$u"
    systemctl disable "$u" 2>/dev/null || true
  fi
done
# Remove only the HYTR-owned TP gateway registrations, never the TP service.
if [[ $role == gateway ]]; then consumer=hytr-ingress; service=sing-box.service; cert_unit=hytr-cert.service
else consumer=hytr-server; service=trusttunnel.service; cert_unit=tt-cert.service; fi
reg=/etc/traefik/consumers.d/$consumer.json
hook=/etc/traefik/hooks.d/$consumer
if [[ -e $reg || -L $reg || -e $hook || -L $hook ]]; then
  if command -v tp-gateway-cert >/dev/null 2>&1 && protected_file /var/lib/tp-gateway/managed &&
     protected_file "$reg" && protected_file "$hook" &&
     cmp -s "$hook" <(printf '#!/bin/sh\nif systemctl is-active --quiet %s; then\n  systemctl start --no-block %s\nfi\n' "$service" "$cert_unit"); then
    tp-gateway-cert unregister "$consumer"
  else preserve "Регистрация/хук $consumer не подтверждены; сохранены."; fi
fi
if [[ $role == server && ( -e /etc/traefik/dynamic/hytr-website.yml || -L /etc/traefik/dynamic/hytr-website.yml ) ]]; then
  route=/etc/traefik/dynamic/hytr-website.yml
  domain=$(sed -n 's/^DECOY_DOMAIN="\([^"]*\)"$/\1/p' /etc/tt/tt.conf)
  [[ -n $domain ]] || domain=$(sed -n 's/^DOMAIN="\([^"]*\)"$/\1/p' /etc/tt/tt.conf)
  if protected_file "$route" && python3 -I - "$route" "$domain" <<'PY_ROUTE'
import json, sys
with open(sys.argv[1], encoding="utf-8") as stream:
    actual = json.load(stream)
q = chr(96)
expected = {"http": {"routers": {"hytr-website": {"rule": f"Host({q}{sys.argv[2].lower()}{q})",
    "entryPoints": ["websecure"], "service": "hytr-website", "priority": 1, "tls": {}}},
    "services": {"hytr-website": {"loadBalancer": {"servers": [{"url": "http://127.0.0.1:8008"}]}}}}}
sys.exit(actual != expected)
PY_ROUTE
  then rm -f "$route"; else preserve "Маршрут Traefik изменён или не подтверждён; сохранён."; fi
fi
# Only restore a byte-identical managed nginx configuration.
site_safe=1
if [[ $role == server && -f /etc/nginx/nginx.conf ]] && grep -q '^# Создано tt\.' /etc/nginx/nginx.conf; then
  if protected_file /usr/local/sbin/hytr &&
     [[ $(bash /usr/local/sbin/hytr version) == 'hytr 0.4.1' ]] &&
     bash /usr/local/sbin/hytr _uninstall-nginx-owned &&
     protected_file /etc/tt/nginx.conf.orig; then
    systemctl stop nginx
    systemctl disable nginx 2>/dev/null || true
    cp -a /etc/tt/nginx.conf.orig /etc/nginx/nginx.conf
    echo 'Исходная конфигурация nginx восстановлена; nginx оставлен остановленным.'
  else
    site_safe=0
    preserve "Изменённый или исторический nginx не остановлен; конфигурация и сайт сохранены."
  fi
elif [[ $role == server && -f /etc/nginx/nginx.conf ]] && grep -Fq '/var/www/tt-decoy' /etc/nginx/nginx.conf; then
  site_safe=0
  preserve "Сторонняя конфигурация nginx использует сайт; сайт сохранён."
fi
if [[ $role == server && -d /var/www/tt-decoy && $site_safe == 1 ]]; then
  if protected_file /var/lib/tt/decoy.stamp && protected_file /usr/local/lib/tt/tt.py; then
    read -r domain theme template extra </var/lib/tt/decoy.stamp
    if [[ -z ${extra:-} && -n ${domain:-} && -n ${theme:-} ]] &&
       python3 -I /usr/local/lib/tt/tt.py decoy-owned /var/www/tt-decoy "$domain" "$theme" "${template:-v1}"; then :
    else site_safe=0; preserve "Содержимое сайта не подтверждено; сохранено."; fi
  else site_safe=0; preserve "Нет подтверждённого шаблона сайта; содержимое сохранено."; fi
fi
# Delete owned firewall entries, protecting TCP/80 and TCP/443 used by TP.
fw() {
  local scope=$1 zone=$2 kind=$3 value=$4 rc
  local -a cmd
  if systemctl is-active --quiet firewalld; then
    cmd=(firewall-cmd --zone="$zone")
    [[ $scope != permanent ]] || cmd+=(--permanent)
  elif [[ $scope == permanent ]]; then
    command -v firewall-offline-cmd >/dev/null || return 1
    cmd=(firewall-offline-cmd --zone="$zone")
  else
    return 0
  fi
  if "${cmd[@]}" "--query-$kind=$value" >/dev/null; then
    "${cmd[@]}" "--remove-$kind=$value"
  else
    rc=$?; [[ $rc == 1 ]]
  fi
}
ufw_tags() {
  local tag=$1 n
  command -v ufw >/dev/null || return 1
  if ! LC_ALL=C ufw status | grep -q '^Status: active'; then
    echo 'UFW неактивен: сохранённые правила необходимо проверить вручную.' >&2
    return 1
  fi
  while read -r n; do
    [[ -z $n ]] || ufw --force delete "$n" || return 1
  done < <(LC_ALL=C ufw status numbered | awk -v t="$tag" 'index($0,"# " t)>0 && index($0,"# " t)==length($0)-length(t)-1 {sub(/^\[[[:space:]]*/,"");sub(/\].*/,"");print}' | sort -rn)
}
for ledger in /etc/tt/hytr-firewall /etc/tt/hyt-firewall; do
  [[ -f $ledger ]] || continue
  while read -r kind zone p extra; do
    [[ -n $kind ]] || continue
    [[ -z ${extra:-} && $p =~ ^[0-9]{1,5}/(tcp|udp)$ ]] || { echo "Некорректная запись: $ledger" >&2; exit 1; }
    case $p in 80/tcp|443/tcp) echo "Сохраняем $p для Teleport"; continue;; esac
    port=${p%/*}; proto=${p#*/}
    if [[ $proto == tcp ]]; then listeners=$(ss -H -ltn "sport = :$port"); else listeners=$(ss -H -lun "sport = :$port"); fi
    if [[ -n $listeners ]]; then preserve "Порт $p используется другой службой; правило сохранено."; continue; fi
    case $kind in
      firewalld-perm) [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]]; fw permanent "$zone" port "$p" ;;
      firewalld-runtime) [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]]; fw runtime "$zone" port "$p" ;;
      ufw) ufw_tags "hytr-${p//\//-}"; ufw_tags "hyt-${p//\//-}" ;;
      *) echo "Неизвестный тип записи: $kind" >&2; exit 1;;
    esac
  done <"$ledger"
done
if [[ -f /etc/hytr-link/firewall ]]; then
  while IFS='|' read -r scope zone rule; do
    [[ -n $scope ]] || continue
    [[ $scope == runtime || $scope == permanent ]]
    [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]]
    [[ $rule =~ ^rule\ family=\"ipv4\"\ source\ address=\"10\.77\.0\.1/32\"\ destination\ address=\"10\.77\.0\.2/32\"\ port\ port=\"[0-9]{1,5}\"\ protocol=\"(tcp|udp)\"\ accept$ ]]
    fw "$scope" "$zone" rich-rule "$rule"
  done </etc/hytr-link/firewall
fi
if command -v ufw >/dev/null && LC_ALL=C ufw status | grep -q '^Status: active'; then ufw_tags hytr-overlay; fi

if (( link_owned )) && ip link show wg-hytr >/dev/null 2>&1; then ip link delete wg-hytr; fi
if command -v nft >/dev/null; then
  nft list ruleset >/dev/null
  tables=('inet hytr_ping')
  if (( link_owned )); then tables+=('inet hytr_link'); fi
  if [[ $role == gateway ]]; then tables+=('inet hytr_guard' 'inet tt_guard' 'ip hytr_hop' 'ip6 hytr_hop'); fi
  if [[ $role == server && -e /etc/tt/egress.nft ]]; then tables+=('inet hytr_egress'); fi
  for spec in "${tables[@]}"; do
    read -r family table <<<"$spec"
    if nft list table "$family" "$table" >/dev/null 2>&1; then nft delete table "$family" "$table"; fi
  done
fi
for u in "${units[@]}"; do
  # Keep the distribution's generic wg-quick template and other instances.
  rm -f -- "/etc/systemd/system/$u"
done
if (( link_owned )); then
  rm -f /etc/systemd/system/wg-quick@wg-hytr.service.d/10-hytr.conf
  rmdir /etc/systemd/system/wg-quick@wg-hytr.service.d 2>/dev/null || true
  rm -f /etc/wireguard/wg-hytr.conf /usr/local/bin/hytr-hysteria
  rm -rf --one-file-system /etc/hytr-link
fi
# Restore only a TCP setting that HYTR changed during this boot.
if [[ -f /run/hytr-tcp-original && ! -L /run/hytr-tcp-original ]]; then
  read -r original </run/hytr-tcp-original
  if [[ $original =~ ^[a-zA-Z0-9_]+$ ]]; then
    if [[ $(sysctl -n net.ipv4.tcp_congestion_control) == bbr ]]; then
      if ! sysctl -w "net.ipv4.tcp_congestion_control=$original" || [[ $(sysctl -n net.ipv4.tcp_congestion_control) != "$original" ]]; then
        preserve "Исходный TCP-алгоритм не восстановлен; состояние сохранено в /run/hytr-tcp-original"
      else rm -f /run/hytr-tcp-original; fi
    else rm -f /run/hytr-tcp-original; fi
  else
    preserve "Некорректный файл исходного TCP-алгоритма; оставлен для проверки"
  fi
fi
echo "Общие /etc/hosts, swap, системные пакеты, DNS, OpenSSH и UDP sysctl без исходного журнала не откатываются вслепую."
rm -rf --one-file-system /etc/tt /usr/local/lib/tt /var/lib/tt
rm -f /usr/local/sbin/hytr
if [[ $role == gateway ]]; then
  rm -rf --one-file-system /etc/sing-box /opt/trusttunnel_client /var/lib/sing-box
  rm -f /usr/local/bin/sing-box
else
  rm -rf --one-file-system /opt/trusttunnel /var/www/tt-acme
  if (( site_safe )); then rm -rf --one-file-system /var/www/tt-decoy; fi
fi
rm -f /var/log/tt.log
# Old installation logs have already been archived.
rm -rf --one-file-system /var/log/hytr
systemctl daemon-reload
for u in "${units[@]}"; do systemctl reset-failed "$u" 2>/dev/null || true; done
printf '\n=== Остаточные слушающие порты (не завершаем чужие процессы) ===\n'
ss -lntup
printf '\n=== Остаточные таблицы nftables ===\n' 
if command -v nft >/dev/null; then nft list tables; fi
printf '\n=== Остаточные правила iptables, относящиеся к проекту ===\n'
for c in iptables-save ip6tables-save iptables-legacy-save ip6tables-legacy-save; do
  if command -v "$c" >/dev/null; then "$c" 2>/dev/null | grep -Ei 'hytr|hyt[-_]|trusttunnel|sing-box|wg-hytr|10\.77\.0\.[0-3]' || true; fi
done
printf '\n=== Проверка конфликтующих старых установок ===\n'
for p in /etc/rp /usr/local/sbin/rp /etc/tt-hy2 /usr/local/sbin/tt-hy2 /usr/local/sbin/tt-ovpn; do
  if [[ -e $p || -L $p ]]; then printf 'ВНИМАНИЕ: %s — требуется отдельная проверка владельца\n' "$p"; fi
done
printf '\n=== Маршруты и policy routing ===\n'
ip -4 rule show
ip -4 route show table all | grep -E 'wg-hytr|10\.77\.0\.' || true
printf '\n=== Возможные постоянные правила nftables ===\n'
for p in /etc/nftables.conf /etc/sysconfig/nftables.conf /etc/nftables; do
  if [[ -e $p ]]; then grep -rlE 'hytr_link|hytr_guard|hyt_guard|tt_guard|hytr_hop|hyt_hop|wg-hytr' "$p" 2>/dev/null || true; fi
done
printf '\n=== Teleport ===\n'
systemctl list-units --all 'teleport*' --no-pager
if (( limitations )); then
  printf '\nПодтверждённые компоненты удалены, но некоторые ресурсы сохранены из соображений безопасности. Архив: %s\n' "$backup"
  exit 3
fi
printf '\nУдаление HYTR завершено. Архив: %s\n' "$backup"
\n''hytr_uninstall_main "$@"' hytr-uninstall "$@"
}
protected_file() {
  local p=$1 bits
  [[ -f $p && ! -L $p && $(stat -c %u -- "$p") == 0 ]] || return 1
  bits=$(stat -c %a -- "$p") || return 1
  [[ $bits =~ ^[0-7]{3,4}$ ]] && (( (8#$bits & 8#022) == 0 ))
}
archive_owned() {
  local p=$1
  protected_file "$p/files.tar.gz" &&
    tar -tzf "$p/files.tar.gz" >/dev/null &&
    tar -xOzf "$p/files.tar.gz" etc/tt/tt.conf 2>/dev/null | grep -Fx 'EDITION="hytr"' >/dev/null
}
# Backup maintenance is available even after HYTR has been removed.
prune_backups() (
  exec 8>/run/hytr-link-setup.lock
  flock -n 8 || { echo "Выполняется сопряжение; повторите позже." >&2; return 1; }
  exec 9>/run/hytr.lock
  flock -n 9 || { echo "HYTR занят; повторите позже." >&2; return 1; }
  local p name stamp latest confirm item
  local -a candidates=() ordered=()
  while IFS= read -r -d '' p; do
    name=${p##*/}
    [[ $name =~ ^hytr-(uninstall|cleanup)-([0-9]{8}-[0-9]{6})-[A-Za-z0-9]{6}$ ]] || continue
    stamp=${BASH_REMATCH[2]}
    if [[ -L $p || ! -d $p || $(stat -c %u -- "$p") != 0 || ! -f $p/files.tar.gz || -L $p/files.tar.gz ]] || mountpoint -q -- "$p"; then
      echo "Пропущено (не подтверждён архив HYTR): $p"
      continue
    fi
    candidates+=("$stamp $p")
  done < <(find /root -mindepth 1 -maxdepth 1 -type d -name 'hytr-*' -print0)
  if (( ${#candidates[@]} < 2 )); then echo "Старых подтверждённых резервных копий нет."; return 0; fi
  mapfile -t ordered < <(printf '%s\n' "${candidates[@]}" | LC_ALL=C sort -r)
  latest=${ordered[0]#* }
  if ! tar -tzf "$latest/files.tar.gz" >/dev/null; then
    echo "Последний архив не прошёл проверку. Ничего не удалено." >&2; return 1
  fi
  echo "Сохраняется: $latest"
  echo "К удалению (только резервные копии HYTR):"
  for item in "${ordered[@]:1}"; do printf '  %s\n' "${item#* }"; done
  IFS= read -r -p "Для удаления старых копий введите PRUNE: " confirm || return 0
  [[ $confirm == PRUNE ]] || { echo "Отменено."; return 0; }
  [[ -d $latest && ! -L $latest && -f $latest/files.tar.gz && ! -L $latest/files.tar.gz ]] && tar -tzf "$latest/files.tar.gz" >/dev/null || return 1
  for item in "${ordered[@]:1}"; do
    p=${item#* }
    [[ -d $p && ! -L $p && $(stat -c %u -- "$p") == 0 && -f $p/files.tar.gz && ! -L $p/files.tar.gz ]] || return 1
    if mountpoint -q -- "$p"; then echo "Пропущена точка монтирования: $p"; continue; fi
    rm -rf --one-file-system -- "$p" || return 1
    [[ ! -e $p ]] || { echo "Не удалось полностью удалить: $p" >&2; return 1; }
    echo "Удалено: $p"
  done
  echo "Очистка завершена. Последний архив сохранён."
)
if [[ ${1:-} == "" ]]; then
  [[ -t 0 ]] || { echo "Для неинтерактивного удаления укажите --yes." >&2; exit 2; }
  while :; do
    printf '\n=== HYTR — обслуживание и удаление ===\n1. Проверка и план (без изменений)\n2. Удалить HYTR с резервным копированием\n3. Удалить старые резервные копии (сохранить последнюю)\n0. Выход\n'
    IFS= read -r -p "Выберите пункт: " choice || exit 0
    case $choice in
      1) bash "$0" --check || true ;;
      # A separate Bash process retains strict error handling and releases
      # both flock descriptors before returning to backup maintenance.
      2) bash "$0" --interactive-remove || echo "Удаление не завершено; проверьте сообщения выше." >&2 ;;
      3) prune_backups || echo "Очистка не завершена; проверьте сообщения выше." >&2 ;;
      0|q|Q|"") echo "Отменено."; exit 0 ;;
      *) echo "Неизвестный пункт." ;;
    esac
  done
fi
for p in /etc/rp /usr/local/sbin/rp /etc/tt-hy2 /usr/local/sbin/tt-hy2 /usr/local/sbin/tt-ovpn /usr/local/sbin/hyt /usr/local/sbin/tt; do
  if [[ -e $p || -L $p ]]; then echo "Обнаружена другая установка: $p. Удаление запрещено." >&2; exit 1; fi
done
[[ -f /etc/tt/tt.conf && ! -L /etc/tt/tt.conf ]] && grep -Fxq 'EDITION="hytr"' /etc/tt/tt.conf || { echo "Не удалось подтвердить принадлежность конфигурации HYTR. Ничего не удалено." >&2; exit 1; }
role=$(sed -n 's/^ROLE="\(gateway\|server\)"$/\1/p' /etc/tt/tt.conf)
mode=$(sed -n 's/^LINK_MODE="\([^"]*\)"$/\1/p' /etc/tt/tt.conf)
link_owned=0
case $mode in
  ""|direct-tt) mode=direct-tt ;;
  direct-hy2|reverse-hy2) link_owned=1 ;;
  *) echo "Неизвестный режим HYTR; удаление запрещено." >&2; exit 1 ;;
esac
if (( ! link_owned )) && [[ -e /etc/hytr-link ]]; then
  echo "Прямой режим, но найдена конфигурация отдельного транспорта. Требуется ручная проверка." >&2; exit 1
fi
case $role in
  gateway) foreign=(/opt/trusttunnel /etc/systemd/system/trusttunnel.service) ;;
  server) foreign=(/opt/trusttunnel_client /etc/sing-box/config.json /etc/systemd/system/sing-box.service /usr/local/bin/sing-box) ;;
  *) echo "Некорректная роль HYTR; ничего не удалено." >&2; exit 1 ;;
esac
for p in "${foreign[@]}"; do
  if [[ -e $p || -L $p ]]; then echo "Неожиданный компонент другой роли: $p. Требуется ручная проверка." >&2; exit 1; fi
done
if [[ -f /etc/nginx/nginx.conf ]] && grep -q '^# Создано tt\.' /etc/nginx/nginx.conf && [[ ! -f /etc/tt/nginx.conf.orig ]]; then
  echo "Отсутствует исходная конфигурация nginx. Удаление остановлено до её восстановления." >&2; exit 1
fi
echo "HYTR: роль $role, режим $mode. Будут остановлены и удалены компоненты HYTR, сохранена резервная копия."
echo "Teleport, его сертификаты, TCP/80, TCP/443, общие пакеты и внешние ACME-хранилища сохраняются."
preview() {
  printf '\n=== План удаления HYTR ===\n'
  printf 'Роль: %s; режим: %s\n' "$role" "$mode"
  if [[ $role == gateway ]]; then
    echo "Приложение: sing-box, TrustTunnelClient, таймеры шлюза"
  else
    echo "Приложение: TrustTunnel, таймер сертификатов, nginx (если настроен HYTR)"
  fi
  if (( link_owned )); then echo "Транспорт: hytr-transport, wg-hytr, hytr-link-guard"; fi
  echo "Архив: /root/hytr-uninstall-*. Сохраняются Teleport, общие пакеты, TCP/80 и TCP/443."
  echo "Проверка завершена. Изменений нет."
}
if [[ ${1:-} == --check ]]; then preview; exit 0; fi
if [[ ${1:-} != --yes ]]; then
  read -r -p "Для подтверждения введите HYTR: " confirm
  [[ $confirm == HYTR ]] || { echo "Отменено."; exit 0; }
fi
exec 8>/run/hytr-link-setup.lock
flock -n 8 || { echo "Выполняется сопряжение; повторите позже." >&2; exit 1; }
exec 9>/run/hytr.lock
flock -n 9 || { echo "HYTR занят; повторите позже." >&2; exit 1; }
backup=$(mktemp -d /root/hytr-uninstall-$(date +%Y%m%d-%H%M%S)-XXXXXX)
trap 'echo "Ошибка на строке $LINENO. Резервная копия: $backup" >&2' ERR
printf "Резервная копия: %s\n" "$backup"
paths=(/etc/tt /etc/hytr-link /etc/sing-box /etc/wireguard/wg-hytr.conf /etc/systemd/system /etc/firewalld /etc/ufw /etc/nftables.conf /etc/sysconfig/nftables.conf /etc/nftables /etc/nginx /opt/trusttunnel /opt/trusttunnel_client /usr/local/lib/tt /usr/local/sbin/hytr /usr/local/sbin/hyt /usr/local/sbin/tt /usr/local/bin/hytr-hysteria /usr/local/bin/sing-box /var/lib/tt /var/lib/sing-box /var/www/tt-decoy /var/www/tt-acme /var/log/tt.log /var/log/hytr)
existing=()
for p in "${paths[@]}"; do [[ ! -e $p && ! -L $p ]] || existing+=("${p#/}"); done
if ((${#existing[@]})); then tar -C / -czf "$backup/files.tar.gz" "${existing[@]}"; tar -tzf "$backup/files.tar.gz" >/dev/null; fi
if command -v nft >/dev/null; then nft list ruleset >"$backup/nftables.txt"; fi
for c in iptables-save ip6tables-save iptables-legacy-save ip6tables-legacy-save; do
  if command -v "$c" >/dev/null; then "$c" >"$backup/$c.txt" || echo "ВНИМАНИЕ: не удалось сохранить $c" >&2; fi
done
ss -lntup >"$backup/listeners.txt"
ip -4 rule show >"$backup/ip-rules.txt"
ip -4 route show table all >"$backup/ip-routes.txt"
ip -6 route show table all >"$backup/ip6-routes.txt" || true

# Timers first, then application, then the private transport.
if [[ $role == gateway ]]; then
  units=(tt-watchdog.timer tt-ru.timer hytr-cert.timer tt-watchdog.service tt-ru.service hytr-cert.service sing-box.service trusttunnel-client.service)
else
  units=(tt-cert.timer tt-cert.service trusttunnel.service)
fi
if (( link_owned )); then
  units+=(hytr-transport.service wg-quick@wg-hytr.service hytr-link-guard.service)
fi
units+=(hytr-ping-guard.service)
for u in "${units[@]}"; do
  state=$(systemctl show -p LoadState --value "$u" 2>/dev/null || true)
  if [[ -n $state && $state != not-found ]]; then
    echo "Остановка: $u"
    systemctl stop "$u"
    systemctl disable "$u" 2>/dev/null || true
  fi
done
# Remove only the HYTR-owned TP gateway registrations, never the TP service.
if command -v tp-gateway-cert >/dev/null 2>&1 && [[ -f /var/lib/tp-gateway/managed ]]; then
  for consumer in hytr-ingress hytr-server; do
    if [[ -f /etc/traefik/consumers.d/$consumer.json ]]; then
      tp-gateway-cert unregister "$consumer"
    fi
  done
  rm -f /etc/traefik/dynamic/hytr-website.yml
fi
# Only stop nginx if its main configuration was generated by this project.
if [[ -f /etc/nginx/nginx.conf ]] && grep -q '^# Создано tt\.' /etc/nginx/nginx.conf; then
  systemctl stop nginx
  systemctl disable nginx 2>/dev/null || true
  if [[ -f /etc/tt/nginx.conf.orig ]]; then
    cp -a /etc/tt/nginx.conf.orig /etc/nginx/nginx.conf
    echo 'Исходная конфигурация nginx восстановлена; nginx оставлен остановленным.'
  else
    echo 'ВНИМАНИЕ: исходной конфигурации nginx нет; текущая сохранена для новой установки.'
  fi
fi
# Delete owned firewall entries, protecting TCP/80 and TCP/443 used by TP.
fw() {
  local scope=$1 zone=$2 kind=$3 value=$4 rc
  local -a cmd
  if systemctl is-active --quiet firewalld; then
    cmd=(firewall-cmd --zone="$zone")
    [[ $scope != permanent ]] || cmd+=(--permanent)
  elif [[ $scope == permanent ]]; then
    command -v firewall-offline-cmd >/dev/null || return 1
    cmd=(firewall-offline-cmd --zone="$zone")
  else
    return 0
  fi
  if "${cmd[@]}" "--query-$kind=$value" >/dev/null; then
    "${cmd[@]}" "--remove-$kind=$value"
  else
    rc=$?; [[ $rc == 1 ]]
  fi
}
ufw_tags() {
  local tag=$1 n
  command -v ufw >/dev/null || return 1
  if ! LC_ALL=C ufw status | grep -q '^Status: active'; then
    echo 'UFW неактивен: сохранённые правила необходимо проверить вручную.' >&2
    return 1
  fi
  while read -r n; do
    [[ -z $n ]] || ufw --force delete "$n" || return 1
  done < <(LC_ALL=C ufw status numbered | awk -v t="$tag" 'index($0,"# " t)>0 && index($0,"# " t)==length($0)-length(t)-1 {sub(/^\[[[:space:]]*/,"");sub(/\].*/,"");print}' | sort -rn)
}
for ledger in /etc/tt/hytr-firewall /etc/tt/hyt-firewall; do
  [[ -f $ledger ]] || continue
  while read -r kind zone p extra; do
    [[ -n $kind ]] || continue
    [[ -z ${extra:-} && $p =~ ^[0-9]{1,5}/(tcp|udp)$ ]] || { echo "Некорректная запись: $ledger" >&2; exit 1; }
    case $p in 80/tcp|443/tcp) echo "Сохраняем $p для Teleport"; continue;; esac
    case $kind in
      firewalld-perm) [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]]; fw permanent "$zone" port "$p" ;;
      firewalld-runtime) [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]]; fw runtime "$zone" port "$p" ;;
      ufw) ufw_tags "hytr-${p//\//-}"; ufw_tags "hyt-${p//\//-}" ;;
      *) echo "Неизвестный тип записи: $kind" >&2; exit 1;;
    esac
  done <"$ledger"
done
if [[ -f /etc/hytr-link/firewall ]]; then
  while IFS='|' read -r scope zone rule; do
    [[ -n $scope ]] || continue
    [[ $scope == runtime || $scope == permanent ]]
    [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]]
    [[ $rule =~ ^rule\ family=\"ipv4\"\ source\ address=\"10\.77\.0\.1/32\"\ destination\ address=\"10\.77\.0\.2/32\"\ port\ port=\"[0-9]{1,5}\"\ protocol=\"(tcp|udp)\"\ accept$ ]]
    fw "$scope" "$zone" rich-rule "$rule"
  done </etc/hytr-link/firewall
fi
if command -v ufw >/dev/null && LC_ALL=C ufw status | grep -q '^Status: active'; then ufw_tags hytr-overlay; fi

if (( link_owned )) && ip link show wg-hytr >/dev/null 2>&1; then ip link delete wg-hytr; fi
if command -v nft >/dev/null; then
  nft list ruleset >/dev/null
  tables=('inet hytr_ping')
  if (( link_owned )); then tables+=('inet hytr_link'); fi
  if [[ $role == gateway ]]; then tables+=('inet hytr_guard' 'inet tt_guard' 'ip hytr_hop' 'ip6 hytr_hop'); fi
  if [[ $role == server && -e /etc/tt/egress.nft ]]; then tables+=('inet hytr_egress'); fi
  for spec in "${tables[@]}"; do
    read -r family table <<<"$spec"
    if nft list table "$family" "$table" >/dev/null 2>&1; then nft delete table "$family" "$table"; fi
  done
fi
for u in "${units[@]}"; do
  # Keep the distribution's generic wg-quick template and other instances.
  rm -f -- "/etc/systemd/system/$u"
done
if (( link_owned )); then
  rm -f /etc/systemd/system/wg-quick@wg-hytr.service.d/10-hytr.conf
  rmdir /etc/systemd/system/wg-quick@wg-hytr.service.d 2>/dev/null || true
  rm -f /etc/wireguard/wg-hytr.conf /usr/local/bin/hytr-hysteria
  rm -rf /etc/hytr-link
fi
# Restore only a TCP setting that HYTR changed during this boot.
if [[ -f /run/hytr-tcp-original && ! -L /run/hytr-tcp-original ]]; then
  read -r original </run/hytr-tcp-original
  if [[ $original =~ ^[a-zA-Z0-9_]+$ ]]; then
    if [[ $(sysctl -n net.ipv4.tcp_congestion_control) == bbr ]]; then
      if ! sysctl -w "net.ipv4.tcp_congestion_control=$original" || [[ $(sysctl -n net.ipv4.tcp_congestion_control) != "$original" ]]; then
        echo "ВНИМАНИЕ: исходный TCP-алгоритм не восстановлен; состояние сохранено в /run/hytr-tcp-original" >&2
      else rm -f /run/hytr-tcp-original; fi
    else rm -f /run/hytr-tcp-original; fi
  else
    echo "ВНИМАНИЕ: некорректный файл исходного TCP-алгоритма; оставлен для проверки" >&2
  fi
fi
rm -rf /etc/tt /usr/local/lib/tt /var/lib/tt
rm -f /usr/local/sbin/hytr
if [[ $role == gateway ]]; then
  rm -rf /etc/sing-box /opt/trusttunnel_client /var/lib/sing-box
  rm -f /usr/local/bin/sing-box
else
  rm -rf /opt/trusttunnel /var/www/tt-decoy /var/www/tt-acme
fi
rm -f /var/log/tt.log
# Old installation logs have already been archived.
rm -rf /var/log/hytr
systemctl daemon-reload
for u in "${units[@]}"; do systemctl reset-failed "$u" 2>/dev/null || true; done
printf '\n=== Остаточные слушающие порты (не завершаем чужие процессы) ===\n'
ss -lntup
printf '\n=== Остаточные таблицы nftables ===\n' 
if command -v nft >/dev/null; then nft list tables; fi
printf '\n=== Остаточные правила iptables, относящиеся к проекту ===\n'
for c in iptables-save ip6tables-save iptables-legacy-save ip6tables-legacy-save; do
  if command -v "$c" >/dev/null; then "$c" 2>/dev/null | grep -Ei 'hytr|hyt[-_]|trusttunnel|sing-box|wg-hytr|10\.77\.0\.[0-3]' || true; fi
done
printf '\n=== Проверка конфликтующих старых установок ===\n'
for p in /etc/rp /usr/local/sbin/rp /etc/tt-hy2 /usr/local/sbin/tt-hy2 /usr/local/sbin/tt-ovpn; do
  if [[ -e $p || -L $p ]]; then printf 'ВНИМАНИЕ: %s — требуется отдельная проверка владельца\n' "$p"; fi
done
printf '\n=== Маршруты и policy routing ===\n'
ip -4 rule show
ip -4 route show table all | grep -E 'wg-hytr|10\.77\.0\.' || true
printf '\n=== Возможные постоянные правила nftables ===\n'
for p in /etc/nftables.conf /etc/sysconfig/nftables.conf /etc/nftables; do
  if [[ -e $p ]]; then grep -rlE 'hytr_link|hytr_guard|hyt_guard|tt_guard|hytr_hop|hyt_hop|wg-hytr' "$p" 2>/dev/null || true; fi
done
printf '\n=== Teleport ===\n'
systemctl list-units --all 'teleport*' --no-pager
printf '\nУдаление HYTR завершено. Архив: %s\n' "$backup"
)
hytr_uninstall_main "$@"
