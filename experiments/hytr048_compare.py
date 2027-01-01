"""Exact ELF comparison on disposable Linux runner; A1 and A5, AB/BA.

Performance evidence is diagnostic on a shared runner, not WAN acceptance.
No production contacts, sysctl buffer changes, or component substitution.
"""
import base64
import concurrent.futures
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time
import r18_final
import r18_path as path
from r18_link import lab, G, E, node, AUDIT, audit
from r18_udp import udp as udp_counters, devices, sockets, owned
from check_rolling_doh import reply
sys.path.insert(0,str(lab.ROOT/"tests"))
from check_trusttunnel import process
from ci_rolling_assets import reg

RATES = (50, 100, 200)
ROOT = lab.ROOT
PORT = path.PORT
DURATION = 15
BASE_HASH = lab.BASE_HASH
ORIGIN = lab.ORIGIN
OUT = None

def record(row):
    print(json.dumps(row), file=OUT, flush=True)
    print("HYTR048", json.dumps({k:v for k,v in row.items() if k not in ("iperf","resources","before","after","metrics_before","metrics_after","udp_audit","dns_log")}), flush=True)

def snapshots(nets):
    return {k:dict(udp=udp_counters(v), dev=devices(v)) for k,v in nets.items()}

def digests(procs):
    return {k:hashlib.sha256((v/"exe").read_bytes()).hexdigest() for k,v in procs.items()}

def measure(stage, label, pair, rate, proto, command, procs, nets, probe, metrics):
    # All measurements include actual target and delivered load, and the same
    # windows/pacing as the previous documented causal investigation.
    args = command + ["iperf3","-c","127.0.0.1","-p",str(PORT),"-R","-t",str(DURATION),
                      "-O","2","-b",f"{rate}M","-w","208K","-J"]
    if proto == "udp":
        args += ["-u","-l","1060","--pacing-timer","1000"]
    hashes = digests(procs)
    pre, cpu0, m0 = snapshots(nets), path.sample(procs), metrics()
    start = time.monotonic()
    samples, probes = [], None
    with tempfile.TemporaryFile() as raw, concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        p = sp.Popen(args, stdout=raw, stderr=sp.STDOUT)
        try:
            while p.poll() is None:
                elapsed = time.monotonic()-start
                if elapsed > 65:
                    raise RuntimeError("iperf timeout")
                if 4 <= elapsed and probes is None:
                    # No blocking of CPU/RSS sampling or iperf progress.
                    probes = pool.submit(probe)
                samples.append(dict(t=elapsed, processes=path.sample(procs),
                    socket_drops={k:[dict(inode=ino,local=local,peer=peer,rxq=rxq,drops=drops)
                                     for ids in [owned(v)] for ino,local,peer,rxq,drops in sockets(v/"net") if ino in ids]
                                  for k,v in procs.items()}))
                time.sleep(.25)
            elapsed = time.monotonic()-start
            raw.seek(0)
            output = raw.read().decode(errors="replace")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        after, cpu1, m1 = snapshots(nets), path.sample(procs), metrics()
        observations = probes.result(timeout=30) if probes else []
    row = dict(stage=stage, variant=label, pair=pair, rate=rate, proto=proto,
               elapsed_s=elapsed, elf=hashes, offered_mbps=rate,
               before=pre, after=after, metrics_before=m0, metrics_after=m1,
               resources=samples, probes=observations, returncode=p.returncode)
    row["cpu_pct"] = {k:(cpu1[k][0]-cpu0[k][0])*100/os.sysconf("SC_CLK_TCK")/elapsed for k in procs}
    row["rss_peak_mib"] = {k:max([cpu0[k][1],cpu1[k][1]]+[i["processes"][k][1] for i in samples]) for k in procs}
    try:
        row["iperf"] = json.loads(output)
        end = row["iperf"]["end"]
        tx, rx = end["sum_sent"],end["sum_received"]
        row.update(tx_mbps=tx["bits_per_second"]/1e6,rx_mbps=rx["bits_per_second"]/1e6,
                   measured_s=rx["seconds"])
        if proto == "udp":
            row.update(loss_pct=rx["lost_percent"],packets=rx["packets"],lost=rx["lost_packets"])
    except (ValueError, KeyError, TypeError):
        row["iperf_error"] = output[-4000:]
    rec_drops = after["gw"]["udp"]["RcvbufErrors"]-pre["gw"]["udp"]["RcvbufErrors"]
    row["gateway_rcvbuf_errors_delta"] = rec_drops
    # The gateway namespace includes client and proxy sockets in A5:
    # these are real path losses, not automatically a measurement invalidity.
    row["valid"] = p.returncode==0 and row.get("measured_s",0)>=14 and (
        proto != "udp" or abs(row.get("tx_mbps",0)/rate-1)<=.01
    ) and digests(procs)==hashes
    record(row)
    if not row["valid"]:
        raise RuntimeError("unqualified measurement; do not mark PASS")

# Small independent per-operation probes; record timeout/latency explicitly.
PROBE = r"""
import json,socket,struct,sys,time,urllib.request,subprocess
mode, origin = sys.argv[1:3]
results=[]
for i in range(3):
    prefix=f'load-{time.monotonic_ns()}.rolling-ci.test'
    for kind in ('tcp','dns','echo'):
        t=time.monotonic()
        result={'kind':kind,'name':prefix,'start':t}
        try:
            if kind=='tcp':
                p=subprocess.run(['curl','-q','--noproxy','','--proxy','socks5h://127.0.0.1:'+('1080' if mode=='A1' else '11080'),'-fsS','--max-time','2','http://'+origin+':18081/marker'],capture_output=True,timeout=3)
                assert p.returncode==0 and p.stdout==b'hytr rolling upgrade\n'
            else:
                port=1054 if mode=='A5' or kind=='echo' else 1053
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
                    s.settimeout(2)
                    if kind=='dns':
                        q=struct.pack('!HHHHHH',i,256,1,0,0,0)+b''.join(bytes([len(x)])+x.encode() for x in prefix.split('.'))+b'\x00\x00\x01\x00\x01'
                    else:
                        q=b'udp-ci'
                    s.sendto(q,('127.0.0.1',port)); packet=s.recv(4096)
                    assert packet==q if kind=='echo' else (packet[:2]==q[:2] and packet[3]&15==0 and socket.inet_aton('203.0.113.42') in packet)
            result['ok']=True
        except (OSError,AssertionError,subprocess.TimeoutExpired) as e:
            result.update(ok=False,error=repr(e))
        result['ms']=(time.monotonic()-t)*1000
        results.append(result)
print(json.dumps(results))
"""

def load_probes(command,mode):
    p=lab.run(*command,"python3","-c",PROBE,mode,ORIGIN,timeout=30)
    return json.loads(p.stdout)

def tt_metrics(command):
    return lab.run(*command,"curl","-q","--noproxy","*","-fsS","--max-time","3",
                   "http://127.0.0.1:1987/metrics").stdout.decode()

class A5(r18_final.Series):
    def exercise(self, origin):
        node(G,"nft","-f","-",data=AUDIT)
        lab.traffic(self.label,origin)
        record(dict(stage="A5",variant=self.label,pair=self.pair, recovery=lab.fault_recovery(self.label,origin)))
        with process(["ip","netns","exec",lab.O,"iperf3","-s","-B",ORIGIN,"-p",str(PORT)],
                     origin/"iperf.log") as server:
            procs=path.processes()
            nets=dict(gw=procs[G+"/sing-box"]/"net",exit=procs[E+"/trusttunnel"]/"net",origin=Path("/proc")/str(server.pid)/"net")
            for rate in RATES:
                for proto in ("tcp","udp"):
                    measure("A5",self.label,self.pair,rate,proto,["docker","exec",G],procs,nets,
                            lambda:load_probes(["docker","exec",G],"A5"),lambda:tt_metrics(["docker","exec",E]))
                    audit()
            record(dict(stage="A5-addresses",variant=self.label,pair=self.pair,
                        dns_log=(origin/"doh.log").read_text(),
                        gw_udp=node(G,"ss","-Huanp").stdout.decode(),
                        exit_udp=node(E,"ss","-Huanp").stdout.decode(),
                        exit_config_ipv6=[x for x in node(E,"cat","/opt/trusttunnel/vpn.toml").stdout.decode().splitlines() if x.startswith("ipv6_available")]))
        assert procs == path.processes()

def a1(baseline, root):
    # A1 has no WireGuard or Hysteria2; official TT client plus the same
    # fixed sing-box SOCKS-to-iperf adapter in both variants.
    src=baseline.read_text()
    lock=reg.parse_lock(base64.b64decode(re.search(r"^EMBEDDED_LOCK = '([^']+)'$",src,re.M)[1]).decode())
    arch=platform.machine()
    binary={label:reg.prepare(l,"trusttunnel-server",arch,root/label,native=True)
            for label,l in (("A",lock),("B",reg.load()))}
    client=reg.prepare(lock,"trusttunnel-client",arch,root/"client",native=True)
    sb=reg.prepare(lock,"sing-box",arch,root/"sb",native=True)
    g,e,o="hytr048-a1-g","hytr048-a1-e","hytr048-a1-o"
    ns=lambda n:["ip","netns","exec",n]
    def run(n,*args):return lab.run(*ns(n),*args)
    with contextlib.ExitStack() as stack:
        for n in (g,e,o):
            lab.run("ip","netns","add",n)
            stack.callback(lab.run,"ip","netns","del",n,check=False)
            run(n,"ip","link","set","lo","up")
        for a,b,n,m,ipa,ipb in (
                ("hy048g","hy048e",g,e,"198.18.47.1/24","198.18.47.2/24"),
                ("hy048x","hy048o",e,o,"93.184.216.35/24",ORIGIN+"/24")):
            lab.run("ip","link","add",a,"type","veth","peer","name",b)
            for name,iface,addr in ((n,a,ipa),(m,b,ipb)):
                lab.run("ip","link","set",iface,"netns",name)
                run(name,"ip","addr","add",addr,"dev",iface)
                run(name,"ip","link","set",iface,"up")
        # Official Client monitors the presence of a default interface.
        # Supply a local default but deny every non-loopback packet except
        # the authenticated endpoint; the namespace has no Internet uplink.
        run(g,"ip","route","add","default","via","198.18.47.2")
        run(e,"sysctl","-w","net.ipv4.ip_forward=0")
        lab.run(*ns(g),"nft","-f","-",data=b"""table inet a1_guard {
 chain output {
  type filter hook output priority -190; policy drop;
  oifname "lo" accept
  oifname "hy048g" ip daddr 198.18.47.2 tcp dport 18443 accept
  counter drop
 }
}
""")
        assert lab.run(*ns(g),"curl","-q","--noproxy","*","-fsS","--max-time","2",f"http://{ORIGIN}:18081/marker",check=False).returncode != 0
        # Exact renderer; lab public fixture addresses allow keeping deny policy.
        embed=root/"renderer.py"
        embed.write_text((ROOT/"dist/hytr.sh").read_text().split("cat <<'HYTR_PY_EOF'\n",1)[1].split("\nHYTR_PY_EOF\n",1)[0]+"\n")
        spec=importlib.util.spec_from_file_location("rt",embed)
        tt=importlib.util.module_from_spec(spec); spec.loader.exec_module(tt)
        sec=root/"server"; sec.mkdir()
        tt.ETC=str(sec);tt.CONF=str(sec/"tt.conf");tt.TT_DIR=str(sec);tt.CREDS=str(sec/"credentials.toml")
        tt.DENY_LIST=str(sec/"deny.list");tt.EP_FILE=str(sec/"endpoint.json");tt.PIN_FILE=str(sec/"endpoint.ip")
        cert=sec/"certs"/"vpn.test";cert.mkdir(parents=True)
        lab.run("openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=vpn.test",
                "-addext","subjectAltName=DNS:vpn.test","-keyout",cert/"privkey.pem","-out",cert/"fullchain.pem")
        original_load=tt.load_conf;tt.load_conf=lambda:original_load(tt.CONF)
        tt.write_file(tt.CONF,'DOMAIN="vpn.test"\nPORT="18443"\nPIN_MODE="pin"\nIPV6_EGRESS="0"\n',0o600)
        tt.creds_save([dict(username="ci",password="ci-only-password")])
        tt.render_server(str(sec))
        vpn,hosts=sec/"vpn.toml",sec/"hosts.toml"
        exported=lab.run(binary["A"],vpn,hosts,"-c","ci","-a","198.18.47.2:18443","--format","toml").stdout.decode()
        ep=tt.endpoint_from_toml(exported);ep["upstream_protocol"]="http2"
        tt.ep_save(ep);tt.ep_cmd(["pin"]);tt.render_client(str(sec))
        cfg=dict(log=dict(level="warn"),inbounds=[
            dict(type="direct",tag=f"in{p}",listen="127.0.0.1",listen_port=p,override_address=ORIGIN,override_port=q)
            for p,q in ((PORT,PORT),(1054,18083),(1053,18084))],
            outbounds=[dict(type="socks",tag="tt",server="127.0.0.1",server_port=1080,version="5")],
            route=dict(final="tt"))
        conf=root/"adapter.json";conf.write_text(json.dumps(cfg))
        (root/"marker").write_bytes(lab.MARK)
        # Reuse DNS reply parser; UDP fixture logs observed source and answers.
        udp_prog="""import sys,socket,threading
sys.path.insert(0,sys.argv[1])
from check_rolling_doh import reply
def loop(port):
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind((sys.argv[2],port))
 while True:
  d,a=s.recvfrom(65535)
  if port==18084:
   name,qt,d=reply(d)
   print(a,name,flush=True)
  else: print(a,'echo',flush=True)
  s.sendto(d,a)
threading.Thread(target=loop,args=(18083,),daemon=True).start()
loop(18084)
"""
        stack.enter_context(process(ns(o)+["python3","-u","-c",udp_prog,str(ROOT/"hytr"),ORIGIN],root/"udp.log"))
        stack.enter_context(process(ns(o)+["python3","-m","http.server","18081","--bind",ORIGIN,"--directory",str(root)],root/"http.log"))
        origin=stack.enter_context(process(ns(o)+["iperf3","-s","-B",ORIGIN,"-p",str(PORT)],root/"iperf.log"))
        for pair, order in enumerate(("AB","BA"),1):
            for label in order:
                with contextlib.ExitStack() as running:
                    server=running.enter_context(process(ns(e)+list(map(str,[binary[label],vpn,hosts])),root/f"server-{pair}-{label}.log"))
                    def ready():
                        p=lab.run(*ns(g),"openssl","s_client","-connect","198.18.47.2:18443","-servername","vpn.test","-verify_hostname","vpn.test","-verify_return_error","-CAfile",cert/"fullchain.pem","-alpn","h2",data=b"",check=False,timeout=5)
                        return p.returncode==0 and b"ALPN protocol: h2" in p.stdout
                    lab.wait_for(ready,30)
                    cli=running.enter_context(process(ns(g)+list(map(str,[client,"--config",sec/"trusttunnel_client.toml"])),root/"client.log"))
                    adapter=running.enter_context(process(ns(g)+list(map(str,[sb,"run","-c",conf])),root/"adapter.log"))
                    lab.wait_for(lambda:lab.run(*ns(g),"curl","-q","--noproxy","","--proxy","socks5h://127.0.0.1:1080","-fsS","--max-time","2",f"http://{ORIGIN}:18081/marker",check=False).stdout==lab.MARK,30)
                    time.sleep(3)
                    lab.wait_for(lambda:lab.run(*ns(g),"curl","-q","--noproxy","","--proxy","socks5h://127.0.0.1:1080","-fsS","--max-time","2",f"http://{ORIGIN}:18081/marker",check=False).stdout==lab.MARK,30)
                    ps={k:Path("/proc")/str(p.pid) for k,p in (("server",server),("client",cli),("adapter",adapter))}
                    for k,b in (("server",binary[label]),("client",client),("adapter",sb)):
                        assert digests(ps)[k]==reg.digest(b)
                    nets=dict(gw=ps["client"]/"net",exit=ps["server"]/"net",origin=Path("/proc")/str(origin.pid)/"net")
                    for rate in RATES:
                        for proto in ("tcp","udp"):
                            measure("A1",label,pair,rate,proto,ns(g),ps,nets,lambda:load_probes(ns(g),"A1"),lambda:tt_metrics(ns(e)))
                    record(dict(stage="A1-addresses",variant=label,pair=pair,udp_audit=(root/"udp.log").read_text()))
                    # Same unchanged client; require no usable direct route.
                    assert lab.run(*ns(g),"curl","-q","--noproxy","*","-fsS","--max-time","2",f"http://{ORIGIN}:18081/marker",check=False).returncode != 0

def main():
    global OUT
    assert os.environ.get("GITHUB_ACTIONS")=="true" and os.geteuid()==0
    baseline=Path(sys.argv[1]).resolve()
    assert hashlib.sha256(baseline.read_bytes()).hexdigest()==BASE_HASH
    with tempfile.TemporaryDirectory(prefix="hytr048-") as tmp, Path(os.environ["HYTR048_OUTPUT"]).open("x") as OUT:
        root=Path(tmp);root.chmod(0o755)
        if os.environ["HYTR048_STAGE"]=="A1":
            a1(baseline,root)
        else:
            assert os.environ["HYTR048_STAGE"]=="A5"
            series=A5(root,OUT)
            for pair, order in enumerate(("AB","BA"),1):
                for label in order:
                    series.run(label,50,pair,DURATION)

if __name__=="__main__":
    sys.path.insert(0,str(ROOT/"tests"))
    main()
