"""Real Hysteria2/Salamander -> original sing-box policy -> TrustTunnel test."""
import contextlib
import http.server
import json
import os
import pathlib
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit, parse_qs

from check_trusttunnel import ROOT, Handler, MARKER, process, wait_tcp, run, stop
import importlib.util
MODULE = ROOT / "dist/hyt-embedded.py"
text = (ROOT / "dist/hyt.sh").read_text()
MODULE.write_text(text.split("cat <<'HYT_PY_EOF'\n",1)[1].split("\nHYT_PY_EOF\n",1)[0]+"\n")
spec = importlib.util.spec_from_file_location("hyt", MODULE)
tt = importlib.util.module_from_spec(spec); spec.loader.exec_module(tt)
from check_gateway import ORIGIN, CLIENT_NS, ORIGIN_NS, PORT, ns, setup_network
V6=os.environ.get("TEST_OUTER_IPV6")=="1"
DUAL=os.environ.get("TEST_OUTER_DUAL")=="1"
CROSS=os.environ.get("TEST_INGRESS_CROSS")=="1"
DEDICATED=os.environ.get("TEST_INGRESS_IPV4")=="1"
assert not (V6 and DUAL) and not (DEDICATED and (V6 or DUAL or CROSS))
INGRESS6="2606:4700:abce::1"
INGRESS4="10.99.0.1"
FAMILY="ip6" if V6 else "ip"
URI_HOST=f"[{INGRESS6}]" if V6 else (INGRESS4 if DEDICATED else "vpn.test")


def client_curl(url, port=11080, timeout=8):
    return subprocess.run(ns(CLIENT_NS, "curl", "-q", "--noproxy", "", "-x", f"socks5h://127.0.0.1:{port}",
                             "--connect-timeout", "3", "--max-time", str(timeout), "-fsS", url),
                          capture_output=True, timeout=timeout+4)


def client_config(directory, settings, pem, port, bad=None, mode="salamander"):
    tls = {"enabled": True, "server_name": "wrong.test" if bad=="tls" else "vpn.test",
           "certificate_path": pem, "insecure": False}
    hy = {"type":"hysteria2","tag":"hy","server":INGRESS6 if V6 else (INGRESS4 if DEDICATED else "198.51.100.1"),"server_port":18446,
          "password": "x"*64 if bad=="password" else settings["users"]["ci"],
          "obfs":{"type":mode,"password":"x"*64 if bad=="obfs" else settings["obfs"]},
          "tls":tls}
    if mode=="none": hy.pop("obfs")
    c = {"log":{"level":"warn"}, "inbounds":[{"type":"mixed","tag":"local","listen":"127.0.0.1","listen_port":port}],
         "outbounds":[hy],"route":{"final":"hy"}}
    if bad is None:
        c["inbounds"] += [{"type":"direct","tag":"dns-test","listen":"127.0.0.1","listen_port":1053,
                            "override_address":"1.1.1.1","override_port":53},
                          {"type":"direct","tag":"udp-test","listen":"127.0.0.1","listen_port":1054,
                            "override_address":ORIGIN,"override_port":18083}]
    p = directory / f"hy-client-{port}.json"
    p.write_text(json.dumps(c))
    return p


def check_r11_local_lists(d, sb, settings):
    """Use the actual renderer, native SRS and the canonical shell validator."""
    direct, proxy = pathlib.Path(tt.EXC_DIRECT), pathlib.Path(tt.EXC_PROXY)
    originals = direct.read_bytes(), proxy.read_bytes()
    # Check all empty/missing combinations without replacing the live fixture.
    for left, right in ((None, None), ("# empty\n// section\n", ""), ("", originals[1]), (originals[0], None)):
        for path, data in ((direct, left), (proxy, right)):
            if data is None:
                path.unlink(missing_ok=True)
            elif isinstance(data, bytes):
                path.write_bytes(data)
            else:
                path.write_text(data)
        config = tt.build_singbox(settings)
        for block, target in ((config["route"], "outbound"), (config["dns"], "server")):
            assert all(rule.get("domain_suffix") != [] for rule in block["rules"])
            assert any("geosite-category-ru" in rule.get("rule_set", []) for rule in block["rules"])
            assert any("ru-blocked" in rule.get("rule_set", []) for rule in block["rules"])
            assert block["final"] == ("proxy" if target == "outbound" else "dns-remote")
        temp = d / "r11-empty.json"
        temp.write_text(json.dumps(config))
        run(sb, "check", "-c", str(temp))
    direct.write_bytes(originals[0])
    proxy.write_bytes(originals[1])

    # The pinned 1.14 engine supports evaluate/respond; legacy engines must
    # retain the old renderer. Every remote rule must keep its position,
    # matching criteria, destination and resolver. Domestic DNS never retries
    # via the foreign resolver. Native sing-box validates both modern modes.
    saved_version = os.environ.get("TT_SB_VERSION")
    try:
        for enabled in ("0", "1"):
            settings_retry = dict(settings, RU_DIRECT=enabled)
            os.environ["TT_SB_VERSION"] = "1.13.21"
            legacy = tt.build_singbox(settings_retry)
            os.environ["TT_SB_VERSION"] = "1.14.8"
            modern = tt.build_singbox(settings_retry)
            assert legacy["route"] == modern["route"]
            # Only the external DoH transport opts out of persistent TCP.
            expected_servers = [
                dict(server, headers={"Connection": "close"})
                if server["tag"] == "dns-remote" else server
                for server in legacy["dns"]["servers"]
            ]
            assert modern["dns"]["servers"] == expected_servers
            assert next(s for s in modern["dns"]["servers"] if s["tag"] == "dns-remote")["detour"] == "proxy"
            assert legacy["dns"]["final"] == modern["dns"]["final"] == "dns-remote"
            expected = []
            for rule in legacy["dns"].get("rules", []) + [{"action": "route", "server": "dns-remote"}]:
                assert rule["action"] == "route"
                if rule["server"] == "dns-remote":
                    expected.extend([
                        dict(rule, action="evaluate", timeout="3s"),
                        {"match_response": True, "action": "respond"},
                        dict(rule, timeout="7s"),
                    ])
                else:
                    expected.append(rule)
            assert modern["dns"]["rules"] == expected
            temp = d / "dns-retry-native.json"
            temp.write_text(json.dumps(modern))
            run(sb, "check", "-c", str(temp))
        print("PASS DoH retry config, unchanged route priority and legacy compatibility", flush=True)
    finally:
        if saved_version is None:
            os.environ.pop("TT_SB_VERSION", None)
        else:
            os.environ["TT_SB_VERSION"] = saved_version

    good, bad = "gen-20261201000000-AbCd12", "gen-20261208000000-EfGh34"
    base = pathlib.Path(tt.RULES_DIR)
    for generation in (good, bad):
        root = base / generation
        root.mkdir()
        sources = []
        for kind, tag, url in tt.RU_SETS:
            if kind == "ip":
                continue
            shutil.copyfile(base / (tag + ".srs"), root / (tag + ".srs"))
            sources.append(f"{kind} {tag} {url}\n")
        (root / "sources.conf").write_text("".join(sources))
    (base / bad / "geosite-category-ru.srs").write_bytes(b"corrupt")
    conf = pathlib.Path(tt.CONF)
    saved = conf.read_bytes()
    conf.write_bytes(saved + f'RU_GENERATION="{bad}"\n'.encode())
    fixture = d / "r11-local.py"
    fixture.write_text(
        "import importlib.util,sys\n"
        "s=importlib.util.spec_from_file_location('fixture',sys.argv[1])\n"
        "m=importlib.util.module_from_spec(s);s.loader.exec_module(m)\n"
        "m.RULES_DIR=sys.argv[2]\n"
        "sys.exit(m.main(['fixture',*sys.argv[3:]]))\n")
    shell = r'''
set -euo pipefail
source <(sed '$d' "$1")
ETC=$2; CONF=$ETC/tt.conf; RULES_DIR=$3; SB_BIN=$4; LOG=$5
module=$6; wrapper=$7; good=$8; bad=$9
py() { TT_ETC="$ETC" python3 -I "$wrapper" "$module" "$RULES_DIR" "$@"; }
conf_load
ru_local_valid "$good"
if ru_local_valid "$bad"; then echo 'corrupt generation accepted'; exit 1; fi
gw_set() { [[ $* == "RU_DIRECT 1 RU_GENERATION $good" && $HY_TUNNEL_OPTIONAL == 1 ]]; }
ru_local_restore
'''
    try:
        run("bash", "-c", shell, "fixture", str(ROOT / "dist/hyt.sh"), tt.ETC, tt.RULES_DIR,
            str(sb), str(d / "r11-local.log"), str(MODULE), str(fixture), good, bad)
    finally:
        conf.write_bytes(saved)
        shutil.rmtree(base / good)
        shutil.rmtree(base / bad)
    print("R11 native SRS validation, empty lists and older valid generation selection: OK", flush=True)


def check_dns():
    r11 = hasattr(tt, "domain_replace")
    cases = [("foreign.test","203.0.113.8"),("direct.test","203.0.113.9"),
             ("blocked.test","203.0.113.9" if r11 else "203.0.113.8")]
    if r11:
        cases += [("guard-only.test","203.0.113.8"), ("user-direct.test","203.0.113.9"),
                  ("child.user-direct.test","203.0.113.9"), ("user-proxy.test","203.0.113.8"),
                  ("api.user-proxy.test","203.0.113.8")]
    for name, expected in cases:
        for proto in ([], ["+tcp"]):
            result=subprocess.check_output(ns(CLIENT_NS,"dig","@127.0.0.1","-p","1053",name,"A","+short",
                                              "+time=4","+tries=1",*proto),text=True,timeout=10)
            assert result.strip()==expected,(name,proto,result)
        print("HY2 DNS",name,expected,"(UDP and TCP)",flush=True)


def apply_hop(d, hop):
    """Real hy_guard from the built script, with port hopping set to `hop` (empty = off)."""
    script = """
set -uo pipefail
source <(sed '$d' "$1/dist/hyt.sh")
HY_CONFIG=$2/config.json
CFG[HY_PORT]=18446
CFG[HY_HOP]=$3
if [[ ${TEST_OUTER_DUAL:-0} == 1 ]]; then CFG[HY_LISTEN]=::; elif [[ ${TEST_OUTER_IPV6:-0} == 1 ]]; then CFG[HY_LISTEN]=2606:4700:abce::1; elif [[ ${TEST_INGRESS_IPV4:-0} == 1 ]]; then CFG[HY_LISTEN]=10.99.0.1; fi
hy_guard
"""
    run("bash","-c",script,"test",str(ROOT),str(d),hop)


def hop_packets(family=FAMILY):
    table=json.loads(subprocess.check_output(["nft","-j","list","table",family,"hyt_hop"],text=True))
    return sum(e["counter"]["packets"] for o in table["nftables"] if "rule" in o
               for e in o["rule"]["expr"] if "counter" in e)


def hop_test(d, binpath, settings, pem, mode):
    for hop in ("21000-21050","20000-20050"):       # changing the range replaces the rule
        apply_hop(d,hop)
    listing=subprocess.check_output(["nft","list","table",FAMILY,"hyt_hop"],text=True)
    expected=f"dnat to [{INGRESS6}]:18446" if V6 else (f"dnat to {INGRESS4}:18446" if DEDICATED else "redirect to :18446")
    assert expected in listing and "20000-20050" in listing and "21000" not in listing, listing
    if DEDICATED:
        assert f"ip daddr {INGRESS4}" in listing
        assert subprocess.run(["nft","list","table","ip6","hyt_hop"],capture_output=True).returncode!=0
    if DUAL:
        listing6=subprocess.check_output(["nft","list","table","ip6","hyt_hop"],text=True)
        assert "redirect to :18446" in listing6 and "20000-20050" in listing6 and "21000" not in listing6, listing6
    tt.write_file(tt.CONF,pathlib.Path(tt.CONF).read_text()+'HY_HOP="20000-20050"\n',0o600)
    import io
    links={}
    for action in ("uri","uri-ports"):
        out=io.StringIO()
        with contextlib.redirect_stdout(out): tt.hy_cmd([action,"ci"])
        links[action]=out.getvalue().strip()
    assert f"@{URI_HOST}:18446/?" in links["uri"] and parse_qs(urlsplit(links["uri"]).query)["mport"]==["20000-20050"]
    assert f"@{URI_HOST}:20000-20050/?" in links["uri-ports"] and "mport" not in links["uri-ports"]
    cpath=client_config(d,settings,pem,11087,mode=mode)
    config=json.loads(cpath.read_text())
    config["inbounds"]=config["inbounds"][:1]       # the main client still owns the DNS/UDP test ports
    hy=config["outbounds"][0]
    del hy["server_port"]
    hy.update({"server_ports":["20000:20050"],"hop_interval":"5s"})
    cpath.write_text(json.dumps(config))
    # An input filter must never see the range: the redirect happens first (as with UFW/firewalld).
    run("nft","add","table","inet","hyt_ci")
    try:
        run("nft","add","chain","inet","hyt_ci","input","{ type filter hook input priority 0 ; }")
        run("nft","add","rule","inet","hyt_ci","input","udp","dport","20000-20050","drop")
        with contextlib.ExitStack() as hopping:
            hopping.enter_context(process(ns(CLIENT_NS,str(binpath),"run","-c",str(cpath)),d/"hop-client.log"))
            if DUAL:
                c6=client_config(d,settings,pem,11089,mode=mode)
                config6=json.loads(c6.read_text())
                config6["inbounds"]=config6["inbounds"][:1]
                config6["outbounds"][0].update(hy,server=INGRESS6)
                del config6["outbounds"][0]["server_port"]
                c6.write_text(json.dumps(config6))
                hopping.enter_context(process(ns(CLIENT_NS,str(binpath),"run","-c",str(c6)),d/"hop-client6.log"))
            for _ in range(20):
                if client_curl("http://"+ORIGIN+":18081/",11087).returncode==0 and (not DUAL or client_curl("http://"+ORIGIN+":18081/",11089).returncode==0): break
                time.sleep(.5)
            deadline=time.time()+17          # at least three hop intervals
            while time.time()<deadline:
                result=client_curl("http://"+ORIGIN+":18081/",11087)
                assert result.returncode==0 and result.stdout==MARKER, result.stderr
                if DUAL:
                    result6=client_curl("http://"+ORIGIN+":18081/",11089)
                    assert result6.returncode==0 and result6.stdout==MARKER, result6.stderr
                time.sleep(1)
        assert hop_packets()>=2, "client did not hop"
        if DUAL: assert hop_packets("ip6")>=2, "IPv6 client did not hop"
        if DEDICATED:
            before=hop_packets()
            run(*ns(CLIENT_NS,sys.executable,"-c",
                     "import socket; socket.socket(socket.AF_INET,socket.SOCK_DGRAM).sendto(b'test',('198.51.100.1',20000))"))
            time.sleep(.2)
            assert hop_packets()==before, "other local IPv4 matched dedicated hopping rule"
    finally:
        run("nft","delete","table","inet","hyt_ci")
    apply_hop(d,"")
    assert subprocess.run(["nft","list","table",FAMILY,"hyt_hop"],capture_output=True).returncode!=0
    if DUAL: assert subprocess.run(["nft","list","table","ip6","hyt_hop"],capture_output=True).returncode!=0
    print("HYT port hopping",mode,"(redirect, hops, links, disable): OK",flush=True)


def hy2_test(d, stack, sb, pem, key, endpoint, mode):
    user=pwd.getpwnam("sing-box")
    binpath=d/"sing-box"
    shutil.copy2(sb,binpath)
    binpath.chmod(0o755)
    run("setcap","cap_net_admin,cap_net_bind_service+ep",str(binpath))
    cfg=d/"config.json"
    os.chown(cfg,0,user.pw_gid); cfg.chmod(0o640)
    script = """
set -uo pipefail
source <(sed '$d' "$1/dist/hyt.sh")
HY_CONFIG=$2/config.json
TTC_DIR=$2
PY=$2/embedded.py
py_source >"$PY"
if [[ ${TEST_OUTER_DUAL:-0} == 1 ]]; then CFG[HY_LISTEN]=::; elif [[ ${TEST_OUTER_IPV6:-0} == 1 ]]; then CFG[HY_LISTEN]=2606:4700:abce::1; elif [[ ${TEST_INGRESS_IPV4:-0} == 1 ]]; then CFG[HY_LISTEN]=10.99.0.1; fi
gw_guard && hy_guard && hy_guard
"""
    run("bash","-c",script,"test",str(ROOT),str(d))
    run("runuser","-u","sing-box","--",str(binpath),"check","-c",str(cfg))
    settings=tt.hy_load()
    generated=json.loads(cfg.read_text())
    assert len(generated["inbounds"])==2 and all(i["type"]!="tproxy" for i in generated["inbounds"])
    assert ("obfs" in generated["inbounds"][0])==(mode!="none")
    import io
    out=io.StringIO()
    with contextlib.redirect_stdout(out): tt.hy_cmd(["uri","ci"])
    uri=urlsplit(out.getvalue().strip())
    query=parse_qs(uri.query)
    assert uri.username==settings["users"]["ci"] and uri.port==18446 and query["insecure"]==["0"]
    assert uri.hostname==(INGRESS6 if V6 else (INGRESS4 if DEDICATED else "vpn.test")) and query["sni"]==["vpn.test"]
    if DEDICATED:
        assert generated["inbounds"][0]["listen"]==INGRESS4
        for family in ("auto","ipv4"):
            assert tt.hy_profile_host({"HY_LISTEN":INGRESS4},"vpn.test",family)==INGRESS4
        try:
            tt.hy_profile_host({"HY_LISTEN":INGRESS4},"vpn.test","ipv6")
        except SystemExit:
            pass
        else:
            raise AssertionError("IPv6 profile accepted for dedicated IPv4")
    assert (query.get("obfs-password")==[settings["obfs"]])==(mode!="none")
    if mode!="none":
        assert query["obfs"]==[mode] and generated["inbounds"][0]["obfs"]["type"]==mode
    (d/"marker").write_bytes(MARKER)
    stack.enter_context(process(ns(ORIGIN_NS,sys.executable,"-m","http.server","18082","--bind","203.0.113.9",
                                   "--directory",str(d)),d/"direct-origin.log"))
    echo="import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(('192.0.2.2',18083));\nwhile True:\n d,a=s.recvfrom(65535); s.sendto(d,a)"
    stack.enter_context(process(ns(ORIGIN_NS,sys.executable,"-c",echo),d/"udp-origin.log"))
    h=stack.enter_context(process([str(binpath),"run","-c",str(cfg)],d/"hy-server.log",
                                   user=user.pw_uid,group=user.pw_gid,cwd=str(d)))
    cpath=client_config(d,settings,pem,11080,mode=mode)
    run(str(binpath),"check","-c",str(cpath))
    c=stack.enter_context(process(ns(CLIENT_NS,str(binpath),"run","-c",str(cpath)),d/"hy-client.log"))
    for _ in range(8):
        result=client_curl("http://"+ORIGIN+":18081/")
        if result.returncode==0 and result.stdout==MARKER: break
        if h.poll() is not None or c.poll() is not None: raise RuntimeError("HY2 process exited")
        time.sleep(.5)
    else: raise RuntimeError("HY2 path failed: "+result.stderr.decode(errors="replace"))
    print("HYT",mode,"Hysteria2 -> TrustTunnel: OK",flush=True)
    if DEDICATED:
        listeners=subprocess.check_output(["ss","-H","-lun","sport = :18446"],text=True)
        assert [line.split()[3] for line in listeners.splitlines()]==[f"{INGRESS4}:18446"], listeners
    if DUAL or V6 or CROSS or DEDICATED:
        other=client_config(d,settings,pem,11088,mode=mode)
        alt=json.loads(other.read_text())
        alt["inbounds"]=alt["inbounds"][:1]
        alt["outbounds"][0]["server"]="198.51.100.1" if V6 or DEDICATED else INGRESS6
        other.write_text(json.dumps(alt))
        with process(ns(CLIENT_NS,str(binpath),"run","-c",str(other)),d/"hy-other-family.log") as second:
            time.sleep(.5)
            result=client_curl("http://"+ORIGIN+":18081/",11088,6)
            if DUAL:
                assert result.returncode==0 and result.stdout==MARKER, result.stderr
                assert client_curl("http://"+ORIGIN+":18081/").stdout==MARKER
            else:
                assert result.returncode!=0, "disabled ingress family accepted a client"
            assert second.poll() is None
        print("HYT ingress family isolation / concurrent dual-family access: OK",flush=True)
    if DUAL:
        from unittest.mock import patch
        def addresses(host, port, family, socktype):
            return [(family,socktype,0,"",("1.1.1.1",0) if family==socket.AF_INET else (INGRESS6,0,0,0))]
        with patch("socket.getaddrinfo",side_effect=addresses):
            for family,host in (("auto","vpn.test"),("ipv4","1.1.1.1"),("ipv6",INGRESS6)):
                profile=io.StringIO()
                with contextlib.redirect_stdout(profile): tt.hy_cmd(["uri","ci",family])
                u=urlsplit(profile.getvalue().strip())
                assert u.hostname==host and u.username==settings["users"]["ci"] and u.port==18446
                assert parse_qs(u.query)["sni"]==["vpn.test"]
        print("HYT profiles reuse the same credentials and TLS SNI: OK",flush=True)
    check_dns()
    result=client_curl("http://direct.test:18082/marker")
    assert result.returncode==0 and result.stdout==MARKER, result.stderr
    assert client_curl("http://198.51.100.1:18080/",timeout=3).returncode!=0
    assert client_curl("http://127.0.0.1:1080/",timeout=3).returncode!=0
    for i,bad in enumerate(("password","tls","obfs") if mode!="none" else ("password","tls"),11081):
        cfgbad=client_config(d,settings,pem,i,bad,mode)
        with process(ns(CLIENT_NS,str(binpath),"run","-c",str(cfgbad)),d/f"bad-{bad}.log") as bad_client:
            time.sleep(.3)
            assert client_curl("http://"+ORIGIN+":18081/",i,3).returncode!=0,bad
            assert bad_client.poll() is None,bad
        print("HYT rejected",bad,flush=True)
    send="import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(8); s.sendto(b'udp-ci',('127.0.0.1',1054)); assert s.recv(64)==b'udp-ci'"
    run(*ns(CLIENT_NS,sys.executable,"-c",send))
    print("HYT UDP echo: OK",flush=True)
    hop_test(d,binpath,settings,pem,mode)
    tt.hy_cmd(["add","second"])
    tt.hy_cmd(["del","ci"])
    settings2=tt.hy_load()
    assert "ci" not in settings2["users"] and "second" in settings2["users"]
    new=tt.build_singbox(tt.load_conf())
    for resolver in new["dns"]["servers"]:
        if resolver["tag"]=="dns-remote": resolver["tls"]["certificate_path"]=pem
    cfg.write_text(json.dumps(new)); stop(c); stop(h)
    stack.enter_context(process([str(binpath),"run","-c",str(cfg)],d/"revoked-server.log",
                                    user=user.pw_uid,group=user.pw_gid,cwd=str(d)))
    time.sleep(.5)
    stale=client_config(d,settings,pem,11085,mode=mode)
    with process(ns(CLIENT_NS,str(binpath),"run","-c",str(stale)),d/"revoked-client.log") as stale_client:
        time.sleep(.3)
        assert client_curl("http://"+ORIGIN+":18081/",11085,4).returncode!=0
        assert stale_client.poll() is None
    settings2["users"]["ci"]=settings2["users"]["second"]
    newclient=client_config(d,settings2,pem,11086,mode=mode)
    with process(ns(CLIENT_NS,str(binpath),"run","-c",str(newclient)),d/"new-client.log"):
        time.sleep(.3)
        assert client_curl("http://"+ORIGIN+":18081/",11086).stdout==MARKER
        stop(endpoint)
        assert client_curl("http://"+ORIGIN+":18081/",11086,5).returncode!=0,"fallback leak"
        assert client_curl("http://direct.test:18082/marker",11086).stdout==MARKER
        # Query fresh names after the upstream is down: foreign DoH must not fall back to direct.
        for proto in ([], ["+tcp"]):
            foreign=subprocess.run(ns(CLIENT_NS,"dig","@127.0.0.1","-p","1053","uncached-foreign.test","A","+short","+time=2","+tries=1",*proto),capture_output=True,timeout=5)
            assert b"203.0.113.8" not in foreign.stdout, "DNS direct fallback"
        print("HYT remote DNS fallback denied: OK",flush=True)
    print("HYT revocation and no foreign fallback, direct remains: OK",flush=True)


def main(bins, mode):
    endpoint = str(bins / "trusttunnel_endpoint")
    sb = str(bins / "sing-box")
    user = pwd.getpwnam("ttclient")
    with tempfile.TemporaryDirectory(prefix="tt-gateway-ci-") as raw, contextlib.ExitStack() as stack:
        d = pathlib.Path(raw)
        d.chmod(0o755)
        client = d / "trusttunnel_client"
        shutil.copy2(bins / "trusttunnel_client", client)
        client.chmod(0o755)
        # All network interfaces and policy rules are local to the outer namespace.
        for space in (ORIGIN_NS, CLIENT_NS):
            stack.callback(subprocess.run, ["ip", "netns", "del", space], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        setup_network(d, "openvpn")
        # Complete the synthetic origin topology before starting TT's network
        # monitor. Adding this route after startup can interrupt a live DoH
        # query (VPN_SS_WAITING_RECOVERY), unrelated to the static DNS test.
        run(*ns(ORIGIN_NS,"ip","address","add","203.0.113.9/32","dev","lo"))
        run("ip","route","add","203.0.113.9/32","via",ORIGIN)
        if DEDICATED:
            run("ip","address","add",INGRESS4+"/32","dev","ttc0")
            run(*ns(CLIENT_NS,"ip","route","add",INGRESS4+"/32","via","198.51.100.1"))
        if V6 or DUAL or CROSS:
            print("TEST IPv6 client-side interface explicitly enabled",flush=True)
            run("ip","-6","address","add",INGRESS6+"/64","dev","ttc0","nodad")
            run(*ns(CLIENT_NS,"ip","-6","address","add","2606:4700:abce::2/64","dev","ttc1","nodad"))
        etc = d / "etc"
        etc.mkdir()
        tt.ETC = str(etc)
        tt.HY_USERS = str(etc / "hy-users.json")
        tt.CONF = str(etc / "tt.conf")
        tt.TT_DIR = str(d)
        tt.CREDS = str(d / "credentials.toml")
        tt.DENY_LIST = str(etc / "deny.list")
        tt.EP_FILE = str(etc / "endpoint.json")
        tt.PIN_FILE = str(etc / "endpoint.ip")
        tt.EXC_DIRECT = str(etc / "ru-direct.list")
        tt.EXC_PROXY = str(etc / "ru-proxy.list")
        tt.RULES_DIR = str(d / "rules")
        os.mkdir(tt.RULES_DIR)
        cert = etc / "certs" / "vpn.test"
        cert.mkdir(parents=True)
        pem, key = str(cert / "fullchain.pem"), str(cert / "privkey.pem")
        run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=vpn.test", "-addext", "subjectAltName=DNS:vpn.test,IP:" + ORIGIN,
            "-keyout", key, "-out", pem, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tt.write_file(tt.CONF, 'DOMAIN="vpn.test"\nPORT="18443"\nPIN_MODE="pin"\n', 0o600)
        load_conf = tt.load_conf
        tt.load_conf = lambda: load_conf(tt.CONF)
        tt.creds_save([{"username": "ci", "password": "ci-only-password"}])
        tt.render_server(str(d))
        vpn = d / "vpn-test.toml"
        vpn.write_text((d / "vpn.toml").read_text().replace("allow_private_network_connections = false",
                                                             "allow_private_network_connections = true"))
        ep = tt.endpoint_from_toml(subprocess.check_output(
            [endpoint, str(d / "vpn.toml"), str(d / "hosts.toml"), "-c", "ci",
             "-a", "127.0.0.1:18443", "--format", "toml"], text=True, timeout=20))
        ep["upstream_protocol"] = "http2"
        tt.ep_save(ep)
        tt.ep_cmd(["pin"])
        tt.render_client(str(d))
        os.chown(d / "trusttunnel_client.toml", 0, user.pw_gid)
        (d / "trusttunnel_client.toml").chmod(0o640)
        (d / "wg0.conf").write_text("Address = 10.11.42.1/24\n")
        for kind, tag, _ in tt.RU_SETS:
            if kind == "ip":
                continue
            names = ["direct.test", "blocked.test"] if tag == "geosite-category-ru" else (
                ["blocked.test"] if kind == "guard" else [tag + ".test"])
            if hasattr(tt, "domain_replace"):
                if tag == "geosite-category-ru":
                    names.append("user-proxy.test")
                if kind == "guard":
                    names.extend(["guard-only.test", "user-direct.test"])
            source = d / (tag + ".json")
            source.write_text(json.dumps({"version": 3, "rules": [{"domain_suffix": names}]}))
            run(sb, "rule-set", "compile", "--output", str(pathlib.Path(tt.RULES_DIR) / (tag + ".srs")), str(source))
        if hasattr(tt, "domain_replace"):
            pathlib.Path(tt.EXC_DIRECT).write_text("# local\nuser-direct.test\n// section\n")
            pathlib.Path(tt.EXC_PROXY).write_text("user-proxy.test\nchild.user-direct.test\n")
        settings = {"RU_DIRECT":"1","RU_GEOIP":"0","RU_GUARD":"1","RU_SUFFIX":"0",
                    "DOH":"custom","DOH_URL":"https://"+ORIGIN+":18444/dns-query",
                    "RU_DNS":"custom","RU_DNS_CUSTOM":ORIGIN,"HY_HOST":"vpn.test","HY_PORT":"18446",
                    "HY_CERT":pem,"HY_KEY":key,"HY_MODE":mode}
        if DUAL: settings["HY_LISTEN"]="::"
        elif V6: settings["HY_LISTEN"]=INGRESS6
        elif DEDICATED: settings["HY_LISTEN"]=INGRESS4
        import io
        out=io.StringIO()
        raw_export=subprocess.check_output([endpoint,str(d/"vpn.toml"),str(d/"hosts.toml"),"-c","ci","-a","127.0.0.1:18443","--format","toml"],text=True,timeout=20)
        orig_stdin=sys.stdin
        try:
            sys.stdin=io.StringIO(raw_export)
            with contextlib.redirect_stdout(out): tt.key_encode([])
            connection=out.getvalue().strip()
            sys.stdin=io.StringIO(connection)
            tt.ep_cmd(["import","-"])
        finally: sys.stdin=orig_stdin
        assert tt.ep_load()["password"]==ep["password"]
        print("HYT actual endpoint key round trip: OK",flush=True)
        native=subprocess.check_output([endpoint,str(d/"vpn.toml"),str(d/"hosts.toml"),"-c","ci","-a","127.0.0.1:18443","--format","deeplink"],text=True,timeout=20)
        uri=next(line.strip() for line in native.splitlines() if line.strip().startswith("tt://"))
        try:
            sys.stdin=io.StringIO(uri)
            tt.ep_cmd(["import","-"])
        finally: sys.stdin=orig_stdin
        native_ep=tt.ep_load()
        for field in ("hostname","addresses","username","password","upstream_protocol"):
            assert native_ep[field]==ep[field],field
        assert not native_ep.get("skip_verification",False)
        print("HYT real TrustTunnel native deeplink import: OK",flush=True)
        tt.ep_cmd(["pin"])
        tt.render_client(str(d))
        os.chown(d/"trusttunnel_client.toml",0,user.pw_gid)
        (d/"trusttunnel_client.toml").chmod(0o640)
        tt.write_file(tt.CONF,"\n".join(f'{k}="{v}"' for k,v in settings.items())+"\n",0o600)
        tt.hy_cmd(["init","ci"])
        if hasattr(tt, "domain_replace") and mode == "salamander" and not DEDICATED:
            check_r11_local_lists(d, sb, settings)
        cfg=tt.build_singbox(settings)
        # Test-only trust anchor. Production configuration retains normal CA verification.
        for resolver in cfg["dns"]["servers"]:
            if resolver["tag"] == "dns-remote":
                resolver["tls"]["certificate_path"] = pem
        (d / "config.json").write_text(json.dumps(cfg))
        run(sb, "check", "-c", str(d / "config.json"))
        origin = stack.enter_context(process(ns(ORIGIN_NS, sys.executable, str(ROOT / "tests/check_gateway.py"), "--origin", pem, key), d / "origin.log"))
        for _ in range(50):
            try:
                with socket.create_connection((ORIGIN, 18081), timeout=.2):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("origin unavailable")
        decoy = http.server.ThreadingHTTPServer(("127.0.0.1", tt.DECOY_PORT), Handler)
        threading.Thread(target=decoy.serve_forever, daemon=True).start()
        stack.callback(decoy.server_close)
        stack.callback(decoy.shutdown)
        server = stack.enter_context(process([endpoint, str(vpn), str(d / "hosts.toml")], d / "server.log"))
        wait_tcp(PORT, server)
        cli = stack.enter_context(process([str(client), "--config", str(d / "trusttunnel_client.toml")],
                                          d / "client.log", user=user.pw_uid, group=user.pw_gid, cwd=str(d)))
        wait_tcp(1080, cli)
        hy2_test(d, stack, sb, pem, key, server, mode)


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]),sys.argv[2])
