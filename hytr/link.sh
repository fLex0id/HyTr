# HYTR transport integration, experimental; shared HYT paths are exclusive.
HYTR_LINK=/etc/hytr-link
HYTR_HYSTERIA_BIN=/usr/local/bin/hytr-hysteria
# IPv6 is only the outer transport: no changes to the kernel forwarding,
# network manager, DNS or the protected IPv4 WireGuard/application path.
hytr_ipv6_source() { python3 -c "$(hytr_link_python)" source6 "$@" 2>/dev/null; }
hytr_ipv6_device() { python3 -c "$(hytr_link_python)" local6 "$1" 2>/dev/null; }
hytr_ipv6_assigned() { hytr_ipv6_device "$1" >/dev/null; }
hytr_ipv6_routed() { python3 -c "$(hytr_link_python)" route6-from "$1" >/dev/null 2>&1; }
hytr_ipv6_report() {
  local a
  [[ ${HYTR_IPV6_REPORTED:-0} != 1 ]] || return 0
  HYTR_IPV6_REPORTED=1
  if a=$(hytr_ipv6_source); then
    ok "IPv6: $a — глобальный адрес и маршрут найдены"
    if curl -q -6 --noproxy '*' --connect-timeout 3 --max-time 6 -fsS -o /dev/null https://api64.ipify.org; then
      ok "IPv6: исходящий HTTPS работает"
    else warn "IPv6: внешний HTTPS не подтверждён; проверка адреса и маршрута пройдена"; fi
  else note "IPv6: пригодный глобальный адрес/маршрут не найден; IPv4 остаётся доступен"; fi
  return 0
}
hytr_ipv6_fw_open() {
  local addr=$1 p=$2 dev kind status
  dev=$(hytr_ipv6_device "$addr") || { err "IPv6-адрес не назначен локальному интерфейсу"; return 1; }
  kind=$(fw_kind)
  if [[ $kind == ufw ]]; then
    grep -Eq '^IPV6=yes[[:space:]]*$' /etc/default/ufw || { err "UFW не поддерживает IPv6 в текущих настройках; включите вручную"; return 1; }
    status=$(LC_ALL=C ufw status) || return 1
    if grep -Eq "^$p[[:space:]]+\\(v6\\)[[:space:]]+ALLOW" <<<"$status"; then return 0; fi
    [[ $p =~ ^[0-9]{1,5}/(tcp|udp)$ ]] || return 1
    ufw allow in from ::/0 to any port "${p%/*}" proto "${p#*/}" comment "hytr-${p//\//-}" >>"$LOG" 2>&1 || return 1
    if ! grep -Fxq "ufw - $p" "$FW_LEDGER" 2>/dev/null; then
      printf 'ufw - %s\n' "$p" >>"$FW_LEDGER" || return 1
    fi
    LC_ALL=C ufw status | grep -Eq "^$p[[:space:]]+\\(v6\\)[[:space:]]+ALLOW" || { err "UFW: разрешение IPv6 не подтверждено"; return 1; }
  else
    HYTR_FW_IF="$dev" fw_open "$p" || return 1
  fi
  return 0
}
hytr_open_ingress() {
  local addr
  addr=$(cf HY_LISTEN 0.0.0.0)
  if [[ $addr == :: ]]; then
    local a
    a=$(hytr_ipv6_source) || return 1
    hytr_ipv4_ready || return 1
    hytr_ipv6_fw_open "$a" "$1" && fw_open "$@"
  elif [[ $addr == 0.0.0.0 ]]; then fw_open "$@"; else hytr_ipv6_fw_open "$addr" "$1"; fi
}
hytr_ipv4_ready() { ip -4 route get 1.1.1.1 >/dev/null 2>&1; }
hytr_pick_ingress_address() {
  local selected=$1 family= default=ipv4 a selected6=
  if [[ $selected == :: ]]; then
    hytr_ipv6_source >/dev/null && hytr_ipv4_ready || return 1
    printf '%s\n' ::; return
  fi
  if [[ $selected != 0.0.0.0 ]]; then
    hytr_ipv6_routed "$selected" || { err "Сохранённый IPv6 недоступен; автоматический переход на IPv4 запрещён" >&2; return 1; }
    printf '%s\n' "$selected"; return
  fi
  # The interactive chooser writes to stderr; stdout contains the address only.
  if a=$(hytr_ipv6_source); then
    if ! hytr_ipv4_ready; then printf '%s\n' "$a"; return; fi
    choose family "Семейство IP клиентского входа" "dual" "dual|Dual Stack|IPv4 и IPv6 одновременно" "ipv4|IPv4|Сохранить прежнее поведение" "ipv6|IPv6|Клиенту нужен доступ по IPv6" >&2
    if [[ $family == dual ]]; then
      printf '%s\n' ::; return
    fi
    if [[ $family == ipv6 ]]; then
      ask selected6 "Публичный IPv6 этого VPS" "$a" "" "Глобальный IPv6, назначенный интерфейсу" hytr_ipv6_routed >&2
      hytr_ipv6_routed "$selected6" || return 1
      python3 -c 'import ipaddress,sys; print(ipaddress.IPv6Address(sys.argv[1]))' "$selected6"; return
    fi
  fi
  printf '%s\n' 0.0.0.0
}
# Change only the client-facing listener; never modify the pairing or credentials.
hytr_ingress_apply() {
  hytr_open_ingress "$(cf HY_PORT)/udp" && gw_apply
}
hytr_ingress_cmd() {
  local mode=${1:-status} selected=${2:-} old
  old=$(cf HY_LISTEN 0.0.0.0)
  case $mode in
    status) case $old in 0.0.0.0) echo ipv4;; ::) echo dual;; *) printf 'ipv6 %s\n' "$old";; esac; return ;;
    ipv4) hytr_ipv4_ready || { err "Нет IPv4-маршрута"; return 1; }; selected=0.0.0.0 ;;
    dual) hytr_ipv4_ready && hytr_ipv6_source >/dev/null || { err "Для Dual Stack нужны IPv4 и глобальный IPv6"; return 1; }; selected=:: ;;
    ipv6) [[ -n $selected ]] || selected=$(hytr_ipv6_source) || return 1
      hytr_ipv6_routed "$selected" || { err "IPv6 адрес или маршрут недоступен"; return 1; }
      selected=$(python3 -c 'import ipaddress,sys; print(ipaddress.IPv6Address(sys.argv[1]))' "$selected") || return 1 ;;
    *) err "ingress status|ipv4|ipv6 [ADDRESS]|dual"; return 1 ;;
  esac
  [[ $selected != "$old" ]] || return 0
  HY_TUNNEL_OPTIONAL=1
  settings_transaction hytr_ingress_apply HY_LISTEN "$selected" || return 1
  ok "Семейство входа обновлено; ключи и межсерверная конфигурация сохранены"
  note "Проверьте A/AAAA и UDP у провайдера; обновите клиентские профили: hytr show ИМЯ"
}
hytr_ingress_menu() {
  local mode= current
  current=$(hytr_ingress_cmd status)
  current=${current%% *}
  choose mode "Семейство IP клиентского входа" "$current" "dual|Dual Stack|" "ipv4|IPv4 only|" "ipv6|IPv6 only|"
  "$BIN" ingress "$mode"
}
hytr_is_link() { case ${CFG[LINK_MODE]:-} in direct-hy2|reverse-hy2) return 0;; *) return 1;; esac; }
hytr_link_get() {
  python3 -c 'import json,sys; data=json.load(open(sys.argv[1])); print(*(data[key] for key in sys.argv[2:]))' "$HYTR_LINK/meta.json" "$@"
}
hytr_link_check() { [[ -s $HYTR_LINK/meta.json ]] && systemctl is-active --quiet wg-quick@wg-hytr && systemctl is-active --quiet hytr-transport && nft list table inet hytr_link >/dev/null; }
# Accept only the exact A/B-tested, release-approved transport.
hytr_hysteria_hash() {
  case $(uname -m) in
    x86_64) printf '%s\n' "$HYTR_HY_HASH_AMD64";;
    aarch64) printf '%s\n' "$HYTR_HY_HASH_ARM64";;
    *) return 1;;
  esac
}
hytr_hysteria_matches() {
  local expected actual
  expected=$(hytr_hysteria_hash) || return 1
  [[ $expected =~ ^[a-f0-9]{64}$ && -f $HYTR_HYSTERIA_BIN && ! -L $HYTR_HYSTERIA_BIN && -x $HYTR_HYSTERIA_BIN ]] || return 1
  actual=$(sha256sum "$HYTR_HYSTERIA_BIN") || return 1
  [[ ${actual%% *} == "$expected" ]]
}
hytr_link_binary() {
  local a expected tmp actual stage
  case $(uname -m) in x86_64) a=amd64;; aarch64) a=arm64;; *) return 1;; esac
  expected=$(hytr_hysteria_hash) || return 1
  [[ $expected =~ ^[a-f0-9]{64}$ ]] || { err "Нет утверждённого SHA256 Hysteria2 для $a"; return 1; }
  hytr_hysteria_matches && return 0
  tmp=$(mktemp -d) || return 1
  if ! fetch "https://github.com/$HYTR_RELEASE_REPO/releases/download/hytr-hysteria-v2.14.0-q2048-r1/hysteria-q2048-$a" "$tmp/bin"; then
    rm -rf "$tmp"; err "Проверенная сборка Hysteria2 недоступна"; return 1
  fi
  actual=$(sha256sum "$tmp/bin") || { rm -rf "$tmp"; return 1; }
  if [[ ${actual%% *} != "$expected" ]]; then rm -rf "$tmp"; err "SHA256 Hysteria2 не совпадает"; return 1; fi
  stage=$(mktemp "$(dirname "$HYTR_HYSTERIA_BIN")/.hytr-hysteria.XXXXXXXX") || { rm -rf "$tmp"; return 1; }
  if ! install -m 755 "$tmp/bin" "$stage" ||
     ! "$stage" version >>"$LOG" 2>&1 ||
     ! mv -fT "$stage" "$HYTR_HYSTERIA_BIN"; then
    rm -f "$stage"; rm -rf "$tmp"; return 1
  fi
  rm -rf "$tmp"
  if command -v restorecon >/dev/null 2>&1; then restorecon "$HYTR_HYSTERIA_BIN" >>"$LOG" 2>&1 || true; fi
  return 0
}
# Explicit apply/update only: retain keys, WireGuard and pairing configuration.
hytr_link_upgrade_apply() {
  local backup
  if ! hytr_is_link || hytr_hysteria_matches; then role_apply; return; fi
  [[ -f $HYTR_HYSTERIA_BIN && ! -L $HYTR_HYSTERIA_BIN && -x $HYTR_HYSTERIA_BIN ]] ||
    { err "Сначала восстановите межсерверный транспорт"; return 1; }
  hytr_link_check || { err "Для обновления требуется работающий межсерверный транспорт"; return 1; }
  backup=$(mktemp -d "$(dirname "$HYTR_HYSTERIA_BIN")/.hytr-transport-backup.XXXXXXXX") || return 1
  cp -a -- "$HYTR_HYSTERIA_BIN" "$backup/old" || { rm -rf "$backup"; return 1; }
  if ! hytr_link_binary; then rm -rf "$backup"; return 1; fi
  if systemctl restart hytr-transport.service >>"$LOG" 2>&1 &&
     unit_up hytr-transport 15 && hytr_link_check && role_apply; then
    rm -rf "$backup"
    ok "Hysteria2 2.14.0-q2048-r1: обновление применено"
    return 0
  fi
  if cp -a "$backup/old" "$backup/restore" &&
     mv -fT "$backup/restore" "$HYTR_HYSTERIA_BIN" &&
     systemctl restart hytr-transport.service >>"$LOG" 2>&1 &&
     unit_up hytr-transport 15 && hytr_link_check; then
    rm -rf "$backup"; warn "Обновление Hysteria2 не применилось; прежний транспорт восстановлен"
  else
    warn "Откат Hysteria2 не подтверждён; резервная копия: $backup/old"
  fi
  return 1
}
hytr_link_pkgs() {
  os_detect
  hy_pkgs && pkg_install wireguard-tools || return 1
  command -v wg >/dev/null && command -v wg-quick >/dev/null || return 1
  getent group hytr-link >/dev/null || groupadd -r hytr-link || return 1
  id hytr-link >/dev/null 2>&1 || useradd -r -M -g hytr-link -s /sbin/nologin hytr-link || return 1
  [[ $(id -u hytr-link) != 0 && $(id -gn hytr-link) == hytr-link ]] || return 1
  # New pairs always use the validated release; never silently replace the
  # binary of an already configured pair. Gecko requires a supported binary.
  if [[ ! -x /usr/local/bin/hytr-hysteria || ( ! -e $HYTR_LINK/meta.json && ${HYTR_LINK_NEW:-0} == 1 ) ]]; then
    hytr_link_binary || return 1
  fi
  return 0
}
hytr_link_preflight() {
  local p=$1
  [[ ! -e /etc/wireguard/wg-hytr.conf && ! -e /etc/systemd/system/hytr-transport.service ]] || return 1
  local busy q
  for q in 51820 51821 $p; do
    [[ $q != 0 ]] || continue
    busy=$(ss -H -lun "sport = :$q") && [[ -z $busy ]] || return 1
  done
  ip -j -4 route show table main | python3 -c 'import ipaddress as i,json,sys; n=i.ip_network("10.77.0.0/30"); sys.exit(any(r.get("dst") not in (None,"default") and i.ip_network(r["dst"],strict=False).overlaps(n) for r in json.load(sys.stdin)))'
}
hytr_overlay_firewall() {
  local port=$1 zone proto rule
  case $(fw_kind) in
    ufw)
      for proto in tcp udp; do
        ufw allow in on wg-hytr from 10.77.0.1 to 10.77.0.2 port "$port" proto "$proto" comment hytr-overlay >>"$LOG" 2>&1 || return 1
      done ;;
    firewalld)
      zone=$(firewall-cmd --get-zone-of-interface=wg-hytr 2>/dev/null) || zone=
      [[ -n $zone && $zone != "no zone" ]] || zone=$(firewall-cmd --get-default-zone) || return 1
      [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]] || return 1
      for proto in tcp udp; do
        rule="rule family=\"ipv4\" source address=\"10.77.0.1/32\" destination address=\"10.77.0.2/32\" port port=\"$port\" protocol=\"$proto\" accept"
        local scope
        for scope in runtime permanent; do
          local -a opts=(--zone="$zone")
          [[ $scope != permanent ]] || opts+=(--permanent)
          if ! firewall-cmd "${opts[@]}" --query-rich-rule="$rule" >/dev/null 2>&1; then
            firewall-cmd "${opts[@]}" --add-rich-rule="$rule" >>"$LOG" 2>&1 || return 1
            printf '%s|%s|%s\n' "$scope" "$zone" "$rule" >>"$HYTR_LINK/firewall" || return 1
          fi
        done
      done ;;
  esac
}
hytr_link_apply() {
  local meta schema listener r port tt_port action nftbin outer_ip
  meta=$(hytr_link_get schema listener role port tt_port ip) || return 1
  read -r schema listener r port tt_port outer_ip <<<"$meta"
  [[ $schema == 2 && ( $listener == True || $listener == False ) ]] || return 1
  if [[ $outer_ip == *:* ]]; then
    if [[ $listener == True ]]; then hytr_ipv6_assigned "$outer_ip" || { err "IPv6 слушателя недоступен"; return 1; }
    else hytr_ipv6_source "$outer_ip" >/dev/null || { err "Нет IPv6-маршрута к слушателю"; return 1; }; fi
  fi
  [[ $r == "$(role)" && $tt_port == "$(cf LINK_TT_PORT)" ]] || return 1
  hytr_outer_port "$port" || return 1
  # Refuse to install a guard over an existing unrelated listener.
  if [[ $r == server ]]; then
    local protocol users
    hytr_inner_port_fixed "$tt_port" "$port" || return 1
    for protocol in tcp udp; do
      users=$(ss -H -l"${protocol:0:1}"np "sport = :$tt_port") || return 1
      if [[ -n $users ]] && grep -vE 'users:\(\("trusttunnel' <<<"$users" | grep -q .; then
        err "TCP/UDP $tt_port is used by another service; no link firewall changes"
        return 1
      fi
    done
  fi
  action=client; [[ $listener != True ]] || action=server
  nftbin=$(command -v nft) || return 1
  chmod 751 "$HYTR_LINK" || return 1
  chown root:hytr-link "$HYTR_LINK/hysteria.json" && chmod 640 "$HYTR_LINK/hysteria.json" || return 1
  if [[ $listener == True ]]; then
    chown root:hytr-link "$HYTR_LINK/cert.pem" "$HYTR_LINK/key.pem" && chmod 640 "$HYTR_LINK/cert.pem" "$HYTR_LINK/key.pem" || return 1
  fi
  install -d -m 700 /etc/wireguard
  install -m 600 "$HYTR_LINK/wg.conf" /etc/wireguard/wg-hytr.conf || return 1
  install -d -m 755 /etc/systemd/system/wg-quick@wg-hytr.service.d || return 1
  cat >/etc/systemd/system/hytr-link-guard.service <<EOF
[Unit]
Description=HYTR private link firewall
Before=wg-quick@wg-hytr.service hytr-transport.service
After=firewalld.service ufw.service
[Service]
Type=oneshot
ExecStart=$nftbin -f $HYTR_LINK/guard-active.nft
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
  cat >/etc/systemd/system/wg-quick@wg-hytr.service.d/10-hytr.conf <<EOF
[Unit]
Requires=hytr-link-guard.service
After=hytr-link-guard.service
EOF
  cat >/etc/systemd/system/hytr-transport.service <<EOF
[Unit]
Description=HYTR Hysteria2 link
Wants=network-online.target
Requires=wg-quick@wg-hytr.service hytr-link-guard.service
After=network-online.target wg-quick@wg-hytr.service hytr-link-guard.service
[Service]
User=hytr-link
Group=hytr-link
$(if [[ $listener == True ]] && (( 10#$port < 1024 )); then echo 'AmbientCapabilities=CAP_NET_BIND_SERVICE'; fi)
Environment=HYSTERIA_DISABLE_UPDATE_CHECK=1
ExecStartPre=+$BIN tune-udp
ExecStart=/usr/local/bin/hytr-hysteria $action -c $HYTR_LINK/hysteria.json
Restart=always
RestartSec=3
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
EOF
  local active_guard
  active_guard=$(mktemp "$HYTR_LINK/guard.XXXXXX") || return 1
  if [[ $r == server && $(cf LINK_PUBLIC_TT 0) == 1 ]]; then
    grep -vF 'iifname != { "lo", "wg-hytr" }' "$HYTR_LINK/guard.nft" >"$active_guard" || { rm -f "$active_guard"; return 1; }
  else cp "$HYTR_LINK/guard.nft" "$active_guard" || { rm -f "$active_guard"; return 1; }; fi
  "$nftbin" -c -f "$active_guard" && mv -f "$active_guard" "$HYTR_LINK/guard-active.nft" || { rm -f "$active_guard"; return 1; }
  systemctl daemon-reload && systemctl enable hytr-link-guard.service || return 1
  if systemctl is-active --quiet hytr-link-guard.service; then
    "$nftbin" -f "$HYTR_LINK/guard-active.nft" || return 1
  else
    systemctl start hytr-link-guard.service || return 1
  fi
  systemctl enable --now wg-quick@wg-hytr.service || return 1
  if [[ $listener == True ]]; then
    if [[ $outer_ip == *:* ]]; then hytr_ipv6_fw_open "$outer_ip" "$port/udp" || return 1
    else fw_open "$port/udp" || return 1; fi
  fi
  if [[ $r == server ]]; then
    hytr_overlay_firewall "$tt_port" || return 1
    if [[ $(cf LINK_PUBLIC_TT 0) == 1 ]]; then fw_open "$tt_port/tcp" "$tt_port/udp" || return 1
    else fw_close "$tt_port/tcp" "$tt_port/udp" || return 1; fi
  fi
  systemctl enable --now hytr-transport.service || return 1
  unit_up hytr-transport 10 && hytr_link_check
}
hytr_code() {
  [[ -s $HYTR_LINK/code && -t 1 ]] || { warn "Код доступен только на узле-слушателе в терминале."; return 1; }
  note "Секретный код для второго VPS (не публикуйте):"
  cat "$HYTR_LINK/code"
}
hytr_link_status() {
  section "Межсерверный транспорт" "$(cf LINK_MODE direct-tt) · $(role)"
  if ! hytr_is_link; then kv "TrustTunnel" "$(if [[ $(role) == server ]]; then dot_state trusttunnel; else dot_state trusttunnel-client; fi)"; return; fi
  local meta outer_ip port obfs
  meta=$(hytr_link_get obfs ip port) || return 1
  read -r obfs outer_ip port <<<"$meta"
  kv "Обфускация" "$obfs"
  kv "MTU" "$(cat /sys/class/net/wg-hytr/mtu 2>/dev/null || echo недоступен)"
  if [[ $outer_ip == *:* ]]; then kv "Внешний UDP / IPv6" "[$outer_ip]:$port"
  else kv "Внешний UDP / IPv4" "$outer_ip:$port"; fi
  kv "TrustTunnel" "10.77.0.2:$(cf LINK_TT_PORT)"
  if [[ $(role) == server ]]; then kv "Публичный TrustTunnel" "$(onoff "$(cf LINK_PUBLIC_TT 0)")"; fi
  local u
  for u in hytr-link-guard wg-quick@wg-hytr hytr-transport; do kv "$u" "$(dot_state "$u")"; done
  if nft list table inet hytr_link >/dev/null 2>&1; then ok "Link guard"; else err "Link guard missing"; fi
  wg show wg-hytr latest-handshakes || true
  wg show wg-hytr transfer || true
  if [[ $(role) == gateway && -s $HY_CONFIG ]]; then kv "Выход через туннель" "$(gw_exit_ip || echo недоступен)"; fi
}
hytr_public_tt() {
  need_role server
  local current new=
  current=$(cf LINK_PUBLIC_TT 0)
  choose new "Публичный порт TrustTunnel" "$current" "0|Private overlay only|" "1|Private overlay + native public clients|"
  [[ $new == 0 || $new == 1 ]] || return 1
  if [[ $new == 1 ]]; then yesno "Разрешить публичные TCP и UDP подключения TrustTunnel?" n || return 0; fi
  [[ $current != "$new" ]] || return 0
  if conf_set LINK_PUBLIC_TT "$new" && hytr_link_apply; then ok "Public native TT: $new"; return 0; fi
  conf_set LINK_PUBLIC_TT "$current" && hytr_link_apply || warn "Rollback incomplete; use transport repair"
  return 1
}

hytr_link_mtu() {
  local n=${1:-} live src="$HYTR_LINK/wg.conf" dst=/etc/wireguard/wg-hytr.conf tmp
  [[ $n =~ ^[0-9]{4}$ ]] && (( 10#$n >= 1000 && 10#$n <= 1280 )) || { warn "MTU: целое число 1000–1280 (IPv4); измените на обоих VPS"; return 1; }
  [[ -f $src && -f $dst && ! -L $src && ! -L $dst ]] || return 1
  [[ $(grep -c '^MTU = [0-9]\+$' "$src") == 1 && $(grep -c '^MTU = [0-9]\+$' "$dst") == 1 ]] || return 1
  live=$(cat /sys/class/net/wg-hytr/mtu) || return 1
  tmp=$(mktemp -d "$HYTR_LINK/mtu.XXXXXX") || return 1
  chmod 700 "$tmp"
  if ! cp -p "$src" "$tmp/source" || ! cp -p "$dst" "$tmp/installed"; then rm -rf -- "$tmp"; return 1; fi
  if ! sed "s/^MTU = [0-9]\+$/MTU = $n/" "$tmp/source" >"$tmp/source-new" ||
     ! sed "s/^MTU = [0-9]\+$/MTU = $n/" "$tmp/installed" >"$tmp/installed-new"; then rm -rf -- "$tmp"; return 1; fi
  if install -m 600 "$tmp/source-new" "$src" && install -m 600 "$tmp/installed-new" "$dst" && ip link set dev wg-hytr mtu "$n"; then
    rm -rf -- "$tmp"
    ok "MTU $n применён и сохранён. Установите такое же значение на втором VPS."
  else
    if install -m 600 "$tmp/source" "$src" && install -m 600 "$tmp/installed" "$dst" && ip link set dev wg-hytr mtu "$live"; then
      rm -rf -- "$tmp"
    else warn "Откат MTU не подтверждён; резервная копия: $tmp"; fi
    return 1
  fi
}

hytr_transport_cmd() {
  local c=${1:-status}
  case $c in status|doctor) hytr_link_status; return;; esac
  hytr_is_link || { note "Direct TrustTunnel: используйте основные пункты HYTR."; return 1; }
  case $c in
    code) hytr_code;;
    restart) systemctl restart hytr-transport;;
    enable|repair) hytr_link_pkgs && hytr_link_apply;;
    stop) systemctl disable --now hytr-transport;;
    logs) journalctl -u hytr-transport -u wg-quick@wg-hytr -u hytr-link-guard -n 60 --no-pager;;
    components) /usr/local/bin/hytr-hysteria version; if hytr_hysteria_matches; then ok "HYTR Hysteria2 2.14.0-q2048-r1 · SHA256 подтверждён"; else warn "Установлен другой бинарник Hysteria2"; fi; wg --version;;
    public) hytr_public_tt;;
    *) err "transport status|doctor|code|restart|enable|stop|repair|logs|components"; return 1;;
  esac
}
hytr_transport_menu() {
  local c
  while :; do
    conf_load; banner "Межсерверный транспорт" "$(cf LINK_MODE direct-tt)"
    mi 1 "Состояние и диагностика"
    if hytr_is_link; then
      mi 2 "Код подключения (слушатель)"
      mi 3 "Перезапустить транспорт"
      mi 4 "Запустить / восстановить"
      mi 5 "Остановить транспорт"
      mi 6 "Журнал транспорта"
      mi 7 "Версии компонентов"
      mi 9 "MTU приватного канала" "$(cat /sys/class/net/wg-hytr/mtu 2>/dev/null || echo недоступен)"
      if [[ $(role) == server ]]; then mi 8 "Публичный доступ TrustTunnel" "$(cf LINK_PUBLIC_TT 0)"; fi
    fi
    mi 0 "Назад"; mpick c
    case $c in
      0|q|Q|"") return 0;;
      1) "$BIN" transport status;;
      2) "$BIN" transport code;;
      3) "$BIN" transport restart;;
      4) "$BIN" transport repair;;
      5) yesno "Остановить межсерверный транспорт?" n && "$BIN" transport stop;;
      6) "$BIN" transport logs;;
      7) "$BIN" transport components;;
      8) "$BIN" transport public;;
      9) local mtu=; ask mtu "MTU (1000–1280; одинаково на обоих VPS)" 1120 "^[0-9]{4}$" "Допустимый диапазон 1000–1280"; "$BIN" transport mtu "$mtu";;
      *) warn "Неизвестный пункт";;
    esac
    pause
  done
}
hytr_outer_port() { v_port "$1" && (( (10#$1 == 443 || 10#$1 >= 1024) && 10#$1 != 1080 && 10#$1 != 1987 && 10#$1 != 4433 && 10#$1 != 8008 && 10#$1 != 18080 && 10#$1 != 19080 && 10#$1 != 51820 && 10#$1 != 51821 )); }
hytr_inner_port() { srv_valid_port "$1" && (( 10#$1 != 22 && 10#$1 != 443 && 10#$1 != 51820 && 10#$1 != 51821 && 10#$1 != outer_port )); }
hytr_inner_port_fixed() { local outer_port=$2; hytr_inner_port "$1"; }

# Separate immutable executable; never overwrite the GPG-verified upstream client.
hytr_client_path() {
  if hytr_is_link; then printf '%s\n' "$TTC_DIR/trusttunnel_client-hytr-1.3.0-r2"
  else printf '%s\n' "$TTC_DIR/trusttunnel_client"; fi
}
hytr_client_prepare() {
  local a expected target actual tmp name
  hytr_is_link || return 0
  a=$(arch) || return 1
  case $a in
    x86_64) expected=$HYTR_TTC_HASH_X86_64;;
    aarch64) expected=$HYTR_TTC_HASH_AARCH64;;
    *) return 1;;
  esac
  [[ $expected =~ ^[a-f0-9]{64}$ ]] || { err "Нет проверенной сборки HYTR для $a; официальный SOCKS-клиент не поддерживает bound_if"; return 1; }
  target=$(hytr_client_path) || return 1
  if [[ -f $target && ! -L $target && -x $target ]]; then
    actual=$(sha256sum "$target") || return 1
    [[ ${actual%% *} != "$expected" ]] || return 0
  fi
  name=trusttunnel_client-hytr-1.3.0-r2-$a
  tmp=$(mktemp -d) || return 1
  if ! fetch "https://github.com/$HYTR_RELEASE_REPO/releases/download/hytr-client-v1.3.0-r2/$name" "$tmp/bin"; then
    rm -rf "$tmp"; err "Проверенный компонент HYTR недоступен"; return 1
  fi
  actual=$(sha256sum "$tmp/bin") || { rm -rf "$tmp"; return 1; }
  if [[ ${actual%% *} != "$expected" ]]; then rm -rf "$tmp"; err "SHA256 клиента HYTR не совпадает"; return 1; fi
  install -d -m 755 "$TTC_DIR" || { rm -rf "$tmp"; return 1; }
  if ! install -m 0755 "$tmp/bin" "$target.new" || ! mv -fT "$target.new" "$target"; then
    rm -f "$target.new"; rm -rf "$tmp"; return 1
  fi
  rm -rf "$tmp"
  if command -v restorecon >/dev/null 2>&1; then restorecon "$target" >>"$LOG" 2>&1 || true; fi
  if command -v chcon >/dev/null 2>&1 && [[ $(getenforce 2>/dev/null) == Enforcing ]]; then chcon -t bin_t "$target" >>"$LOG" 2>&1 || true; fi
  "$target" --version >>"$LOG" 2>&1 || { err "Не удалось запустить сборку HYTR на этой ОС"; return 1; }
}

hytr_link_prepare() {
  local action=$1 mode= obfs= ip= outer_port= tt_port= code= r family= a meta HYTR_LINK_PREPARED=0
  [[ $EUID == 0 ]] || die "Нужны права root"
  hytr_install_start
  [[ ! -e $CONF && ! -e $HYTR_LINK && ! -e /etc/rp && ! -e /usr/local/sbin/rp && ! -e /usr/local/sbin/hytr && ! -e /usr/local/sbin/hyt && ! -e /usr/local/sbin/tt && ! -e /usr/local/sbin/tt-hy2 && ! -e /usr/local/sbin/tt-ovpn && ! -e /etc/sing-box/config.json && ! -e $TT_DIR && ! -e $TTC_DIR ]] || die "Требуется чистый VPS (Teleport допускается)"
  [[ -d /run/systemd/system ]] || die "Требуется systemd"
  exec 8>/run/hytr-link-setup.lock
  flock -n 8 || die "Настройка уже выполняется"
  [[ ! -e $CONF && ! -e $HYTR_LINK ]] || die "Установка уже существует"
  os_detect
  [[ -n $PM ]] || die "Нужен apt или dnf"
  install -d -m 700 "$ETC" && install -d -m 755 "$STATE" && touch "$LOG" && chmod 600 "$LOG" || die "Каталоги"
  section "Подготовка системы" "Проверка базовых зависимостей."
  pkg_install python3 ca-certificates curl util-linux || die "Базовые зависимости"
  hytr_ipv6_report
  if [[ $action == join ]]; then
    section "Сопряжение серверов" "Введите код H2-... (IPv4) или H6-... (IPv6), полученный на первом VPS. Это не ключ TrustTunnel."
    hytr_read_masked code "Код сопряжения (H2-/H6-...): " 65536 || return 1
    ip=$(printf '%s' "$code" | python3 -c "$(hytr_link_python)" inspect-ip) || die "Неверный код"
    if [[ $ip == *:* ]]; then
      hytr_ipv6_source "$ip" >/dev/null || die "Нет пригодного IPv6-маршрута к первому VPS; код не применён"
      ok "IPv6-маршрут к первому VPS найден (UDP-связность ещё не проверена)"
    fi
    ok "Код сопряжения принят"
    outer_port=0
  else
    mode=$action
    hytr_install_intro "$mode" "$(if [[ $mode == reverse-hy2 ]]; then echo "VPS-1 — подготовка транспорта"; else echo "VPS-2 — подготовка транспорта"; fi)"
    HYTR_INTRO_SHOWN=1
    section "Параметры межсерверного транспорта"
    choose obfs "Межсерверная обфускация" none "salamander|Salamander|" "none|Без обфускации|" "gecko|Gecko (экспериментальный)|Требуется совместимый Hysteria2 на обоих VPS"
    if a=$(hytr_ipv6_source); then
      choose family "Семейство IP межсерверного транспорта" ipv4 "ipv4|IPv4|Совместимый режим" "ipv6|IPv6|Оба VPS должны поддерживать IPv6"
    else family=ipv4; note "IPv6 недоступен: межсерверный транспорт IPv4"; fi
    if [[ $family == ipv6 ]]; then
      ask ip "Публичный IPv6 этого VPS" "$a" "" "Глобальный IPv6, назначенный интерфейсу" hytr_ipv6_routed
      hytr_ipv6_routed "$ip" || die "IPv6-адрес или маршрут недоступен"
    else ask ip "Публичный IPv4 этого VPS" "$(public_ip)" '^[0-9.]+$' "IPv4"; fi
    ask outer_port "UDP-порт межсерверного транспорта" "$(hytr_default_outer_port "$mode")" "" "Порт занят или недопустим; выберите свободный UDP/443 либо 1024–65535, кроме внутренних портов HYTR" hytr_outer_port_available
    outer_port=$((10#$outer_port))
    if [[ $outer_port == 443 && -f /var/lib/tp-gateway/managed ]]; then
      note "Traefik: TCP/443; межсерверный транспорт: UDP/443. Пользовательский вход использует другой свободный UDP-порт."
    fi
    ask tt_port "Порт TrustTunnel на VPS-2 (TCP + UDP)" 8443 "" "Свободный порт, кроме 22/80/443/8008/1987/51820/51821 и порта транспорта" hytr_inner_port
    tt_port=$((10#$tt_port))
  fi
  section "Подготовка компонентов транспорта"
  note "Проверка и установка компонентов транспорта..."
  HYTR_LINK_NEW=1 HYTR_PKG_QUIET=1 hytr_link_pkgs || die "Компоненты HYTR не установлены"
  ok "Компоненты транспорта готовы"
  hytr_link_preflight "$outer_port" || die "Конфликт портов, сети 10.77.0.0/30 или существующего WG"
  if [[ $action == join ]]; then
    printf '%s' "$code" | python3 -c "$(hytr_link_python)" join || die "Не удалось создать конфигурацию"
    unset code
  else
    python3 -c "$(hytr_link_python)" listen "$mode" "$obfs" "$ip" "$outer_port" "$tt_port" || die "Не удалось создать конфигурацию"
  fi
  meta=$(hytr_link_get role mode tt_port) || die "Метаданные"
  read -r r mode tt_port <<<"$meta"
  if [[ $action == join ]]; then
    hytr_install_intro "$mode" "$(if [[ $r == server ]]; then echo "VPS-2 — второй сервер"; else echo "VPS-1 — второй сервер"; fi)"
    HYTR_INTRO_SHOWN=1
  fi
  if [[ ! ${BASH_SOURCE[0]} -ef $BIN ]]; then install -m 755 "${BASH_SOURCE[0]}" "$BIN.new" && mv -f "$BIN.new" "$BIN" || die "Установка команды"; fi
  conf_set EDITION hytr ROLE "$r" LINK_SCHEMA 2 LINK_MODE "$mode" LINK_TT_PORT "$tt_port" || die "Сохранение параметров"
  section "Запуск межсерверного транспорта"
  hytr_link_apply >>"$LOG" 2>&1 || die "Транспорт не запущен. Для повторной попытки: hytr install"
  HYTR_LINK_PREPARED=1
  hytr_event OK "Службы транспорта запущены"
  ok "Службы транспорта запущены; сквозная связь ещё не подтверждена."
  if [[ $action != join ]]; then hytr_code; note "На втором VPS выберите пункт 4 или выполните bash hytr.sh join"; fi
  exec 8>&-
  if [[ $r == server || $action == join ]]; then
    hytr_manage install "$r"
  else
    hytr_install_memo pairing
  fi
}
main() {
  local c cmd=${1:-}
  case $cmd in version|--version|help|--help|-h) hytr_manage "$@"; return;; esac
  conf_load
  if [[ $(cf EDITION) == hytr ]]; then
    if [[ $cmd == egress-load ]]; then
      [[ $EUID == 0 && $(role) == server ]] || return 1
      hytr_egress_load "${2:-}"; return
    fi
    if hytr_is_link && [[ $(cf LINK_SCHEMA) != 2 ]]; then die "Старая alpha.1 несовместима с новой схемой; требуется чистая установка обоих VPS."; fi
    if [[ $cmd == ingress ]]; then
      [[ $EUID == 0 && $(role) == gateway ]] || die "Нужны root и роль шлюза"
      exec 9>/run/hytr.lock; flock -w 120 9 || die "HYTR занят"
      conf_load
      if [[ ${2:-status} != status ]]; then
        systemctl is-active --quiet sing-box || die "Сначала hytr enable"
        py_install || return 1
      fi
      hytr_ingress_cmd "${2:-status}" "${3:-}"; return
    fi
    if [[ $cmd == perf ]]; then
      [[ $EUID == 0 ]] || die "Нужны права root"
      hytr_perf; return
    fi
    if [[ $cmd == ru && ${2:-} == explain ]]; then
      [[ $EUID == 0 && $(role) == gateway ]] || die "Нужны root и роль шлюза"
      exec 9>/run/hytr.lock; flock -w 120 9 || die "HYTR занят"
      conf_load
      hytr_ru_explain "${3:-}"; return
    fi
    if [[ $cmd == tune-tcp ]]; then
      [[ $EUID == 0 && $(role) == server ]] || return 1
      hytr_tcp_tune; return
    fi
    if [[ $cmd == transport && ${2:-} == mtu ]]; then
      [[ $EUID == 0 ]] && hytr_is_link || die "Нужны root и межсерверный режим"
      exec 9>/run/hytr.lock; flock -w 120 9 || die "HYTR занят"
      conf_load
      hytr_link_mtu "${3:-}"; return
    fi
    if [[ $cmd == ping || $cmd == tcp ]]; then
      [[ $EUID == 0 ]] || die "Нужны права root"
      if [[ $cmd == ping && ${2:-status} == status ]]; then hytr_ping_status; return; fi
      exec 9>/run/hytr.lock
      flock -w 120 9 || die "HYTR занят"
      conf_load
      if [[ $cmd == ping ]]; then hytr_ping_set "${2:-}" "${3:-}"; else hytr_tcp_mode "${2:-}"; fi
      return
    fi
    if [[ $cmd == tune-udp ]]; then
      [[ $EUID == 0 ]] || die "Нужны права root"
      hytr_is_link || die "Настройка UDP-буферов предназначена для межсерверного Hysteria2"
      if [[ $(cf HYTR_UDP_TUNE 1) == 0 ]]; then note "Автоматическая настройка UDP отключена"; return 0; fi
      hytr_udp_buffers; return
    fi
    hytr_manage "$@"; return
  fi
  if [[ -e $CONF || -e /usr/local/sbin/hyt || -e /etc/rp || -e /usr/local/sbin/rp || -e $HYTR_LINK ]]; then die "Обнаружена существующая установка. HYTR требует отдельный VPS."; fi
  if [[ $cmd == join ]]; then
    [[ -t 0 ]] || die "Pairing requires a terminal"
    hytr_link_prepare join; return
  fi
  if [[ $cmd == install || ( -z $cmd && -t 0 && -t 1 ) ]]; then
    [[ $EUID == 0 ]] || die "Нужны права root"
    if [[ -t 0 && -z ${2:-} ]]; then
      hytr_initial_menu
      mpick c
      case $c in
        1|"") hytr_manage install;;
        2) hytr_link_prepare reverse-hy2;;
        3) hytr_link_prepare direct-hy2;;
        4) hytr_link_prepare join;;
        0|q|Q) return 0;;
        *) err "Invalid choice"; return 1;;
      esac
    else hytr_manage "$@"; fi
  else hytr_manage "$@"; fi
}
