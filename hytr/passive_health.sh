# shellcheck shell=bash
# PHM is opt-in. No VPN configuration is changed.
hytr_phm_period() {
  local p=300
  if [[ -r $ETC/phm-period ]]; then read -r p <"$ETC/phm-period" || return 1; fi
  [[ $p == 120 || $p == 300 ]] || { err "Некорректный период PHM"; return 1; }
  printf '%s\n' "$p"
}
hytr_phm_run() {
  local period
  period=$(hytr_phm_period) || return 1
  python3 -I -c "$(hytr_phm_python)" "$(role)" "$(cf LINK_MODE direct-tt)" "$period" "$1"
}
hytr_phm_description() {
  if [[ $1 == hytr-phm-hub.service ]]; then echo "HYTR Central Health Monitor (hub)"
  else echo "HYTR Passive Health Monitor (${1##*.})"; fi
}
hytr_phm_owned_units() {
  local unit path fragment
  for unit in hytr-phm.service hytr-phm.timer hytr-phm-hub.service; do
    path=/etc/systemd/system/$unit
    fragment=$(systemctl show -p FragmentPath --value "$unit" 2>/dev/null || true)
    [[ -z $fragment || $fragment == "$path" ]] || { err "Сторонний unit: $fragment"; return 1; }
    if [[ -e $path || -L $path ]]; then
      [[ -f $path && ! -L $path && $(stat -c '%u:%a' "$path") == 0:644 ]] &&
        grep -qx "Description=$(hytr_phm_description "$unit")" "$path" ||
        { err "Не подтверждён unit $path"; return 1; }
    fi
  done
}
hytr_phm_install_units() {
  local period=$1 minutes=$(( $1 / 60 )) d unit
  [[ $period == 120 || $period == 300 ]] || return 1
  hytr_phm_owned_units || return 1
  d=$(mktemp -d) || return 1
  cat >"$d/hytr-phm.service" <<'PHM_SERVICE'
[Unit]
Description=HYTR Passive Health Monitor (service)
After=network.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/hytr monitor tick
TimeoutStartSec=90
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/var/lib/tt/phm
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
PHM_SERVICE
  cat >"$d/hytr-phm.timer" <<PHM_TIMER
[Unit]
Description=HYTR Passive Health Monitor (timer)

[Timer]
OnCalendar=*-*-* *:00/$minutes:00
AccuracySec=5s
Persistent=false
Unit=hytr-phm.service

[Install]
WantedBy=timers.target
PHM_TIMER
  for unit in hytr-phm.service hytr-phm.timer; do
    if ! install -m 644 "$d/$unit" "/etc/systemd/system/$unit.new" ||
       ! mv -fT "/etc/systemd/system/$unit.new" "/etc/systemd/system/$unit"; then
      rm -rf "$d"; return 1
    fi
  done
  rm -rf "$d"
  systemctl daemon-reload
}
hytr_phm_guard_update() {
  [[ $(role) == server ]] && hytr_is_link || return 0
  local f
  # The guard is owned even if the private link is temporarily down.
  [[ -f $HYTR_LINK/guard.nft ]] && nft list table inet hytr_link >/dev/null 2>&1 || return 1
  f=$(mktemp "$HYTR_LINK/guard.XXXXXX") || return 1
  if ! hytr_link_active_guard "$f" || ! nft -c -f "$f" || ! nft -f "$f"; then
    rm -f "$f"; return 1
  fi
  mv -fT "$f" "$HYTR_LINK/guard-active.nft"
}
hytr_phm_install_hub() {
  [[ $(role) == server ]] || return 0
  hytr_phm_owned_units || return 1
  if hytr_is_link; then
    [[ $(cf LINK_TT_PORT) != 18745 ]] || { err "Приватный порт мониторинга занят TrustTunnel"; return 1; }
    if ! systemctl is-active --quiet hytr-phm-hub.service && [[ -n $(ss -H -ltn 'sport = :18745') ]]; then
      err "Приватный порт мониторинга TCP/18745 занят"; return 1
    fi
    (umask 077; touch "$ETC/phm-hub-enabled") || return 1
    if ! hytr_overlay_firewall 18745 tcp || ! hytr_phm_guard_update; then
      warn "Приватный приёмник недоступен; VPS-2 продолжит работу. Проверьте hytr transport repair"
    fi
  fi
  local d
  d=$(mktemp -d) || return 1
  cat >"$d/hytr-phm-hub.service" <<'PHM_HUB'
[Unit]
Description=HYTR Central Health Monitor (hub)
After=network.target

[Service]
Type=simple
ExecStart=/usr/local/sbin/hytr monitor hub
Restart=on-failure
RestartSec=10s
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/var/lib/tt/phm
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6

[Install]
WantedBy=multi-user.target
PHM_HUB
  if ! install -m 644 "$d/hytr-phm-hub.service" /etc/systemd/system/hytr-phm-hub.service.new ||
     ! mv -fT /etc/systemd/system/hytr-phm-hub.service.new /etc/systemd/system/hytr-phm-hub.service; then
    rm -rf "$d"; return 1
  fi
  rm -rf "$d"
  systemctl daemon-reload && systemctl enable hytr-phm-hub.service && systemctl restart hytr-phm-hub.service
}
hytr_phm_migrate() {
  # Existing opted-in monitoring survives self-update; never turn it on for
  # an installation that did not opt in. Report a monitor error separately.
  systemctl is-active --quiet hytr-phm.timer || return 0
  local period
  period=$(hytr_phm_period) || return 1
  hytr_phm_owned_units || return 1
  systemctl stop hytr-phm.timer hytr-phm.service || return 1
  if [[ $(role) == server && -f /etc/systemd/system/hytr-phm-hub.service ]]; then
    systemctl stop hytr-phm-hub.service || { systemctl start hytr-phm.timer; return 1; }
  fi
  local rc=0
  hytr_phm_run validate && hytr_phm_install_units "$period" && hytr_phm_install_hub || rc=1
  systemctl start hytr-phm.timer || return 1
  return "$rc"
}
hytr_monitor_cmd() {
  local action=${1:-status} period value tmp enabled=0
  [[ $EUID == 0 && $(cf EDITION) == hytr && ( $(role) == gateway || $(role) == server ) ]] || die "Нужны root и установленный HYTR"
  [[ -x $BIN ]] || die "Сначала установите HYTR"
  case $action in
    tick|status|report|test|hub)
      [[ $# -le 1 ]] || return 1
      if [[ $action == status ]]; then
        kv "Мониторинг" "$(systemctl is-active hytr-phm.timer 2>/dev/null || true)"
        kv "Период (сек)" "$(hytr_phm_period)"
        if [[ $(role) == server ]]; then kv "Центр мониторинга" "$(systemctl is-active hytr-phm-hub.service 2>/dev/null || true)"; fi
      fi
      hytr_phm_run "$action" ;;
    setup|enable)
      [[ $# -le 1 ]] || return 1
      hytr_phm_owned_units || return 1
      period=$(hytr_phm_period) || return 1
      if [[ $action == setup ]]; then hytr_phm_run setup || return 1
      elif ! hytr_phm_run validate; then hytr_phm_run setup || return 1; fi
      hytr_phm_install_units "$period" && hytr_phm_install_hub && systemctl enable --now hytr-phm.timer ;;
    disable)
      [[ $# -le 1 ]] || return 1
      hytr_phm_owned_units || return 1
      if [[ -f /etc/systemd/system/hytr-phm.timer ]]; then
        systemctl disable --now hytr-phm.timer && systemctl stop hytr-phm.service || return 1
      fi
      if [[ $(role) == server && -f /etc/systemd/system/hytr-phm-hub.service ]]; then
        systemctl disable --now hytr-phm-hub.service || return 1
        rm -f "$ETC/phm-hub-enabled"
        if hytr_is_link && hytr_link_check; then hytr_phm_guard_update || return 1; fi
      fi ;;
    reference)
      [[ $# == 2 && ( $2 == 0 || $2 == 15 || $2 == 30 || $2 == 60 ) ]] || { err "hytr monitor reference 0|15|30|60"; return 1; }
      hytr_phm_run "reference:$(( $2 * 60 ))" ;;
    period)
      [[ $# == 2 && ( $2 == 2 || $2 == 5 ) ]] || { err "hytr monitor period 2|5"; return 1; }
      hytr_phm_owned_units || return 1
      value=$(( $2 * 60 ))
      systemctl is-active --quiet hytr-phm.timer && enabled=1
      if [[ -f /etc/systemd/system/hytr-phm.timer ]]; then
        hytr_phm_install_units "$value" || return 1
      fi
      tmp=$(mktemp "$ETC/.phm-period.XXXXXX") || return 1
      if ! printf '%s\n' "$value" >"$tmp" || ! mv -fT "$tmp" "$ETC/phm-period"; then
        rm -f "$tmp"; return 1
      fi
      if (( enabled )); then
        systemctl restart hytr-phm.timer || return 1
        if [[ $(role) == server && -f /etc/systemd/system/hytr-phm-hub.service ]]; then systemctl restart hytr-phm-hub.service; fi
      fi ;;
    *) note "hytr monitor setup|status|enable|disable|report|test|period 2|5|reference 0|15|30|60"; return 1 ;;
  esac
}
hytr_monitor_menu() {
  local c
  while :; do
    section "Мониторинг HYTR"
    if [[ $(role) == server ]]; then mi 1 "Настроить Telegram и включить"; else mi 1 "Включить телеметрию VPS-1"; fi
    mi 2 "Состояние"
    mi 3 "Отправить отчёт"
    if [[ $(role) == server ]]; then mi 4 "Тест Telegram"; else mi 4 "Тест связи с VPS-2"; fi
    mi 5 "Включить с сохранёнными настройками"
    mi 6 "Отключить мониторинг"
    mi 7 "Интервал 5 минут"
    mi 8 "Интервал 2 минуты"
    if [[ $(role) == server ]]; then
      mi 9 "Контроль Telegram: 15 минут"
      mi 10 "Контроль Telegram: 30 минут"
      mi 11 "Контроль Telegram: 60 минут"
      mi 12 "Выключить внешний контроль"
    fi
    mi 0 "Назад"
    mpick c
    case $c in
      1) "$BIN" monitor setup;; 2) "$BIN" monitor status;;
      3) "$BIN" monitor report;; 4) "$BIN" monitor test;;
      5) "$BIN" monitor enable;; 6) "$BIN" monitor disable;;
      7) "$BIN" monitor period 5;; 8) "$BIN" monitor period 2;;
      9) "$BIN" monitor reference 15;; 10) "$BIN" monitor reference 30;;
      11) "$BIN" monitor reference 60;; 12) "$BIN" monitor reference 0;;
      0|q|Q|"") return 0;; *) warn "Неизвестный пункт";;
    esac
    pause
  done
}
