#!/usr/bin/env python3
"""HYTR v2 pairing and private transport, no application-proxy replacement."""
import base64, hashlib, hmac, ipaddress, json, os, pathlib, re, secrets, socket, struct, subprocess, sys, uuid
D = pathlib.Path("/etc/hytr-link")
NET = ipaddress.IPv4Network("10.77.0.0/30")
GW, EXIT = "10.77.0.1", "10.77.0.2"
PORT, WG, FWD = 19080, 51821, 51820
PRIVATE = ["0.0.0.0/8","10.0.0.0/8","100.64.0.0/10","127.0.0.0/8","169.254.0.0/16","172.16.0.0/12","192.0.0.0/24","192.168.0.0/16","198.18.0.0/15","224.0.0.0/4","240.0.0.0/4"]

def address(s):
    a=ipaddress.ip_address(s)
    if not a.is_global or a.is_multicast or (a.version==6 and (a.scope_id is not None or a not in ipaddress.IPv6Network("2000::/3"))):
        raise ValueError("A public unicast IP address is required")
    return a

def socket_address(ip,port):
    a=address(ip)
    return f"[{a}]:{port}" if a.version==6 else f"{a}:{port}"

# Read-only checks; never turn IPv6 on, change interfaces or install routes.
PROBE6="2606:4700:4700::1111"
def ip_json(*args):
    return json.loads(subprocess.check_output(["ip","-j",*args],stderr=subprocess.DEVNULL,text=True,timeout=4))

def local6(value):
    a=address(value)
    if a.version!=6: raise ValueError("Expected IPv6")
    if pathlib.Path("/proc/sys/net/ipv6/conf/all/disable_ipv6").read_text().strip()!="0":
        raise ValueError("IPv6 disabled")
    for iface in ip_json("-6","address","show","scope","global"):
        if "UP" not in iface.get("flags",[]): continue
        for item in iface.get("addr_info",[]):
            if item.get("family")!="inet6" or item.get("scope")!="global": continue
            if any(item.get(k) or k in item.get("flags",[]) for k in ("tentative","dadfailed","deprecated")): continue
            if item.get("preferred_life_time")==0: continue
            if ipaddress.IPv6Address(item["local"])==a:
                dev=iface["ifname"]
                if pathlib.Path("/proc/sys/net/ipv6/conf",dev,"disable_ipv6").read_text().strip()=="0":
                    return dev
    raise ValueError("IPv6 address is not usable on a local interface")

def local4_addresses():
    """Usable locally assigned unicast IPv4 addresses; no address mutation."""
    result = {}
    for iface in ip_json("-4", "address", "show", "up", "scope", "global"):
        if iface["ifname"] in ("lo", "wg-hytr"):
            continue
        for item in iface.get("addr_info", []):
            if item.get("family") != "inet" or item.get("scope") != "global":
                continue
            try:
                a = ipaddress.IPv4Address(item["local"])
            except ValueError:
                continue
            if (a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or
                a in ipaddress.IPv4Network("0.0.0.0/8") or item.get("preferred_life_time") == 0 or any(
                item.get(flag) or flag in item.get("flags", [])
                for flag in ("tentative", "dadfailed", "deprecated")
            )):
                continue
            result[str(a)] = iface["ifname"]
    return result

def local4(value):
    a = ipaddress.IPv4Address(value)
    dev = local4_addresses().get(str(a))
    if not dev:
        raise ValueError("IPv4 address is not usable on a local interface")
    return dev

def ingress4_addresses(admin=""):
    routes = ip_json("-4", "route", "get", "1.1.1.1")
    if len(routes) != 1:
        raise ValueError("No unique IPv4 route")
    primary = routes[0].get("prefsrc") or routes[0].get("src")
    if not primary:
        raise ValueError("No IPv4 source")
    for value in sorted(local4_addresses(), key=ipaddress.IPv4Address):
        if value not in (primary, admin):
            print(value)

def source6(target=PROBE6):
    a=address(target)
    if a.version!=6: raise ValueError("Expected IPv6 destination")
    routes=ip_json("route","get",str(a))
    if len(routes)!=1: raise ValueError("No unique IPv6 route")
    r=routes[0]
    src=address(r.get("prefsrc") or r.get("src") or "")
    if src.version!=6 or local6(src)!=r.get("dev"): raise ValueError("No usable IPv6 source")
    return str(src)

def route6_from(value):
    a=address(value)
    dev=local6(a)
    routes=ip_json("route","get",PROBE6,"from",str(a))
    if len(routes)!=1 or routes[0].get("dev")!=dev: raise ValueError("No IPv6 route from selected address")
    return dev

def dns_addresses(host):
    """Query DNS directly, bypassing /etc/hosts; errors are not empty answers."""
    host = host.rstrip(".")
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host):
        raise ValueError("Invalid DNS name")
    result = set()
    for kind in ("A", "AAAA"):
        response = subprocess.check_output(
            ["dig", "+time=2", "+tries=1", "+nosearch", "+noall", "+comments",
             "+answer", host + ".", kind], text=True, timeout=5)
        status = re.search(r"\bstatus: ([A-Z]+),", response)
        if not status or status[1] not in ("NOERROR", "NXDOMAIN"):
            raise ValueError("DNS query failed: " + host)
        for line in response.splitlines():
            if line.startswith(";"):
                continue
            fields = line.split()
            if len(fields) == 5 and fields[2:4] == ["IN", kind]:
                addr = ipaddress.ip_address(fields[4])
                if addr.version == (4 if kind == "A" else 6):
                    result.add(str(addr))
    return result


def nss_addresses(host):
    result = set()
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            records = socket.getaddrinfo(host, None, family, socket.SOCK_STREAM)
        except socket.gaierror as e:
            if e.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -5)):
                continue
            raise ValueError(f"NSS query failed: {host}") from e
        for record in records:
            addr = ipaddress.ip_address(record[4][0])
            result.add(str(getattr(addr, "ipv4_mapped", None) or addr))
    return result


def print_dns_records(host, source):
    for addr in sorted((dns_addresses if source == "dns" else nss_addresses)(host)):
        print("AAAA" if ":" in addr else "A", addr)


def corrected_hosts(text, host, bad_addresses, short_alias):
    """Remove only conflicting tokens, never unrelated aliases or comments."""
    output = []
    for line in text.splitlines(keepends=True):
        body, sep, comment = line.partition("#")
        fields = body.split()
        if len(fields) < 2 or fields[0] not in bad_addresses:
            output.append(line)
            continue
        names = {name.lower().rstrip(".") for name in fields[1:]}
        if host not in names:
            output.append(line)
            continue
        aliases = {host}
        if short_alias:
            aliases.add(short_alias)
        remaining = [name for name in fields[1:] if name.lower().rstrip(".") not in aliases]
        if remaining:
            output.append(fields[0] + "\t" + " ".join(remaining) +
                          (" #" + comment if sep else "\n" if line.endswith("\n") else ""))
        elif sep:
            output.append("#" + comment)
    return "".join(output)


def repair_hosts(host, path=pathlib.Path("/etc/hosts")):
    """Only repair a proven wrong secondary local IPv4 on this node's own FQDN."""
    import tempfile
    host = host.lower().rstrip(".")
    hostname = socket.gethostname().lower().rstrip(".")
    if hostname != host and hostname != host.split(".")[0]:
        return
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Unsupported /etc/hosts file type; no changes made")
    original = path.read_bytes()
    text = original.decode("utf-8")
    # Avoid DNS calls when there is no relevant local IPv4 override.
    entries = set()
    for line in text.splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 2 and host in {x.lower().rstrip(".") for x in fields[1:]}:
            try:
                addr = ipaddress.ip_address(fields[0])
            except ValueError:
                continue
            if addr.version == 4:
                entries.add(str(addr))
    if not entries:
        return
    routes = ip_json("-4", "route", "get", "1.1.1.1")
    if len(routes) != 1:
        return
    primary = routes[0].get("prefsrc") or routes[0].get("src")
    if not primary:
        return
    locals_ = {str(ipaddress.ip_address(a["local"]))
               for iface in ip_json("address", "show", "up")
               for a in iface.get("addr_info", []) if a.get("scope") == "global"}
    bad = (entries & locals_) - {primary}
    if not bad:
        return
    if "cloud-init" in text.lower():
        raise ValueError("/etc/hosts managed by cloud-init; no changes made")
    if path == pathlib.Path("/etc/hosts"):
        cloud = pathlib.Path("/etc/cloud")
        for cfg in [cloud / "cloud.cfg", *sorted((cloud / "cloud.cfg.d").glob("*.cfg"))]:
            if cfg.is_file() and re.search(r"(?mi)^\s*manage_etc_hosts\s*:\s*['\"]?(?:true|yes|on|localhost)\b", cfg.read_text(errors="replace")):
                raise ValueError("cloud-init manages hosts; no changes made")
    dns = dns_addresses(host)
    nss = nss_addresses(host)
    if {a for a in dns if ":" not in a} != {primary} or not dns <= locals_:
        raise ValueError("DNS does not unambiguously identify the primary local IP; hosts unchanged")
    if not (nss & bad):
        return
    if not nss - dns <= bad:
        raise ValueError("Additional NSS overrides; hosts unchanged")
    revised = corrected_hosts(text, host, bad, host.split(".")[0]).encode("utf-8")
    if revised == original:
        return
    # Copy metadata (including ACL/xattrs/SELinux) before modifying a temporary
    # file in the same directory. The old file is retained as a unique backup.
    backup_fd, backup_name = tempfile.mkstemp(prefix="hosts.hytr-backup-", dir=path.parent)
    os.close(backup_fd)
    stage_fd, stage_name = tempfile.mkstemp(prefix=".hosts.hytr-", dir=path.parent)
    os.close(stage_fd)
    backup, stage = pathlib.Path(backup_name), pathlib.Path(stage_name)
    applied = False
    try:
        for target in (backup, stage):
            subprocess.run(["cp", "--preserve=all", "--", str(path), str(target)], check=True)
        if path.read_bytes() != original or backup.read_bytes() != original:
            raise ValueError("/etc/hosts changed during inspection")
        with stage.open("wb") as stream:
            stream.write(revised)
            stream.flush()
            os.fsync(stream.fileno())
        if path.read_bytes() != original:
            raise ValueError("/etc/hosts changed during preparation")
        os.replace(stage, path)
        applied = True
        if nss_addresses(host) != dns:
            raise ValueError("NSS still differs from DNS after repair")
        print("Исправлен /etc/hosts: " + host + "; резервная копия: " + str(backup))
    except BaseException:
        if applied:
            if path.read_bytes() == revised:
                os.replace(backup, path)
            else:
                print("Concurrent hosts change; backup: " + str(backup), file=sys.stderr)
        raise
    finally:
        stage.unlink(missing_ok=True)
        if not applied:
            backup.unlink(missing_ok=True)


def infrastructure_addresses(domains, managed=pathlib.Path("/var/lib/tp-gateway/managed"),
                             consumers=pathlib.Path("/etc/traefik/consumers.d")):
    # All currently selected and saved service names, including TP's registered
    # certificate consumers, are infrastructure, not dedicated user egress.
    names = set(domains)
    if managed.is_file():
        host, site, _ = managed.read_text().split()
        names.update((host, site))
        for path in consumers.glob("*.json"):
            cfg = json.loads(path.read_text())
            names.add(cfg["domain"])
            names.update(cfg.get("sans", []))
    reserved = set()
    for host in sorted(name for name in names if name and name != "-"):
        found = dns_addresses(host) | nss_addresses(host)
        if not found:
            raise ValueError(f"No A/AAAA for infrastructure domain: {host}")
        reserved.update(found)
    return reserved

def egress_addresses(admin, domains=()):
    probes = {4: "1.1.1.1", 6: PROBE6}

    def route(target, *args):
        try:
            return ip_json("route", "get", target, *args)[0]
        except (IndexError, subprocess.CalledProcessError):
            return {}

    defaults = {family: route(probe) for family, probe in probes.items()}
    reserved = {admin, *(r.get("prefsrc") or r.get("src") for r in defaults.values())}
    reserved.update(infrastructure_addresses(domains))
    if (D / "meta.json").is_file():
        link = json.loads((D / "meta.json").read_text())
        if link["listener"]:
            reserved.add(link["ip"])
        else:
            peer_route = route(link["ip"])
            reserved.add(peer_route.get("prefsrc") or peer_route.get("src"))

    for iface in ip_json("address", "show", "up"):
        if iface["ifname"] in ("lo", "wg-hytr"):
            continue
        for item in iface.get("addr_info", []):
            if item.get("scope") != "global":
                continue
            addr = ipaddress.ip_address(item["local"])
            if str(addr) in reserved or addr.is_multicast or addr.is_unspecified:
                continue
            if item.get("preferred_life_time") == 0 or any(
                item.get(flag) or flag in item.get("flags", [])
                for flag in ("tentative", "dadfailed", "deprecated", "temporary")
            ):
                continue
            # SNAT occurs after routing. A source-specific uplink needs its own
            # policy and cannot be selected by this rule.
            default = defaults[addr.version]
            specific = route(probes[addr.version], "from", str(addr))
            if default.get("dev") and all(
                default.get(key) == specific.get(key) for key in ("dev", "gateway")
            ):
                print(addr)

def encode(mode, obfs, ip, port, seed, pin, tt_port=8443):
    if mode not in ("direct-hy2","reverse-hy2") or obfs not in ("none","salamander","gecko"):
        raise ValueError("Invalid mode")
    if type(port) is not int or not (port == 443 or 1024<=port<=65535) or port in (1080,1987,4433,8008,18080,PORT,WG,FWD):
        raise ValueError("Invalid transport port")
    if type(tt_port) is not int or not 1<=tt_port<=65535 or tt_port in (22,80,443,8008,1987,WG,FWD,port): raise ValueError("Invalid TrustTunnel port")
    if len(seed)!=16 or len(pin)!=32: raise ValueError("Invalid key size")
    # Preserve byte-for-byte legacy none/Salamander tokens. Reserve 8/9 for Gecko;
    # old decoders reject these rather than silently downgrading the transport.
    flags=(8 if obfs=="gecko" else 4+2*(obfs=="salamander"))+(mode=="reverse-hy2")
    a=address(ip)
    raw=struct.pack(f"!B{4 if a.version==4 else 16}sH16s32sH",flags,a.packed,port,seed,pin,tt_port)
    # Detect accidental transcription errors; this is not authentication.
    raw+=hashlib.sha256(raw).digest()[:2]
    return ("H2-" if a.version==4 else "H6-")+base64.urlsafe_b64encode(raw).decode().rstrip("=")

def decode(token):
    if re.fullmatch(r"H2-[A-Za-z0-9_-]{79}",token): size=4
    elif re.fullmatch(r"H6-[A-Za-z0-9_-]{95}",token): size=16
    else: raise ValueError("Invalid pairing code")
    raw=base64.b64decode(token[3:]+"=",altchars=b"-_",validate=True)
    if len(raw)!=55+size or hashlib.sha256(raw[:-2]).digest()[:2]!=raw[-2:]:
        raise ValueError("Pairing code checksum mismatch")
    f,ip,p,seed,pin,tt_port=struct.unpack(f"!B{size}sH16s32sH",raw[:-2])
    if f not in range(4,10): raise ValueError("Unsupported code version")
    result=("reverse-hy2" if f&1 else "direct-hy2","gecko" if f&8 else ("salamander" if f&2 else "none"),str(ipaddress.ip_address(ip)),p,seed,pin,tt_port)
    if encode(*result)!=token: raise ValueError("Invalid pairing code")
    return result

def material(seed,label):
    return hmac.digest(seed,("hytr-v2/"+label).encode(),"sha256")

def key(seed,label):
    return base64.b64encode(material(seed,label)).decode()

def pub(k):
    return subprocess.check_output(["wg","pubkey"],input=k+"\n",text=True).strip()

def render(token,listener):
    mode,obfs,ip,port,seed,pin,tt_port=decode(token)
    role=("gateway" if mode=="reverse-hy2" else "server") if listener else ("server" if mode=="reverse-hy2" else "gateway")
    local,peer=(GW,EXIT) if role=="gateway" else (EXIT,GW)
    other="server" if role=="gateway" else "gateway"
    mykey,peerkey=key(seed,"wg/"+role),key(seed,"wg/"+other)
    wg=f"[Interface]\nAddress = {local}/30\nListenPort = {WG}\nPrivateKey = {mykey}\nMTU = 1120\nTable = off\n\n[Peer]\nPublicKey = {pub(peerkey)}\nPresharedKey = {key(seed,'wg/psk')}\nAllowedIPs = {peer}/32\n"
    auth=material(seed,"hy2/auth").hex()
    if listener:
        hy={"listen":socket_address(ip,port) if address(ip).version==6 else f"0.0.0.0:{port}","tls":{"cert":str(D/"cert.pem"),"key":str(D/"key.pem")},
            "auth":{"type":"password","password":auth},"disableUDP":False,"udpIdleTimeout":"120s",
            "acl":{"inline":[f"direct(127.0.0.1, udp/{WG})","reject(all)"]}}
    else:
        wg+=f"Endpoint = 127.0.0.1:{FWD}\nPersistentKeepalive = 25\n"
        hy={"server":socket_address(ip,port),"auth":auth,"tls":{"sni":"hytr.local","insecure":True,
            "pinSHA256":":".join(f"{b:02X}" for b in pin)},"transport":{"type":"udp"},
            "udpForwarding":[{"listen":f"127.0.0.1:{FWD}","remote":f"127.0.0.1:{WG}","timeout":"120s"}]}
    if obfs in ("salamander","gecko"): hy["obfs"]={"type":obfs,obfs:{"password":material(seed,"hy2/obfs").hex()}}
    guard=f"""table inet hytr_link
delete table inet hytr_link
table inet hytr_link {{
 chain input {{
  type filter hook input priority -10; policy accept;
  iifname != "lo" udp dport {{ {WG}, {FWD} }} drop
"""
    if role=="server":
        # Public TT traffic is not required in link mode. Preserve loopback health checks.
        guard+=f'''  iifname != {{ "lo", "wg-hytr" }} tcp dport {tt_port} drop
  iifname != {{ "lo", "wg-hytr" }} udp dport {tt_port} drop
  iifname "wg-hytr" ip saddr {peer} ip daddr {local} tcp dport {tt_port} accept
  iifname "wg-hytr" ip saddr {peer} ip daddr {local} udp dport {tt_port} accept
'''
    guard+=f'  iifname "wg-hytr" ip saddr {peer} ip daddr {local} ct state established,related accept\n'
    guard+='  iifname "wg-hytr" drop\n }\n chain forward {\n  type filter hook forward priority -10; policy accept;\n  iifname "wg-hytr" drop\n  oifname "wg-hytr" drop\n }\n}\n'
    return dict(schema=2,mode=mode,obfs=obfs,role=role,listener=listener,ip=ip,family=address(ip).version,port=port,tt_port=tt_port,local=local,peer=peer),wg,hy,guard

def write(p,s):
    p.write_text(s,encoding="utf-8")
    p.chmod(0o600)

def main():
    os.umask(0o077)
    action=sys.argv[1]
    if action=="source6": print(source6(sys.argv[2] if len(sys.argv)>2 else PROBE6));return
    if action=="local6": print(local6(sys.argv[2]));return
    if action=="local4": print(local4(sys.argv[2]));return
    if action=="ingress4-addresses": ingress4_addresses(sys.argv[2]);return
    if action=="route6-from": print(route6_from(sys.argv[2]));return
    if action=="dns-records": print_dns_records(sys.argv[3], sys.argv[2]);return
    if action=="repair-hosts": repair_hosts(sys.argv[2]);return
    if action=="egress-addresses": egress_addresses(sys.argv[2], sys.argv[3:]);return
    if action=="inspect-peer":
        mode,_,ip,*_=decode(sys.stdin.read().strip())
        print(ip,mode)
        return
    if action=="inspect-ip": print(decode(sys.stdin.read().strip())[2]);return
    if action=="inspect":
        v=decode(sys.stdin.read().strip())
        print(json.dumps({"mode":v[0],"obfs":v[1],"ip":v[2],"port":v[3],"tt_port":v[6]}));return
    if D.exists(): raise ValueError("Existing HYTR link state; refusing to overwrite")
    stage=pathlib.Path(str(D)+".new")
    stage.mkdir(mode=0o700)
    try:
        if action=="listen":
            mode,obfs,ip,port,tt_port=sys.argv[2:7]
            subprocess.run(["openssl","req","-new","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
              "-nodes","-days","1825","-subj","/CN=hytr.local","-addext","subjectAltName=DNS:hytr.local",
              "-keyout",str(stage/"key.pem"),"-out",str(stage/"cert.pem")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            der=subprocess.check_output(["openssl","x509","-in",str(stage/"cert.pem"),"-outform","DER"])
            token=encode(mode,obfs,ip,int(port),secrets.token_bytes(16),hashlib.sha256(der).digest(),int(tt_port))
            listener=True
        elif action=="join":
            token=sys.stdin.read().strip();decode(token);listener=False
        else: raise ValueError("Invalid operation")
        meta,wg,hy,guard=render(token,listener)
        write(stage/"meta.json",json.dumps(meta))
        write(stage/"wg.conf",wg)
        write(stage/"hysteria.json",json.dumps(hy,indent=2))
        write(stage/"guard.nft",guard)
        if listener: write(stage/"code",token+"\n")
        stage.rename(D)
    except BaseException:
        import shutil
        shutil.rmtree(stage,ignore_errors=True)
        raise

if __name__=="__main__":
    try: main()
    except (ValueError,OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired,KeyError) as e:
        print("HYTR link error:",type(e).__name__,file=sys.stderr);sys.exit(1)
