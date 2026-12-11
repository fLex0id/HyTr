"""HYTR-only TP gateway support; shared TT/HYT sources remain unchanged."""
def apply(s, singbox):
    def rep(old, new):
        nonlocal s
        if s.count(old) != 1:
            raise RuntimeError("HYTR Traefik overlay mismatch: "+old[:100])
        s = s.replace(old, new, 1)
    version = singbox["version"]
    if version == "1.14.6":
        raise RuntimeError("legacy sing-box compatibility branch conflicts with approved version")
    amd64 = singbox["assets"]["linux-x86_64"]["sha256"]
    arm64 = singbox["assets"]["linux-aarch64"]["sha256"]
    rep('SB_PINNED=v1.14.6', 'SB_PINNED=v'+version)
    rep('  case $v:$a in\n    1.14.6:amd64)',
        f'''  case $v:$a in
    {version}:amd64) digest={amd64} ;;
    {version}:arm64) digest={arm64} ;;
    1.14.6:amd64)''')
    # UDP/443 is independent of Traefik's TCP/443.
    rep('v_port "$1" && (( 10#$1 != 443 ))', 'v_port "$1"')
    rep('if p == 443 or not 1 <= p <= 65535: raise ValueError()', 'if not 1 <= p <= 65535: raise ValueError()')
    rep('неверный порт Hysteria2 (443 зарезервирован)', 'неверный порт Hysteria2')
    rep('Порт 443 запрещён', 'Недопустимый UDP-порт Hysteria2')
    rep('Порт 443 зарезервирован для Teleport. По умолчанию UDP/4433.', 'Hysteria2 работает напрямую по UDP. Порт выбирается с учётом уже запущенного транспорта.')
    rep('ask port "UDP-порт (443 зарезервирован)" "$(cf HY_PORT 4433)" "" "Допустимый порт кроме 443" hy_valid_port',
        'hytr_ingress_port_note\n    ask port "UDP-порт клиентского Hysteria2" "$(hytr_ingress_port_default)" "" "Порт недопустим или занят. Выберите другой свободный UDP-порт." hytr_ingress_port_available')
    rep('ok "Hysteria2 $host:$port/UDP · $mode; 443 не изменялся"', 'ok "Hysteria2 $host:$port/UDP · $mode; TCP/443 не изменялся"')
    rep('default_port=$(cf PORT 443)', 'default_port=$(cf PORT "$(hytr_default_tt_port)")')
    rep('  srv_questions\n  srv_preflight_ports', '  hytr_traefik_tt_port_check "$PORT" || die "Конфликт с TP"\n  srv_questions\n  srv_preflight_ports')
    rep('TrustTunnel слушает выбранный порт TCP и UDP. По умолчанию 443.', 'TrustTunnel слушает TCP и UDP. По умолчанию 443, при занятом порте — 8443.')
    # Add an explicit certificate source to the existing rollback-aware certificate flow.
    rep('local h=$1 default=$(cf HY_CERT_MODE certbot) source stage chosen=${HY_CERT_MODE:-}', 
        'local h=$1 default=$(cf HY_CERT_MODE certbot) source stage chosen=${HY_CERT_MODE:-}\n  local -a traefik_option=() teleport_option=("teleport|Teleport ACME|использовать сертификат Teleport и автоматически обновлять копию")')
    rep('if [[ -z $(cf HY_CERT_MODE) && -f $source ]]; then default=teleport; fi',
        '''if [[ -z $(cf HY_CERT_MODE) && -f $source ]]; then default=teleport; fi
  if hytr_traefik_available; then
    traefik_option=("traefik|Traefik ACME|готовый сертификат или выпуск через TCP/443; автоматическое обновление PEM")
    if [[ -z $chosen && ( -z $(cf HY_CERT_MODE) || $default == teleport ) ]]; then default=traefik; fi
    if [[ $chosen != teleport ]]; then teleport_option=(); fi
  elif [[ $chosen == traefik || $default == traefik ]]; then
    err "Traefik недоступен; действующий источник не изменён"; return 1
  fi''')
    rep('$chosen != external && $chosen != certbot', '$chosen != external && $chosen != certbot && $chosen != traefik')
    rep('HY_CERT_MODE: teleport, external или certbot', 'HY_CERT_MODE: traefik, teleport, external или certbot')
    rep('choose chosen "Источник TLS-сертификата" "$default" \\\n    "teleport|', 'choose chosen "Источник TLS-сертификата" "$default" "${traefik_option[@]}" "${teleport_option[@]}" \\\n    "teleport|')
    rep("    \"teleport|Teleport ACME|использовать сертификат Teleport и автоматически обновлять копию\" \\\n", '')
    rep('  case $cmode in\n    teleport)', '''  case $cmode in
    traefik)
      stage=$(hytr_traefik_cert hytr-ingress "$h") || return 1
      cert=$stage/fullchain.pem; key=$stage/privkey.pem ;;
    teleport)''')
    rep('external|teleport|certbot) printf', 'external|teleport|certbot|traefik) printf')
    rep('Можно использовать сертификат Teleport без повторного выпуска.', '$(hytr_cert_source_hint)')
    rep('TCP/80 занят — выберите Teleport или готовые PEM-файлы', 'TCP/80 занят — выберите доступный источник готового сертификата')
    # Server cert metadata and generation logic from install_overlay.py.
    rep('if conf.get("CERT_CLIENT") in ("teleport", "external"):', 'if conf.get("CERT_CLIENT") in ("teleport", "external", "traefik"):')
    rep('""|teleport|external|acme|certbot|self)', '""|teleport|external|traefik|acme|certbot|self)')
    rep('      teleport) kv "Сертификат" "Teleport ACME" ;;', '      teleport) kv "Сертификат" "Teleport ACME" ;;\n      traefik) kv "Сертификат" "Traefik ACME" ;;')
    rep('elif [[ $HYTR_SRV_CERT_MODE == teleport || $HYTR_SRV_CERT_MODE == external ]]; then', 'elif [[ $HYTR_SRV_CERT_MODE == teleport || $HYTR_SRV_CERT_MODE == external || $HYTR_SRV_CERT_MODE == traefik ]]; then')
    rep('conf_set CERT_CLIENT external HYTR_SERVER_CERT_DIR "$HYTR_SRV_STAGE"', 'conf_set CERT_CLIENT "$HYTR_SRV_CERT_MODE" HYTR_SERVER_CERT_DIR "$HYTR_SRV_STAGE"')
    rep('teleport|external) cmd="$BIN cert renew" ;;', 'teleport|external|traefik) cmd="$BIN cert renew" ;;')
    # This occurs in renew, force and status. Retain all other certificate sources.
    old='[[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external ]]'
    if s.count(old) != 3:
        raise RuntimeError("HYTR Traefik overlay mismatch: cert renewal branches")
    s=s.replace(old, '[[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external || $(cf CERT_CLIENT) == traefik ]]')
    rep("  step \"Проверка\"\n  srv_status >/dev/null 2>&1 || true", "  if [[ $(cf CERT_CLIENT) == traefik ]]; then\n    hytr_traefik_site \"${DECOY_DOMAIN:-$DOMAIN}\" || { err \"Traefik: не удалось зарегистрировать маршрут сайта\"; return 1; }\n    ok \"Traefik: зарегистрирован маршрут $(hytr_site_url \"${DECOY_DOMAIN:-$DOMAIN}\" \"$PORT\" traefik)\"\n  fi\n  step \"Проверка\"\n  srv_status >/dev/null 2>&1 || true")
    rep("  kv \"Сайт-заглушка\" \"https://${DECOY_DOMAIN:-$DOMAIN}$(srv_port_suffix \"$PORT\") · тема: $(theme_name \"$THEME\")\"", "  kv \"Сайт-заглушка\" \"$(hytr_site_url \"${DECOY_DOMAIN:-$DOMAIN}\" \"$PORT\" \"$HYTR_SRV_CERT_MODE\") · тема: $(theme_name \"$THEME\")\"")
    rep("  if hytr_is_link && [[ $(cf LINK_PUBLIC_TT 0) != 1 ]]; then kv \"Сайт\" \"Доступен внутри приватного канала\"; else kv \"Сайт\" \"https://${DECOY_DOMAIN:-$DOMAIN}$(srv_port_suffix \"$PORT\")\"; fi", "  if [[ $(cf CERT_CLIENT) == traefik ]]; then kv \"Сайт\" \"$(hytr_site_url \"${DECOY_DOMAIN:-$DOMAIN}\" \"$PORT\" traefik)\"; elif hytr_is_link && [[ $(cf LINK_PUBLIC_TT 0) != 1 ]]; then kv \"Сайт\" \"Доступен внутри приватного канала\"; else kv \"Сайт\" \"$(hytr_site_url \"${DECOY_DOMAIN:-$DOMAIN}\" \"$PORT\" \"$(cf CERT_CLIENT)\")\"; fi")
    rep("https://$(cf DECOY_DOMAIN \"$(srv_domain)\")$(srv_port_suffix \"$(srv_port)\") в браузере", "$(hytr_site_url \"$(cf DECOY_DOMAIN \"$(srv_domain)\")\" \"$(srv_port)\" \"$(cf CERT_CLIENT)\") в браузере")
    rep("    chk \"https://$d$(srv_port_suffix \"$(srv_port)\") открывается как обычный сайт\"", "    chk \"Внутренний HTTPS TrustTunnel: $d:$(srv_port)\"")
    rep("  kv \"Сертификат\" \"$(cert_label) · $(cert_days) дн.\"", "  kv \"Сертификат\" \"$(cert_label) · $(cert_days) дн.\"\n  if [[ $(cf CERT_CLIENT) == traefik ]]; then kv \"Сайт Traefik\" \"$(hytr_site_url \"$(cf DECOY_DOMAIN \"$(srv_domain)\")\" \"$(srv_port)\" traefik)\"; fi")
    rep("  cert [status|select|renew]   сертификаты и источник Teleport", "  cert [status|select|renew]   источник TLS-сертификатов и продление")
    rep("ask PORT \"Порт TrustTunnel (TCP + UDP)\" \"$default_port\" \"\" \"Порт 1–65535, кроме 80, 8008 и 1987\" srv_valid_port", "ask PORT \"Порт TrustTunnel (TCP + UDP)\" \"$default_port\" \"\" \"Выберите допустимый порт, не принадлежащий TP/Traefik\" hytr_tt_port_selectable")
    return s
