"""HYTR-only installation UI and foreign certificate overlay; HYT sources stay intact."""
import re

def apply(s):
    def rep(old,new):
        nonlocal s
        if s.count(old)!=1:
            raise RuntimeError("HYTR install overlay mismatch: "+old[:100])
        s=s.replace(old,new,1)
    rep('  dns_explain_app\n  if [[ -n ${APP_DNS:-} ]]; then ok "DNS: $(dns_name "$APP_DNS")"\n  else APP_DNS=$(cf APP_DNS); [[ -f $CONF ]] || APP_DNS=; pick_app_dns cloudflare; fi', '  hytr_app_dns_install')
    # HYTR-only A/AAAA checks; keep the shared TT/HYT sources unchanged.
    rep("Создайте у регистратора A-запись: домен → ${ip:-IP этого сервера}.", "DNS: A → ${ip:-IPv4 этого сервера}; AAAA → глобальный IPv6 этого VPS. Для IPv6-only достаточно AAAA.")
    rep("  r=$(resolve4 \"$DOMAIN\")\n  if [[ -n $r && $r == \"$ip\" ]]; then ok \"$DOMAIN → $r\"\n  else warn \"$DOMAIN пока указывает ${r:+на $r}${r:-в никуда}. Создайте запись — проверю ещё раз перед выпуском сертификата.\"; fi", "  if r=$(hytr_server_dns_check \"$DOMAIN\" \"$ip\"); then ok \"$DOMAIN: $r\"\n  else warn \"$DOMAIN: $r. Перед новым выпуском сертификата DNS будет проверен повторно.\"; fi")
    rep("      dnsip=$(resolve4 \"$d\")\n      chk \"DNS: $d → ${dnsip:-нет записи}\" '[[ -n $ip && $dnsip == \"$ip\" ]]'", "      if dnsip=$(hytr_server_dns_check \"$d\" \"$ip\"); then ok \"DNS: $d: $dnsip\"\n      else err \"DNS: $d: $dnsip\"; fi")
    rep("        r=$(resolve4 \"$d\")\n        if [[ -n $r && $r == \"$ip\" ]]; then ok \"DNS: $d → $r\"; else err \"DNS: $d → ${r:-нет записи} (нужно $ip)\"; bad=1; fi", "        if r=$(hytr_server_dns_check \"$d\" \"$ip\"); then ok \"DNS: $d: $r\"\n        else err \"DNS: $d: $r\"; bad=1; fi")
    rep("      yesno \"Проверить ещё раз?\" y || die \"Создайте A-запись и запустите установку снова\"", "      yesno \"Проверить ещё раз?\" y || die \"Исправьте A/AAAA и запустите установку снова\"")
    rep("    until run \"Выпуск сертификата Let's Encrypt\" cert_issue; do", "    for d in \"$DOMAIN\" ${DECOY_DOMAIN:+\"$DECOY_DOMAIN\"}; do\n      hytr_server_acme_ipv6 \"$d\" \"$ip\" || die \"IPv6 HTTP-01: проверьте DNS и доступность TCP/80\"\n    done\n    until run \"Выпуск сертификата Let's Encrypt\" cert_issue; do")
    # Keep public function names used by existing regression fixtures.
    s,n=re.subn(r"(?ms)^hy_welcome\(\) \{\n.*?^\}", "hy_welcome() { hytr_welcome \"$@\"; }", s)
    assert n==1
    rep('section() { printf', 'hytr_original_section() { printf')
    rep('run() {\n  local msg=', 'hytr_original_run() {\n  local msg=')
    rep('die()  { printf', 'hytr_original_die()  { printf')
    rep('pkg_install() {\n  case $PM', 'hytr_original_pkg_install() {\n  case $PM')
    rep('      choose r "Роль VPS" server "server|TrustTunnel сервер за рубежом|устанавливается первым" "gateway|Hysteria2 шлюз|устанавливается вторым" "exit|Выход|"',
        '      choose r "Роль этого VPS" server "server|VPS-2 — зарубежный сервер TrustTunnel|первый этап Direct TrustTunnel" "gateway|VPS-1 — шлюз Hysteria2|после получения ключа с VPS-2" "exit|Выход|"')
    rep('    install) if [[ $(role) == server ]]; then srv_install; else gw_install; fi ;;',
        '    install) hytr_event INFO "Роль: $(role); режим: $(cf LINK_MODE direct-tt)"\n      if [[ $(role) == server ]]; then srv_install; else gw_install; fi\n      local install_rc=$?\n      if (( install_rc == 0 )); then hytr_install_memo; fi\n      return "$install_rc" ;;')
    rep('  if [[ $cmd == menu ]]; then\n    [[ $(cf EDITION) == hytr ]]', '  if [[ $cmd == install ]]; then hytr_install_start; fi\n  if [[ $cmd == menu ]]; then\n    [[ $(cf EDITION) == hytr ]]')
    rep('    logs) tail -n 60 "$LOG" ;;','    logs) if [[ $r == install ]]; then hytr_install_log_latest; else tail -n 60 "$LOG"; fi ;;')
    rep('  ok "Сайт «${DECOY_INFO#* }» готов — $(theme_name "${DECOY_INFO%% *}")"','  ok "Сайт готов — $(theme_name "$(cf THEME random)")"')
    rep('    hy_welcome\n    pkg_install python3 ca-certificates', '    hy_welcome "$r"\n    pkg_install python3 ca-certificates')
    rep('    hytr_link_pkgs && hytr_link_apply || die "Link setup failed; retry install or use transport repair"',
        '    section "Проверка межсерверного транспорта"\n    if [[ ${HYTR_LINK_PREPARED:-0} != 1 ]] || ! hytr_link_check; then\n      hytr_link_pkgs && hytr_link_apply >>"$LOG" 2>&1 || die "Транспорт не готов; повторите install или hytr transport repair"\n    fi\n    ok "Межсерверные службы готовы"')
    rep('  UI_STEP=$((UI_STEP + 1))\n  printf', '  UI_STEP=$((UI_STEP + 1))\n  hytr_event INFO "Шаг $UI_STEP/$UI_STEPS: $*"\n  printf')
    rep('    yesno "Вернуться к выбору сертификата?" y || die', '    hytr_event ERROR "TLS Hysteria2: источник не прошёл проверку"\n    yesno "Вернуться к выбору сертификата?" y || die')
    # Only the server certificate paths are extended. Application ingress and
    # every transport, firewall guard, endpoint pin, and client binary stay intact.
    rep('cert_dir() { echo "$ETC/certs/$(srv_domain)"; }','cert_dir() { hytr_srv_cert_dir; }')
    rep('def cert_dir(conf):\n    return os.path.join(ETC, "certs", conf.get("DOMAIN", ""))',
        '''def cert_dir(conf):
    if conf.get("CERT_CLIENT") in ("teleport", "external"):
        path = conf.get("HYTR_SERVER_CERT_DIR", "")
        if os.path.dirname(path) != os.path.join(ETC, "hytr-certs") or not re.fullmatch(r"gen-[A-Za-z0-9]+", os.path.basename(path)):
            die("Invalid server certificate generation")
        return path
    return os.path.join(ETC, "certs", conf.get("DOMAIN", ""))''')
    rep('srv_nginx_main() {\n  local usr=nginx', 'hytr_original_srv_nginx_main() {\n  local usr=nginx')
    rep('  for p in 80 "$PORT"; do','  local -a ports=("$PORT")\n  if hytr_srv_uses_webroot; then ports=(80 "$PORT"); fi\n  for p in "${ports[@]}"; do')
    rep('  ok "Проверка портов 80/tcp и $PORT tcp+udp завершена"',
        '  if hytr_srv_uses_webroot; then ok "Проверка портов 80/tcp и $PORT tcp+udp завершена"; else ok "Проверка порта $PORT tcp+udp завершена; TCP/80 для сертификата не нужен"; fi')
    rep('  srv_preflight_ports\n  srv_questions','  srv_questions\n  srv_preflight_ports')
    rep('srv_install() {\n  steps 7','''srv_install() {
  local HYTR_SRV_CERT_MODE=${HYTR_SERVER_CERT_MODE:-} HYTR_SRV_SOURCE= HYTR_SRV_KEY= HYTR_SRV_STAGE= ACME_CLIENT_OVERRIDE=${ACME_CLIENT:-}
  local old_client old_dir old_source old_pem old_key old_egress HYTR_EGRESS_IP
  if [[ ${CERT_SELF_SIGNED:-0} == 1 ]]; then HYTR_SRV_CERT_MODE=self; fi
  case $HYTR_SRV_CERT_MODE in ""|teleport|external|acme|certbot|self) ;; *) die "Недопустимый HYTR_SERVER_CERT_MODE" ;; esac
  old_client=$(cf CERT_CLIENT); old_dir=$(cf HYTR_SERVER_CERT_DIR); old_source=$(cf HYTR_SERVER_TP_SOURCE)
  old_pem=$(cf HYTR_SERVER_PEM_CERT); old_key=$(cf HYTR_SERVER_PEM_KEY); old_egress=$(cf EGRESS_IP)
  steps 7''')
    rep('Дополнительные параметры (сайт-заглушка, сертификаты)?','Дополнительные параметры сайта-заглушки?')
    rep('''    if [[ ${CERT_SELF_SIGNED:-0} != 1 ]]; then
      section "Программа для сертификатов"
      ac=$ACME_CLIENT; ACME_CLIENT=
      choose ACME_CLIENT "" "$ac" "acme|acme.sh|лёгкая, без лишних пакетов · рекомендуется" "certbot|certbot|официальный клиент Let's Encrypt"
    fi
''','')
    rep('  [[ $PORT == 443 ]] || warn "Порт $PORT: проверка Let\'s Encrypt всё равно идёт через 80/tcp"',
        '''  if [[ ${CERT_SELF_SIGNED:-0} != 1 ]]; then
    hytr_srv_choose_cert || die "Не удалось подготовить сертификат"
    if hytr_srv_uses_webroot && [[ $PORT != 443 ]]; then warn "Проверка Let's Encrypt идёт через 80/tcp"; fi
  fi''')
    rep('  else kv "Сертификат" "Let\'s Encrypt · $([[ $ACME_CLIENT == certbot ]] && echo certbot || echo acme.sh)${EMAIL:+ · $EMAIL}"; fi',
        '''  else
    case $HYTR_SRV_CERT_MODE in
      teleport) kv "Сертификат" "Teleport ACME" ;;
      external) kv "Сертификат" "Готовые PEM-файлы" ;;
      *) kv "Сертификат" "Let's Encrypt · $([[ $ACME_CLIENT == certbot ]] && echo certbot || echo acme.sh)${EMAIL:+ · $EMAIL}" ;;
    esac
  fi''')
    rep('  if [[ ${CERT_SELF_SIGNED:-0} != 1 ]]; then\n    if [[ $ACME_CLIENT == certbot ]]; then run',
        '  if [[ ${CERT_SELF_SIGNED:-0} != 1 ]] && hytr_srv_uses_webroot; then\n    if [[ $ACME_CLIENT == certbot ]]; then run')
    rep('    none) if hytr_is_link; then note "80/tcp ACME; TrustTunnel — private overlay (nft guard)"; else note "Файрвол не включён — проверьте, что у хостера открыты 80/tcp и $PORT tcp+udp"; fi ;;',
        '''    none) if hytr_srv_uses_webroot; then note "TCP/80 нужен для ACME"; fi
      if hytr_is_link; then note "TrustTunnel — private overlay (nft guard)"; else note "Проверьте доступность $PORT tcp+udp у хостера"; fi ;;''')
    rep('    *) if hytr_is_link; then fw_open 80/tcp || die "ACME firewall"; ok "80/tcp ACME; TrustTunnel — private overlay"; else fw_open 80/tcp "$PORT/tcp" "$PORT/udp" || die "Не удалось открыть порты"; ok "Файрвол: открыты 80/tcp и $PORT tcp+udp"; fi ;;',
        '''    *) if hytr_srv_uses_webroot; then fw_open 80/tcp || die "ACME firewall"; ok "TCP/80 для ACME открыт"; fi
      if hytr_is_link; then ok "TrustTunnel — private overlay"; else fw_open "$PORT/tcp" "$PORT/udp" || die "Не удалось открыть порты"; ok "Файрвол: открыты $PORT tcp+udp"; fi ;;''')
    rep('  elif [[ $(cf CERT_CLIENT) == "$ACME_CLIENT" ]] && cert_names_ok',
        '''  elif [[ $HYTR_SRV_CERT_MODE == teleport || $HYTR_SRV_CERT_MODE == external ]]; then
    [[ -s $HYTR_SRV_STAGE/fullchain.pem && -s $HYTR_SRV_STAGE/privkey.pem ]] || die "Снимок TLS отсутствует"
    if [[ $HYTR_SRV_CERT_MODE == teleport ]]; then
      conf_set CERT_CLIENT teleport HYTR_SERVER_CERT_DIR "$HYTR_SRV_STAGE" HYTR_SERVER_TP_SOURCE "$HYTR_SRV_SOURCE" HYTR_SERVER_PEM_CERT "" HYTR_SERVER_PEM_KEY "" || die "Сохранение источника TLS"
    else
      conf_set CERT_CLIENT external HYTR_SERVER_CERT_DIR "$HYTR_SRV_STAGE" HYTR_SERVER_TP_SOURCE "" HYTR_SERVER_PEM_CERT "$HYTR_SRV_SOURCE" HYTR_SERVER_PEM_KEY "$HYTR_SRV_KEY" || die "Сохранение источника TLS"
    fi
    ok "Сертификат проверен; копия синхронизируется автоматически"
  elif [[ $(cf CERT_CLIENT) == "$ACME_CLIENT" ]] && cert_names_ok''')
    # Restore certificate source metadata if the inherited transactional service apply fails.
    rep('  run "Настройка и запуск TrustTunnel" srv_apply || die "Сервер не запустился. Журнал: $LOG"',
        '''  if ! run "Настройка и запуск TrustTunnel" srv_apply; then
    conf_set EGRESS_IP "$old_egress" || warn "Не удалось вернуть выходной IP"
    if [[ -n $old_client ]]; then
      conf_set CERT_CLIENT "$old_client" HYTR_SERVER_CERT_DIR "$old_dir" HYTR_SERVER_TP_SOURCE "$old_source" HYTR_SERVER_PEM_CERT "$old_pem" HYTR_SERVER_PEM_KEY "$old_key" || warn "Не удалось вернуть параметры TLS"
    fi
    die "Сервер не запустился. Журнал: $LOG"
  fi''')
    rep('    acme) cmd="$ACME_BIN --home $ACME_HOME --cron" ;;',
        '    acme) cmd="$ACME_BIN --home $ACME_HOME --cron" ;;\n    teleport|external) cmd="$BIN cert renew" ;;')
    rep('cert_label() { [[ $(cf CERT_CLIENT)', 'hytr_original_cert_label() { [[ $(cf CERT_CLIENT)')
    rep('cert_renew_check() { if [[ $(cf CERT_CLIENT) == certbot ]]; then',
        'cert_renew_check() { if [[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external ]]; then hytr_srv_cert_sync; elif [[ $(cf CERT_CLIENT) == certbot ]]; then')
    rep('cert_renew_force() { if [[ $(cf CERT_CLIENT) == certbot ]]; then',
        'cert_renew_force() { if [[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external ]]; then hytr_srv_cert_sync; elif [[ $(cf CERT_CLIENT) == certbot ]]; then')
    rep('  [[ $(cf CERT_CLIENT) == self ]] && { note "Тестовый сертификат не продлевается.";',
        '  if [[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external ]]; then note "Продлением управляет внешний источник; HYTR только проверяет и синхронизирует копию."; cert_renew_check; return; fi\n  [[ $(cf CERT_CLIENT) == self ]] && { note "Тестовый сертификат не продлевается.";')
    rep("  EMAIL=${EMAIL:-}\n  if [[ ${CERT_SELF_SIGNED:-0} != 1 ]]; then\n    section \"E-mail\" \"Let's Encrypt напишет, если с сертификатом что-то пойдёт не так. Можно пропустить.\"\n    ask EMAIL \"E-mail\" \"$(cf EMAIL)\" '^([^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+)?$' \"Похоже, в адресе ошибка\"\n  fi", "  EMAIL=${EMAIL:-$(cf EMAIL)}")
    rep("    hytr_srv_choose_cert || die \"Не удалось подготовить сертификат\"\n", "    hytr_srv_choose_cert || die \"Не удалось подготовить сертификат\"\n    if hytr_srv_uses_webroot && [[ -t 0 && -z $EMAIL ]]; then\n      section \"E-mail\" \"Для выпуска сертификата Let's Encrypt; можно пропустить.\"\n      ask EMAIL \"E-mail\" \"$(cf EMAIL)\" '^([^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+)?$' \"Похоже, в адресе ошибка\"\n    fi\n")
    # Export both link formats for every user, including arbitrary user names.
    rep("  local gw=''\n  for u in $(user_names); do\n    case $u in gw|gateway|router) gw=$u; continue ;; esac\n    show_user \"$u\"\n  done\n  if [[ -n $gw ]]; then show_key \"$gw\"; else echo; note \"Для шлюза: hytr key ИМЯ — ключ подключения одной строкой.\"; fi", "  hytr_server_exports || return 1")
    rep("  kv \"Управление\" \"hytr\"\n  kv \"Журнал\" \"$LOG\"", "  kv \"Управление\" \"hytr\"\n  kv \"Ключ шлюза\" \"ttgw: — ниже, для VPS-1\"\n  kv \"Ссылки\" \"tt:// — ниже, для приложений\"\n  kv \"Журнал\" \"$LOG\"")
    rep('  kv "Сайт" "https://${DECOY_DOMAIN:-$DOMAIN}$(srv_port_suffix "$PORT") — обычный сайт для посторонних"', '  if hytr_is_link && [[ $(cf LINK_PUBLIC_TT 0) != 1 ]]; then kv "Сайт" "Доступен внутри приватного канала"; else kv "Сайт" "https://${DECOY_DOMAIN:-$DOMAIN}$(srv_port_suffix "$PORT")"; fi')
    rep('Private link: 10.77.0.2:$(cf LINK_TT_PORT); TLS hostname remains unchanged.', 'Приватный канал: 10.77.0.2:$(cf LINK_TT_PORT); имя TLS сохранено.')
    rep('TrustTunnel port: $PORT (TCP + UDP, from pairing)', 'Порт TrustTunnel: $PORT (TCP + UDP, из сопряжения)')
    s=s.replace('TrustTunnel — private overlay','TrustTunnel — приватный канал')
    rep('  # Повторный install сохраняет ранее выбранные настройки.', '  ok "sing-box: $(sb_version)"\n  if hytr_is_link; then ok "TrustTunnelClient: проверенная сборка HYTR 1.3.0-r2"; else ok "TrustTunnelClient: штатный компонент"; fi\n  # Повторный install сохраняет ранее выбранные настройки.')
    rep("      IFS= read -r -s -n 65536 -p \"$(ui_prompt 'Ключ подключения TrustTunnel')\" key || return 1\n      echo", "      hytr_read_masked key \"$(ui_prompt 'Ключ подключения TrustTunnel')\" 65536 || return 1")
    rep("    IFS= read -r -s -p \"$(ui_prompt \"$_uq\")\" _ua || die \"Ввод прерван\"\n    echo", "    hytr_read_masked _ua \"$(ui_prompt \"$_uq\")\" 65536 || die \"Ввод прерван\"")
    rep("ask_secret pass \"Пароль TrustTunnel (не отображается)\"", "ask_secret pass \"Пароль TrustTunnel (маскируется)\"")
    return s
