"""Isolated replacement under the v0.4.6 renderer. This is NOT a HYTR upgrade."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hytr"))
import check_rolling_upgrade as lab
from check_rolling_upgrade import G, E, node

baseline_sha = "4287bb802d21d3767bb8a65caa1717a9c7d4cbcb3df84a3c4e62d3abc4c7f9e9"
h2 = os.getenv("HYTR_H2_ORIGIN")
# Only the selected factor changes. The test ingress generator remains the original ELF.
TARGETS = {
    "SB": ("sing-box", "sing-box", "/usr/local/bin/sing-box", (G,)),
    "HY": ("hysteria", "hytr-transport", "/usr/local/bin/hytr-hysteria", (E, G)),
}
AUDIT = b"""table inet r18 {
 chain observe {
  type filter hook output priority -190; policy accept;
  oifname "hyrwg0" ip daddr 93.184.216.34 counter
  oifname "hyrwg0" meta l4proto { tcp, udp } th dport { 53, 853, 18443 } counter
 }
}
"""


def prepare(d, ctx, bins):
    for kit, (name, *_) in TARGETS.items():
        shutil.copy2(bins.parent / kit / name, d / kit)


def client(cfg):
    pass


def switch(bins, factor, variant):
    name, service, path, nodes = TARGETS[factor]
    expected = hashlib.sha256((bins.parent / variant / name).read_bytes()).hexdigest()
    source = "/ci/bins/" + name if variant == "A" else "/ci/" + variant
    assert variant in ("A", factor)
    for n in nodes:
        node(n, "systemctl", "stop", service)
    for n in nodes:
        node(n, "install", "-m", "755", source, path)
        node(n, "systemctl", "start", service)
        pid = node(n, "systemctl", "show", service, "-p", "MainPID", "--value").stdout.strip().decode()
        assert int(pid) > 0
        actual = node(n, "sha256sum", "/proc/" + pid + "/exe").stdout.decode().split()[0]
        assert actual == expected
        print("RUNNING", variant, n, name, actual, flush=True)


def audit():
    rules = json.loads(node(G, "nft", "-j", "list", "table", "inet", "r18").stdout)["nftables"]
    counts = [expr["counter"]["packets"] for item in rules if "rule" in item
              for expr in item["rule"]["expr"] if "counter" in expr]
    assert counts == [0, 0], counts
    for n in (G, E):
        wg = node(n, "wg", "show", "wg-hytr", "transfer").stdout.decode().split()
        assert len(wg) == 3 and all(int(v) > 0 for v in wg[1:])
        print("WG", n, "rx/tx", *wg[1:])
    print("PASS no direct origin packets or external DNS/TT connections on gateway uplink")


def exercise(d, origin, bins):
    variant = sys.argv[3]
    assert variant in ("A", "SB", "HY")
    node(G, "nft", "-f", "-", data=AUDIT)
    lab.traffic("A before isolated selection", origin)
    if variant != "A":
        switch(bins, variant, variant)
        lab.traffic("isolated " + variant, origin)
    dns = json.loads(node(G, "cat", "/etc/sing-box/config.json").stdout)["dns"]
    remote = next(s for s in dns["servers"] if s["tag"] == "dns-remote")
    assert remote["detour"] == "proxy" and remote["headers"] == {"Connection": "close"}
    assert dns["rules"][-3:] == [
        {"action": "evaluate", "server": "dns-remote", "timeout": "3s"},
        {"match_response": True, "action": "respond"},
        {"action": "route", "server": "dns-remote", "timeout": "7s"},
    ]
    for cycle in (1, 2, 3):
        result = lab.fault_recovery(f"{variant} cycle={cycle}", origin)
        print("R18-RECOVERY", variant, cycle, json.dumps(result), flush=True)
        assert all(result[k] == 1 for k in ("udp_attempts", "dns_attempts", "bulk_attempts"))
    neg = f"negative-{time.monotonic_ns()}.negative-ci.test"
    reply = node(G, "dig", "@127.0.0.1", "-p", "1054", neg, "A", "+noedns", "+tries=1", "+time=8", timeout=12)
    assert b"status: NXDOMAIN" in reply.stdout
    assert [x for x in (origin/"doh.log").read_text().splitlines() if neg in x.split()] == [f"93.184.216.35 {neg} A"]
    if h2:
        trace = [s for s in (d/"h2-trace.log").read_text().splitlines() if s.startswith("H2QUERY ")]
        assert trace and all(" HTTP/2.0 " in s for s in trace)
        peers = [s.split()[1] for s in trace]
        assert len(peers) == len(set(peers)) and len(peers) >= 7, peers
        print("PASS HTTP/2 single-use", len(peers))
    print("PASS fresh external DNS, one NXDOMAIN transaction", variant)
    audit()


if __name__ == "__main__":
    lab.main(sys.modules[__name__])
