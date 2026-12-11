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
    rep('  case $v:$a in\n    1.14.6:amd64)',
        f'''  case $v:$a in
    {version}:amd64) digest={amd64} ;;
    {version}:arm64) digest={arm64} ;;
    1.14.6:amd64)''')
    # UDP/443 is independent of Traefik's TCP/443.
    rep('v_port "$1" && (( 10#$1 != 443 ))', 'v_port "$1"')
    rep('Порт 443 запрещён', 'Недопустимый UDP-порт Hysteria2')
    rep('Порт 443 зарезервирован для Teleport. По умолчанию UDP/4433.', 'Hysteria2 работает напрямую по UDP. Порт выбирается с учётом уже запущенного транспорта.')
    rep('ask port "UDP-порт (443 зарезервирован)" "$(cf HY_PORT 4433)" "" "Допустимый порт кроме 443" hy_valid_port',
        'hytr_ingress_port_note\n    ask port "UDP-порт клиентского Hysteria2" "$(hytr_ingress_port_default)" "" "Порт недопустим или занят. Выберите другой свободный UDP-порт." hytr_ingress_port_available')
    rep('ok "Hysteria2 $host:$port/UDP · $mode; 443 не изменялся"', 'ok "Hysteria2 $host:$port/UDP · $mode; TCP/443 не изменялся"')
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
    rep("  cert [status|select|renew]   сертификаты и источник Teleport", "  cert [status|select|renew]   источник TLS-сертификатов и продление")
    return s
