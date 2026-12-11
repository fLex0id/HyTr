# TP owns the TCP gateway. HYTR owns its certificate registrations and site route only.
hytr_traefik_available() {
  command -v tp-gateway-cert >/dev/null 2>&1 &&
    [[ -f /var/lib/tp-gateway/managed ]] &&
    systemctl is-active --quiet traefik.service
}
hytr_udp_free() {
  local busy
  busy=$(ss -H -lun "sport = :$1") && [[ -z $busy ]]
}
# Reserve the paired listener even when its service is temporarily stopped.
hytr_ingress_port_available() {
  hy_valid_port "$1" || return 1
  local p=$((10#$1))
  if hytr_is_link && [[ $(hytr_link_get listener) == True && $(hytr_link_get port) == "$p" ]]; then
    return 1
  fi
  hytr_udp_free "$p"
}
hytr_outer_port_available() {
  hytr_outer_port "$1" && hytr_udp_free "$((10#$1))"
}
hytr_default_ingress_port() {
  local p
  for p in 443 4433 4443; do
    if hytr_ingress_port_available "$p"; then printf '%s\n' "$p"; return 0; fi
  done
  return 0
}
hytr_ingress_port_default() {
  local p
  p=$(cf HY_PORT)
  if [[ -n $p ]] && hytr_ingress_port_available "$p"; then printf '%s\n' "$p"
  else hytr_default_ingress_port; fi
}
hytr_ingress_port_note() {
  local p
  if hytr_is_link && [[ $(hytr_link_get listener) == True ]]; then
    p=$(hytr_link_get port)
    note "Межсерверный транспорт уже использует UDP/$p. Клиентскому Hysteria2 нужен отдельный свободный UDP-порт."
  fi
  if ! hytr_ingress_port_available 443; then
    note "UDP/443 недоступен для клиентского входа; предлагается UDP/4433, если он свободен."
  fi
  if hytr_traefik_available; then
    note "Traefik обслуживает TCP/443 и не конфликтует с UDP-портами Hysteria2."
  fi
}
hytr_default_outer_port() {
  local p
  for p in 443 4444 4445; do
    if hytr_outer_port_available "$p"; then printf '%s\n' "$p"; return 0; fi
  done
  return 0
}
hytr_default_tt_port() {
  local busy
  if busy=$(ss -H -ltn 'sport = :443') && [[ -z $busy ]] && hytr_udp_free 443; then
    printf '443\n'
  else printf '8443\n'; fi
}
hytr_traefik_cert() {
  local name=$1 host=$2 second=${3:-} unit service path tmp
  hytr_traefik_available || { err "TP с активным Traefik не найден" >&2; return 1; }
  case $name in
    hytr-ingress) unit=hytr-cert.service; service=sing-box.service ;;
    hytr-server) unit=tt-cert.service; service=trusttunnel.service ;;
    *) return 1 ;;
  esac
  v_domain "$host" || return 1
  [[ -z $second ]] || v_domain "$second" || return 1
  [[ -d /etc/traefik/hooks.d && ! -L /etc/traefik/hooks.d && $(stat -c '%u:%a' /etc/traefik/hooks.d) == 0:700 ]] || return 1
  tmp=$(mktemp /etc/traefik/hooks.d/.hytr-XXXXXXXX) || return 1
  if ! printf '#!/bin/sh\nif systemctl is-active --quiet %s; then\n  systemctl start --no-block %s\nfi\n' "$service" "$unit" >"$tmp" ||
    ! chmod 700 "$tmp" || ! mv -Tf "$tmp" "/etc/traefik/hooks.d/$name"; then
    rm -f -- "$tmp"; return 1
  fi
  note "Traefik: получение или повторное использование сертификата для $host${second:+ и $second}; TCP/80 не требуется" >&2
  local -a domains=("$host")
  [[ -z $second || $second == "$host" ]] || domains+=("$second")
  path=$(tp-gateway-cert register "$name" "${domains[@]}") || return 1
  [[ $path == "/etc/traefik/certificates/$name/current" && -s $path/fullchain.pem && -s $path/privkey.pem ]] || return 1
  printf '%s\n' "$path"
}
hytr_traefik_site() {
  local domain=$1
  hytr_traefik_available && v_domain "$domain" || return 1
  python3 -I - "$(norm_domain "$domain")" "$DECOY_PORT" /var/lib/tp-gateway/managed /etc/traefik/dynamic <<'PY_SITE'
import json, os, sys, tempfile
from pathlib import Path
domain, port, marker, directory = sys.argv[1:]
domain = domain.lower()
tp, site, _ = Path(marker).read_text().split()
root = Path(directory)
# Preserve legacy TP gateways and TP-owned websites.
if domain == site.lower():
    sys.exit("Traefik: domain belongs to the legacy TP website")
if domain == tp.lower():
    config = json.loads((root / "teleport.yml").read_text())
    router = config.get("http", {}).get("routers", {}).get("tp-web", {})
    if config.get("tcp", {}).get("routers") or "PathRegexp(" not in router.get("rule", "") or router.get("priority", 0) <= 1:
        sys.exit("Traefik: same-domain website requires TP 2.3.3 path routing")
q = chr(96)
cfg = {"http": {
    "routers": {"hytr-website": {"rule": f"Host({q}{domain}{q})",
        "entryPoints": ["websecure"], "service": "hytr-website", "priority": 1, "tls": {}}},
    "services": {"hytr-website": {"loadBalancer": {"servers": [{"url": "http://127.0.0.1:"+port}]}}}
}}
fd, name = tempfile.mkstemp(prefix=".hytr-", dir=root)
try:
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f)
    os.replace(name, root / "hytr-website.yml")
finally:
    if os.path.exists(name):
        os.unlink(name)
PY_SITE
}

# Shared-gateway port ownership is checked before modifying any service.
hytr_traefik_tt_port_check() {
  local p=$1
  [[ ! -f /var/lib/tp-gateway/managed ]] || {
    case $p in
      443|3022|3025|10443) err "TCP/$p принадлежит TP/Traefik; выберите свободный TCP+UDP порт TrustTunnel"; return 1 ;;
    esac
  }
  return 0
}

hytr_site_url() {
  local host=$1 port=$2 mode=$3
  if [[ $mode == traefik ]]; then printf 'https://%s/' "$host"
  else printf 'https://%s%s' "$host" "$(srv_port_suffix "$port")"; fi
}
hytr_cert_source_hint() {
  if hytr_traefik_available; then
    printf '%s' 'Рекомендуется Traefik ACME: готовый сертификат или выпуск через TCP/443.'
  else
    printf '%s' 'Выберите доступный источник сертификата: готовые PEM, ACME или прежний кэш Teleport.'
  fi
}
hytr_tt_port_selectable() {
  srv_valid_port "$1" && hytr_traefik_tt_port_check "$((10#$1))"
}
