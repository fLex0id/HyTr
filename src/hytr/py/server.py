# ══ СЕРВЕР ═══════════════════════════════════════════════════════════════════
# connection_establishment_timeout_secs = 10 (у TrustTunnel по умолчанию 30): сервер берёт ПЕРВЫЙ адрес сайта
# и не пробует остальные — если этот адрес недоступен из сети хостера, соединение висит до тайм-аута.
# 10 с с запасом хватает нормальному соединению, а неудачная попытка быстрее уступает повтору браузера.
BASE_VPN = """@CFG_TT_VPN@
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
LEGACY_DECOY_THEMES = {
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
LEGACY_DECOY_CSS = """*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#222;background:#fafafa}
header,main,footer{max-width:760px;margin:0 auto;padding:1.2rem}header{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid #e5e5e5}
header a.brand{font-weight:700;font-size:1.2rem;color:#111;text-decoration:none}nav a{margin-left:1rem;color:#444;text-decoration:none}nav a:hover{text-decoration:underline}
h1{font-size:2rem;line-height:1.2}.card{background:#fff;border:1px solid #e8e8e8;border-radius:8px;padding:1rem 1.2rem;margin:1rem 0}
.card h3{margin:.2rem 0}footer{color:#777;font-size:.85rem;border-top:1px solid #e5e5e5;margin-top:2rem}a{color:#0b5cad}
"""


def legacy_decoy_files(domain, theme, year):
    """Exact 0.4.0 rendering for recognition only; never writes files."""
    parts = [p for p in domain.split(".") if p != "www"]
    brand = (parts[-2] if len(parts) >= 2 else parts[0]).replace("-", " ").title()
    rnd = random.Random(int(hashlib.sha256(domain.encode()).hexdigest(), 16))
    if theme not in LEGACY_DECOY_THEMES:
        theme = rnd.choice(sorted(LEGACY_DECOY_THEMES))
    t = LEGACY_DECOY_THEMES[theme]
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
        "style.css": LEGACY_DECOY_CSS,
        "favicon.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#%06x"/>'
                       '<text x="16" y="22" font-size="18" text-anchor="middle" fill="#fff" font-family="sans-serif">%s</text></svg>\n'
                       % (rnd.randrange(0x224466, 0x995533), html.escape(brand[0])),
        "robots.txt": "User-agent: *\nAllow: /\n",
    }
    return files


# The old renderer is retained solely for byte-for-byte ownership recognition.
# New sites are deterministic, contain no invented references/contact details,
# and share the same small static layout. No web service configuration changes.
DECOY_TEMPLATE = "v2"
DECOY_CONTENT = {
    "studio": {
        "tag": "Design for a clearer web",
        "intro": "A small collection of design ideas, useful patterns and thoughtful digital interfaces.",
        "nav": ("Work", "Services", "About", "Contact"),
        "cards": (
            ("Visual identity", "A coherent palette, typography and flexible marks for a consistent visual language."),
            ("Editorial layouts", "Readable grids, careful spacing and a hierarchy that lets the content lead."),
            ("Accessible websites", "Responsive pages with clear navigation, keyboard focus and semantic markup."),
        ),
        "secondary": (
            ("Discovery", "Start with the audience and the problem. A short content inventory helps distinguish essential pages from decoration."),
            ("Design systems", "Define reusable spacing, type and color tokens before composing individual pages. Consistency should reduce effort, not restrict expression."),
            ("Development", "Prefer semantic HTML, small stylesheets and progressive enhancement. Test the result with narrow viewports and keyboard navigation."),
        ),
        "about": "This studio-style notebook brings together practical approaches to visual communication and digital design.",
        "color": "#365e72",
    },
    "blog": {
        "tag": "Notes from everyday experiments",
        "intro": "Short essays on software, bicycles and the small rituals that make ordinary days interesting.",
        "nav": ("Posts", "Archive", "About", "Contact"),
        "cards": (
            ("A backup worth keeping", "A reliable backup starts with a restore plan.",
             "Choose one important directory, make an encrypted copy and restore it into a temporary location. Compare the files before relying on the schedule. Keep another copy away from the original machine.",
             "A successful job notification is useful, but a tested restore is the result that matters. Write down the recovery steps while they are still fresh."),
            ("A simpler ride", "A quiet ride is a good excuse to pay attention.",
             "Check tire pressure, brakes and lights before leaving. Choose a familiar route and adjust the pace to the conditions rather than chasing a number on a display.",
             "Afterward, note anything that felt uncomfortable or needed adjustment. Small maintenance habits make the next ride more pleasant."),
            ("A better morning coffee", "Consistency matters more than complicated equipment.",
             "Start with fresh water, a measured quantity of coffee and a repeatable grind. Change only one variable at a time so that the difference in taste is meaningful.",
             "Clean the equipment after brewing and keep beans away from heat and moisture. A short routine can be as useful as an expensive upgrade."),
        ),
        "about": "An editorial notebook about everyday tools, learning and making room for curiosity.",
        "color": "#52684e",
    },
    "workshop": {
        "tag": "Wood, craft and patient details",
        "intro": "A guide to furniture materials, traditional joinery and the care that keeps everyday objects useful.",
        "nav": ("Projects", "Process", "About", "Contact"),
        "cards": (
            ("Oak tables", "Oak is durable and has a pronounced grain. An oil finish can highlight its natural texture."),
            ("Walnut shelving", "Walnut brings warm tones to small interiors. A restrained profile lets the material speak."),
            ("Furniture restoration", "Careful assessment helps retain sound original parts while repairing loose joints and worn surfaces."),
        ),
        "secondary": (
            ("Preparing timber", "Let timber acclimatize to the intended room. Check grain direction and moisture before cutting; allow for seasonal movement in the design."),
            ("Joinery and finish", "Dry-fit joints before glue-up. Sand along the grain and test a compatible finish on an offcut before applying it to the full piece."),
            ("Everyday care", "Use a soft cloth, wipe spills promptly and protect wood from standing water and direct heat. Follow the finish manufacturer's maintenance guidance."),
        ),
        "about": "A small reference on thoughtful woodworking: useful objects, natural materials and repairable construction.",
        "color": "#88572e",
    },
}
DECOY_CSS = """*{box-sizing:border-box}
:root{color-scheme:light dark;--bg:#f8f8f5;--paper:#fff;--ink:#252c30;--muted:#52606a;--line:#d9e0e0;--accent:#365e72}
body.blog{--bg:#f3f5ef;--paper:#fcfdf9;--ink:#26342b;--muted:#53634f;--line:#d6dfd0;--accent:#405c3e}
body.workshop{--bg:#f8f1e7;--paper:#fffaf2;--ink:#382c20;--muted:#705b49;--line:#e4d6c3;--accent:#87532c}
@media(prefers-color-scheme:dark){
:root{--bg:#182127;--paper:#222e36;--ink:#e7edf0;--muted:#b9c9d0;--line:#45545b;--accent:#a9d8e9}
body.blog{--bg:#1e2921;--paper:#28362c;--ink:#e5eee1;--muted:#bbcbb7;--line:#435645;--accent:#b9d8a9}
body.workshop{--bg:#2a221c;--paper:#392e25;--ink:#f4e7d8;--muted:#d1bda7;--line:#614e3e;--accent:#efc08b}}
body{margin:0;background:var(--bg);color:var(--ink);font:1rem/1.7 system-ui,sans-serif}
header,main,footer{max-width:70rem;margin:auto;padding:1.3rem clamp(1rem,4vw,3rem)}
header{display:flex;flex-wrap:wrap;gap:1rem;align-items:center;justify-content:space-between;border-bottom:1px solid var(--line)}
.brand{font-size:1.35rem;font-weight:750;color:var(--ink);text-decoration:none}
nav{display:flex;flex-wrap:wrap;gap:.45rem 1rem}a{color:var(--accent);text-underline-offset:.2em}
nav a{text-decoration:none;padding:.25rem 0}nav a[aria-current=page]{font-weight:700;border-bottom:2px solid currentColor}
a:focus-visible{outline:2px solid var(--accent);outline-offset:4px}
.hero{padding:clamp(1.5rem,5vw,4rem) 0;max-width:48rem}
h1,h2,h3{line-height:1.2;margin:0 0 .65em;overflow-wrap:anywhere}
h1{font-size:clamp(2rem,5vw,3.8rem);letter-spacing:-.04em}
.blog h1,.blog h2,.workshop h1,.workshop h2{font-family:Georgia,serif;letter-spacing:-.02em}
.lead{font-size:1.15rem;color:var(--muted);max-width:42rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));gap:1rem}
.card,article{background:var(--paper);border:1px solid var(--line);border-radius:.85rem;padding:clamp(1rem,3vw,2rem)}
.card p:last-child,article p:last-child{margin-bottom:0}
.blog .grid{grid-template-columns:1fr;max-width:45rem}
.workshop .card{border-top:4px solid var(--accent)}
article{max-width:46rem;margin:1.2rem auto;font-size:1.08rem}
footer{border-top:1px solid var(--line);color:var(--muted);margin-top:3rem;font-size:.9rem}
@media(max-width:35rem){header{align-items:flex-start;flex-direction:column}nav{gap:.4rem .8rem}}
"""


def decoy_files(domain, theme):
    parts = [p for p in domain.split(".") if p != "www"]
    brand = (parts[-2] if len(parts) >= 2 else parts[0]).replace("-", " ").title()
    rnd = random.Random(int(hashlib.sha256(domain.encode()).hexdigest(), 16))
    if theme not in DECOY_CONTENT:
        theme = rnd.choice(sorted(DECOY_CONTENT))
    t = DECOY_CONTENT[theme]
    esc = html.escape

    def page(title, body, active=""):
        nav = []
        for i, label in enumerate(t["nav"]):
            url = "/" if i == 0 else "/" + label.lower() + ".html"
            current = ' aria-current="page"' if label == active else ""
            nav.append('<a href="%s"%s>%s</a>' % (url, current, esc(label)))
        return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>%s</title><meta name="description" content="%s">'
                '<link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/style.css">'
                '</head><body class="%s"><header><a class="brand" href="/">%s</a>'
                '<nav aria-label="Main navigation">%s</nav></header><main>%s</main>'
                '<footer>%s · A collection of notes and ideas.</footer></body></html>\n'
                % (esc(title), esc(t["tag"]), theme, esc(brand), "".join(nav), body, esc(brand)))

    def cards(items):
        return '<div class="grid">' + "".join(
            '<section class="card"><h2>%s</h2><p>%s</p></section>' % (esc(a), esc(b))
            for a, b in items) + '</div>'

    first, second, about, contact = t["nav"]
    files = {}
    if theme == "blog":
        teasers, archive = [], []
        for i, (title, lead, paragraph, ending) in enumerate(t["cards"], 1):
            path = "post-%d.html" % i
            teasers.append('<section class="card"><h2><a href="/%s">%s</a></h2><p>%s</p></section>'
                           % (path, esc(title), esc(lead)))
            archive.append('<li><a href="/%s">%s</a></li>' % (path, esc(title)))
            files[path] = page(title + " — " + brand,
                               '<article><h1>%s</h1><p class="lead">%s</p><p>%s</p><p>%s</p>'
                               '<p><a href="/archive.html">All posts</a></p></article>'
                               % tuple(map(esc, (title, lead, paragraph, ending))), first)
        home = '<div class="grid">' + "".join(teasers) + '</div>'
        secondary = '<ul>' + "".join(archive) + '</ul>'
    else:
        home = cards(t["cards"])
        secondary = cards(t["secondary"])
    files["index.html"] = page(brand, '<section class="hero"><h1>%s</h1><p class="lead">%s</p></section>%s'
                               % (esc(t["tag"]), esc(t["intro"]), home), first)
    files[second.lower() + ".html"] = page(second + " — " + brand,
                                           '<h1>%s</h1>%s' % (esc(second), secondary), second)
    files[about.lower() + ".html"] = page(about + " — " + brand,
                                          '<h1>About</h1><p class="lead">%s</p>' % esc(t["about"]), about)
    files[contact.lower() + ".html"] = page(contact + " — " + brand,
                                            '<h1>Contact</h1><p>No public contact details are listed on this site.</p>', contact)
    files["404.html"] = page("Page not found — " + brand,
                             '<section class="hero"><h1>Page not found</h1><p>The requested page is unavailable.</p>'
                             '<p><a href="/">Return to the home page</a></p></section>')
    files["style.css"] = DECOY_CSS
    files["favicon.svg"] = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                            '<rect width="32" height="32" rx="8" fill="%s"/>'
                            '<text x="16" y="23" text-anchor="middle" font-size="20" font-family="sans-serif" fill="#fff">%s</text></svg>\n'
                            % (t["color"], esc(brand[0])))
    files["robots.txt"] = "User-agent: *\nAllow: /\n"
    return files, theme, brand


def decoy_matches(root, files):
    try:
        if set(os.listdir(root)) != set(files):
            return False
        for name, value in files.items():
            path = os.path.join(root, name)
            expected = value.encode("utf-8")
            if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) != len(expected):
                return False
            with open(path, "rb") as stream:
                if stream.read(len(expected) + 1) != expected:
                    return False
        return True
    except OSError:
        return False


def decoy_owned(root, domain, theme, version):
    if not domain or not re.fullmatch(r"[a-zA-Z0-9.-]+", domain):
        return False
    if version == DECOY_TEMPLATE:
        return decoy_matches(root, decoy_files(domain, theme)[0])
    if version != "v1":
        return False
    # The old footer used the generation year. Infer it only to reproduce
    # the complete old file set; the year alone proves no ownership.
    try:
        path = os.path.join(root, "index.html")
        if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > 65536:
            return False
        with open(path, encoding="utf-8") as stream:
            year = re.search(r"&copy; (20[0-9]{2}) ", stream.read(65536))
        return bool(year and decoy_matches(root, legacy_decoy_files(domain, theme, int(year.group(1)))))
    except (OSError, UnicodeError, IndexError):
        return False


def decoy(args):
    """Generate a static site; preserve unknown or modified content by default."""
    if len(args) not in (2, 3, 7):
        die("Invalid decoy arguments")
    root, domain = args[:2]
    theme = args[2] if len(args) >= 3 else "random"
    previous = args[3:6] if len(args) == 7 else (domain, theme, "v1")
    force = len(args) == 7 and args[6] == "force"
    if len(args) == 7 and args[6] not in ("force", "safe"):
        die("Invalid decoy update mode")
    root = os.path.abspath(root)
    if os.path.islink(root) or (os.path.lexists(root) and not os.path.isdir(root)):
        die("Unsafe website path")
    files, selected, brand = decoy_files(domain, theme)
    if os.path.isdir(root) and os.listdir(root) and not force:
        if not decoy_owned(root, *previous):
            print("PRESERVED")
            return 0
    parent = os.path.dirname(root)
    os.makedirs(parent, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".hytr-site-", dir=parent) as workspace:
        new, old = os.path.join(workspace, "new"), os.path.join(workspace, "previous")
        os.mkdir(new, 0o755)
        for name, data in files.items():
            write_file(os.path.join(new, name), data, 0o644)
        os.chmod(new, 0o755)
        had_old = os.path.isdir(root)
        if had_old:
            os.rename(root, old)
        try:
            os.rename(new, root)
        except OSError:
            if had_old:
                os.rename(old, root)
            raise
    print("%s %s" % (selected, brand))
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


