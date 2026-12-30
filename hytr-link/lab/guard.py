#!/usr/bin/env python3
"""Stage2 disposable namespace guard candidate; not an HYTR installer.
Only apply in an empty, named lab network namespace and mount-private /run.
The root manager owns config, nft and the receipt; the Go binary never applies rules.
"""
import argparse
import hashlib
import ipaddress as ip
import json
import os
import re
from pathlib import Path
import subprocess
import sys

TABLE = "hytr_link_v1"
RUNTIME = Path("/run/hytr-link-v1")
BUILTIN = [
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/4",
    "240.0.0.0/4", "::/128", "::1/128", "fc00::/7", "fe80::/10",
    "ff00::/8", "fec0::/10",
]
MARKS = {"underlay": 0x484C0101, "local": 0x484C0102, "dns": 0x484C0103, "user": 0x484C0104}


def num(v, lo=1, hi=65535):
    if type(v) is not int or not lo <= v <= hi:
        raise ValueError("invalid numeric field")
    return v


def address(s):
    a = ip.ip_address(s)
    if getattr(a, "scope_id", None) or getattr(a, "ipv4_mapped", None):
        raise ValueError("noncanonical address")
    return a


def family(a):
    return "ip" if a.version == 4 else "ip6"


def endpoint(o):
    return address(o["ip"]), num(o["port"])


def render(c, uid, sing_uid, proxy_mark):
    uid = num(uid, 1, 2**31-1)
    sing_uid = num(sing_uid, 1, 2**31-1)
    proxy_mark = num(proxy_mark, 1, 2**32-1)
    if uid == sing_uid or proxy_mark in MARKS.values():
        raise ValueError("identity/mark collision")
    if c["config_version"] != 1 or c["transport"] != "quic":
        raise ValueError("incompatible config")
    a, port = endpoint(c["local_underlay"])
    f = family(a)
    allow = {k: [] for k in MARKS}
    inbound = []
    output = []
    base = f"{f} saddr {a} udp sport {port}"
    if c["role"] == "gateway":
        peers = [ip.ip_network(v, strict=True) for v in c.get("peer_source_cidrs", [])]
        if any(p.version != a.version for p in peers):
            raise ValueError("peer family")
        suffix = "" if not peers else " " + f + " daddr { " + ", ".join(map(str, peers)) + " }"
        allow["underlay"].append(base + suffix)
        s = num(c.get("socks_port", 1080))
        first, last = num(c.get("relay_first", 20000), 1024), num(c.get("relay_last", 21023), 1024)
        if last-first+1 < 512 or first <= s <= last or first <= port <= last or s == port:
            raise ValueError("reserved range")
        for proto, ports in (("tcp", str(s)), ("udp", f"{first}-{last}")):
            dst = f"ip daddr 127.0.0.1 {proto} dport {ports}"
            output.append(f"meta mark {proxy_mark} meta skuid {sing_uid} {dst} oifname \"lo\" accept")
            output.append(f"{dst} meta skuid != {{ 0, {sing_uid} }} counter drop")
            inbound.append(f'iifname != "lo" {proto} dport {ports} counter drop')
            allow["local"].append(f'ip saddr 127.0.0.1 ip daddr 127.0.0.1 {proto} sport {ports} oifname "lo"')
        output.insert(2, f"meta skuid {sing_uid} meta mark {proxy_mark} ip daddr != 127.0.0.1 counter drop")
        # Definitive marked guard after both allowed protocol/port combinations.
        output.append(f"meta skuid {sing_uid} meta mark {proxy_mark} counter drop")
        if peers:
            inbound.append(f"{f} daddr {a} udp dport {port} {f} saddr != {{ " + ", ".join(map(str, peers)) + " } counter drop")
    elif c["role"] == "exit":
        peer, peerport = endpoint(c["peer_endpoint"])
        if peer.version != a.version:
            raise ValueError("underlay family")
        allow["underlay"].append(f"{base} {f} daddr {peer} udp dport {peerport}")
        inbound += [f"{f} daddr {a} udp dport {port} {f} saddr {peer} udp sport {peerport} ct state established accept",
                    f"{f} daddr {a} udp dport {port} counter drop"]
        first, last = num(c.get("dns_first", 22000), 1024), num(c.get("dns_last", 22255), 1024)
        if last-first+1 < 128 or first <= port <= last:
            raise ValueError("reserved DNS ports")
        dedicated = address(c["egress_ip"]) if c["egress_ip"] else None
        if dedicated == a:
            raise ValueError("dedicated source equals underlay")
        deny = [ip.ip_network(v, strict=True) for v in BUILTIN+c["deny_cidrs"]]
        for x in [a, peer, *map(address, c["infra_ips"])]:
            deny.append(ip.ip_network(x))
        def source(v):
            if dedicated:
                return f"{family(v)} saddr {dedicated} fib saddr type local" if v.version == dedicated.version else None
            if v.version == 6 and not c["ipv6_egress"]:
                return None
            return "fib saddr type local"
        def denied(v):
            return any(v in p for p in deny)
        for r in map(address, c["resolver_ips"]):
            s = source(r)
            if r.is_loopback and not dedicated and s:
                prefix = "127.0.0.0/8" if r.version == 4 else "::1"
                s = f"{family(r)} saddr {prefix} fib daddr type local oifname \"lo\""
            elif denied(r):
                raise ValueError("prohibited external resolver")
            if s:
                for proto in ("tcp","udp"):
                    allow["dns"].append(f"{s} {family(r)} daddr {r} {proto} sport {first}-{last} {proto} dport 53")
        for v in [ip.ip_address("1.1.1.1"), ip.ip_address("::2")]:
            s = source(v)
            if not s:
                continue
            ff=family(v)
            pfx=", ".join(str(p) for p in ip.collapse_addresses(p for p in deny if p.version == v.version))
            for proto in ("tcp","udp"):
                allow["user"].append(f"{s} {ff} daddr != {{ {pfx} }} fib daddr type != {{ local, broadcast, multicast }} {proto} sport != {{ {port}, {first}-{last} }}")
        for proto in ("tcp","udp"):
            inbound += [f"{proto} dport {first}-{last} ct state established accept",f"{proto} dport {first}-{last} counter drop"]
        if dedicated:
            df=family(dedicated)
            inbound.append(f"{df} daddr {dedicated} ct state established,related accept")
            if dedicated.version==6:
                inbound.append(f"ip6 daddr {dedicated} icmpv6 type {{ nd-neighbor-solicit, nd-neighbor-advert }} accept")
            inbound.append(f"{df} daddr {dedicated} counter drop")
    else:
        raise ValueError("invalid role")
    # Output tags the class; postrouting independently checks the same class,
    # including the final source and destination after NAT.
    for name,rules in allow.items():
        for rule in rules:
            output.append(f"meta skuid {uid} {rule} meta mark set {MARKS[name]} accept")
    output.append(f"meta skuid {uid} counter drop")
    post=[]
    for name,rules in allow.items():
        for rule in rules:
            post.append(f"meta mark {MARKS[name]} {rule} accept")
        post.append(f"meta mark {MARKS[name]} counter drop")
    post += [f"meta skuid {uid} counter drop"]
    if c["role"]=="gateway":
        s = num(c.get("socks_port",1080))
        first,last=num(c.get("relay_first",20000)),num(c.get("relay_last",21023))
        for proto,ports in (("tcp",str(s)),("udp",f"{first}-{last}")):
            post.append(f"meta skuid {sing_uid} meta mark {proxy_mark} ip daddr 127.0.0.1 {proto} dport {ports} oifname \"lo\" accept")
        post.append(f"meta skuid {sing_uid} meta mark {proxy_mark} counter drop")
    def chain(name,hook,priority,rules):
        return f" chain {name} {{ type filter hook {hook} priority {priority}; policy accept;\n" + "".join("  "+rule+";\n" for rule in rules)+" }\n"
    return "table inet "+TABLE+" {\n"+chain("inbound","input",-10,inbound)+chain("outbound","output",-10,output)+chain("final_egress","postrouting",110,post)+"}\n"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def nft(*args, data=None):
    return subprocess.check_output(["nft", *args], input=data, stderr=subprocess.STDOUT)


def apply(args, c, rules):
    if os.geteuid() != 0:
        raise RuntimeError("root required")
    # Never install on a default host namespace or use a shared /run.
    # /run is private, so ip netns identify cannot see the host registry.
    # Verify the explicit name against the trusted PID1 mount namespace.
    name=args.netns
    if not name or not re.fullmatch(r"hytr-link-lab-[A-Za-z0-9_-]+",name):
        raise RuntimeError("explicit lab namespace required")
    registered=Path("/proc/1/root/run/netns")/name
    if not os.path.samefile("/proc/self/ns/net",registered) or os.stat("/proc/self/ns/net").st_ino==os.stat("/proc/1/ns/net").st_ino:
        raise RuntimeError("refusing non-lab namespace")
    if os.stat("/proc/self/ns/mnt").st_ino==os.stat("/proc/1/ns/mnt").st_ino or os.path.samefile("/run","/proc/1/root/run"):
        raise RuntimeError("private mount namespace required")
    if nft("list","ruleset").strip() or RUNTIME.exists():
        raise RuntimeError("refusing foreign rules or runtime")
    # Refuse stale generation, nonlocal addresses, and reserved port overlap.
    config=Path(args.config)
    if config.is_symlink() or config.stat().st_uid!=0 or config.stat().st_mode&0o22:
        raise RuntimeError("unsafe config")
    local,port=endpoint(c["local_underlay"])
    addrs={address(a["local"]) for it in json.loads(subprocess.check_output(["ip","-j","address"])) for a in it["addr_info"]}
    if local not in addrs or (c.get("egress_ip") and address(c["egress_ip"]) not in addrs):
        raise RuntimeError("source is not local")
    ephem=tuple(map(int,Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split()))
    ranges=[(port,port)]
    if c["role"]=="gateway":
        ranges.extend([(c.get("socks_port",1080),c.get("socks_port",1080)),(c.get("relay_first",20000),c.get("relay_last",21023))])
    else:
        ranges.append((c.get("dns_first",22000),c.get("dns_last",22255)))
    if any(max(a,ephem[0])<=min(b,ephem[1]) for a,b in ranges):
        raise RuntimeError("reserved port overlaps ephemeral range")
    if subprocess.check_output(["ss","-H","-lntu"],text=True).strip():
        raise RuntimeError("lab namespace contains listeners")
    resolv=Path("/etc/resolv.conf").read_bytes() if c["role"]=="exit" else b""
    manifest=dict(c)
    manifest.pop("policy_generation",None)
    generation=digest(json.dumps(manifest,sort_keys=True,separators=(",",":")).encode()+b"\0"+rules.encode()+b"\0"+resolv+b"\0"+str(args.uid).encode()+b"\0"+str(args.gid).encode())
    if c["policy_generation"]!=generation:
        raise RuntimeError("generation does not match; use manifest command first")
    nft("-c","-f","-",data=rules.encode())
    nft("-f","-",data=rules.encode())
    live=nft("-s","list","table","inet",TABLE)
    if not live.strip():
        raise RuntimeError("live guard missing")
    RUNTIME.mkdir(mode=0o750)
    os.chown(RUNTIME,0,args.gid)
    child=RUNTIME/"link";child.mkdir(mode=0o750);os.chown(child,args.uid,args.gid)
    receipt={"config_sha256":digest(config.read_bytes()),"policy_generation":generation,"uid":args.uid,"role":c["role"],"netns_inode":os.stat("/proc/self/ns/net").st_ino,"guard_sha256":digest(live),"resolver_sha256":digest(resolv)}
    f=RUNTIME/"guard.json"
    with f.open("x") as out:
        json.dump(receipt,out)
    f.chmod(0o644)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["render","manifest","apply"])
    p.add_argument("--config",required=True)
    p.add_argument("--netns",help="required for apply; named disposable namespace")
    p.add_argument("--uid",required=True,type=int)
    p.add_argument("--gid",required=True,type=int)
    p.add_argument("--sing-uid",required=True,type=int)
    p.add_argument("--proxy-mark",required=True,type=lambda s:int(s,0))
    a=p.parse_args()
    c=json.loads(Path(a.config).read_bytes())
    rules=render(c,a.uid,a.sing_uid,a.proxy_mark)
    if a.command=="render":
        print(rules,end="")
    elif a.command=="manifest":
        c.pop("policy_generation",None)
        resolv=Path("/etc/resolv.conf").read_bytes() if c["role"]=="exit" else b""
        print(digest(json.dumps(c,sort_keys=True,separators=(",",":")).encode()+b"\0"+rules.encode()+b"\0"+resolv+b"\0"+str(a.uid).encode()+b"\0"+str(a.gid).encode()))
    else:
        apply(a,c,rules)


if __name__=="__main__":
    try:
        main()
    except Exception as e:
        print(f"guard refused: {e}",file=sys.stderr)
        sys.exit(1)
