# HYTR performance diagnostics and bounded UDP socket tuning.
# Raise runtime floors only. Do not reduce existing larger values or rewrite
# the host's sysctl configuration. New sockets use the updated limits.
hytr_udp_buffers() {
  local name target value applied max
  for name in net.core.rmem_max net.core.wmem_max net.core.rmem_default; do
    target=16777216
    if [[ $name == net.core.rmem_default ]]; then
      target=1048576
      max=$(sysctl -n net.core.rmem_max 2>/dev/null) || max=
      if [[ ! $max =~ ^[0-9]{1,10}$ ]] || (( 10#$max < target )); then
        warn "$name: не увеличен, недостаточный rmem_max"; continue
      fi
    fi
    if ! value=$(sysctl -n "$name" 2>/dev/null) || [[ ! $value =~ ^[0-9]{1,10}$ ]]; then
      warn "$name: невозможно прочитать текущее значение"; continue
    fi
    if (( 10#$value >= target )); then
      note "$name: $value (сохранено)"; continue
    fi
    if sysctl -w "$name=$target" >/dev/null 2>&1 && applied=$(sysctl -n "$name" 2>/dev/null) && [[ $applied =~ ^[0-9]{1,10}$ ]] && (( 10#$applied >= target )); then
      ok "$name: $value → $applied"
    else
      warn "$name: не удалось подтвердить увеличение $value → $target; запуск транспорта продолжается"
    fi
  done
  return 0
}

hytr_perf() {
  local name value
  section "Сеть и производительность" "Роль: $(role); режим: $(cf LINK_MODE direct-tt)"
  for name in net.core.rmem_max net.core.wmem_max net.core.rmem_default net.core.wmem_default net.ipv4.tcp_congestion_control net.core.default_qdisc; do
    value=$(sysctl -n "$name" 2>/dev/null) || value=недоступно
    kv "$name" "$value"
    if [[ $name == net.core.*mem_max && $value =~ ^[0-9]+$ ]] && (( value < 16777216 )); then
      note "Лимит ниже 16 МиБ (ориентир документации Hysteria2); проверьте журнал транспорта."
    fi
  done
  section "UDP: накопленные счётчики ядра"
  if [[ -r /proc/net/snmp ]]; then
    awk '$1=="Udp:" {if(!seen++){for(i=2;i<=NF;i++) k[i]=$i} else {for(i=2;i<=NF;i++) if(k[i] ~ /^(InDatagrams|OutDatagrams|InErrors|RcvbufErrors|SndbufErrors|NoPorts)$/) printf "  %s: %s\n", k[i], $i}}' /proc/net/snmp
  fi
  note "Снимите показания до и после теста; важен прирост ошибок, а не абсолютное число."
  if command -v ip >/dev/null; then
    section "Интерфейсы и MTU"
    ip -br link
    if hytr_is_link; then ip -s link show wg-hytr || true; fi
  fi
  if command -v ss >/dev/null; then
    section "Фактические UDP-буферы и потери сокетов HYTR"
    ss -ulnpm | awk '/users:.*"(sing-box|hytr-hysteria)"/ {print; found=1; next} found {if ($0 ~ /skmem:/) print; found=0}' || true
  fi
  section "TCP TrustTunnel: активные сокеты"
  local p
  p=$(cf LINK_TT_PORT "$(cf PORT 443)")
  if [[ $p =~ ^[0-9]+$ ]]; then ss -tin state established "( sport = :$p or dport = :$p )" || true; fi
  hytr_ping_status || true
  note "hytr speedtest — загрузка через туннель и напрямую (без участка клиент → VPS-1)."
  note "Настройки системы не изменены."
}

hytr_speed_sample() {
  local label=$1 url=$2 data rc=0 bytes rate code ttfb total extra
  shift 2
  data=$(LC_ALL=C curl -q -4 -fsS --proto "=https" --connect-timeout 10 --max-time 60 "$@" -o /dev/null -w "%{size_download} %{speed_download} %{http_code} %{time_starttransfer} %{time_total}" "$url") || rc=$?
  read -r bytes rate code ttfb total extra <<<"$data"
  if [[ ${bytes:-} =~ ^[0-9]+([.][0-9]+)?$ && ${rate:-} =~ ^[0-9]+([.][0-9]+)?$ && ${code:-} =~ ^[0-9]{3}$ && ${ttfb:-} =~ ^[0-9]+([.][0-9]+)?$ && ${total:-} =~ ^[0-9]+([.][0-9]+)?$ && -z ${extra:-} ]]; then
    LC_ALL=C awk -v label="$label" -v n="$bytes" -v r="$rate" -v http="$code" -v t="$ttfb" -v all="$total" 'BEGIN{printf "%s: %.2f Мбит/с; %.0f байт; HTTP %s; TTFB %.3f с; всего %.3f с\n",label,r*8/1000000,n,http,t,all}'
  else
    warn "$label: нет корректного результата измерения."
    return 1
  fi
  if (( rc != 0 )) || [[ $code != 200 ]] || ! LC_ALL=C awk -v n="$bytes" 'BEGIN{exit (n==25000000?0:1)}'; then
    warn "$label: неполный или неуспешный тест (curl: $rc). Не сравнивайте как завершённое измерение."
    return 1
  fi
}

hy_speedtest() {
  local url=https://speed.cloudflare.com/__down?bytes=25000000 rc=0
  section "Тест загрузки" "25 МБ на измерение; IPv4; одинаковый URL; до 60 секунд на запрос."
  if [[ $(role) == gateway ]]; then
    hytr_speed_sample "Через зарубежный выход" "$url" --noproxy "" -x "socks5h://127.0.0.1:$TEST_PORT" || rc=1
  fi
  hytr_speed_sample "Прямой выход этого VPS" "$url" --noproxy "*" || rc=1
  note "Это HTTP-загрузка с VPS, не тест всей цепочки от телефона. Anycast/CDN может выбрать разные площадки."
  return "$rc"
}

# Only the linked exit defaults to BBR. The setting is global to NEW TCP
# sockets, not to QUIC. Preserve the boot-local original value for rollback.
HYTR_TCP_ORIGINAL=/run/hytr-tcp-original
hytr_tcp_restore() {
  local original current
  [[ -f $HYTR_TCP_ORIGINAL && ! -L $HYTR_TCP_ORIGINAL ]] || return 0
  read -r original <"$HYTR_TCP_ORIGINAL" || return 1
  [[ $original =~ ^[a-zA-Z0-9_]+$ ]] || return 1
  current=$(sysctl -n net.ipv4.tcp_congestion_control) || return 1
  if [[ $current == bbr ]]; then
    sysctl -w "net.ipv4.tcp_congestion_control=$original" >/dev/null || return 1
    [[ $(sysctl -n net.ipv4.tcp_congestion_control) == "$original" ]] || return 1
  fi
  rm -f -- "$HYTR_TCP_ORIGINAL"
}
hytr_tcp_tune() {
  local current mode
  mode=$(cf HYTR_TCP_MODE "$(if hytr_is_link && [[ $(role) == server ]]; then echo bbr; else echo system; fi)")
  if [[ $mode == system ]]; then hytr_tcp_restore || warn "Не удалось восстановить исходный TCP-алгоритм"; return 0; fi
  [[ $mode == bbr ]] || { warn "Некорректный режим TCP: $mode"; return 0; }
  current=$(sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null) || { warn "TCP sysctl недоступен"; return 0; }
  [[ $current != bbr ]] || return 0
  [[ $current =~ ^[a-zA-Z0-9_]+$ ]] || return 0
  if ! sysctl -n net.ipv4.tcp_available_congestion_control | grep -qw bbr; then modprobe tcp_bbr >/dev/null 2>&1 || true; fi
  if ! sysctl -n net.ipv4.tcp_available_congestion_control | grep -qw bbr; then warn "BBR недоступен; сохранён $current"; return 0; fi
  if [[ ! -e $HYTR_TCP_ORIGINAL ]]; then
    (umask 077; set -o noclobber; printf '%s\n' "$current" >"$HYTR_TCP_ORIGINAL") || { warn "Не удалось сохранить исходный TCP-алгоритм"; return 0; }
  fi
  if sysctl -w net.ipv4.tcp_congestion_control=bbr >/dev/null 2>&1 && [[ $(sysctl -n net.ipv4.tcp_congestion_control) == bbr ]]; then
    ok "TCP: $current → BBR"
  else
    warn "BBR не применён; запуск службы продолжается"
  fi
  return 0
}
hytr_tcp_mode() {
  local mode=$1 old
  [[ $(role) == server ]] || { warn "Настройка TCP доступна на VPS-2"; return 1; }
  [[ $mode == bbr || $mode == system ]] || return 1
  old=$(cf HYTR_TCP_MODE "$(if hytr_is_link; then echo bbr; else echo system; fi)")
  conf_set HYTR_TCP_MODE "$mode" || return 1
  if systemctl is-active --quiet trusttunnel; then
    if ! systemctl restart trusttunnel || ! unit_up trusttunnel 10; then
      conf_set HYTR_TCP_MODE "$old" && systemctl restart trusttunnel || warn "Откат TCP не подтверждён"
      return 1
    fi
  else
    hytr_tcp_tune
  fi
  kv "Выбранный режим" "$mode"
  kv "Текущий TCP" "$(sysctl -n net.ipv4.tcp_congestion_control)"
}
# Opt-in public echo control. Dedicated nft table, no ICMP error/PMTUD
# rules, no changes to firewalld/UFW or private WireGuard.
hytr_ping_status() {
  local unit=/etc/systemd/system/hytr-ping-guard.service
  if [[ -f $unit ]]; then
    kv "Публичный Echo Request" "ограничение настроено"
    nft list table inet hytr_ping || return 1
  else note "HYTR не ограничивает Echo Request; действует системный firewall."; fi
}
hytr_ping_set() {
  local mode=$1 iface=${2:-} nftbin unit=/etc/systemd/system/hytr-ping-guard.service rule="$ETC/public-ping.nft" tmp
  nftbin=$(command -v nft) || { warn "nftables недоступен"; return 1; }
  if [[ $mode == on ]]; then
    if [[ -f $unit ]]; then systemctl disable --now hytr-ping-guard.service || return 1; fi
    if nft list table inet hytr_ping >/dev/null 2>&1; then nft delete table inet hytr_ping || return 1; fi
    rm -f -- "$rule" "$unit"
    systemctl daemon-reload
    note "Ограничение HYTR снято; остальные firewall-правила сохранены."
    return
  fi
  [[ $mode == off ]] || return 1
  if [[ -z $iface ]]; then
    iface=$(ip -4 route show default | awk '{for(i=1;i<NF;i++)if($i=="dev")print $(i+1)}' | sort -u)
  fi
  [[ $iface =~ ^[a-zA-Z0-9_.:-]{1,15}$ && $iface != lo && $iface != wg-hytr ]] && ip link show dev "$iface" >/dev/null || { warn "Укажите публичный интерфейс явно: hytr ping off ИНТЕРФЕЙС"; return 1; }
  # Changing interface requires explicit removal first; avoid partial replacement.
  if [[ -e $unit || -e $rule ]] || nft list table inet hytr_ping >/dev/null 2>&1; then
    warn "Ограничение уже существует. Сначала hytr ping on, затем hytr ping off ИНТЕРФЕЙС."
    return 1
  fi
  tmp=$(mktemp -d) || return 1
  cat >"$tmp/rules" <<EOF
table inet hytr_ping
flush table inet hytr_ping
table inet hytr_ping {
  chain input {
    type filter hook input priority -10; policy accept;
    iifname "$iface" icmp type echo-request counter drop
    iifname "$iface" icmpv6 type echo-request counter drop
  }
}
EOF
  cat >"$tmp/unit" <<EOF
[Unit]
Description=HYTR public ICMP echo policy
Wants=network-online.target
After=network-online.target firewalld.service ufw.service
[Service]
Type=oneshot
ExecStart=$nftbin -f $rule
ExecStop=-$nftbin delete table inet hytr_ping
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
  if ! nft -c -f "$tmp/rules" || ! install -m 600 "$tmp/rules" "$rule" || ! install -m 644 "$tmp/unit" "$unit" ||
     ! systemctl daemon-reload || ! systemctl enable --now hytr-ping-guard.service; then
    systemctl disable --now hytr-ping-guard.service >/dev/null 2>&1 || true
    if nft list table inet hytr_ping >/dev/null 2>&1; then nft delete table inet hytr_ping || true; fi
    rm -f -- "$rule" "$unit"; systemctl daemon-reload || true
    rm -rf -- "$tmp"; return 1
  fi
  rm -rf -- "$tmp"
  ok "Ограничены только Echo Request на $iface. PMTUD не изменён."
}
hytr_network_menu() {
  local c
  while :; do
    banner "Сеть и производительность" ""
    mi 1 "Диагностика сети и TCP"
    mi 2 "Состояние публичного ping"
    mi 3 "Ограничить публичный ping"
    mi 4 "Снять ограничение публичного ping"
    if [[ $(role) == server ]]; then
      mi 5 "BBR (перезапуск TrustTunnel)"
      mi 6 "Исходный алгоритм TCP (перезапуск)"
      mi 7 "IP для выхода пользователей" "$(cf EGRESS_IP 'основной IP')"
    fi
    mi 0 "Назад"; mpick c
    case $c in
      0|q|Q|"") return 0;;
      1) "$BIN" perf;; 2) "$BIN" ping status;;
      3) yesno "Ограничить входящие Echo Request на публичном интерфейсе?" n && "$BIN" ping off;;
      4) "$BIN" ping on;;
      5) [[ $(role) == server ]] && yesno "Перезапустить TrustTunnel с BBR?" n && "$BIN" tcp bbr;;
      6) [[ $(role) == server ]] && yesno "Вернуть системный алгоритм и перезапустить TrustTunnel?" n && "$BIN" tcp system;;
      7) [[ $(role) == server ]] && "$BIN" egress menu;;
      *) warn "Неизвестный пункт";;
    esac
    pause
  done
}
