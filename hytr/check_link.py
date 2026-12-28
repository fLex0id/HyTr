#!/usr/bin/env python3
"""Real two-role network integration using actual HY2, WG, TT and sing-box.
Run as root inside a disposable CI network/mount namespace. All IPs are synthetic.
"""
import contextlib, concurrent.futures, importlib.util, json, os, pathlib, pwd, shutil, subprocess, sys, tempfile, time, hashlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
from check_trusttunnel import run, process, stop
import link
G="hytr-ci-gw"; E="hytr-ci-exit"; TT_PORT=18443; INGRESS=18446
ORIGIN="93.184.216.34"; MARK=b"hytr-real-integration\n"

def ns(n,*args): return ["ip","netns","exec",n,*map(str,args)]
def go(n,*args,**kw): return run(*ns(n,*args),**kw)
def retry(args, expected, limit=20):
    last=None
    for _ in range(limit):
        last=subprocess.run(args,capture_output=True,timeout=8)
        if last.returncode==0 and last.stdout==expected:return
        time.sleep(.5)
    raise RuntimeError("Data path failed: "+repr(last.stderr if last else b""))
def link_diagnostics(mode, stage):
    # Only public peer identifiers, counters and synthetic lab addresses; never dump keys.
    print(f"HYTR diagnostic: {mode} / {stage}", file=sys.stderr, flush=True)
    for name in (G, E):
        for args in (
            ("ip", "-br", "address"),
            ("ip", "-4", "route", "show"),
            ("ip", "-s", "link", "show", "dev", "wg-hytr"),
            ("wg", "show", "wg-hytr", "latest-handshakes"),
            ("wg", "show", "wg-hytr", "endpoints"),
            ("wg", "show", "wg-hytr", "transfer"),
            ("ss", "-lnutp"),
            ("nft", "list", "ruleset"),
        ):
            try:
                result = subprocess.run(ns(name, *args), capture_output=True, text=True, timeout=5)
                print(f"[{name}] {' '.join(args)} (rc={result.returncode})\n{result.stdout}{result.stderr}",
                      file=sys.stderr, flush=True)
            except (OSError, subprocess.TimeoutExpired) as exc:
                print(f"[{name}] diagnostic failed: {exc}", file=sys.stderr, flush=True)

def certificate(cert,key,name):
    run("openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
        "-nodes","-days","1","-subj","/CN="+name,"-addext","subjectAltName=DNS:"+name,
        "-keyout",str(key),"-out",str(cert),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def readable(path,user):
    os.chown(path,0,pwd.getpwnam(user).pw_gid);path.chmod(0o640)
def clean_ns(name):
    for pid in subprocess.run(["ip","netns","pids",name],capture_output=True,text=True).stdout.split():
        try: os.kill(int(pid),15)
        except ProcessLookupError: pass
    subprocess.run(["ip","netns","del",name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def one(bins,mode,obfs,proto,ingress="salamander",outer6=False,ingress6=False,dual=False,old_role=None,transaction_role=None,legacy_migration=False,bootstrap=False):
    assert not (ingress6 and dual)
    direct = mode == "direct-tt"
    assert not direct or (bootstrap and transaction_role == G and old_role is None)
    with tempfile.TemporaryDirectory(prefix="hytr-real-") as path, contextlib.ExitStack() as stack:
        d=pathlib.Path(path);d.chmod(0o755)
        for n in (G,E):
            run("ip","netns","add",n)
            stack.callback(clean_ns,n)
            go(n,"ip","link","set","lo","up")
        run("ip","link","add","hytrg","type","veth","peer","name","hytre")
        run("ip","link","set","hytrg","netns",G);run("ip","link","set","hytre","netns",E)
        listener=G if mode=="reverse-hy2" else E
        connector=E if listener==G else G
        gw_ip="8.8.8.8" if listener==G else "8.8.8.9"
        exit_ip="8.8.8.8" if listener==E else "8.8.8.9"
        for n,iface,local,peer in ((G,"hytrg",gw_ip,exit_ip),(E,"hytre",exit_ip,gw_ip)):
            go(n,"ip","addr","add",local+"/24","dev",iface)
            go(n,"ip","link","set",iface,"up")
            go(n,"ip","route","add","default","via",peer)
        gw6,exit6="2606:4700:abcd::1","2606:4700:abcd::2"
        if outer6 or ingress6 or dual:
            for n,iface,local,peer in ((G,"hytrg",gw6,exit6),(E,"hytre",exit6,gw6)):
                go(n,"ip","-6","addr","add",local+"/64","dev",iface,"nodad")
                go(n,"ip","-6","route","add","default","via",peer)
                # Exercise the same read-only probes used by the installer, not merely the renderer.
                for args,expected in ((("source6",peer),local),(("source6",),local),(("local6",local),iface),(("route6-from",local),iface)):
                    output=subprocess.check_output(ns(n,sys.executable,ROOT/"hytr/link.py",*args),text=True,timeout=8).strip()
                    assert output==expected,(n,args,output,expected)
                bad=subprocess.run(ns(n,sys.executable,ROOT/"hytr/link.py","local6","2606:4700:abcd::99"),capture_output=True,timeout=8)
                assert bad.returncode!=0,"accepted IPv6 address not assigned to a local interface"
            print("PASS installer IPv6 global-address, interface and route probes",flush=True)
        else:
            assert subprocess.run(ns(G,sys.executable,ROOT/"hytr/link.py","source6"),capture_output=True,timeout=8).returncode!=0
        go(E,"ip","addr","add",ORIGIN+"/32","dev","lo")
        ttclient=d/"trusttunnel_client";shutil.copy2(bins/("trusttunnel_client" if direct else "trusttunnel_client-r1" if legacy_migration else "trusttunnel_client-hytr"),ttclient);ttclient.chmod(0o755)
        sb=d/"sing-box";shutil.copy2(bins/"sing-box",sb);sb.chmod(0o755)
        run("setcap","cap_net_admin,cap_net_bind_service+ep",str(sb))
        sb_gateway=sb
        if legacy_migration:
            sb_gateway=d/"sing-box-old";shutil.copy2(bins/"sing-box-old",sb_gateway);sb_gateway.chmod(0o755)
            run("setcap","cap_net_admin,cap_net_bind_service+ep",str(sb_gateway))
        managed=None
        if transaction_role is not None:
            from component_link_fixture import LinkTransactionFixture
            assert transaction_role in (G,E) and dual and (bootstrap or old_role==transaction_role)
            managed=LinkTransactionFixture(ROOT,bins,mode,"gateway" if transaction_role==G else "server")
            stack.callback(managed.cleanup)
            managed.setup()
            if bootstrap:
                managed.bootstrap_before_start()
        if not direct:
            # Use the actual shipped renderer and actual certificate pin.
            link.D=d/"listener"
            link.D.mkdir(mode=0o755)
            certificate(link.D/"cert.pem",link.D/"key.pem","hytr.local")
            for f in ("cert.pem","key.pem"):readable(link.D/f,"hytr-link")
            der=subprocess.check_output(["openssl","x509","-in",str(link.D/"cert.pem"),"-outform","DER"])
            outer_port=443 if mode=="reverse-hy2" else 4444
            token=link.encode(mode,obfs,(gw6 if listener==G else exit6) if outer6 else "8.8.8.8",outer_port,os.urandom(16),hashlib.sha256(der).digest(),TT_PORT)
            hy=d/"hysteria";shutil.copy2(bins/"hysteria",hy);hy.chmod(0o755)
            # The installed listener receives this capability from systemd.
            run("setcap","cap_net_bind_service+ep",str(hy))
            oldhy=hy
            if old_role is not None:
                assert old_role in (G,E)
                oldhy=d/"hysteria-old";shutil.copy2(bins/"hysteria-old",oldhy);oldhy.chmod(0o755)
                run("setcap","cap_net_bind_service+ep",str(oldhy))
            configs={}
            for n,is_listener in ((listener,True),(connector,False)):
                meta,wg,cfg,guard=link.render(token,is_listener)
                nd=d/n;nd.mkdir(mode=0o755)
                wgfile=nd/"wg-hytr.conf";wgfile.write_text(wg);wgfile.chmod(0o600)
                gf=nd/"guard.nft";gf.write_text(guard)
                hf=nd/"hy.json";hf.write_text(json.dumps(cfg));readable(hf,"hytr-link")
                go(n,"nft","-c","-f",gf);go(n,"nft","-f",gf)
                go(n,"wg-quick","up",wgfile)
                assert json.loads(subprocess.check_output(ns(n,"ip","-j","link","show","dev","wg-hytr")))[0]["mtu"]==1120
                configs[n]=hf
            # Match the shipped systemd service environment in the isolated lab.
            server_cmd=ns(listener,"runuser","-u","hytr-link","--","env","HYSTERIA_DISABLE_UPDATE_CHECK=1",oldhy if old_role==listener else hy,"server","-c",configs[listener])
            client_cmd=ns(connector,"runuser","-u","hytr-link","--","env","HYSTERIA_DISABLE_UPDATE_CHECK=1",oldhy if old_role==connector else hy,"client","-c",configs[connector])
            if transaction_role==listener:
                managed.start("hytr-transport.service",listener,oldhy,["server","-c",configs[listener]],"hytr-link",prepared_existing=bootstrap)
                outer_server=None
            else:
                outer_server=stack.enter_context(process(server_cmd,d/"outer-server.log"))
            if transaction_role==connector:
                managed.start("hytr-transport.service",connector,oldhy,["client","-c",configs[connector]],"hytr-link",prepared_existing=bootstrap)
                outer_client=None
            else:
                outer_client=stack.enter_context(process(client_cmd,d/"outer-client.log"))
            if bootstrap:
                managed.bootstrap_partial()
            if old_role is None and transaction_role is None and obfs == "gecko" and proto == "http2" and outer6 and not ingress6 and not dual:
                from check_central_link import check_pair
                check_pair(ns,G,E,d,exit_ip,process,stack)
        # Render the actual preserved application server and gateway, using only lab-specific paths.
        embedded=d/"embedded.py"
        text=(ROOT/"dist/hytr.sh").read_text()
        embedded.write_text(text.split("cat <<'HYTR_PY_EOF'\n",1)[1].split("\nHYTR_PY_EOF\n",1)[0]+"\n")
        spec=importlib.util.spec_from_file_location("hytr_ci",embedded)
        tt=importlib.util.module_from_spec(spec);spec.loader.exec_module(tt)
        load=tt.load_conf
        sec=d/"server";sec.mkdir(mode=0o755)
        etc=sec/"etc";etc.mkdir()
        tt.ETC=str(etc);tt.CONF=str(etc/"tt.conf");tt.TT_DIR=str(sec)
        tt.CREDS=str(sec/"credentials.toml");tt.DENY_LIST=str(etc/"deny.list")
        tt.load_conf=lambda:load(tt.CONF)
        cert=etc/"certs"/"vpn.test";cert.mkdir(parents=True)
        certificate(cert/"fullchain.pem",cert/"privkey.pem","vpn.test")
        tt.write_file(tt.CONF,'DOMAIN="vpn.test"\nPORT="%d"\n'%TT_PORT,0o600)
        tt.creds_save([{"username":"ci","password":"ci-only-password"}])
        tt.render_server(str(sec))
        vpn=sec/"vpn.toml";fixture=sec/"vpn-ci.toml"
        assert "initial_stream_window_size = 524288" in vpn.read_text()
        assert "allow_private_network_connections = false" in vpn.read_text()
        fixture.write_text(vpn.read_text().replace("allow_private_network_connections = false","allow_private_network_connections = true"))
        origin=d/"origin";origin.mkdir();(origin/"marker").write_bytes(MARK)
        payload=os.urandom(4*1024*1024)
        (origin/"bulk").write_bytes(payload)
        udp_echo="import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(("+repr(ORIGIN)+",18083));\nwhile True:\n d,a=s.recvfrom(65535); s.sendto(d,a)"
        stack.enter_context(process(ns(E,sys.executable,"-c",udp_echo),d/"udp-origin.log"))
        for addr,port,name in (("127.0.0.1",8008,"decoy"),(ORIGIN,18081,"origin")):
            stack.enter_context(process(ns(E,sys.executable,"-m","http.server",port,"--bind",addr,"--directory",origin),d/(name+".log")))
        endpoint=str(bins/"trusttunnel_endpoint")
        exported=subprocess.check_output([endpoint,str(vpn),str(sec/"hosts.toml"),"-c","ci","-a",exit_ip+":"+str(TT_PORT),"--format","toml"],text=True,timeout=20)
        ep=tt.endpoint_from_toml(exported);ep["upstream_protocol"]=proto
        assert ep["hostname"]=="vpn.test" and ep.get("certificate") and not ep.get("skip_verification",False)
        if transaction_role==E:
            managed.start("trusttunnel.service",E,pathlib.Path(endpoint),[fixture,sec/"hosts.toml"],prepared_existing=bootstrap)
            ttserver=None
        else:
            ttserver=stack.enter_context(process(ns(E,endpoint,fixture,sec/"hosts.toml"),d/"tt-server.log"))
        gw=d/"gateway";gw.mkdir(mode=0o755)
        gcert=gw/"cert.pem";gkey=gw/"key.pem";certificate(gcert,gkey,"gw.test")
        tt.ETC=str(gw);tt.CONF=str(gw/"tt.conf");tt.EP_FILE=str(gw/"endpoint.json");tt.PIN_FILE=str(gw/"endpoint.ip");tt.HY_USERS=str(gw/"hy-users.json")
        config=dict(EDITION="hytr",ROLE="gateway",LINK_MODE=mode,LINK_TT_PORT=str(TT_PORT),HY_HOST="gw.test",HY_PORT=str(INGRESS),HY_MODE=ingress,HY_CERT=str(gcert),HY_KEY=str(gkey),RU_DIRECT="0",DOH="quad9",PIN_MODE="pin",UDP_MODE="tunnel")
        if dual: config["HY_LISTEN"]="::"
        elif ingress6: config["HY_LISTEN"]=gw6
        tt.write_file(tt.CONF,"".join('%s="%s"\n'%kv for kv in config.items()),0o600)
        tt.ep_save(ep);tt.ep_cmd(["pin"])
        assert pathlib.Path(tt.PIN_FILE).read_text()==("%s:%d\n"%(exit_ip if direct else "10.77.0.2",TT_PORT))
        tt.render_client(str(gw))
        assert ('bound_if = "wg-hytr"' in (gw/"trusttunnel_client.toml").read_text()) == (not direct)
        readable(gw/"trusttunnel_client.toml","ttclient")
        tt.hy_cmd(["init","ci"])
        cfg=tt.build_singbox(config)
        assert any(o.get("type")=="socks" for o in cfg["outbounds"])
        sbcfg=gw/"config.json";sbcfg.write_text(json.dumps(cfg));readable(sbcfg,"sing-box")
        shell=r'''
set -uo pipefail
source <(sed '$d' "$1/dist/hytr.sh")
ETC=$2; CONF=$ETC/tt.conf; PY=$3; TTC_DIR=$ETC; HY_CONFIG=$ETC/config.json
conf_load
gw_guard && hy_guard
'''
        go(G,"bash","-c",shell,"test",ROOT,gw,embedded)
        # A normal public TT request must fail, while TLS through the overlay succeeds.
        base=["curl","-q","--noproxy","*","-fsS","--connect-timeout","2","--max-time","4","--cacert",str(cert/"fullchain.pem")]
        url="https://vpn.test:%d/marker"%TT_PORT
        if direct:
            private=ns(G,*base,"--resolve","vpn.test:%d:%s"%(TT_PORT,exit_ip),url)
            retry(private,MARK)
        else:
            private=ns(G,*base,"--resolve","vpn.test:%d:10.77.0.2"%TT_PORT,url)
            print("CHECK",mode,obfs,proto,"private TLS before TrustTunnelClient",flush=True)
            try:
                retry(private,MARK)
                retry(ns(G,"runuser","-u","ttclient","--",*base,"--resolve","vpn.test:%d:10.77.0.2"%TT_PORT,url),MARK)
            except (RuntimeError, subprocess.TimeoutExpired):
                link_diagnostics(mode, "private TLS")
                raise
            # Force the old application's wrong-interface route to fail. The
            # corrected client below must succeed with the identical firewall.
            wrong=ns(G,"runuser","-u","ttclient","--",*base,"--interface","hytrg","--resolve","vpn.test:%d:10.77.0.2"%TT_PORT,url)
            assert subprocess.run(wrong,capture_output=True,timeout=7).returncode!=0
            public=ns(G,*base,"--resolve","vpn.test:%d:%s"%(TT_PORT,exit_ip),url)
            assert subprocess.run(public,capture_output=True,timeout=7).returncode!=0
        if transaction_role==G:
            client_config=gw/"trusttunnel_client.toml"
            if legacy_migration:
                fixed=pathlib.Path(managed.m.CLIENT_CONFIG_PATH)
                shutil.copy2(client_config,fixed)
                readable(fixed,"ttclient")
                client_config=fixed
            managed.start("trusttunnel-client.service",G,ttclient,["--config",client_config],"ttclient",
                          target_override=managed.m.LEGACY_CLIENT_PATH if legacy_migration else None,prepared_existing=bootstrap)
            cli=None
        else:
            cli=stack.enter_context(process(ns(G,"runuser","-u","ttclient","--",ttclient,"--config",gw/"trusttunnel_client.toml"),d/"tt-client.log"))
        # Test actual ingress and authenticated egress, not only WG state.
        go(G,sb_gateway,"check","-c",sbcfg)
        if transaction_role==G:
            config_path=managed.gateway_config(sbcfg)
            managed.start("sing-box.service",G,sb_gateway,["run","-c",config_path],"sing-box",prepared_existing=bootstrap)
            gateway=None
        else:
            gateway=stack.enter_context(process(ns(G,"runuser","-u","sing-box","--",sb,"run","-c",sbcfg),d/"sb-gateway.log"))
        users=tt.hy_load()
        client_cfg={"log":{"level":"warn"},"inbounds":[{"type":"mixed","tag":"local","listen":"127.0.0.1","listen_port":11080}],
                    "outbounds":[{"type":"hysteria2","tag":"hy","server":gw6 if ingress6 else "127.0.0.1","server_port":INGRESS,"password":users["users"]["ci"],
                    "obfs":{"type":ingress,"password":users["obfs"]},"tls":{"enabled":True,"server_name":"gw.test","certificate_path":str(gcert)}}],"route":{"final":"hy"}}
        client_cfg["inbounds"].append({"type":"direct","tag":"udp-test","listen":"127.0.0.1","listen_port":1054,
                                      "override_address":ORIGIN,"override_port":18083})
        cpath=d/"ingress-client.json";cpath.write_text(json.dumps(client_cfg))
        end=stack.enter_context(process(ns(G,sb,"run","-c",cpath),d/"sb-client.log"))
        through=ns(G,"curl","-q","--noproxy","","--proxy","socks5h://127.0.0.1:11080","-fsS","--connect-timeout","2","--max-time","5","http://"+ORIGIN+":18081/marker")
        retry(through,MARK)
        if dual:
            alt=json.loads(json.dumps(client_cfg))
            alt["inbounds"]=alt["inbounds"][:1]
            alt["inbounds"][0]["listen_port"]=11089
            alt["outbounds"][0]["server"]=gw6
            other=d/"ingress-client6.json";other.write_text(json.dumps(alt))
            stack.enter_context(process(ns(G,sb,"run","-c",other),d/"sb-client6.log"))
            through6=[a.replace(":11080",":11089") if isinstance(a,str) else a for a in through]
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                for future in (pool.submit(retry,through,MARK),pool.submit(retry,through6,MARK)): future.result()
            print("PASS",mode,proto,"outer IPv6" if outer6 else "outer IPv4","dual ingress with simultaneous authenticated clients",flush=True)
        print("PASS",mode,obfs,proto,ingress,"outer IPv6" if outer6 else "outer IPv4","ingress Dual Stack" if dual else "ingress IPv6" if ingress6 else "ingress IPv4","real Hysteria2 ingress -> sing-box -> TrustTunnel -> WG/HY2 link -> origin",flush=True)
        expected=hashlib.sha256(payload).digest()
        bulk=ns(G,"curl","-q","--noproxy","","--proxy","socks5h://127.0.0.1:11080","-fsS","--connect-timeout","3","--max-time","30","http://"+ORIGIN+":18081/bulk")
        def transfer():
            result=subprocess.run(bulk,capture_output=True,timeout=35,check=True)
            assert len(result.stdout)==len(payload) and hashlib.sha256(result.stdout).digest()==expected
        started=time.monotonic()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: transfer(),range(2)))
        elapsed=time.monotonic()-started
        print("PASS",mode,obfs,proto,"two parallel 4 MiB TCP transfers, SHA256 verified; aggregate lab Mbit/s",round(2*len(payload)*8/elapsed/1e6,2),flush=True)
        if outer6 and (mode,obfs,proto,ingress)==("reverse-hy2","gecko","http2","gecko") and ingress6:
            # One long transfer, no retry. Observe the actual HTTP/2 transport
            # tuple while refreshing only the lifetime of the existing IPv6.
            def sockets():
                data=subprocess.check_output(ns(G,"ss","-Hnt","state","established"),text=True)
                return {tuple(line.split()[-2:]) for line in data.splitlines()
                        if line.split()[-1]=="10.77.0.2:%d"%TT_PORT}
            before=sockets()
            assert before, "no active TrustTunnel HTTP/2 socket"
            slow=bulk[:]
            slow[slow.index("-fsS")+1:slow.index("-fsS")+1]=["--limit-rate","512k"]
            p=subprocess.Popen(slow,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                first=p.stdout.read(65536)
                assert first, "no data before IPv6 event"
                for lifetime in (600,720,840):
                    go(G,"ip","-6","addr","change",gw6+"/64","dev","hytrg","nodad",
                       "valid_lft",str(lifetime),"preferred_lft",str(lifetime))
                    time.sleep(.5)
                    assert before & sockets(), "HTTP/2 connection replaced during harmless IPv6 refresh"
                rest,err=p.communicate(timeout=25)
                assert p.returncode==0, err
                assert hashlib.sha256(first+rest).digest()==expected, "stream disrupted by IPv6 lifetime refresh"
            finally:
                if p.poll() is None:
                    p.kill();p.wait()
            print("PASS existing IPv6 lifetime refresh: same HTTP/2 socket and uninterrupted SHA256 transfer",flush=True)
        # A sustained transfer sequence on the reference reverse HTTP/2 link.
        # No WAN bandwidth threshold: CI runner throughput is not production throughput.
        if not outer6 and not ingress6 and not dual and (mode,obfs,proto)==("reverse-hy2","none","http2"):
            start=time.monotonic()
            count=0
            while time.monotonic()-start < 60:
                transfer()
                count+=1
            elapsed=time.monotonic()-start
            print("PASS sustained 60s reference link, verified transfers",count,"aggregate Mbit/s",round(count*len(payload)*8/elapsed/1e6,2),flush=True)
        send="import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(8); s.sendto(b'udp-ci',('127.0.0.1',1054)); assert s.recv(64)==b'udp-ci'"
        go(G,sys.executable,"-c",send)
        print("PASS",mode,obfs,proto,"UDP echo over full chain",flush=True)
        if managed is not None:
            # This extra scenario uses actual host systemd with isolated network
            # namespaces; no test-only path or fault injection CLI in the product.
            protected=[*sec.glob("*.toml"),*etc.rglob("*"),*gw.rglob("*"),
                       *[p for n in (G,E) for p in (d/n).glob("*")]]
            try:
                # The direct TrustTunnel SOCKS probe is diagnostic only: it
                # helps distinguish a stale ingress client from a broken
                # upstream, while full IPv4/IPv6/UDP acceptance is unchanged.
                upstream=[arg.replace("127.0.0.1:11080","127.0.0.1:1080") for arg in through]
                managed.exercise(through,through6,private,upstream,ns(G,sys.executable,"-c",send),retry,MARK,protected,legacy_migration=legacy_migration,bootstrap=bootstrap)
            except BaseException:
                managed.diagnostics()
                raise
            return
        stop(outer_client)
        assert subprocess.run(through,capture_output=True,timeout=8).returncode!=0,"unexpected direct fallback"
        outer_client=stack.enter_context(process(client_cmd,d/"outer-client-restart.log"))
        retry(through,MARK,30)
        if dual: retry(through6,MARK,30)
        print("PASS",mode,obfs,proto,"link restart and no direct fallback",flush=True)
if __name__=="__main__":
    assert os.geteuid()==0
    bins=pathlib.Path(sys.argv[1]).resolve()
    if sys.argv[2:]==["--direct-bootstrap"]:
        assert os.environ.get("GITHUB_ACTIONS")=="true", "disposable CI runner required"
        one(bins,"direct-tt","none","http2","salamander",dual=True,transaction_role=G,bootstrap=True)
        sys.exit(0)
    if sys.argv[2:]==["--bootstrap-transaction"]:
        assert os.environ.get("GITHUB_ACTIONS")=="true", "disposable CI runner required"
        for target in (G,E):
            one(bins,"reverse-hy2","gecko","http2","salamander",outer6=True,dual=True,
                transaction_role=target,bootstrap=True)
        sys.exit(0)
    if sys.argv[2:]==["--legacy-migration"]:
        assert os.environ.get("GITHUB_ACTIONS")=="true", "disposable CI runner required"
        one(bins,"reverse-hy2","gecko","http2","salamander",outer6=True,dual=True,
            old_role=G,transaction_role=G,legacy_migration=True)
        sys.exit(0)
    if sys.argv[2:]==["--component-transaction"]:
        assert os.environ.get("GITHUB_ACTIONS")=="true", "disposable CI runner required"
        for target in (G,E):
            one(bins,"reverse-hy2","gecko","http2","gecko",outer6=True,dual=True,
                old_role=target,transaction_role=target)
        sys.exit(0)
    assert len(sys.argv)==2
    for mode in ("reverse-hy2", "direct-hy2"):
        for obfs in ("none", "salamander"):
            for proto in ("http2", "http3"):
                one(bins, mode, obfs, proto)
        # Additional independent and combined Gecko paths, with both TT protocols.
        for proto in ("http2","http3"):
            one(bins,mode,"gecko",proto,"gecko")
        one(bins,mode,"gecko","http2","salamander")
        one(bins,mode,"salamander","http2","gecko")
        # Independent address families, with real transport sockets and full application path.
        for proto in ("http2","http3"):
            one(bins,mode,"gecko",proto,"gecko",outer6=True,ingress6=True)
        one(bins,mode,"gecko","http2","salamander",outer6=True)
        one(bins,mode,"salamander","http2","gecko",ingress6=True)
        one(bins,mode,"none","http2","salamander",outer6=True)
        one(bins,mode,"salamander","http2","salamander",outer6=True,ingress6=True)
        for outer6 in (False,True):
            one(bins,mode,"salamander","http2","salamander",outer6=outer6,dual=True)

    # Verify both orders of a sequential upgrade against the old official binary.
    for old_role in (G,E):
        one(bins,"reverse-hy2","gecko","http2","gecko",outer6=True,dual=True,old_role=old_role)
        print("PASS mixed official 2.14.0 / 2.14.1",old_role,"old; IPv6 Gecko and Dual Stack",flush=True)
