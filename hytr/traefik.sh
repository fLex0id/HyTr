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
hytr_default_ingress_port() {
  if hytr_udp_free 443; then
    if hytr_is_link && [[ $(hytr_link_get listener) == True && $(hytr_link_get port) == 443 ]]; then
      printf '4433\n'
    else printf '443\n'; fi
  else printf '4433\n'; fi
}
hytr_default_outer_port() {
  # Prefer a separate reverse listener port; UDP/443 remains selectable when free.
  if [[ ${1:-} == reverse-hy2 ]]; then printf '4444\n'
  elif hytr_udp_free 443; then printf '443\n'; else printf '4444\n'; fi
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
