# HYTR server certificate sources. Existing acme/certbot/self modes keep their paths.
hytr_srv_uses_webroot() {
  case ${HYTR_SRV_CERT_MODE:-$(cf CERT_CLIENT acme)} in teleport|external|traefik) return 1;; *) return 0;; esac
}
hytr_srv_nginx() {
  if hytr_srv_uses_webroot; then hytr_original_srv_nginx_main; return; fi
  # The first block is the public ACME/redirect listener. The second is the
  # loopback site used by the endpoint. Keep all other directives unchanged.
  hytr_original_srv_nginx_main | awk '
    !seen && /^    server \{$/ { seen=1; skip=1; next }
    skip && /^    }$/ { skip=0; next }
    !skip {print}
    END {if(!seen || skip) exit 1}'
}
hytr_srv_cert_dir() {
  case ${HYTR_SRV_CERT_MODE:-$(cf CERT_CLIENT)} in
    teleport|external|traefik) cf HYTR_SERVER_CERT_DIR ;;
    *) printf '%s/certs/%s\n' "$ETC" "$(srv_domain)" ;;
  esac
}
hytr_srv_stage_cert() (
  set -e
  umask 077
  local mode=$1 host=$2 second=$3 source=$4 key=$5 stage
  case $mode in
    teleport) stage=$(hy_tp_stage "$host" "$source") || exit 1 ;;
    external|traefik)
      [[ $source == /* && $key == /* && -f $source && -f $key ]] || exit 1
      install -d -m 700 "$ETC/hytr-certs" || exit 1
      stage=$(mktemp -d "$ETC/hytr-certs/gen-XXXXXXXX") || exit 1
      ;;
    *) exit 1 ;;
  esac
  trap 'rm -rf -- "$stage"' EXIT
  if [[ $mode == external || $mode == traefik ]]; then
    install -m 600 "$source" "$stage/fullchain.pem" || exit 1
    install -m 600 "$key" "$stage/privkey.pem" || exit 1
  fi
  hy_cert_check "$host" "$stage/fullchain.pem" "$stage/privkey.pem" >&2 || exit 1
  if [[ -n $second ]]; then hy_cert_check "$second" "$stage/fullchain.pem" "$stage/privkey.pem" >&2 || exit 1; fi
  trap - EXIT
  printf '%s\n' "$stage"
)
hytr_srv_choose_cert() {
  local def source existing path
  local -a traefik_option=() teleport_option=("teleport|Teleport ACME|использовать сертификат Teleport и синхронизировать копию")
  existing=$(cf CERT_CLIENT)
  def=$ACME_CLIENT
  source=$(hy_tp_default "$DOMAIN")
  case $existing in teleport|external|traefik|certbot|acme) def=$existing;; esac
  case ${ACME_CLIENT_OVERRIDE:-} in acme|certbot) def=$ACME_CLIENT_OVERRIDE;; esac
  if [[ -z $existing && -z ${ACME_CLIENT_OVERRIDE:-} && -f $source ]]; then
    # Prefer the discovered cache only if it has a valid certificate/key.
    local probe
    if probe=$(hytr_srv_stage_cert teleport "$DOMAIN" "$DECOY_DOMAIN" "$source" "" 2>/dev/null); then
      rm -rf -- "$probe"; def=teleport
    fi
  fi
  if hytr_traefik_available; then
    traefik_option=("traefik|Traefik ACME|готовый сертификат или выпуск через TCP/443; автоматическое обновление PEM")
    if [[ -z ${ACME_CLIENT_OVERRIDE:-} && ( -z $existing || $def == teleport ) ]]; then def=traefik; fi
    if [[ $HYTR_SRV_CERT_MODE != teleport ]]; then teleport_option=(); fi
  elif [[ $HYTR_SRV_CERT_MODE == traefik || $def == traefik ]]; then
    err "Traefik недоступен; действующий источник не изменён"; return 1
  fi
  while :; do
    choose HYTR_SRV_CERT_MODE "Источник TLS-сертификата VPS-2" "$def" "${traefik_option[@]}" "${teleport_option[@]}" \
      "external|Готовые PEM-файлы|внешний выпуск и продление" \
      "acme|Let's Encrypt (acme.sh)|выпуск и продление через TCP/80" \
      "certbot|Let's Encrypt (Certbot)|выпуск и продление через TCP/80"
    case $HYTR_SRV_CERT_MODE in
      acme|certbot) ACME_CLIENT=$HYTR_SRV_CERT_MODE; return 0 ;;
      traefik)
        path=$(hytr_traefik_cert hytr-server "$DOMAIN" "$DECOY_DOMAIN") || return 1
        HYTR_SRV_SOURCE=$path/fullchain.pem; HYTR_SRV_KEY=$path/privkey.pem ;;
      teleport)
        HYTR_SRV_SOURCE=${HYTR_SERVER_TP_SOURCE:-}
        ask HYTR_SRV_SOURCE "Файл ACME-кэша Teleport" "$(cf HYTR_SERVER_TP_SOURCE "$source")" '^/[^[:cntrl:]]+$' "Абсолютный путь"
        HYTR_SRV_KEY= ;;
      external)
        HYTR_SRV_SOURCE=${HYTR_SERVER_PEM_CERT:-}; HYTR_SRV_KEY=${HYTR_SERVER_PEM_KEY:-}
        ask HYTR_SRV_SOURCE "Файл полной цепочки сертификатов" "$(cf HYTR_SERVER_PEM_CERT)" '^/[^[:cntrl:]]+$' "Абсолютный путь"
        ask HYTR_SRV_KEY "Файл приватного ключа" "$(cf HYTR_SERVER_PEM_KEY)" '^/[^[:cntrl:]]+$' "Абсолютный путь" ;;
      *) return 1 ;;
    esac
    if HYTR_SRV_STAGE=$(hytr_srv_stage_cert "$HYTR_SRV_CERT_MODE" "$DOMAIN" "$DECOY_DOMAIN" "$HYTR_SRV_SOURCE" "$HYTR_SRV_KEY"); then
      ok "Сертификат и ключ проверены; повторный выпуск не требуется"
      return 0
    fi
    err "Сертификат не прошёл проверку домена, цепочки, срока или ключа"
    [[ -t 0 ]] && yesno "Вернуться к выбору источника?" y || return 1
    HYTR_SRV_CERT_MODE=; unset HYTR_SERVER_TP_SOURCE HYTR_SERVER_PEM_CERT HYTR_SERVER_PEM_KEY
  done
}
hytr_srv_cert_sync() {
  local mode host second source key stage old
  mode=$(cf CERT_CLIENT); host=$(srv_domain); second=$(cf DECOY_DOMAIN)
  case $mode in
    teleport) source=$(cf HYTR_SERVER_TP_SOURCE "$(hy_tp_default "$host")"); key= ;;
    external|traefik) source=$(cf HYTR_SERVER_PEM_CERT); key=$(cf HYTR_SERVER_PEM_KEY) ;;
    *) return 1 ;;
  esac
  if ! stage=$(hytr_srv_stage_cert "$mode" "$host" "$second" "$source" "$key"); then
    warn "Сертификат не прошёл проверку; действующая версия сохранена"
    return 1
  fi
  old=$(cert_dir)
  if [[ -n $old ]] && files_equal "$stage/fullchain.pem" "$old/fullchain.pem" && files_equal "$stage/privkey.pem" "$old/privkey.pem"; then
    rm -rf -- "$stage"
    ok "Сертификат не изменился"
    return 0
  fi
  # Configuration uses immutable generation paths. Existing transaction restores
  # both the old settings and the previous service manifest on failure.
  systemctl is-active --quiet trusttunnel || { warn "TrustTunnel остановлен; синхронизация отложена"; rm -rf -- "$stage"; return 1; }
  if srv_set HYTR_SERVER_CERT_DIR "$stage"; then
    ok "Новый сертификат применён в TrustTunnel"
    return 0
  fi
  warn "Синхронизация не применена; проверьте журнал и состояние сервера"
  return 1
}
hytr_srv_cert_label() {
  case $(cf CERT_CLIENT) in
    teleport) echo 'Teleport ACME' ;;
    external) echo 'Готовые PEM-файлы' ;;
    traefik) echo 'Traefik ACME' ;;
    *) hytr_original_cert_label ;;
  esac
}

srv_nginx_main() { hytr_srv_nginx; }
cert_label() { hytr_srv_cert_label; }


# DNS and NSS are independent: local hosts overrides must not masquerade as DNS.
hytr_server_dns_records() {
  timeout 15 python3 -c "$(hytr_link_python)" dns-records dns "$1"
}
hytr_server_nss_records() {
  timeout 15 python3 -c "$(hytr_link_python)" dns-records nss "$1"
}
hytr_dns_dependencies() {
  command -v dig >/dev/null && return 0
  case $PM in
    apt) pkg_install dnsutils ;;
    dnf) pkg_install bind-utils ;;
    *) return 1 ;;
  esac
}
hytr_hosts_prepare() {
  local host result
  for host in "$@"; do
    [[ -n $host ]] || continue
    if result=$(timeout --signal=INT 30 python3 -c "$(hytr_link_python)" repair-hosts "$host" 2>&1); then
      [[ -z $result ]] || ok "$result"
    else
      warn "Проверка /etc/hosts: $host. Автокоррекция не подтверждена; проверьте DNS и локальные записи."
      [[ -z $result ]] || printf '%s\n' "$result" >>"$LOG"
    fi
  done
}
hytr_server_dns_validate() {
  local records=$1 public4=$2 kind addr summary= bad=0
  if [[ -z $records ]]; then printf '%s\n' 'нет A/AAAA'; return 1; fi
  while read -r kind addr; do
    [[ -n $addr ]] || continue
    summary+=" $kind=$addr"
    case $kind in
      A) [[ -n $public4 && $addr == "$public4" ]] || bad=1 ;;
      AAAA) hytr_ipv6_assigned "$addr" || bad=1 ;;
      *) bad=1 ;;
    esac
  done <<<"$records"
  if (( bad )); then
    printf '%s\n' "${summary# } (DNS не совпадает с основным IPv4 или назначенным IPv6 этого VPS)"
    return 1
  fi
  printf '%s\n' "${summary# }"
}
hytr_server_dns_check() {
  local records nss summary
  if ! records=$(hytr_server_dns_records "$1" 2>/dev/null); then
    printf '%s\n' 'не удалось проверить DNS (dig или резолвер недоступен)'
    return 1
  fi
  summary=$(hytr_server_dns_validate "$records" "$2") || { printf '%s\n' "$summary"; return 1; }
  if ! nss=$(hytr_server_nss_records "$1" 2>/dev/null); then
    printf '%s\n' "$summary; NSS недоступен"; return 1
  fi
  if [[ $records != "$nss" ]]; then
    printf '%s\n' "$summary; NSS отличается: ${nss//
}
# Existing IPv4 firewall handling stays intact. For HTTP-01 with AAAA, verify
# TCP/80 is allowed on the actual IPv6 interface (including another firewalld zone).
hytr_server_acme_ipv6() {
  local records kind addr
  records=$(hytr_server_dns_records "$1") || return 1
  hytr_server_dns_validate "$records" "$2" || return 1
  while read -r kind addr; do
    [[ $kind == AAAA ]] || continue
    hytr_ipv6_fw_open "$addr" 80/tcp || return 1
  done <<<"$records"
}
\n'/, }; проверьте /etc/hosts"
    return 1
  fi
  printf '%s\n' "$summary"
}
# Existing IPv4 firewall handling stays intact. For HTTP-01 with AAAA, verify
# TCP/80 is allowed on the actual IPv6 interface (including another firewalld zone).
hytr_server_acme_ipv6() {
  local records kind addr
  records=$(hytr_server_dns_records "$1") || return 1
  hytr_server_dns_validate "$records" "$2" || return 1
  while read -r kind addr; do
    [[ $kind == AAAA ]] || continue
    hytr_ipv6_fw_open "$addr" 80/tcp || return 1
  done <<<"$records"
}
