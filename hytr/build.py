#!/usr/bin/env python3
"""Assemble the standalone HYTR installer from the shared gateway sources."""
from pathlib import Path
import hashlib, re, subprocess, sys
from install_overlay import apply as apply_install_overlay
from traefik_overlay import apply as apply_traefik_overlay
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"build"))
from component_registry import load, legacy_bindings, resolve

def main():
    lock=load(ROOT)
    components=legacy_bindings(lock)
    subprocess.run([sys.executable,str(ROOT/"hyt/build.py")],check=True)
    s=(ROOT/"dist/hyt.sh").read_text().replace("hyt","hytr").replace("HYT","HYTR")
    ver=(ROOT/"hytr/VERSION").read_text().strip()
    def rep(old,new):
        nonlocal s
        if s.count(old)!=1: raise RuntimeError("Base mismatch: "+old[:100])
        s=s.replace(old,new,1)
    rep("SELF_VERSION=1.2.3","SELF_VERSION="+ver+"\nHYTR_RELEASE_REPO=fLex0id/hytr")
    rep("TT_PINNED=v1.3.1", "TT_PINNED="+components["trusttunnel-server"]["tag"])
    rep("TTC_PINNED=v1.3.0", "TTC_PINNED="+components["trusttunnel-client"]["tag"])
    rep('main() {\n  local cmd=', 'hytr_manage() {\n  local cmd=')
    rep('TT_REPO=fLex0id/trusttunnel-gateway\n', '')
    rep('# Общий для tt-endpoint.sh (ttctl) и tt-gateway.sh (ttgwctl).\n', '')
    rep('# наследие 3.0.0–3.0.1: ключ IPV6 включался автоматически',
        '# Перенос сохранённого параметра IPV6 в IPV6_EGRESS.')
    # HYTR has a standalone, ownership-aware uninstaller.
    s, removed = re.subn(r"(?ms)^srv_uninstall\(\) \{\n.*?^\}\n\n", "", s)
    if removed != 1:
        raise RuntimeError("Shared server uninstaller changed")
    # Scope the sing-box policy positively: kernel sockets can lack a skuid,
    # so a negative UID comparison followed by unconditional rejects is unsafe.
    # Preserve every existing sing-box accept/reject rule in the dedicated chain.
    rep("    meta skuid != $uid return\n    ct state established,related accept", "    meta skuid $uid jump singbox_output\n  }\n  chain singbox_output {\n    ct state established,related accept")
    # Keep the application layer, including the complete TrustTunnel server.
    rep('    elif cmd == "pin":\n        ips = []', '''    elif cmd == "pin":
        config = load_conf()
        if config.get("LINK_MODE") in ("direct-hy2","reverse-hy2"):
            port = int(config["LINK_TT_PORT"])
            if any(split_hostport(a)[1] != port for a in ep["addresses"]):
                die("TrustTunnel port does not match pairing configuration")
            write_file(PIN_FILE, "10.77.0.2:%d\\n" % port, 0o600)
            print("10.77.0.2:%d (private link)" % port)
            return 0
        ips = []''')
    rep('  a+="meta skuid ttclient ip daddr . tcp dport { $endpoints } accept"', '  a+="meta skuid ttclient ${link_oif}ip daddr . tcp dport { $endpoints } accept"')
    rep('  a+="meta skuid ttclient ip daddr . udp dport { $endpoints } accept"', '  a+="meta skuid ttclient ${link_oif}ip daddr . udp dport { $endpoints } accept"')
    rep('  local data kind addr port endpoints=\'\' dns=\'\' a=\'\'', '''  local data kind addr port endpoints='' dns='' a='' link_oif=''
  conf_load
  if hytr_is_link; then link_oif='oifname "wg-hytr" '; fi''')
    rep('  if [[ -n $dns ]]; then\n    a+="meta skuid ttclient', '  if [[ -n $dns ]] && ! hytr_is_link; then\n    a+="meta skuid ttclient')
    rep('p=${TT_PORT:-443}', 'p=${TT_PORT:-$(cf LINK_TT_PORT 443)}')
    rep('address=; p=443; continue;', 'address=; p=$(cf LINK_TT_PORT 443); continue;')
    rep('address=; user=; pass=; proto=; p=443', 'address=; user=; pass=; proto=; p=$(cf LINK_TT_PORT 443)')
    rep('  srv_select_port\n  srv_preflight_ports','''  if hytr_is_link; then
    PORT=$(cf LINK_TT_PORT)
    srv_valid_port "$PORT" || die "Некорректный порт пары"
    note "TrustTunnel port: $PORT (TCP + UDP, from pairing)"
  else srv_select_port; fi
  srv_preflight_ports''')
    # Only open public ACME in link mode. The private overlay rule is installed by link setup.
    rep('    *) fw_open 80/tcp "$PORT/tcp" "$PORT/udp" || die "Не удалось открыть порты"; ok "Файрвол: открыты 80/tcp и $PORT tcp+udp" ;;',
        '    *) if hytr_is_link; then fw_open 80/tcp || die "ACME firewall"; ok "80/tcp ACME; TrustTunnel — private overlay"; else fw_open 80/tcp "$PORT/tcp" "$PORT/udp" || die "Не удалось открыть порты"; ok "Файрвол: открыты 80/tcp и $PORT tcp+udp"; fi ;;')
    rep('none) note "Файрвол не включён — проверьте, что у хостера открыты 80/tcp и $PORT tcp+udp" ;;',
        'none) if hytr_is_link; then note "80/tcp ACME; TrustTunnel — private overlay (nft guard)"; else note "Файрвол не включён — проверьте, что у хостера открыты 80/tcp и $PORT tcp+udp"; fi ;;')
    # Keep all server key/link operations. Exported gateway keys retain original hostname and port.
    # Pinning redirects the client to the private overlay without changing the TLS identity.
    rep('  gw_guard && hy_guard && gw_health','  { ! hytr_is_link || hytr_link_check; } && gw_guard && hy_guard && gw_health')
    rep('  section "3. Сервер TrustTunnel" "Используйте готовый зарубежный сервер, tt или hytr."',
        '  section "3. Сервер TrustTunnel" "Используйте готовый зарубежный сервер, tt или hytr."\n  if hytr_is_link; then note "Private link: 10.77.0.2:$(cf LINK_TT_PORT); TLS hostname remains unchanged."; fi')
    rep('  hy_valid_port "$port" || die "Порт 443 запрещён"','  hy_valid_port "$port" || die "Порт 443 запрещён"\n  if hytr_is_link && [[ $(hytr_link_get listener) == True && $((10#$port)) == "$(hytr_link_get port)" ]]; then die "UDP/$port зарезервирован межсерверным транспортом; используйте другой порт"; fi')
    # This assertion intentionally unchanged: the existing busy-port test protects the outer listener from hopping.
    rep('  py_install || die "Не удалось установить Python-модуль"\n  conf_load',
        '''  py_install || die "Не удалось установить Python-модуль"
  conf_load
  if hytr_is_link && [[ $cmd == install ]]; then
    hytr_link_pkgs && hytr_link_apply || die "Link setup failed; retry install or use transport repair"
  fi
  if [[ $cmd == transport ]]; then hytr_transport_cmd "$r"; return; fi''')
    rep('After=network-online.target nginx.service\nWants=network-online.target\n', '''After=network-online.target nginx.service
Wants=network-online.target
$(if hytr_is_link; then printf '%s\\n' 'Requires=hytr-link-guard.service' 'After=hytr-link-guard.service wg-quick@wg-hytr.service'; fi)
''')
    rep('After=network-online.target firewalld.service\nWants=network-online.target\n[Service]\nUser=ttclient', '''After=network-online.target firewalld.service
Wants=network-online.target
$(if hytr_is_link; then printf '%s\\n' 'Requires=hytr-link-guard.service' 'After=hytr-link-guard.service wg-quick@wg-hytr.service hytr-transport.service'; fi)
[Service]
User=ttclient''')
    # Preserve the original menus; append one submenu per role, including recovery.
    rep('mi 3 "Журнал"; mi 0 "Выход"; mpick c','mi 3 "Журнал"; mi 4 "Межсерверный транспорт"; mi 0 "Выход"; mpick c')
    rep('        3) "$BIN" logs ;;','        3) "$BIN" logs ;; 4) hytr_transport_menu ;;')
    rep('mi 22 "Уведомления Telegram"; mi 0 "Выход"','mi 22 "Уведомления Telegram"; mi 23 "Межсерверный транспорт"; mi 0 "Выход"')
    rep('21) "$BIN" doctor ;; 22) "$BIN" notify ;;','21) "$BIN" doctor ;; 22) "$BIN" notify ;; 23) hytr_transport_menu ;;')
    rep('mi 16 "Диагностика"; mi 0 "Выход"','mi 16 "Диагностика"; mi 17 "Межсерверный транспорт"; mi 0 "Выход"')
    rep('15) "$BIN" settings ;; 16) "$BIN" doctor ;;','15) "$BIN" settings ;; 16) "$BIN" doctor ;; 17) hytr_transport_menu ;;')
    rep('      kv "TrustTunnel" "$(dot_state trusttunnel-client)"','      kv "TrustTunnel" "$(dot_state trusttunnel-client)"\n      kv "Транспорт" "$(cf LINK_MODE direct-tt)"')
    rep('      kv "TrustTunnel" "$(dot_state trusttunnel) · $(srv_domain)"','      kv "TrustTunnel" "$(dot_state trusttunnel) · $(srv_domain):$(srv_port)"\n      kv "Транспорт" "$(cf LINK_MODE direct-tt)"')
    rep('  note "Журнал: hytr logs. Не публикуйте ключи и необработанные журналы."','  if hytr_is_link; then hytr_link_status; fi\n  note "Журнал: hytr logs. Не публикуйте ключи и необработанные журналы."')
    # The independent distribution uses stable GitHub Releases, not a mutable development branch.
    rep('  if ! fetch "https://raw.githubusercontent.com/$TT_REPO/main/hytr/VERSION" "$tmp/version"; then rm -rf "$tmp"; return 1; fi\n  ver=$(cat "$tmp/version")',
        '  local tag\n  tag=$(gh_latest "$HYTR_RELEASE_REPO")\n  ver=${tag#v}\n  if [[ -z $ver ]]; then rm -rf "$tmp"; warn "Стабильный релиз HYTR недоступен"; return 1; fi')
    rep('https://github.com/$TT_REPO/releases/download/hytr-v$ver/hytr.sh.sha256','https://github.com/$HYTR_RELEASE_REPO/releases/download/v$ver/hytr.sh.sha256')
    rep('https://github.com/$TT_REPO/releases/download/hytr-v$ver/hytr.sh','https://github.com/$HYTR_RELEASE_REPO/releases/download/v$ver/hytr.sh')
    # Fresh-install rollback: do not restart units that were absent before application.
    rep('  local -a changed=() acts=()', '  local -a changed=() acts=()\n  local -A old_active=() old_enabled=() old_load=()')
    rep('  for line in "${changed[@]}"; do\n    IFS=\'|\' read -r f dst mode own act <<<"$line"\n    done_count=', '''  local action u
  for action in "${acts[@]}"; do
    case $action in restart:*|reload:*) u=${action#*:};; nginx) u=nginx;; *) continue;; esac
    old_active[$u]=$(systemctl is-active "$u" 2>/dev/null || true)
    old_enabled[$u]=$(systemctl is-enabled "$u" 2>/dev/null || true)
    old_load[$u]=$(systemctl show "$u" -p LoadState --value 2>/dev/null || true)
  done
  for line in "${changed[@]}"; do
    IFS='|' read -r f dst mode own act <<<"$line"
    done_count=''')
    rep('  if (( rc )); then\n    for ((i = done_count;', '''  if (( rc )); then
    if (( activated )); then
      journalctl -u trusttunnel-client -u sing-box -u trusttunnel -n 40 --no-pager >>"$LOG" 2>&1 || true
      for u in "${!old_load[@]}"; do
        if [[ ${old_load[$u]} == not-found || -z ${old_load[$u]} ]]; then
          systemctl stop "$u" >>"$LOG" 2>&1 || true
          systemctl disable "$u" >>"$LOG" 2>&1 || true
        fi
      done
    fi
    for ((i = done_count;''')
    rep('      apply_actions "${acts[@]}" >>"$LOG" 2>&1 || rollback_rc=1', '''      systemctl daemon-reload >>"$LOG" 2>&1 || rollback_rc=1
      for u in "${!old_load[@]}"; do
        [[ ${old_load[$u]} != not-found && -n ${old_load[$u]} ]] || continue
        if [[ ${old_enabled[$u]} == disabled ]]; then systemctl disable "$u" >>"$LOG" 2>&1 || rollback_rc=1; fi
        if [[ ${old_active[$u]} == active ]]; then systemctl restart "$u" >>"$LOG" 2>&1 || rollback_rc=1
        else systemctl stop "$u" >>"$LOG" 2>&1 || rollback_rc=1; fi
      done''')
    rep('  err "Нет выхода через TrustTunnel"; return 1','  journalctl -u trusttunnel-client -u sing-box -n 40 --no-pager >>"$LOG" 2>&1 || true\n  err "Нет выхода через TrustTunnel"; return 1')

    # A pinned upstream client is used only in link mode. A source build with
    # no CI-produced checksums must fail closed instead of silently using the
    # official client, which ignores SOCKS bound_if in v1.3.0.
    hashes={a: resolve(lock, "hytr-client", a)[1]["sha256"] for a in ("x86_64","aarch64")}
    rep("SELF_VERSION="+ver, "SELF_VERSION="+ver+"\nHYTR_TTC_HASH_X86_64="+hashes.get("x86_64","")+"\nHYTR_TTC_HASH_AARCH64="+hashes.get("aarch64",""))
    rep('    write_file(os.path.join(out, "trusttunnel_client.toml"), "\\n".join(lines), 0o640)', '''    if c.get("LINK_MODE") in ("direct-hy2","reverse-hy2"):
        lines.insert(-1, 'bound_if = "wg-hytr"')
    write_file(os.path.join(out, "trusttunnel_client.toml"), "\\n".join(lines), 0o640)''')
    rep('gw_stage() {\n  local s=$1', '''gw_stage() {
  local s=$1
  if hytr_is_link; then hytr_client_prepare || return 1; fi''')
    rep('gw_units() {\n  local d=$1', '''gw_units() {
  local d=$1 client_bin
  client_bin=$(hytr_client_path) || return 1''')
    rep('ExecStart=$TTC_DIR/trusttunnel_client --config $TTC_DIR/trusttunnel_client.toml', 'ExecStart=$client_bin --config $TTC_DIR/trusttunnel_client.toml')
    rep('gw_update_client() {\n  local cur want bk', '''gw_update_client() {
  if hytr_is_link; then
    section "Клиент TrustTunnel" "HYTR: проверенная сборка с привязкой SOCKS к wg-hytr"
    if [[ -n ${1:-} && $1 != 1.3.0-r2 ]]; then err "Обновление link-клиента выполняется через проверенный релиз HYTR"; return 1; fi
    hytr_client_prepare && gw_apply || return 1
    ok "Клиент HYTR 1.3.0-r2 проверен"
    return 0
  fi
  local cur want bk''')
    # The server hook runs before its listening TCP socket is created.
    rep('WorkingDirectory=$TT_DIR\nExecStart=$TT_DIR/trusttunnel_endpoint', 'WorkingDirectory=$TT_DIR\nExecStartPre=+$BIN tune-tcp\nExecStart=$TT_DIR/trusttunnel_endpoint')
    rep('mi 23 "Межсерверный транспорт"; mi 0 "Выход"', 'mi 23 "Межсерверный транспорт"; mi 24 "Сеть и производительность"; mi 0 "Выход"')
    rep('23) hytr_transport_menu ;;', '23) hytr_transport_menu ;; 24) hytr_network_menu ;;')
    rep('mi 17 "Межсерверный транспорт"; mi 0 "Выход"', 'mi 17 "Межсерверный транспорт"; mi 18 "Сеть и производительность"; mi 0 "Выход"')
    rep('17) hytr_transport_menu ;;', '17) hytr_transport_menu ;; 18) hytr_network_menu ;;')
    rep('mi 12 "Защитный список" "$(cf RU_GUARD 1)"; mi 0 "Назад"', 'mi 12 "Защитный список" "$(cf RU_GUARD 1)"; mi 13 "Почему выбран маршрут домена"; mi 0 "Назад"')
    rep('      10|11|12) d=; local default key', '      13) d=; ask d "Домен" "" "" ""; "$BIN" ru explain "$d" ;;\n      10|11|12) d=; local default key')
    s=apply_install_overlay(s)
    # Gecko is optional and does not change existing ingress defaults or HYT.
    rep("if m not in (\"salamander\", \"none\"):", "if m not in (\"salamander\", \"none\", \"gecko\"):")
    rep("die(\"режим: salamander или none\")", "die(\"режим: salamander, none или gecko\")")
    rep("if hy_mode(c)==\"salamander\":\n            q.update({\"obfs\":\"salamander\",\"obfs-password\":data[\"obfs\"]})", "if hy_mode(c)!=\"none\":\n            q.update({\"obfs\":hy_mode(c),\"obfs-password\":data[\"obfs\"]})")
    rep("if mode==\"salamander\":\n        inbound[\"obfs\"]={\"type\":\"salamander\",\"password\":data[\"obfs\"]}", "if mode!=\"none\":\n        inbound[\"obfs\"]={\"type\":mode,\"password\":data[\"obfs\"]}")
    rep("choose mode \"Обфускация\" \"$(cf HY_MODE salamander)\" \"salamander|Salamander|\" \"none|Без обфускации|\"", "choose mode \"Обфускация\" \"$(cf HY_MODE salamander)\" \"salamander|Salamander|\" \"none|Без обфускации|\" \"gecko|Gecko (экспериментальный)|Требуется поддержка клиента\"")
    rep("choose value \"Обфускация\" \"$(cf HY_MODE)\" \"salamander|Salamander|\" \"none|Без обфускации|\"", "choose value \"Обфускация\" \"$(cf HY_MODE)\" \"salamander|Salamander|\" \"none|Без обфускации|\" \"gecko|Gecko (экспериментальный)|Требуется поддержка клиента\"")
    rep("[[ $mode == salamander || $mode == none ]] || die \"Неверный режим\"", "[[ $mode == salamander || $mode == none || $mode == gecko ]] || die \"Неверный режим\"")
    rep("[[ $r == salamander || $r == none ]] || die \"obfs salamander|none\"", "[[ $r == salamander || $r == none || $r == gecko ]] || die \"obfs salamander|none|gecko\"")
    rep("           obfs salamander|none | hop", "           obfs salamander|none|gecko | hop")
    # gw_apply already validates the generated sing-box configuration and rolls back on failure.
    # Optional outer IPv6 only; the application and all existing IPv4 routes remain unchanged.
    rep("      iface=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i==\"dev\"){print $(i+1);exit}}')", "      iface=${HYTR_FW_IF:-}; if [[ -z $iface ]]; then iface=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i==\"dev\"){print $(i+1);exit}}'); fi")
    rep("def hy_cmd(args):", "def hy_ingress_address(c):\n    value = c.get(\"HY_LISTEN\", \"0.0.0.0\")\n    if value in (\"0.0.0.0\", \"::\"):\n        return value\n    a = ipaddress.IPv6Address(value)\n    if not a.is_global or a.is_multicast or a not in ipaddress.IPv6Network(\"2000::/3\") or a.scope_id is not None:\n        die(\"некорректный IPv6 шлюза\")\n    return str(a)\n\ndef hy_profile_host(c, domain, family):\n    import socket\n    listen = hy_ingress_address(c)\n    if family == \"auto\":\n        return domain if listen in (\"0.0.0.0\", \"::\") else \"[\"+listen+\"]\"\n    if family not in (\"ipv4\", \"ipv6\"):\n        die(\"профиль: auto, ipv4 или ipv6\")\n    if family == \"ipv4\" and listen not in (\"0.0.0.0\", \"::\"):\n        die(\"IPv4 вход отключён\")\n    if family == \"ipv6\" and listen == \"0.0.0.0\":\n        die(\"IPv6 вход отключён\")\n    if family == \"ipv6\" and listen != \"::\":\n        return \"[\"+listen+\"]\"\n    af = socket.AF_INET if family == \"ipv4\" else socket.AF_INET6\n    try:\n        records = socket.getaddrinfo(domain, None, af, socket.SOCK_DGRAM)\n    except OSError:\n        die(\"нет DNS-записи для профиля \"+family)\n    ips = sorted({ipaddress.ip_address(r[4][0]) for r in records})\n    ips = [a for a in ips if a.is_global and not a.is_multicast and (a.version == 4 or (a.scope_id is None and a in ipaddress.IPv6Network(\"2000::/3\")))]\n    if not ips:\n        die(\"нет публичного адреса для профиля \"+family)\n    return str(ips[0]) if family == \"ipv4\" else \"[\"+str(ips[0])+\"]\"\n\ndef hy_cmd(args):")
    rep("        port, hop = str(hy_port(c)), hy_hop(c)", "        family = args[2].lower() if len(args) > 2 else \"auto\"\n        if len(args) > 3: die(\"лишние параметры профиля\")\n        host = hy_profile_host(c, host, family)\n        port, hop = str(hy_port(c)), hy_hop(c)")
    rep("quote(name,safe=\"\")))\n        return 0\n    else: die(\"неизвестная команда\")", "quote(name if family==\"auto\" else name+\"-\"+family,safe=\"\")))\n        return 0\n    else: die(\"неизвестная команда\")")
    rep("\"tag\":\"hy2-in\",\"listen\":\"0.0.0.0\",\"listen_port\":hy_port(c)", "\"tag\":\"hy2-in\",\"listen\":hy_ingress_address(c),\"listen_port\":hy_port(c)")
    rep("  local dns uid hop port table=''", "  local dns uid hop port table='' table6='' listen\n  listen=$(cf HY_LISTEN 0.0.0.0)\n  if [[ $listen != :: && $listen != 0.0.0.0 ]]; then hytr_ipv6_assigned \"$listen\" || { err \"Недоступен IPv6 входа\"; return 1; }; fi")
    rep("  # Всё применяется одной транзакцией; при выключенном port hopping таблицы hytr_hop не остаётся.", "  if [[ -n $hop && $listen != 0.0.0.0 ]]; then\n    if [[ $listen == :: ]]; then\n      table6=\"table ip6 hytr_hop {\n  chain prerouting {\n    type nat hook prerouting priority dstnat; policy accept;\n    iifname != \\\"lo\\\" fib daddr type local udp dport $hop counter redirect to :$port\n  }\n}\"\n    else\n      table=''\n      table6=\"table ip6 hytr_hop {\n  chain prerouting {\n    type nat hook prerouting priority dstnat; policy accept;\n    iifname != \\\"lo\\\" ip6 daddr $listen udp dport $hop counter dnat to [$listen]:$port\n  }\n}\"\n    fi\n  fi\n  # Обе семьи обновляются одной транзакцией; чужие таблицы не затрагиваются.")
    rep("delete table ip hytr_hop\n$table", "delete table ip hytr_hop\ntable ip6 hytr_hop\ndelete table ip6 hytr_hop\n$table\n$table6")
    rep("    nft list table ip hytr_hop | grep -F \"redirect to :$(cf HY_PORT)\" >/dev/null || { err \"Port hopping не включился\"; return 1; }", "    local listen\n    listen=$(cf HY_LISTEN 0.0.0.0)\n    if [[ $listen == 0.0.0.0 || $listen == :: ]]; then\n      nft list table ip hytr_hop | grep -F \"redirect to :$(cf HY_PORT)\" >/dev/null || { err \"IPv4 Port hopping не включился\"; return 1; }\n    fi\n    if [[ $listen == :: ]]; then\n      nft list table ip6 hytr_hop | grep -F \"redirect to :$(cf HY_PORT)\" >/dev/null || { err \"IPv6 Port hopping не включился\"; return 1; }\n    elif [[ $listen != 0.0.0.0 ]]; then\n      nft list table ip6 hytr_hop | grep -F \"dnat to [$listen]:$(cf HY_PORT)\" >/dev/null || { err \"IPv6 Port hopping не включился\"; return 1; }\n    fi")
    rep("local host port mode names='' cert key cmode=external hop tp_source='' existing=0", "local host port mode names='' cert key cmode=external hop tp_source='' existing=0 listen")
    rep("  host=$(norm_domain \"$host\") || die \"Некорректный FQDN\"", "  host=$(norm_domain \"$host\") || die \"Некорректный FQDN\"\n  listen=$(cf HY_LISTEN 0.0.0.0)\n  if (( ! existing )); then\n    listen=$(hytr_pick_ingress_address \"$listen\") || die \"IPv6 входа не готов\"\n  elif [[ $listen == :: ]]; then\n    hytr_ipv6_source >/dev/null || die \"IPv6 входа недоступен\"\n  elif [[ $listen != 0.0.0.0 ]]; then\n    hytr_ipv6_routed \"$listen\" || die \"Сохранённый IPv6 входа недоступен\"\n  fi\n  if [[ $listen == :: ]]; then note \"Вход: Dual Stack; TLS SNI $host\"; elif [[ $listen != 0.0.0.0 ]]; then note \"Вход: IPv6 $listen; TLS SNI остаётся $host\"; fi")
    rep("conf_set ROLE gateway HY_HOST \"$host\" HY_PORT \"$port\" HY_MODE \"$mode\"", "conf_set ROLE gateway HY_HOST \"$host\" HY_PORT \"$port\" HY_MODE \"$mode\" HY_LISTEN \"$listen\"")
    rep("  if ! gw_apply; then\n    if [[ -n $install_backup ]]; then", "  if ! hytr_ingress_apply; then\n    if [[ -n $install_backup ]]; then")
    rep("  fw_open \"$port/udp\" || { systemctl stop sing-box; die \"Не удалось открыть UDP/$port\"; }", "")
    rep("&& gw_apply && fw_open \"$(cf HY_PORT)/udp\" && systemctl enable", "&& gw_apply && hytr_open_ingress \"$(cf HY_PORT)/udp\" && systemctl enable")
    rep("nft delete table ip hytr_hop 2>/dev/null || true; } && fw_close", "nft delete table ip hytr_hop 2>/dev/null || true; nft delete table ip6 hytr_hop 2>/dev/null || true; } && fw_close")
    rep("  kv \"Вход\" \"$(cf HY_HOST):$(cf HY_PORT)/UDP · $(cf HY_MODE)\"", "  kv \"Вход\" \"$(cf HY_HOST):$(cf HY_PORT)/UDP · $(cf HY_MODE)\"\n  kv \"Адрес входа\" \"$(cf HY_LISTEN 0.0.0.0)\"")
    rep("    install) hytr_event INFO \"Роль: $(role); режим: $(cf LINK_MODE direct-tt)\"", "    install) hytr_ipv6_report\n      hytr_event INFO \"Роль: $(role); режим: $(cf LINK_MODE direct-tt)\"")
    rep("hy_links() { # в stdout только ссылки, пояснения — в stderr\n  local uri alt\n  uri=$(py hy uri \"$1\") || return 1\n  printf '%s\\n' \"$uri\"\n  [[ -n $(cf HY_HOP) ]] || return 0\n  alt=$(py hy uri-ports \"$1\") || return 1\n  note \"Выше — ссылка с параметром mport: приложение без его поддержки подключится на основной порт без прыжков.\" >&2\n  note \"Ниже — для официального клиента Hysteria (диапазон на месте порта):\" >&2\n  printf '%s\\n' \"$alt\"\n}", "hy_links() { # в stdout только ссылки, пояснения — в stderr\n  local uri alt family=${2:-auto} f\n  if [[ $family == all ]]; then\n    hy_links \"$1\" auto || return 1\n    for f in ipv4 ipv6; do\n      if ! hy_links \"$1\" \"$f\"; then warn \"Профиль $f недоступен: проверьте DNS\" >&2; fi\n    done\n    return 0\n  fi\n  uri=$(py hy uri \"$1\" \"$family\") || return 1\n  if [[ $(cf HY_LISTEN 0.0.0.0) == :: ]]; then note \"Профиль: $family\" >&2; fi\n  printf '%s\\n' \"$uri\"\n  [[ -n $(cf HY_HOP) ]] || return 0\n  alt=$(py hy uri-ports \"$1\" \"$family\") || return 1\n  note \"Выше — ссылка с параметром mport; ниже — для официального клиента Hysteria:\" >&2\n  printf '%s\\n' \"$alt\"\n}")
    rep("  hy_links \"$1\" || return 1", "  if [[ $(cf HY_LISTEN 0.0.0.0) == :: ]]; then hy_links \"$1\" all || return 1; else hy_links \"$1\" || return 1; fi")
    rep("    show) need_role gateway; hy_links \"$r\" ;;", "    show) need_role gateway; if [[ -n ${3:-} ]]; then hy_links \"$r\" \"$3\"; elif [[ $(cf HY_LISTEN 0.0.0.0) == :: ]]; then hy_links \"$r\" all; else hy_links \"$r\"; fi ;;")
    rep("    qr) need_role gateway; local uri; uri=$(py hy uri \"$r\")", "    qr) need_role gateway; local uri; uri=$(py hy uri \"$r\" \"${3:-auto}\")")
    rep("           udp auto|tunnel|block | disable | enable | renew", "           udp auto|tunnel|block | disable | enable | renew\n           ingress [status|ipv4|ipv6|dual] [IPv6]\n           show NAME [auto|ipv4|ipv6|all] | qr NAME [auto|ipv4|ipv6]")
    rep("mi 24 \"Сеть и производительность\"; mi 0 \"Выход\"", "mi 24 \"Сеть и производительность\"; mi 25 \"Семейство IP входа\"; mi 0 \"Выход\"")
    rep("24) hytr_network_menu ;;", "24) hytr_network_menu ;; 25) hytr_ingress_menu ;;")
    s=apply_traefik_overlay(s, components["sing-box"])
    rep('ExecStartPre=+$BIN tune-tcp\n', '$(hytr_egress_unit "${1:-}")\nExecStartPre=+$BIN tune-tcp\n')
    rep('  srv_unit >"$s/trusttunnel.service"',
        '  hytr_egress_stage "$s" || return 1\n  srv_unit "$s" >"$s/trusttunnel.service"')
    rep('vpn.toml|$TT_DIR/vpn.toml|600|root:root|restart:trusttunnel',
        '''egress.nft|$ETC/egress.nft|600|root:root|restart:trusttunnel
$([[ ! -f $s/egress-resolv.conf ]] || printf '%s\\n' \
  "egress-resolv.conf|$ETC/egress-resolv.conf|644|root:root|restart:trusttunnel" \
  "egress-nsswitch.conf|$ETC/egress-nsswitch.conf|644|root:root|restart:trusttunnel")
vpn.toml|$TT_DIR/vpn.toml|600|root:root|restart:trusttunnel''')
    rep('  card "Проверьте настройки"\n  kv "Сервер"',
        '  hytr_egress_select HYTR_EGRESS_IP || die "Не удалось получить список выходных IP"\n  card "Проверьте настройки"\n  kv "Выход пользователей" "${HYTR_EGRESS_IP:-основной IP-адрес}"\n  kv "Сервер"')
    rep('    IPV6_EGRESS "$(cf IPV6_EGRESS 0)"',
        '    IPV6_EGRESS "$(cf IPV6_EGRESS 0)" EGRESS_IP "$HYTR_EGRESS_IP" || die "Не удалось сохранить параметры сервера"')
    rep('    head = [\n        \'listen_address', '    egress_ip = c.get("EGRESS_IP")\n    ipv6_egress = ":" in egress_ip if egress_ip else c.get("IPV6_EGRESS") == "1"\n    head = [\n        \'listen_address')
    rep('("true" if c.get("IPV6_EGRESS") == "1" else "false")', '("true" if ipv6_egress else "false")')
    rep('    settings) need_role server; srv_settings_menu ;;',
        '    settings) need_role server; srv_settings_menu ;;\n    egress) need_role server; hytr_egress_cmd "$r" "${3:-}" ;;')
    rep('  server: add NAME | del NAME | users | key NAME | link NAME',
        '  server: add NAME | del NAME | users | key NAME | link NAME\n          egress [status|menu|off|set IP]')
    rep('# Настройки tt. Меняйте командами hytr', '# Настройки HYTR. Меняйте командами hytr')
    rep('    for net in DEFAULT_DENY + read_cidrs(DENY_LIST):', '    for net in DEFAULT_DENY:')
    rep('# Создано tt: сети, недоступные пользователям VPN (tt → Настройки → Запрещённые адреса).',
        '# Создано HYTR. Правила входящих подключений TrustTunnel.')
    rep('COMMANDS = {\n', 'COMMANDS = {\n    "deny-cidrs": lambda _: print("\\n".join(read_cidrs(DENY_LIST))),\n')
    # Use the exact binaries from successful A/B run 48814425442.
    hy_hashes={a: resolve(lock, "hysteria2", a)[1]["sha256"] for a in ("amd64","arm64")}
    rep("HYTR_RELEASE_REPO=fLex0id/hytr", "HYTR_RELEASE_REPO=fLex0id/hytr\nHYTR_HY_HASH_AMD64="+hy_hashes.get("amd64","")+"\nHYTR_HY_HASH_ARM64="+hy_hashes.get("arm64",""))
    # Use the measured 512 KiB stream receive window, not a global TCP tweak.
    rep('[listen_protocols.http2]\n\n[listen_protocols.quic]', '[listen_protocols.http2]\ninitial_stream_window_size = 524288\n\n[listen_protocols.quic]')
    # Install DNS tooling before domain selection. Existing deployments get it
    # on the explicit apply (including the existing transactional updater).
    rep('  pkg_install python3 ca-certificates || die "Не удалось установить базовые зависимости"', '  pkg_install python3 ca-certificates || die "Не удалось установить базовые зависимости"\n    hytr_dns_dependencies || die "Не удалось установить DNS-диагностику"')
    rep('  DOMAIN=$(norm_domain "$DOMAIN")\n', '  DOMAIN=$(norm_domain "$DOMAIN")\n  hytr_hosts_prepare "$DOMAIN"\n')
    rep('  DECOY_DOMAIN=$(norm_domain "$DECOY_DOMAIN"); [[ $DECOY_DOMAIN == "$DOMAIN" ]] && DECOY_DOMAIN=\n', '  DECOY_DOMAIN=$(norm_domain "$DECOY_DOMAIN"); [[ $DECOY_DOMAIN == "$DOMAIN" ]] && DECOY_DOMAIN=\n  hytr_hosts_prepare "$DECOY_DOMAIN"\n')
    rep('  host=$(norm_domain "$host") || die "Некорректный FQDN"\n', '  host=$(norm_domain "$host") || die "Некорректный FQDN"\n  hytr_hosts_prepare "$host"\n')
    rep('    apply) role_apply ;;', '    apply) hytr_dns_dependencies || return 1\n      hytr_hosts_prepare "$(cf DOMAIN)" "$(cf DECOY_DOMAIN)" "$(cf HY_HOST)"\n      hytr_link_upgrade_apply ;;')
    rep('  kv "Вход" "$(cf HY_HOST):$(cf HY_PORT)/UDP · $(cf HY_MODE)"', '  kv "Вход" "$(cf HY_HOST):$(cf HY_PORT)/UDP · $(cf HY_MODE)"\n  local dns_summary\n  if dns_summary=$(hytr_server_dns_check "$(cf HY_HOST)" "$(public_ip)"); then ok "DNS/NSS: $dns_summary"; else warn "DNS/NSS: $dns_summary"; fi')
    code=(ROOT/"hytr/link.py").read_text().rstrip()
    link="\n".join((ROOT/"hytr"/name).read_text() for name in ("install_ui.sh","secret_input.sh","server_certificates.sh","traefik.sh","performance.sh","routing.sh","link.sh"))
    rep('\nmain "$@"\n','\n'+link+'\nhytr_link_python() {\n  cat <<\'HYTR_LINK_PY_EOF\'\n'+code+'\nHYTR_LINK_PY_EOF\n}\nmain "$@"\n')
    # These literals occur in inherited prompts, paths and version guards.
    # Replacing the complete approved versions preserves the old bytes for 0.3.6.
    s=s.replace("1.3.0-r2", components["hytr-client"]["version"])
    s=s.replace("2.14.0-q2048-r1", components["hysteria2"]["version"])
    py=s.split("  cat <<'HYTR_PY_EOF'\n",1)[1].split("\nHYTR_PY_EOF\n",1)[0]+"\n"
    compile(py,"tt.py","exec")
    compile(code,"link.py","exec")
    s=re.sub(r"(?m)^PY_SHA=[a-f0-9]+$", "PY_SHA="+hashlib.sha256(py.encode()).hexdigest()[:16],s,count=1)
    p=ROOT/"dist/hytr.sh"
    p.write_text(s);p.chmod(0o755)
    subprocess.run(["bash","-n",str(p)],check=True)
    lock_bytes=(ROOT/"components.lock.json").read_bytes()
    (p.parent/"components.lock.json").write_bytes(lock_bytes)
    (p.parent/"components.lock.json.sha256").write_text(hashlib.sha256(lock_bytes).hexdigest()+"  components.lock.json\n")
    print("HYTR built:",p,hashlib.sha256(p.read_bytes()).hexdigest())
if __name__=="__main__": main()
