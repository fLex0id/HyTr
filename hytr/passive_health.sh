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
hytr_phm_owned_units() {
  local unit path fragment
  for unit in hytr-phm.service hytr-phm.timer; do
    path=/etc/systemd/system/$unit
    fragment=$(systemctl show -p FragmentPath --value "$unit" 2>/dev/null || true)
    [[ -z $fragment || $fragment == "$path" ]] || { err "Сторонний unit: $fragment"; return 1; }
    if [[ -e $path || -L $path ]]; then
      [[ -f $path && ! -L $path && $(stat -c '%u:%a' "$path") == 0:644 ]] &&
        grep -qx "Description=HYTR Passive Health Monitor (${unit##*.})" "$path" ||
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
hytr_monitor_cmd() {
  local action=${1:-status} period value tmp enabled=0
  [[ $EUID == 0 && $(cf EDITION) == hytr && ( $(role) == gateway || $(role) == server ) ]] || die "Нужны root и установленный HYTR"
  [[ -x $BIN ]] || die "Сначала установите HYTR"
  case $action in
    tick|status|report|test)
      [[ $# -le 1 ]] || return 1
      if [[ $action == status ]]; then
        kv "Мониторинг" "$(systemctl is-active hytr-phm.timer 2>/dev/null || true)"
        kv "Период (сек)" "$(hytr_phm_period)"
      fi
      hytr_phm_run "$action" ;;
    setup|enable)
      [[ $# -le 1 ]] || return 1
      hytr_phm_owned_units || return 1
      period=$(hytr_phm_period) || return 1
      if [[ $action == setup ]]; then hytr_phm_run setup || return 1
      elif ! hytr_phm_run validate; then hytr_phm_run setup || return 1; fi
      hytr_phm_install_units "$period" && systemctl enable --now hytr-phm.timer ;;
    disable)
      [[ $# -le 1 ]] || return 1
      hytr_phm_owned_units || return 1
      if [[ -f /etc/systemd/system/hytr-phm.timer ]]; then
        systemctl disable --now hytr-phm.timer && systemctl stop hytr-phm.service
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
      if (( enabled )); then systemctl restart hytr-phm.timer; fi ;;
    *) note "hytr monitor setup|status|enable|disable|report|test|period 2|5|reference 0|15|30|60"; return 1 ;;
  esac
}
hytr_monitor_menu() {
  local c
  while :; do
    section "Пассивный мониторинг HYTR"
    mi 1 "Настроить Telegram и включить"
    mi 2 "Состояние"
    mi 3 "Отправить отчёт"
    mi 4 "Тест Telegram"
    mi 5 "Включить с сохранёнными настройками"
    mi 6 "Отключить мониторинг"
    mi 7 "Интервал 5 минут"
    mi 8 "Интервал 2 минуты"
    mi 9 "Контроль Telegram: 15 минут"
    mi 10 "Контроль Telegram: 30 минут"
    mi 11 "Контроль Telegram: 60 минут"
    mi 12 "Выключить внешний контроль"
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
