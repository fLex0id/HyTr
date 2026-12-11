# ── WireGuard ────────────────────────────────────────────────────────────────
def peers():
    """[(имя, ip, pubkey, psk)] по возрастанию адреса."""
    res = []
    if os.path.isdir(PEERS_DIR):
        for f in sorted(os.listdir(PEERS_DIR)):
            if not f.endswith(".peer"):
                continue
            d = {}
            for line in read_text(os.path.join(PEERS_DIR, f)).splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    d[k.strip()] = v.strip()
            if d.get("PublicKey") and d.get("Address"):
                res.append((f[:-5], d["Address"], d["PublicKey"], d.get("PresharedKey", "")))
    res.sort(key=lambda p: ipaddress.ip_address(p[1]))
    return res


def render_wg(out):
    c = load_conf()
    base = c.get("WG_BASE", "10.11.42")
    key = read_text(os.path.join(ETC, "wg.key")).strip()
    lines = ["# Создано tt. Клиенты: tt → Клиенты WireGuard.", "[Interface]", "Address = %s.1/24" % base,
             "ListenPort = %s" % c.get("WG_PORT", "51820"), "PrivateKey = %s" % key,
             "# TPROXY port: %s" % c.get("TPROXY_PORT", "14205"), "# policy: v3.1",
             "PreUp = /usr/local/sbin/tt rules up", "PostDown = /usr/local/sbin/tt rules down", ""]
    for name, ip, pub, psk in peers():
        lines += ["# %s" % name, "[Peer]", "PublicKey = %s" % pub]
        if psk:
            lines.append("PresharedKey = %s" % psk)
        lines += ["AllowedIPs = %s/32" % ip, ""]
    write_file(os.path.join(out, "wg0.conf"), "\n".join(lines), 0o600)


def next_ip(args):
    base = load_conf().get("WG_BASE", "10.11.42")
    used = {p[1] for p in peers()}
    for n in range(2, 255):
        ip = "%s.%d" % (base, n)
        if ip not in used:
            print(ip)
            return 0
    die("свободные адреса в %s.0/24 закончились" % base)


def clients_table(args):
    ok, dim, z = colors()
    dump = {}
    for line in os.environ.get("WG_DUMP", "").splitlines():
        f = line.split("\t")
        if len(f) >= 7:
            dump[f[0]] = (int(f[4] or 0), int(f[5] or 0), int(f[6] or 0))
    rows = peers()
    if not rows:
        print("    %sклиентов нет — добавьте: tt add ИМЯ%s" % (dim, z))
        return 0

    def ago(t):
        if not t:
            return "ещё не подключался"
        s = int(time.time()) - t
        if s < 60:
            return "только что"
        if s < 3600:
            return "%d мин назад" % (s // 60)
        if s < 86400:
            return "%d ч назад" % (s // 3600)
        return "%d дн. назад" % (s // 86400)

    w = max(len(r[0]) for r in rows + [("КЛИЕНТ",)])
    print("    %s  %-*s  %-14s %-19s %s%s" % (dim, w, "КЛИЕНТ", "АДРЕС", "СВЯЗЬ", "ТРАФИК ↓ / ↑", z))
    for name, ip, pub, _ in rows:
        hs, rx, tx = dump.get(pub, (0, 0, 0))
        mark = ("%s●%s" % (ok, z)) if hs and time.time() - hs < 180 else ("%s○%s" % (dim, z))
        print("    %s %-*s  %-14s %-19s %s" % (mark, w, name, ip, ago(hs), ("%s / %s" % (human(tx), human(rx))) if hs else ""))
    return 0


# ── проверка UDP через SOCKS5 (UDP ASSOCIATE) ────────────────────────────────
def udp_test(args):
    port = int(args[0]) if args and args[0].isdigit() else TEST_PORT
    dns_q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01"
    probes = [("1.1.1.1", 53, dns_q, lambda d: len(d) > 12 and d[:2] == b"\x12\x34"),
              ("8.8.8.8", 53, dns_q, lambda d: len(d) > 12 and d[:2] == b"\x12\x34"),
              ("162.159.200.1", 123, b"\x1b" + b"\x00" * 47, lambda d: len(d) >= 48)]
    for addr, dport, payload, check in probes:
        try:
            tcp = socket.create_connection(("127.0.0.1", port), timeout=5)
        except OSError:
            return 1
        try:
            tcp.settimeout(5)
            tcp.sendall(b"\x05\x01\x00")
            if tcp.recv(2) != b"\x05\x00":
                continue
            tcp.sendall(b"\x05\x03\x00\x01\x00\x00\x00\x00\x00\x00")
            rep = tcp.recv(10)
            if len(rep) < 10 or rep[1] != 0 or rep[3] != 1:
                continue
            raddr = socket.inet_ntoa(rep[4:8])
            raddr = "127.0.0.1" if raddr == "0.0.0.0" else raddr
            rport = struct.unpack(">H", rep[8:10])[0]
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp.settimeout(4)
            pkt = b"\x00\x00\x00\x01" + socket.inet_aton(addr) + struct.pack(">H", dport) + payload
            for _ in range(3):
                udp.sendto(pkt, (raddr, rport))
                try:
                    data, _src = udp.recvfrom(4096)
                except socket.timeout:
                    continue
                if len(data) > 10 and check(data[10:]):
                    return 0
        except OSError:
            continue
        finally:
            tcp.close()
    return 1


