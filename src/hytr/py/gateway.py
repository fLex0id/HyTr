# ══ ШЛЮЗ ═════════════════════════════════════════════════════════════════════
# Наборы списков для режима «российские сайты напрямую». Скачиваются раз в неделю через туннель.
#   domain — домены РФ напрямую; ip — IP-адреса РФ напрямую (переключатель geoip);
#   guard  — заблокированные в РФ: всегда через туннель (приоритет выше).
# category-ru (v2fly) включает банки, маркетплейсы (Ozon, Wildberries, Avito…), ритейл, госсайты,
# операторов связи (МТС, МегаФон, Билайн, T2, Ростелеком…), Яндекс, VK, Mail.ru; остальные — страховка.
SG = "https://raw.githubusercontent.com/SagerNet/sing-geosite/rule-set/"
RU_SETS = [
    ("domain", "geosite-category-ru", SG + "geosite-category-ru.srs"),
    ("domain", "geosite-yandex", SG + "geosite-yandex.srs"),
    ("domain", "geosite-vk", SG + "geosite-vk.srs"),
    ("domain", "geosite-category-gov-ru", SG + "geosite-category-gov-ru.srs"),
    ("domain", "geosite-2gis", SG + "geosite-2gis.srs"),
    ("ip", "geoip-ru", "https://raw.githubusercontent.com/SagerNet/sing-geoip/rule-set/geoip-ru.srs"),
    ("guard", "ru-blocked", "https://github.com/itdoginfo/allow-domains/releases/latest/download/russia_inside.srs"),
]

DOH_PRESETS = {   # DNS через туннель: (адрес, SNI, путь)
    "cloudflare": ("1.1.1.1", "cloudflare-dns.com", "/dns-query"),
    "quad9": ("9.9.9.9", "dns.quad9.net", "/dns-query"),
    "google": ("8.8.8.8", "dns.google", "/dns-query"),
    "opendns": ("208.67.222.222", "doh.opendns.com", "/dns-query"),
}
RU_DNS_PRESETS = {   # DNS для российских сайтов (напрямую)
    "yandex-doh": ("77.88.8.8", "common.dot.dns.yandex.net", "/dns-query"),   # IP есть в сертификате
    "cloudflare-doh": ("1.1.1.1", "cloudflare-dns.com", "/dns-query"),
    "google-doh": ("8.8.8.8", "dns.google", "/dns-query"),
    "quad9-doh": ("9.9.9.9", "dns.quad9.net", "/dns-query"),
    "opendns-doh": ("208.67.222.222", "doh.opendns.com", "/dns-query"),
}
GOV_SUFFIX = ["gosuslugi.ru", "government.ru", "kremlin.ru", "gov.ru", "nalog.ru", "sfr.gov.ru", "pfr.gov.ru",
              "fssp.gov.ru", "sudrf.ru", "arbitr.ru", "rosreestr.ru", "xn--b1aew.xn--p1ai", "mos.ru", "mosreg.ru",
              "pravo.gov.ru", "customs.gov.ru", "cbr.ru"]
PUBLIC_DOH = ["cloudflare-dns.com", "one.one.one.one", "dns.google", "dns.quad9.net", "dns.nextdns.io",
              "dns.adguard-dns.com", "dns.adguard.com", "common.dns.yandex.net", "safe.dns.yandex.net",
              "family.dns.yandex.net", "common.dot.dns.yandex.net", "safe.dot.dns.yandex.net", "family.dot.dns.yandex.net",
              "doh.opendns.com", "doh.cleanbrowsing.org", "dns.mullvad.net"]
YANDEX_DNS_IPS = [x + "/32" for x in ("77.88.8.8", "77.88.8.1", "77.88.8.88", "77.88.8.2", "77.88.8.7", "77.88.8.3")]
PRIVATE_CIDRS = ["0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
                 "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16"]


def parse_sources(path):
    out, tags = [], set()
    for line in read_text(path).splitlines():
        parts = line.split("#", 1)[0].split()
        if not parts:
            continue
        if len(parts) != 3:
            die("некорректная строка в " + path)
        kind, tag, url = parts
        u = urlsplit(url)
        if (kind not in ("domain", "ip", "guard") or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", tag)
                or tag in tags or u.scheme != "https" or not u.hostname or u.username or u.password):
            die("некорректный источник SRS: " + tag)
        tags.add(tag)
        out.append((kind, tag, url))
    return out


def rule_dir(c):
    generation = c.get("RU_GENERATION", "")
    if not generation:
        return RULES_DIR
    if not re.fullmatch(r"gen-[0-9]{14}-[a-zA-Z0-9]{6}", generation):
        die("некорректное поколение SRS")
    return os.path.join(RULES_DIR, generation)


def select_sets(sources, c):
    selected = [(kind, tag, url) for kind, tag, url in sources
                if kind == "domain" or kind == "ip" and c.get("RU_GEOIP", "0") == "1"
                or kind == "guard" and c.get("RU_GUARD", "1") == "1"]
    kinds = {kind for kind, _, _ in selected}
    if "domain" not in kinds or (c.get("RU_GUARD", "1") == "1" and "guard" not in kinds) or (
            c.get("RU_GEOIP", "0") == "1" and "ip" not in kinds):
        die("нет обязательного источника SRS для выбранной политики")
    return selected


def config_overrides(c, args):
    if len(args) % 2:
        die("ожидались пары ключ значение")
    for key, value in zip(args[::2], args[1::2]):
        if key in ("RU_DIRECT", "RU_SUFFIX", "RU_GEOIP", "RU_GUARD") and value in ("0", "1"):
            c[key] = value
        elif key == "RU_GENERATION" and re.fullmatch(r"gen-[0-9]{14}-[a-zA-Z0-9]{6}", value):
            c[key] = value
        else:
            die("некорректный параметр " + key)
    return c


def wanted_sets(args):
    """Desired sources (not the active manifest), filtered by effective policy."""
    c = load_conf()
    if args and args[0] == "--all":
        c.update(RU_GEOIP="1", RU_GUARD="1")
        args = args[1:]
    config_overrides(c, args)
    sources = parse_sources(RULE_SOURCES) if os.path.exists(RULE_SOURCES) else RU_SETS
    for kind, tag, url in select_sets(sources, c):
        print("%s %s %s" % (kind, tag, url))
    return 0


def init_sources(args):
    if not os.path.exists(RULE_SOURCES):
        write_file(RULE_SOURCES, "# kind tag HTTPS-url; changes become active after hytr ru update\n" +
                   "".join("%s %s %s\n" % row for row in RU_SETS), 0o600)
    return 0


def rule_count(args):
    """Count entries in a decompiled domain/geoip list; reject unexpected selectors."""
    if len(args) != 2 or args[0] not in ("domain", "guard", "ip"):
        die("rule-count: domain|guard|ip FILE")
    kind, path = args
    keys = {"ip_cidr"} if kind == "ip" else {"domain", "domain_suffix", "domain_keyword", "domain_regex"}
    try:
        data = json.loads(read_text(path))
        rules = data["rules"]
        if not isinstance(rules, list) or not rules:
            raise ValueError("empty rule set")
        entries = set()
        for rule in rules:
            if not isinstance(rule, dict) or rule.get("type", "default") != "default" or rule.get("invert", False):
                raise ValueError("unexpected rule type or inversion")
            if set(rule) - keys - {"type", "invert"} or not keys & set(rule):
                raise ValueError("unexpected or empty selector")
            for key in keys & set(rule):
                values = rule[key]
                if isinstance(values, str):
                    values = [values]
                if not isinstance(values, list) or not values:
                    raise ValueError("empty selector")
                for val in values:
                    if not isinstance(val, str) or not val.strip():
                        raise ValueError("invalid entry")
                    if key in ("domain", "domain_suffix", "domain_keyword") and val.strip() in (".", "*"):
                        raise ValueError("universal domain selector")
                    if key == "domain_regex" and val.strip() in (".*", "^.*$", ".+", "^.+$"):
                        raise ValueError("universal domain regex")
                    if key == "ip_cidr":
                        net = ipaddress.ip_network(val, strict=False)
                        if net.prefixlen == 0:
                            raise ValueError("default route in geoip")
                        val = str(net)
                    entries.add((key, val))
        if not entries:
            raise ValueError("no entries")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        die("некорректный набор правил: %s" % exc)
    print(len(entries))
    return 0


def split_hostport(addr, default=443):
    addr = addr.strip()
    if addr.startswith("["):
        end = addr.find("]")
        host, rest = addr[1:end], addr[end + 1:]
        return host, int(rest[1:]) if rest[1:].isdigit() else default
    if addr.count(":") == 1:
        h, p = addr.rsplit(":", 1)
        if p.isdigit():
            return h, int(p)
    return addr, default


def validate_endpoint(ep):
    if not isinstance(ep, dict):
        die("некорректные параметры сервера")
    for key in ("hostname", "username", "password"):
        if not isinstance(ep.get(key), str) or not ep[key]:
            die("отсутствует поле " + key)
    if not (HOST_RE.fullmatch(ep["hostname"]) or is_ip(ep["hostname"])):
        die("некорректное имя сервера")
    if ep.get("upstream_protocol", "http2") not in ("http2", "http3"):
        die("протокол: http2 или http3")
    if ep.get("skip_verification", False) is not False:
        die("проверка сертификата обязательна; для собственного CA передайте certificate")
    if not isinstance(ep.get("addresses"), list) or not ep["addresses"]:
        die("нет адресов сервера")
    for addr in ep["addresses"]:
        if not isinstance(addr, str):
            die("некорректный адрес сервера")
        host, port = split_hostport(addr)
        if not 1 <= port <= 65535 or not (HOST_RE.fullmatch(host) or is_ip(host)):
            die("некорректный адрес сервера: " + addr)
        if is_ip(host) and ipaddress.ip_address(host).version != 4:
            die("шлюз использует IPv4 для подключения к серверу")


def guard_targets(args):
    """Emit validated IPv4/port pairs and DNS resolvers from the deployed config."""
    if len(args) != 1:
        die("guard-targets: FILE")
    ep = toml_loads(read_text(args[0])).get("endpoint", {})
    validate_endpoint(ep)
    tuples, names = set(), False
    for addr in ep["addresses"]:
        host, port = split_hostport(addr)
        if is_ip(host):
            tuples.add((str(ipaddress.IPv4Address(host)), port))
        else:
            names = True
            try:
                for info in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
                    tuples.add((info[4][0], port))
            except OSError:
                continue
    for ip, port in sorted(tuples):
        print("endpoint %s %d" % (ip, port))
    if names:
        for line in read_text("/etc/resolv.conf").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver":
                try:
                    ip = ipaddress.IPv4Address(parts[1])
                except ValueError:
                    continue
                print("dns %s 53" % ip)
    return 0


def ep_save(ep):
    for k in ("hostname", "addresses", "username", "password"):
        if not ep.get(k):
            die("в параметрах сервера нет поля %s" % k)
    if not isinstance(ep["addresses"], list):
        ep["addresses"] = [ep["addresses"]]
    validate_endpoint(ep)
    ep["has_ipv6"] = False   # IPv6 через шлюз не пропускается
    write_file(EP_FILE, json.dumps(ep, ensure_ascii=False, indent=2), 0o600)


def ep_load():
    try:
        return json.loads(read_text(EP_FILE))
    except (OSError, ValueError) as exc:
        die("нет параметров сервера TrustTunnel (%s)" % exc)


def ep_describe(ep):
    _, port = split_hostport(ep["addresses"][0])
    return "%s:%d · %s · %s" % (ep["hostname"], port, ep.get("username", "?"),
                                "HTTP/3" if ep.get("upstream_protocol") == "http3" else "HTTP/2")


def ep_cmd(args):
    if not args:
        die("ep: import|set|info|host|pin")
    cmd = args[0]
    if cmd == "import":
        src = (sys.stdin.read(65537) if len(args) > 1 and args[1] == "-" else (args[1] if len(args) > 1 else "")).strip()
        if len(src) > 65536: die("Слишком длинный ключ")
        if src.startswith("ttgw:"):
            raw = src[5:]
            try:
                dec = zlib.decompressobj()
                data = dec.decompress(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), 262145).decode("utf-8")
                if not dec.eof or dec.unused_data or len(data) > 262144: raise ValueError("invalid key size")
            except Exception:
                die("ключ повреждён — скопируйте строку ttgw:… целиком (на сервере: hytr key ИМЯ)")
            ep = json.loads(data) if data.lstrip().startswith("{") else endpoint_from_toml(data)   # v2: TOML
        elif src.startswith("tt://"):
            ep = hy_decode_deeplink(src)
        else:
            try:
                ep = endpoint_from_toml(read_text(src))
            except OSError as exc:
                die("не удалось прочитать экспорт: %s" % exc.strerror)
            except ValueError as exc:
                die("файл не является экспортом TrustTunnel")
        if not isinstance(ep, dict): die("некорректные параметры сервера")
        ep = {k: v for k, v in ep.items() if k in EP_KEYS}
        if "hostname" not in ep and ep.get("addresses"):
            ep["hostname"] = split_hostport(ep["addresses"][0])[0]
        if not (ep.get("hostname") and ep.get("password")):
            die("в ключе нет адреса или пароля сервера")
        ep_save(ep)
        print(ep_describe(ep))
        return 0
    if cmd == "set":   # из окружения TT_HOST TT_PORT TT_USER TT_PASS [TT_PROTO]
        e = os.environ
        host, port = e.get("TT_HOST", ""), int(e.get("TT_PORT") or 443)
        proto = e.get("TT_PROTO") or "http2"
        if proto not in ("http2", "http3"):
            die("протокол: http2 или http3")
        ep = {"hostname": host, "addresses": ["%s:%d" % (host if ":" not in host else "[%s]" % host, port)],
              "username": e.get("TT_USER", ""), "password": e.get("TT_PASS", ""), "upstream_protocol": proto}
        ep_save(ep)
        print(ep_describe(ep))
        return 0
    ep = ep_load()
    if cmd == "info":
        print(ep_describe(ep))
    elif cmd == "host":
        print(ep["hostname"])
    elif cmd == "pin":
        config = load_conf()
        if config.get("LINK_MODE") in ("direct-hy2","reverse-hy2"):
            port = int(config["LINK_TT_PORT"])
            if any(split_hostport(a)[1] != port for a in ep["addresses"]):
                die("TrustTunnel port does not match pairing configuration")
            write_file(PIN_FILE, "10.77.0.2:%d\n" % port, 0o600)
            print("10.77.0.2:%d (private link)" % port)
            return 0
        ips = []
        for a in ep["addresses"]:
            host, port = split_hostport(a)
            if is_ip(host):
                ips.append("%s:%d" % (host if ":" not in host else "[%s]" % host, port))
                continue
            try:
                infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
            except OSError as exc:
                die("не удалось узнать IP %s: %s" % (host, exc))
            for inf in infos:
                s = "%s:%d" % (inf[4][0], port)
                if s not in ips:
                    ips.append(s)
        if not ips:
            die("адрес сервера не определился")
        write_file(PIN_FILE, "\n".join(ips) + "\n", 0o600)
        print(", ".join(ips))
    else:
        die("ep: неизвестная команда %s" % cmd)
    return 0


def render_client(out):
    c = load_conf()
    ep = dict(ep_load())
    if c.get("PIN_MODE", "pin") == "pin":
        if not os.path.exists(PIN_FILE):
            die("нет закреплённого IP; выполните hytr repin")
        pins = [x.strip() for x in read_text(PIN_FILE).splitlines() if x.strip()]
        if not pins or any(not is_ip(split_hostport(addr)[0]) for addr in pins):
            die("некорректный закреплённый IP; выполните hytr repin")
        ep["addresses"] = pins
    validate_endpoint(ep)
    ep["skip_verification"] = False
    ep["has_ipv6"] = False
    lines = ["# Создано tt. Не правьте вручную: tt → Сервер TrustTunnel.",
             'loglevel = "info"', 'vpn_mode = "general"', "killswitch_enabled = true", "exclusions = []", "", "[endpoint]"]
    order = ["hostname", "addresses", "username", "password", "upstream_protocol"]
    for k in order + [k for k in ep if k not in order]:
        if k in ep:
            lines.append("%s = %s" % (k, toml_val(ep[k])))
    lines += ["", "[listener.socks]", 'address = "127.0.0.1:%d"' % SOCKS_PORT, ""]
    if c.get("LINK_MODE") in ("direct-hy2","reverse-hy2"):
        lines.insert(-1, 'bound_if = "wg-hytr"')
    write_file(os.path.join(out, "trusttunnel_client.toml"), "\n".join(lines), 0o640)


# ── sing-box ─────────────────────────────────────────────────────────────────
def parse_doh_url(url):
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        die("некорректный адрес DoH: %s" % url)
    path = (u.path or "/dns-query") + ("?" + u.query if u.query else "")
    return u.hostname, u.hostname, path, u.port or 443


def make_doh(tag, host, sni, path, port, detour=None):
    """С detour домен DoH-сервера уходит в туннель как есть; без detour резолвится через dns-tunnel-boot."""
    srv = {"type": "https", "tag": tag, "server": host, "server_port": port, "path": path,
           "tls": {"enabled": True, "server_name": sni}}
    boot = False
    if detour:
        srv["detour"] = detour
    elif not is_ip(host):
        srv["domain_resolver"] = {"server": "dns-tunnel-boot", "strategy": "ipv4_only"}
        boot = True
    return srv, boot


def normalize_domain(raw):
    item = raw.strip().lower()
    if "://" in item:
        parsed = urlsplit(item)
        if parsed.scheme not in ("http", "https") or parsed.username or parsed.password or not parsed.hostname:
            raise ValueError("invalid URL")
        item = parsed.hostname
    if item.startswith("*."):
        item = item[2:]
    item = item.lstrip(".").rstrip(".")
    item = item.encode("idna").decode("ascii")
    labels = item.split(".")
    if len(item) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels):
        raise ValueError("invalid domain")
    if is_ip(item):
        raise ValueError("IP address is not a domain")
    return item


def domain_normalize(args):
    try:
        if len(args) != 1:
            raise ValueError("expected one domain")
        print(normalize_domain(args[0]))
    except (ValueError, UnicodeError):
        die("некорректный домен")
    return 0


def domain_rows(path):
    """Preserve raw lines; normalize only the matching representation."""
    try:
        lines = read_text(path).splitlines(keepends=True)
    except FileNotFoundError:
        return []
    rows, errors = [], []
    for number, raw in enumerate(lines, 1):
        item = raw.strip()
        if not item or item.startswith(("#", "//")):
            rows.append((raw, None))
            continue
        try:
            rows.append((raw, normalize_domain(item.split("#", 1)[0].strip())))
        except (ValueError, UnicodeError):
            errors.append(f"{path}:{number}: некорректный домен: {item[:160]!r}")
    if errors:
        raise ValueError("\n".join(errors))
    return rows


def read_domains(path):
    try:
        return list(dict.fromkeys(dom for _, dom in domain_rows(path) if dom is not None))
    except (OSError, ValueError, UnicodeError) as exc:
        die(str(exc))


def domain_overlaps(direct, proxy):
    """Report each matching pair, including parent/child suffixes."""
    ds, ps = set(direct), set(proxy)
    def ancestors(dom):
        labels = dom.split(".")
        return (".".join(labels[i:]) for i in range(len(labels)))
    pairs = {(d, p) for d in ds for p in ancestors(d) if p in ps}
    pairs.update((d, p) for p in ps for d in ancestors(p) if d in ds)
    return sorted(pairs)


def domain_report(direct, proxy):
    overlaps = domain_overlaps(direct, proxy)
    if overlaps:
        warn(f"Пересечений: {len(overlaps)}; российский список имеет приоритет.")
        for d, p in overlaps[:20]:
            warn(f"direct {d} / proxy {p}")
    return overlaps


def domain_replace(args):
    if len(args) != 2 or args[0] not in ("direct", "proxy"):
        die("domain-replace: direct|proxy FILE")
    kind, source = args
    target = EXC_DIRECT if kind == "direct" else EXC_PROXY
    try:
        rows = domain_rows(source)
        if not os.path.isfile(source):
            raise ValueError("файл редактора отсутствует")
        domains = list(dict.fromkeys(dom for _, dom in rows if dom is not None))
        other = read_domains(EXC_PROXY if kind == "direct" else EXC_DIRECT)
        domain_report(domains, other) if kind == "direct" else domain_report(other, domains)
        write_file(target, "".join(raw for raw, _ in rows), 0o600)
        print(f"Доменов: {len(domains)}")
    except (OSError, ValueError, UnicodeError) as exc:
        die(str(exc))
    return 0


def domain_change(args):
    if len(args) != 2 or args[0] not in ("direct", "proxy", "del"):
        die("domain-change: direct|proxy|del DOMAIN")
    try:
        kind, dom = args[0], normalize_domain(args[1])
        direct, proxy = domain_rows(EXC_DIRECT), domain_rows(EXC_PROXY)
        changes = []
        for name, path, rows in (("direct", EXC_DIRECT, direct), ("proxy", EXC_PROXY, proxy)):
            if kind == "del":
                new = [(raw, entry) for raw, entry in rows if entry != dom]
            elif kind == name and not any(entry == dom for _, entry in rows):
                new = rows + [(("\n" if rows and not rows[-1][0].endswith("\n") else "") + dom + "\n", dom)]
            else:
                new = rows
            if new != rows:
                changes.append((path, "".join(raw for raw, _ in new)))
            if name == "direct":
                direct = new
            else:
                proxy = new
        domain_report([d for _, d in direct if d], [d for _, d in proxy if d])
        for path, content in changes:
            write_file(path, content, 0o600)
    except (OSError, ValueError, UnicodeError) as exc:
        die("не удалось изменить исключения: %s" % exc)
    return 0


def build_base_singbox(c):
    tproxy_port = int(c.get("TPROXY_PORT", "14205") or 14205)
    udp_mode = c.get("UDP_MODE", "tunnel")
    if udp_mode not in ("tunnel", "block"):
        die("некорректный UDP_MODE: %s" % udp_mode)
    block = udp_mode == "block"
    proxy = {"type": "socks", "tag": "proxy", "server": "127.0.0.1", "server_port": SOCKS_PORT, "version": "5"}
    if block:
        proxy["network"] = "tcp"
    direct = {"type": "direct", "tag": "direct"}

    name = c.get("DOH", "cloudflare")
    if name in DOH_PRESETS:
        host, sni, path = DOH_PRESETS[name]
        port = 443
    elif name == "custom" and c.get("DOH_URL"):
        host, sni, path, port = parse_doh_url(c["DOH_URL"])
    else:
        die("неизвестный DNS для туннеля: %s" % name)
    servers = [make_doh("dns-remote", host, sni, path, port, "proxy")[0]]
    dns_rules, rule_sets = [], []
    version = re.fullmatch(r"v?(\d+)\.(\d+)\.\d+", os.environ.get("TT_SB_VERSION", ""))
    retry_doh = bool(version and tuple(map(int, version.groups())) >= (1, 14))
    if retry_doh:
        # A persistent DoH stream can outlive a broken Link and remain
        # unusable even after new TCP/UDP traffic works. Go's HTTP/1.1 and
        # HTTP/2 clients interpret Connection: close as a single-use
        # connection; HTTP/2 does not send the connection-specific header.
        # Apply only to external DNS, not domestic or legacy DNS.
        servers[0]["headers"] = {"Connection": "close"}

    def remote_dns_rule(match):
        if retry_doh:
            # A fresh DoH connection can still fail transiently.
            # sing-box resets HTTPS transport on the first attempt's timeout.
            # Evaluate once, return ANY valid DNS response (including NXDOMAIN),
            # otherwise retry using the SAME resolver, TLS verification and
            # proxy detour. The 3s+7s budget is the original 10s DNS budget.
            dns_rules.append(dict(match, action="evaluate", server="dns-remote", timeout="3s"))
            dns_rules.append({"match_response": True, "action": "respond"})
            dns_rules.append(dict(match, action="route", server="dns-remote", timeout="7s"))
        else:
            dns_rules.append(dict(match, action="route", server="dns-remote"))

    rules = [
        {"inbound": ["test-in"], "action": "route", "outbound": "proxy"},   # самопроверка — всегда через туннель
        {"port": 53, "action": "hijack-dns"},
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"ip_cidr": PRIVATE_CIDRS, "action": "reject"},
    ]
    pnet = {"network": "tcp"} if block else {}

    def proxy_rule(match):
        if block:
            rules.append(dict(match, network="udp", action="reject"))
        rules.append(dict(match, action="route", outbound="proxy", **pnet))

    # Client-selected encrypted DNS must not follow domestic IP/domain rules.
    proxy_rule({"port": 853})
    proxy_rule({"ip_cidr": YANDEX_DNS_IPS, "port": 443})
    proxy_rule({"domain_suffix": PUBLIC_DOH})
    if c.get("RU_DIRECT") == "1":
        remote_dns_rule({"domain_suffix": PUBLIC_DOH})

    if c.get("RU_DIRECT") == "1":
        suffix = c.get("RU_SUFFIX", "1") == "1"
        directory = rule_dir(c)
        manifest = os.path.join(directory, "sources.conf")
        sources = parse_sources(manifest) if c.get("RU_GENERATION") else RU_SETS
        selected = select_sets(sources, c)
        dom = [tag for kind, tag, _ in selected if kind == "domain"]
        ipt = [tag for kind, tag, _ in selected if kind == "ip"]
        grd = [tag for kind, tag, _ in selected if kind == "guard"]
        for tag in dom + ipt + grd:
            p = os.path.join(directory, tag + ".srs")
            if not os.path.isfile(p):
                die("нет списка %s — обновите списки: hytr ru update" % tag)
            rule_sets.append({"type": "local", "tag": tag, "format": "binary", "path": p})
        rname = c.get("RU_DNS", "yandex")
        boot = False
        if rname == "yandex":
            ru = {"type": "udp", "tag": "dns-ru", "server": "77.88.8.8", "server_port": 53}
        elif rname == "system":
            ru = {"type": "local", "tag": "dns-ru"}
        elif rname in RU_DNS_PRESETS:
            ru, boot = make_doh("dns-ru", *RU_DNS_PRESETS[rname], 443)
        elif rname == "custom" and c.get("RU_DNS_CUSTOM", "").startswith("https://"):
            ru, boot = make_doh("dns-ru", *parse_doh_url(c["RU_DNS_CUSTOM"]))
        elif rname == "custom" and is_ip(c.get("RU_DNS_CUSTOM", "")):
            ru = {"type": "udp", "tag": "dns-ru", "server": c["RU_DNS_CUSTOM"], "server_port": 53}
        else:
            die("неизвестный DNS для российских сайтов: %s" % rname)
        servers.append(ru)
        if boot:
            servers.append({"type": "https", "tag": "dns-tunnel-boot", "server": "1.1.1.1", "server_port": 443,
                            "path": "/dns-query", "tls": {"enabled": True, "server_name": "cloudflare-dns.com"},
                            "detour": "proxy"})
        direct["domain_resolver"] = {"server": "dns-ru", "strategy": "ipv4_only"}
        exc_p, exc_d = read_domains(EXC_PROXY), read_domains(EXC_DIRECT)
        # R11: direct > proxy > Russian Geosite/GOV > blocked > suffix > GeoIP.
        if exc_d:
            dns_rules.append({"domain_suffix": exc_d, "action": "route", "server": "dns-ru"})
            rules.append({"domain_suffix": exc_d, "action": "route", "outbound": "direct"})
        if exc_p:
            remote_dns_rule({"domain_suffix": exc_p})
            proxy_rule({"domain_suffix": exc_p})
        dns_rules.append({"domain_suffix": GOV_SUFFIX, "action": "route", "server": "dns-ru"})
        rules.append({"domain_suffix": GOV_SUFFIX, "action": "route", "outbound": "direct"})
        dns_rules.append({"rule_set": dom, "action": "route", "server": "dns-ru"})
        rules.append({"rule_set": dom, "action": "route", "outbound": "direct"})
        if grd:
            remote_dns_rule({"rule_set": grd})
            proxy_rule({"rule_set": grd})
        if suffix:
            tld = ["ru", "su", "xn--p1ai"]
            dns_rules.append({"domain_suffix": tld, "action": "route", "server": "dns-ru"})
            rules.append({"domain_suffix": tld, "action": "route", "outbound": "direct"})
        if ipt:
            rules.append({"type": "logical", "mode": "and", "rules": [
                {"rule_set": ipt}, {"domain_regex": [".+"], "invert": True}],
                "action": "route", "outbound": "direct"})
    if block:   # UDP вне правил «напрямую» отбрасывается — браузеры откатываются на TCP
        rules.append({"network": "udp", "action": "reject"})

    if retry_doh:
        remote_dns_rule({})
    dns = {"servers": servers, "final": "dns-remote", "strategy": "ipv4_only"}
    if dns_rules:
        dns["rules"] = dns_rules
        if version and tuple(map(int, version.groups())) < (1, 14):
            dns["independent_cache"] = True
    route = {"rules": rules, "final": "proxy",
             "default_domain_resolver": {"server": "dns-remote", "strategy": "ipv4_only"}}
    if rule_sets:
        route["rule_set"] = rule_sets
    return {
        "log": {"level": c.get("LOG_LEVEL", "warn"), "timestamp": True},
        "dns": dns,
        "inbounds": [
            {"type": "tproxy", "tag": "tproxy-in", "listen": "0.0.0.0", "listen_port": tproxy_port},
            {"type": "mixed", "tag": "test-in", "listen": "127.0.0.1", "listen_port": TEST_PORT},
        ],
        "outbounds": [proxy, direct],
        "route": route,
    }


