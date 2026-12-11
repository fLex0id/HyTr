# Explain the installed domain-only HTTPS policy, using sing-box's own SRS matcher.
# No DNS/network request; does not claim to observe the route of a live connection.
hytr_ru_explain() {
  local domain=${1:-}
  [[ -n $domain ]] || { warn "Использование: hytr ru explain ДОМЕН"; return 1; }
  domain=$(norm_dom "$domain") || return 1
  [[ -s $HY_CONFIG && -x $SB_BIN ]] || { warn "Конфигурация sing-box недоступна"; return 1; }
  python3 - "$HY_CONFIG" "$SB_BIN" "$domain" <<'PY'
import json, subprocess, sys
config, sb, domain = sys.argv[1:]
with open(config) as stream:
    c = json.load(stream)
sets = {x["tag"]: x["path"] for x in c["route"].get("rule_set", []) if x.get("type") == "local"}
cache = {}
def seq(value):
    return value if isinstance(value, list) else [value]
def native(tag):
    if tag not in cache:
        if tag not in sets:
            raise RuntimeError("Unknown rule-set: " + tag)
        p = subprocess.run([sb, "rule-set", "match", "--format", "binary", sets[tag], domain],
                           capture_output=True, text=True, timeout=30)
        if p.returncode != 0:
            raise RuntimeError("Cannot check rule-set " + tag + ": " + p.stderr.strip())
        cache[tag] = any(x.startswith("match rules.[") for x in (p.stdout + "\n" + p.stderr).splitlines())
    return cache[tag]
def matches(rule):
    # The generated policy uses simple domain-only selectors here.
    # Exclude port/protocol/IP/inbound/logic-specific rules from this estimate.
    if rule.get("type", "default") != "default" or rule.get("invert") or any(k in rule for k in ("inbound", "protocol", "ip_cidr", "domain_regex", "port", "port_range")):
        return []
    if "network" in rule and "tcp" not in seq(rule["network"]):
        return []
    result = []
    for suffix in seq(rule.get("domain_suffix", [])):
        suffix = suffix.lstrip(".")
        if domain == suffix or domain.endswith("." + suffix):
            result.append("suffix:" + suffix)
    for tag in seq(rule.get("rule_set", [])):
        if native(tag):
            result.append("SRS:" + tag)
    return result
def explain(block, key, label):
    result = []
    for i, rule in enumerate(block.get("rules", []), 1):
        if key not in rule:
            continue
        hits = matches(rule)
        if hits:
            result.append((i, rule[key], hits))
    if result:
        first = result[0]
        print(f"{label}: {first[1]} (правило {first[0]}; {', '.join(first[2])})")
        for i, target, hits in result[1:]:
            print(f"  ниже по приоритету: {target} (правило {i}; {', '.join(hits)})")
    else:
        print(f"{label}: {block.get('final', 'не указан')} (по умолчанию)")
try:
    print("Домен:", domain)
    explain(c["route"], "outbound", "Маршрут TCP")
    explain(c["dns"], "server", "DNS")
    print("Оценка доменной политики установленного конфига; не live-трассировка. IP-only, служебные, портовые и протокольные правила не учитываются.")
except (RuntimeError, subprocess.TimeoutExpired, OSError, KeyError) as e:
    print("Диагностика не завершена:", e, file=sys.stderr)
    sys.exit(1)
PY
}
hytr_egress_addresses() {
  local client client_port admin admin_port
  read -r client client_port admin admin_port <<<"${SSH_CONNECTION:-}"
  timeout 45 python3 -c "$(hytr_link_python)" egress-addresses "$admin" \
    "${DOMAIN:-}" "${DECOY_DOMAIN:-}" "$(cf DOMAIN)" "$(cf DECOY_DOMAIN)"
}

hytr_egress_select() {
  local target=$1 current selected mode=
  local -a addresses
  current=$(cf EGRESS_IP)
  printf -v "$target" '%s' "$current"
  [[ -t 0 ]] || return 0
  hytr_dns_dependencies || return 1
  hytr_hosts_prepare "${DOMAIN:-$(cf DOMAIN)}" "${DECOY_DOMAIN:-$(cf DECOY_DOMAIN)}"
  local default=off eligible
  [[ -z $current ]] || default=dedicated
  while :; do
    mode=
    choose mode "Использовать отдельный IP-адрес для выхода пользовательского трафика в интернет?" "$default" \
      "off|Нет|использовать основной IP-адрес" \
      "dedicated|Да|выбрать дополнительный IP-адрес"
    if [[ $mode == off ]]; then printf -v "$target" '%s' ""; return 0; fi
    if ! eligible=$(hytr_egress_addresses); then
      warn "Не удалось проверить инфраструктурные DNS-имена и маршруты. Выделенный IP не изменён."
      default=off; continue
    fi
    if [[ -z $eligible ]]; then
      warn "Нет подходящих дополнительных IP: адреса инфраструктуры исключены. Выберите основной режим или настройте отдельный IP."
      default=off; continue
    fi
    mapfile -t addresses <<<"$eligible"
    [[ -z $current ]] || note "Текущий выделенный IP: $current"
    note "Выход доступен только в семействе выбранного адреса. A/AAAA инфраструктурных имён исключены."
    if pick_from selected "Дополнительный выходной IP" "${addresses[@]}"; then
      printf -v "$target" '%s' "$selected"; return 0
    fi
    if [[ -n $current ]] && grep -Fxq -- "$current" <<<"$eligible"; then return 0; fi
    warn "Выберите допустимый IP либо явно отключите выделенный выход."
  done
}

hytr_egress_status() {
  local address
  address=$(cf EGRESS_IP)
  if [[ -z $address ]]; then note "Пользовательский выход: основной IP-адрес"; return 0; fi
  kv "Выход пользователей" "$address"
  nft list table inet hytr_egress
}

hytr_egress_cmd() {
  local address eligible
  case ${1:-status} in
    status) hytr_egress_status; return ;;
    menu) hytr_egress_select address || return 1 ;;
    off) address= ;;
    set)
      address=$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_address(sys.argv[1]))' "${2:-}" 2>/dev/null) ||
        { err "Укажите IPv4 или IPv6"; return 1; }
      ;;
    *) err "hytr egress [status|menu|off|set IP]"; return 1 ;;
  esac
  if [[ -n $address ]]; then
    hytr_dns_dependencies || return 1
    hytr_hosts_prepare "$(cf DOMAIN)" "$(cf DECOY_DOMAIN)"
    eligible=$(hytr_egress_addresses) || return 1
    grep -Fxq -- "$address" <<<"$eligible" || { err "IP не подходит для выделенного выхода. Доступные адреса: ${eligible:-нет}"; return 1; }
  fi
  [[ $address != "$(cf EGRESS_IP)" ]] || return 0
  srv_set EGRESS_IP "$address" || return 1
  ok "Выход пользователей: ${address:-основной IP-адрес}"
}

hytr_egress_unit() {
  if [[ -n ${1:-} && -s $1/egress.nft ]]; then
    printf '%s\n' "ExecStartPre=+$BIN egress-load dedicated" "Group=hytr-egress"
  else printf 'ExecStartPre=+%s egress-load system\n' "$BIN"; fi
  if [[ -n $(cf EGRESS_IP) ]]; then
    printf '%s\n' "BindReadOnlyPaths=$ETC/egress-resolv.conf:/etc/resolv.conf" \
      "BindReadOnlyPaths=$ETC/egress-nsswitch.conf:/etc/nsswitch.conf" \
      "InaccessiblePaths=-/run/nscd/socket"
  fi
}

hytr_egress_stage() {
  local stage=$1 address cidrs cidr family gid port
  local -A denied=([ip]="" [ip6]="")
  address=$(cf EGRESS_IP)
  cidrs=$(py deny-cidrs) || return 1
  if [[ -z $address && -z $cidrs ]]; then
    : >"$stage/egress.nft"
    return
  fi
  command -v nft >/dev/null || pkg_install nftables >>"$LOG" 2>&1 || return 1
  getent group hytr-egress >/dev/null || groupadd -r hytr-egress || return 1
  IFS=: read -r _ _ gid _ < <(getent group hytr-egress)
  [[ $gid =~ ^[0-9]+$ ]] || return 1
  port=$(srv_port)
  [[ $port =~ ^[0-9]+$ ]] || return 1
  {
    printf '%s\n' 'table inet hytr_egress' 'delete table inet hytr_egress' 'table inet hytr_egress {'
    if [[ -n $cidrs ]]; then
      while IFS= read -r cidr; do
        family=ip; [[ $cidr != *:* ]] || family=ip6
        denied[$family]+="${denied[$family]:+, }$cidr"
      done <<<"$cidrs"
      cat <<EOF
  chain deny {
    type filter hook output priority -10; policy accept;
    meta skgid $gid ct direction original jump destinations
  }
  chain destinations {
    udp sport $port return
    ip daddr 127.0.0.1 tcp dport $DECOY_PORT return
EOF
      for family in ip ip6; do
        if [[ -n ${denied[$family]} ]]; then
          printf '    %s daddr { %s } counter reject\n' "$family" "${denied[$family]}"
        fi
      done
      printf '  }\n'
    fi
    if [[ -n $address ]]; then hytr_egress_snat "$stage" "$address" "$gid" "$port" || return 1; fi
    printf '}\n'
  } >"$stage/egress.nft" || return 1
  nft -c -f "$stage/egress.nft"
}

hytr_egress_snat() {
  local stage=$1 address=$2 gid=$3 port=$4 family proto neighbor=
  local -a nameservers
  address=$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_address(sys.argv[1]))' "$address") || return 1
  if [[ $address == *:* ]]; then
    family=ip6; proto=ipv6; nameservers=(2606:4700:4700::1111 2606:4700:4700::1001)
    neighbor='icmpv6 type { nd-neighbor-solicit, nd-neighbor-advert } accept'
  else
    family=ip; proto=ipv4; nameservers=(1.1.1.1 1.0.0.1)
  fi
  # Resolve names in the TrustTunnel process so its DNS sockets share the
  # same source policy. The host resolver remains available to other units.
  printf 'nameserver %s\n' "${nameservers[@]}" >"$stage/egress-resolv.conf" || return 1
  { sed '/^[[:space:]]*hosts:/d' /etc/nsswitch.conf && printf 'hosts: files dns\n'; } >"$stage/egress-nsswitch.conf" || return 1
  cat <<EOF
  chain input {
    type filter hook input priority -10; policy accept;
    $family daddr $address ct direction reply accept
    $family daddr $address ct state related meta l4proto { icmp, ipv6-icmp } accept
${neighbor:+    $family daddr $address $neighbor}
    $family daddr $address counter drop
  }
  chain source {
    type nat hook postrouting priority srcnat - 10; policy accept;
    meta skgid $gid oifname != "lo" ct direction original udp sport $port return
    meta nfproto $proto meta skgid $gid oifname != "lo" ct direction original snat $family to $address
  }
  chain output {
    type filter hook postrouting priority srcnat + 10; policy accept;
    meta skgid $gid oifname != "lo" jump user
${neighbor:+    $family saddr $address $neighbor}
    $family saddr $address counter drop
  }
  chain user {
    # QUIC uses its listening socket for replies, including after conntrack expiry.
    ct direction reply return
    udp sport $port return
    $family saddr $address fib saddr type local counter accept
    counter drop
  }
EOF
}
hytr_egress_load() {
  if [[ $1 == dedicated ]]; then
    [[ -s $ETC/egress.nft ]] || { err "Правила выхода TrustTunnel отсутствуют"; return 1; }
    nft -f "$ETC/egress.nft"
  elif command -v nft >/dev/null && nft list table inet hytr_egress >/dev/null 2>&1; then
    nft delete table inet hytr_egress
  fi
}
