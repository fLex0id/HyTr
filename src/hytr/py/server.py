# ══ СЕРВЕР ═══════════════════════════════════════════════════════════════════
# connection_establishment_timeout_secs = 10 (у TrustTunnel по умолчанию 30): сервер берёт ПЕРВЫЙ адрес сайта
# и не пробует остальные — если этот адрес недоступен из сети хостера, соединение висит до тайм-аута.
# 10 с с запасом хватает нормальному соединению, а неудачная попытка быстрее уступает повтору браузера.
BASE_VPN = """# Создано tt. Не правьте вручную: изменения делаются через tt и /etc/tt/tt.conf.
tls_handshake_timeout_secs = 10
client_listener_timeout_secs = 600
connection_establishment_timeout_secs = 10
tcp_connections_timeout_secs = 604800
udp_connections_timeout_secs = 300

[listen_protocols.http1]

[listen_protocols.http2]
initial_stream_window_size = 524288

[listen_protocols.quic]

[forward_protocol]
direct = {}
"""
DEFAULT_DENY = ["169.254.0.0/16", "fe80::/10"]


def cert_dir(conf):
    if conf.get("CERT_CLIENT") in ("teleport", "external", "traefik"):
        path = conf.get("HYTR_SERVER_CERT_DIR", "")
        if os.path.dirname(path) != os.path.join(ETC, "hytr-certs") or not re.fullmatch(r"gen-[A-Za-z0-9]+", os.path.basename(path)):
            die("Invalid server certificate generation")
        return path
    return os.path.join(ETC, "certs", conf.get("DOMAIN", ""))


def render_server(out):
    c = load_conf()
    dom = c.get("DOMAIN", "")
    if not dom:
        die("в tt.conf не задан DOMAIN")
    port = int(c.get("PORT", "443") or 443)
    code = c.get("AUTH_CODE", "404")
    code = code if code in ("403", "404", "405", "407") else "404"
    egress_ip = c.get("EGRESS_IP")
    ipv6_egress = ":" in egress_ip if egress_ip else c.get("IPV6_EGRESS") == "1"
    head = [
        'listen_address = "0.0.0.0:%d"' % port,
        "ipv6_available = %s" % ("true" if ipv6_egress else "false"),   # по умолчанию выкл.
        "allow_private_network_connections = false",
        'credentials_file = "%s/credentials.toml"' % TT_DIR,
        'rules_file = "%s/rules.toml"' % TT_DIR,
        "speedtest_enable = false",
        "ping_enable = false",
        # 404 и для CONNECT: стандартный 407 «Proxy Authentication Required» сразу выдаёт прокси
        "non_connect_auth_failure_status_code = %s" % code,
        "auth_failure_status_code = %s" % code,
    ]
    tail = (
        '\n[reverse_proxy]\nserver_address = "127.0.0.1:%d"\npath_mask = "/"\nh3_backward_compatibility = true\n'
        '\n[metrics]\naddress = "127.0.0.1:%d"\nrequest_timeout_secs = 3\nper_client_metrics = true\n'
        % (DECOY_PORT, METRICS_PORT)
    )
    lines = BASE_VPN.splitlines()
    vpn = "\n".join(lines[:1] + head + lines[1:]).rstrip("\n") + "\n" + tail
    write_file(os.path.join(out, "vpn.toml"), vpn, 0o600)

    cd = cert_dir(c)
    hosts = '[[main_hosts]]\nhostname = "%s"\ncert_chain_path = "%s/fullchain.pem"\nprivate_key_path = "%s/privkey.pem"\n' % (dom, cd, cd)
    dd = c.get("DECOY_DOMAIN", "")
    if dd and dd != dom:
        hosts += '\n[[reverse_proxy_hosts]]\nhostname = "%s"\ncert_chain_path = "%s/fullchain.pem"\nprivate_key_path = "%s/privkey.pem"\n' % (dd, cd, cd)
    write_file(os.path.join(out, "hosts.toml"), hosts, 0o600)

    seen, rules = set(), []
    for net in DEFAULT_DENY:
        if net not in seen:
            seen.add(net)
            rules.append('[[rule]]\ncidr = "%s"\naction = "deny"\n' % net)
    write_file(os.path.join(out, "rules.toml"),
               "# Создано HYTR. Правила входящих подключений TrustTunnel.\n\n"
               + "\n".join(rules), 0o600)


def read_cidrs(path):
    res = []
    try:
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                s = raw.split("#", 1)[0].strip()
                if not s:
                    continue
                try:
                    res.append(str(ipaddress.ip_network(s, strict=False)))
                except ValueError:
                    warn("пропущен некорректный адрес в %s: %s" % (path, s))
    except OSError:
        pass
    return res


# ── пользователи (credentials.toml TrustTunnel) ──────────────────────────────
CREDS = os.path.join(TT_DIR, "credentials.toml")


def creds_load():
    if not os.path.exists(CREDS):
        return []
    clients, cur = [], None
    for raw in read_text(CREDS).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.split("#", 1)[0].strip() == "[[client]]":
            cur = {}
            clients.append(cur)
            continue
        if line.startswith("["):
            cur = None
            continue
        m = re.match(r"^([A-Za-z0-9_]+)\s*=\s*(.+)$", line)
        if cur is not None and m:
            v = m.group(2).strip()
            if v.startswith('"'):
                v = json.loads(v[: v.rindex('"') + 1])
            elif v.startswith("'"):
                v = v[1: v.index("'", 1)]
            else:
                v = v.split("#", 1)[0].strip()
            cur[m.group(1)] = v
    return [c for c in clients if "username" in c and "password" in c]


def creds_save(clients):
    out = []
    for c in clients:
        out += ["[[client]]", "username = %s" % json.dumps(c["username"]), "password = %s" % json.dumps(c["password"])]
        for k, v in c.items():
            if k not in ("username", "password"):
                out.append("%s = %s" % (k, v))
        out.append("")
    write_file(CREDS, "\n".join(out), 0o600)


def gen_password(n=24):
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(n))


def creds_cmd(args):
    if not args:
        die("creds: list|count|exists|get|add|del|passwd|limits")
    cmd, rest = args[0], args[1:]
    cl = creds_load()
    find = lambda n: next((c for c in cl if c["username"] == n), None)  # noqa: E731
    if cmd == "list":
        for c in cl:
            print("%s\t%s\t%s" % (c["username"], c.get("max_http2_conns", "-"), c.get("max_http3_conns", "-")))
        return 0
    if cmd == "count":
        print(len(cl))
        return 0
    if not rest:
        die("укажите имя пользователя")
    name = rest[0]
    if cmd == "exists":
        return 0 if find(name) else 1
    if cmd == "get":
        c = find(name) or die("пользователя «%s» нет" % name)
        print(c["password"])
        return 0
    if cmd in ("add", "passwd"):
        pw = rest[1] if len(rest) > 1 and rest[1] else gen_password()
        if not re.fullmatch(r"[A-Za-z0-9._~!@#%^*()+=-]{8,128}", pw):
            die("пароль: 8–128 символов (латиница, цифры, . _ ~ ! @ # % ^ * ( ) + = -)")
        if cmd == "add":
            if not NAME_RE.match(name):
                die("имя: латиница, цифры, точка, _ и - (до 32 символов)")
            if find(name):
                die("пользователь «%s» уже есть" % name)
            cl.append({"username": name, "password": pw})
        else:
            (find(name) or die("пользователя «%s» нет" % name))["password"] = pw
        creds_save(cl)
        print(pw)
        return 0
    if cmd == "del":
        c = find(name) or die("пользователя «%s» нет" % name)
        if len(cl) == 1:
            die("нельзя удалить последнего пользователя")
        cl.remove(c)
        creds_save(cl)
        return 0
    if cmd == "limits":
        c = find(name) or die("пользователя «%s» нет" % name)
        if len(rest) != 3:
            die("limits ИМЯ H2 H3 (0 — без ограничений)")
        for key, val in (("max_http2_conns", rest[1]), ("max_http3_conns", rest[2])):
            if val in ("0", "-", ""):
                c.pop(key, None)
            elif val.isdigit() and int(val) <= 1000:
                c[key] = str(int(val))
            else:
                die("лимит — число от 0 до 1000")
        creds_save(cl)
        return 0
    die("creds: неизвестная команда %s" % cmd)


# ── ключ подключения шлюза ───────────────────────────────────────────────────
EP_KEYS = ("hostname", "custom_sni", "addresses", "username", "password", "upstream_protocol",
           "skip_verification", "certificate", "client_random", "client_random_auth_key", "anti_dpi", "tls_profile", "dns_upstreams")


def endpoint_from_toml(text):
    data = toml_loads(text)
    src = data.get("endpoint") if isinstance(data.get("endpoint"), dict) else data
    src = dict(src)
    if src.get("client_random_prefix") and not src.get("client_random"):
        src["client_random"] = src["client_random_prefix"]   # у сервера и клиента ключ называется по-разному
    ep = {}
    for k in EP_KEYS:
        v = src.get(k)
        if isinstance(v, str):
            v = v.strip()
        if v in (None, "", []):
            continue
        ep[k] = v
    return ep


def key_encode(args):
    """stdin: экспорт сервера (TOML) → ключ ttgw:… (сжатый JSON одной строкой)."""
    ep = endpoint_from_toml(sys.stdin.read())
    if not ep.get("hostname") or not ep.get("password"):
        die("в экспорте нет адреса или пароля")
    raw = json.dumps(ep, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    print("ttgw:" + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode().rstrip("="))
    return 0


# ── сайт-заглушка ────────────────────────────────────────────────────────────
THEMES = {
    "studio": dict(
        tag="Small design & web studio",
        intro="We help small teams ship clear, fast and accessible websites. No buzzwords, just careful work.",
        nav=("Work", "Services", "About", "Contact"),
        items=[("Brand refresh", "A new identity for a regional bakery chain: logo, palette and packaging."),
               ("Booking portal", "A lightweight reservation system for a family-run guesthouse."),
               ("Docs redesign", "Restructured documentation for an open-source library, cutting search time in half."),
               ("Landing pages", "Fast static landing pages with measurable conversion goals.")],
        about="%s is a two-person studio. We keep projects small on purpose, so every client works directly with the people doing the work."),
    "blog": dict(
        tag="Notes on software, cycling and coffee",
        intro="A personal notebook. Occasional posts about things I build, break and eventually fix.",
        nav=("Posts", "Archive", "About", "Contact"),
        items=[("Rebuilding my home network", "Why I replaced three routers with one and what I learned about VLANs."),
               ("A week with a fixed-gear bike", "Fewer gears, more thinking. Notes after 400 km."),
               ("Backups you will actually restore", "A boring checklist that has saved me twice."),
               ("Espresso on a budget", "What matters, what does not, and what to skip entirely.")],
        about="Hi, I'm the person behind %s. I write when I have something worth saying, which is not often."),
    "workshop": dict(
        tag="Handmade furniture and restoration",
        intro="Custom tables, shelves and restored classics, made to order in a small local workshop.",
        nav=("Projects", "Process", "About", "Contact"),
        items=[("Oak dining table", "Solid oak, hand-cut joinery, finished with natural oil."),
               ("Restored bookcase", "A 1960s bookcase brought back from the brink, original hardware kept."),
               ("Walnut shelving", "Floating shelves sized to the room, delivered and installed."),
               ("Repairs", "Chairs, drawers and veneer repairs. Send a photo for an estimate.")],
        about="%s started in a garage and moved to a proper workshop five years ago. Every piece is built to be repaired, not replaced."),
}
CSS = """*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#222;background:#fafafa}
header,main,footer{max-width:760px;margin:0 auto;padding:1.2rem}header{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid #e5e5e5}
header a.brand{font-weight:700;font-size:1.2rem;color:#111;text-decoration:none}nav a{margin-left:1rem;color:#444;text-decoration:none}nav a:hover{text-decoration:underline}
h1{font-size:2rem;line-height:1.2}.card{background:#fff;border:1px solid #e8e8e8;border-radius:8px;padding:1rem 1.2rem;margin:1rem 0}
.card h3{margin:.2rem 0}footer{color:#777;font-size:.85rem;border-top:1px solid #e5e5e5;margin-top:2rem}a{color:#0b5cad}
"""


def decoy(args):
    """decoy КАТАЛОГ ДОМЕН ТЕМА — статический сайт; печатает «тема бренд»."""
    root, domain, theme = args[0], args[1], (args[2] if len(args) > 2 else "random")
    parts = [p for p in domain.split(".") if p != "www"]
    brand = (parts[-2] if len(parts) >= 2 else parts[0]).replace("-", " ").title()
    rnd = random.Random(int(hashlib.sha256(domain.encode()).hexdigest(), 16))
    if theme not in THEMES:
        theme = rnd.choice(sorted(THEMES))
    t = THEMES[theme]
    year = time.gmtime().tm_year
    mail = ".".join(parts[-2:])

    def page(title, body):
        navl = "".join('<a href="/%s">%s</a>' % ("" if i == 0 else n.lower() + ".html", n) for i, n in enumerate(t["nav"]))
        return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>%s</title><meta name="description" content="%s"><link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/style.css"></head><body>'
                '<header><a class="brand" href="/">%s</a><nav>%s</nav></header><main>%s</main>'
                "<footer>&copy; %d %s. All rights reserved.</footer></body></html>\n"
                % (html.escape(title), html.escape(t["tag"]), html.escape(brand), navl, body, year, html.escape(brand)))

    cards = "".join('<div class="card"><h3>%s</h3><p>%s</p></div>' % (html.escape(a), html.escape(b)) for a, b in t["items"])
    _, n1, n2, n3 = t["nav"]
    files = {
        "index.html": page(brand, "<h1>%s</h1><p>%s</p>%s" % (html.escape(t["tag"]), html.escape(t["intro"]), cards)),
        n1.lower() + ".html": page(n1 + " — " + brand, "<h1>%s</h1>%s" % (n1, cards)),
        n2.lower() + ".html": page(n2 + " — " + brand, "<h1>%s</h1><p>%s</p>" % (n2, html.escape(t["about"] % brand))),
        n3.lower() + ".html": page(n3 + " — " + brand, '<h1>%s</h1><p>The best way to reach us is by email: <a href="mailto:hello@%s">hello@%s</a>. '
                                   "We usually reply within two working days.</p>" % (n3, html.escape(mail), html.escape(mail))),
        "404.html": page("Page not found — " + brand, '<h1>404</h1><p>The page you are looking for does not exist.</p><p><a href="/">Back to the home page</a></p>'),
        "style.css": CSS,
        "favicon.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#%06x"/>'
                       '<text x="16" y="22" font-size="18" text-anchor="middle" fill="#fff" font-family="sans-serif">%s</text></svg>\n'
                       % (rnd.randrange(0x224466, 0x995533), html.escape(brand[0])),
        "robots.txt": "User-agent: *\nAllow: /\n",
    }
    new, old = root.rstrip("/") + ".new", root.rstrip("/") + ".old"
    shutil.rmtree(new, ignore_errors=True)
    os.makedirs(new)
    for name, data in files.items():
        write_file(os.path.join(new, name), data, 0o644)
    os.chmod(new, 0o755)
    shutil.rmtree(old, ignore_errors=True)
    if os.path.exists(root):
        os.rename(root, old)
    os.rename(new, root)
    shutil.rmtree(old, ignore_errors=True)
    print("%s %s" % (theme, brand))
    return 0


# ── подключения пользователей ([metrics] TrustTunnel) ───────────────────────
def users_table(args):
    ok, dim, z = colors()
    try:
        import urllib.request
        rows = json.loads(urllib.request.urlopen("http://127.0.0.1:%d/clients" % METRICS_PORT, timeout=2).read())
    except Exception:
        rows = []
    if args and args[0] == "--online":
        print(len({r["username"] for r in rows if r.get("username") and r.get("sessions", 0) > 0}))
        return 0
    live = [r for r in rows if r.get("username") and r.get("sessions", 0) > 0]
    anon = sum(r.get("sessions", 0) for r in rows if not r.get("username"))
    users = [c["username"] for c in creds_load()]
    w = max([len(u) for u in users] + [12])
    print("    %s  %-*s  %-7s %-16s %s%s" % (dim, w, "ПОЛЬЗОВАТЕЛЬ", "СЕССИИ", "IP", "ТРАФИК ↓ / ↑", z))
    for u in users:
        mine = [r for r in live if r["username"] == u]
        if not mine:
            print("    %s○%s %-*s  %s—%s" % (dim, z, w, u, dim, z))
        for i, r in enumerate(mine):
            print("    %s●%s %-*s  %-7s %-16s %s / %s" % (ok, z, w, u if i == 0 else "", r.get("sessions", 0),
                                                      r.get("ip") or "-", human(r.get("inbound", 0)), human(r.get("outbound", 0))))
    if anon:
        print("    %s  + подключений без трафика: %d (имя появится с первым запросом)%s" % (dim, anon, z))
    print("    %s  трафик — с последнего запуска службы%s" % (dim, z))
    return 0


