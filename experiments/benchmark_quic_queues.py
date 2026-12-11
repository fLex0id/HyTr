#!/usr/bin/env python3
"""Controlled real WG-over-Hysteria A/B test in disposable network namespaces."""
import contextlib
import hashlib
import json
import os
import pathlib
import re
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "hytr"))
import link

G, E = "hytr-q-gw", "hytr-q-exit"
G6, E6 = "2606:4700:abcd::1", "2606:4700:abcd::2"
PORT = 18443
RESULT = pathlib.Path(sys.argv[2]).resolve()
BIN = pathlib.Path(sys.argv[1]).resolve()

def run(*args, **kw):
    return subprocess.run(list(map(str, args)), check=True, **kw)

def ns(n, *args):
    return ["ip", "netns", "exec", n, *map(str, args)]

def go(n, *args, **kw):
    return run(*ns(n, *args), **kw)

def read(n, *args):
    return subprocess.check_output(ns(n, *args), text=True, timeout=10)

def terminate(p):
    if p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=4)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()

def start(stack, name, args, folder, **kwargs):
    f = stack.enter_context((folder / (name + ".log")).open("wb"))
    p = subprocess.Popen(args, stdout=f, stderr=subprocess.STDOUT, **kwargs)
    stack.callback(terminate, p)
    return p

def clean(n):
    subprocess.run(["ip", "netns", "del", n], check=False, capture_output=True)

def counters(n):
    keys = {"UdpInErrors", "UdpRcvbufErrors", "UdpSndbufErrors",
            "Udp6InErrors", "Udp6RcvbufErrors", "Udp6SndbufErrors"}
    return {f[0]: int(f[1]) for line in read(n, "nstat", "-az").splitlines()
            if len(f := line.split()) >= 2 and f[0] in keys}

def proc(p):
    a = pathlib.Path(f"/proc/{p.pid}/stat").read_text().rsplit(")", 1)[1].split()
    rss = int(a[21]) * os.sysconf("SC_PAGE_SIZE")
    return (int(a[11]) + int(a[12]), rss)

def percentile(vals, q):
    return sorted(vals)[min(len(vals)-1, int((len(vals)-1)*q+0.5))] if vals else None

def measure(variant, rate, repetition):
    folder = RESULT / f"{rate}M-{repetition}-{variant}"
    folder.mkdir()
    with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
        d = pathlib.Path(td)
        for n in (G,E):
            run("ip","netns","add",n)
            stack.callback(clean,n)
            go(n,"ip","link","set","lo","up")
        run("ip","link","add","qg","type","veth","peer","name","qe")
        run("ip","link","set","qg","netns",G)
        run("ip","link","set","qe","netns",E)
        for n,dev,addr in ((G,"qg",G6),(E,"qe",E6)):
            go(n,"ip","link","set",dev,"up")
            go(n,"ip","-6","addr","add",addr+"/64","dev",dev,"nodad")
            go(n,"tc","qdisc","replace","dev",dev,"root","netem","limit","20000",
               "delay","19.5ms","rate","1gbit")
            # Some kernels expose these settings only in the initial netns.
            # The disposable runner is configured before creating namespaces.
            for key, value in (("rmem_max",16777216),("wmem_max",16777216),
                               ("rmem_default",1048576),("wmem_default",212992)):
                name="net.core."+key
                check=subprocess.run(ns(n,"sysctl","-n",name),capture_output=True,text=True)
                if check.returncode==0 and int(check.stdout.strip())!=value:
                    go(n,"sysctl","-qw",f"{name}={value}")
        link.D = d / "tls"
        link.D.mkdir()
        run("openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
            "-nodes","-days","1","-subj","/CN=hytr.local","-addext","subjectAltName=DNS:hytr.local",
            "-keyout",link.D/"key.pem","-out",link.D/"cert.pem",stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        der = subprocess.check_output(["openssl","x509","-in",str(link.D/"cert.pem"),"-outform","DER"])
        token = link.encode("reverse-hy2","none",G6,4444,os.urandom(16),hashlib.sha256(der).digest(),PORT)
        paths = {}
        for n,listener in ((G,True),(E,False)):
            _,wg,hy,guard = link.render(token,listener)
            nd=d/n
            nd.mkdir()
            cfg=nd/"wg-hytr.conf"
            cfg.write_text(wg)
            cfg.chmod(0o600)
            go(n,"wg-quick","up",cfg)
            # Lab-only ICMP access for RTT probes. All other shipped guard rules stay.
            guard=guard.replace('  iifname "wg-hytr" drop',
                                '  iifname "wg-hytr" ip protocol icmp accept\n  iifname "wg-hytr" drop')
            gf=nd/"guard.nft"
            gf.write_text(guard)
            go(n,"nft","-f",gf)
            paths[n]=nd/"hy.json"
            paths[n].write_text(json.dumps(hy))
        cpus=sorted(os.sched_getaffinity(0))
        if len(cpus)<2:
            raise RuntimeError("Need at least two available CPUs")
        groups=[cpus[:2],cpus[2:4] if len(cpus)>=4 else cpus[:2]]
        env=dict(os.environ,HYSTERIA_DISABLE_UPDATE_CHECK="1",GOMAXPROCS="2")
        ps=[]
        for n,mode,group in ((G,"server",groups[0]),(E,"client",groups[1])):
            cmd=ns(n,"taskset","-c",",".join(map(str,group)),BIN/f"hysteria-{variant}-amd64",mode,"-c",paths[n])
            ps.append(start(stack,mode,cmd,folder,env=env))
        for _ in range(25):
            ready=subprocess.run(ns(E,"ping","-n","-c","1","-W","1","10.77.0.1"),
                                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            if ready.returncode==0:
                break
            if any(p.poll() is not None for p in ps):
                raise RuntimeError("Hysteria exited; inspect logs")
            time.sleep(.2)
        else:
            raise RuntimeError("WireGuard tunnel never became ready")
        go(G,"ping","-n","-c","3","-W","2","10.77.0.2",stdout=subprocess.DEVNULL)
        server=start(stack,"iperf-server",ns(E,"iperf3","-s","-1","-B","10.77.0.2","-p",PORT),folder)
        time.sleep(.3)
        initial={n:counters(n) for n in (G,E)}
        before={n:read(n,"wg","show","wg-hytr","transfer") for n in (G,E)}
        proc0=[proc(p)[0] for p in ps]
        peak=[0,0]
        ping=start(stack,"ping",ns(G,"ping","-n","-i","0.1","-W","1","10.77.0.2"),folder)
        t0=time.monotonic()
        # Reverse UDP: application data E -> G, the direction with identified
        # receive queue drops. The TCP control flow uses the permitted TT port.
        client=start(stack,"iperf-client",ns(G,"iperf3","-c","10.77.0.2","-B","10.77.0.1",
                     "-p",PORT,"-R","-u","-b",f"{rate}M","-l","1060","-t","15","-O","2","-J"),folder)
        while client.poll() is None:
            if time.monotonic()-t0>40:
                raise RuntimeError("iperf timeout")
            for i,p in enumerate(ps):
                peak[i]=max(peak[i],proc(p)[1])
            time.sleep(.25)
        elapsed=time.monotonic()-t0
        if client.returncode:
            raise RuntimeError(f"iperf failed; see {folder}")
        terminate(ping)
        data=json.loads((folder/"iperf-client.log").read_text())
        if data.get("error"):
            raise RuntimeError(data["error"])
        end=data["end"]
        recv=end.get("sum_received") or end["sum"]
        sent=end.get("sum_sent",{})
        if "lost_packets" not in recv or not recv.get("packets"):
            raise RuntimeError("No valid receiver UDP statistics")
        rtts=[float(x) for x in re.findall(r"time[=<]([\d.]+)\s*ms",(folder/"ping.log").read_text())]
        final={n:counters(n) for n in (G,E)}
        result={"variant":variant,"offered_mbps":rate,"repetition":repetition,
                "received_mbps":recv["bits_per_second"]/1e6,
                "sent_mbps":sent.get("bits_per_second",0)/1e6,
                "lost_packets":recv["lost_packets"],"packets":recv["packets"],
                "lost_percent":recv["lost_percent"],"jitter_ms":recv["jitter_ms"],
                "rtt_samples":len(rtts),"rtt_p95_ms":percentile(rtts,.95),
                "cpu_percent":[100*(proc(p)[0]-proc0[i])/os.sysconf("SC_CLK_TCK")/elapsed for i,p in enumerate(ps)],
                "peak_rss_mib":[x/1048576 for x in peak],"cpu_sets":groups,
                "udp_delta":{n:{k:final[n].get(k,0)-v for k,v in initial[n].items()} for n in (G,E)},
                "wg_before":before,"wg_after":{n:read(n,"wg","show","wg-hytr","transfer") for n in (G,E)}}
        (folder/"result.json").write_text(json.dumps(result,indent=2))
        print(json.dumps({k:v for k,v in result.items() if not k.startswith("wg_")}),flush=True)
        return result

def main():
    if os.geteuid()!=0:
        raise SystemExit("Run only as root in disposable CI namespace")
    RESULT.mkdir(parents=True,exist_ok=True)
    records=[]
    for rate in (100,230,500):
        for repetition in range(1,4):
            order=("baseline","q2048") if repetition%2 else ("q2048","baseline")
            for variant in order:
                records.append(measure(variant,rate,repetition))
                (RESULT/"results.json").write_text(json.dumps(records,indent=2))
    report=["# Controlled HYTR queue experiment", "",
            "Real reverse Hysteria/WireGuard, IPv6 outer, MTU 1120, nominal RTT 39 ms, 1 Gbit/s netem.",
            "Both binaries built from the same source; only two queue constants differ.",
            "No WAN or production performance claim. UDP end-to-end loss is not a direct queue-drop counter.",
            "CPU values may exceed 100% (two cores). Peak RSS sampled every 250 ms.", "",
            "| Load Mbit/s | Build | Median received Mbit/s | Median loss % | Median p95 RTT ms | Median server CPU % | Median server RSS MiB |",
            "|---:|---|---:|---:|---:|---:|---:|"]
    for rate in (100,230,500):
        for variant in ("baseline","q2048"):
            group=[r for r in records if r["offered_mbps"]==rate and r["variant"]==variant]
            med=lambda k:statistics.median(r[k] for r in group)
            rtt=[r["rtt_p95_ms"] for r in group if r["rtt_p95_ms"] is not None]
            report.append(f"| {rate} | {variant} | {med('received_mbps'):.2f} | {med('lost_percent'):.3f} | {statistics.median(rtt):.2f} | {statistics.median(r['cpu_percent'][0] for r in group):.1f} | {statistics.median(r['peak_rss_mib'][0] for r in group):.1f} |" if rtt else f"| {rate} | {variant} | {med('received_mbps'):.2f} | {med('lost_percent'):.3f} | unavailable | {statistics.median(r['cpu_percent'][0] for r in group):.1f} | {statistics.median(r['peak_rss_mib'][0] for r in group):.1f} |")
    (RESULT/"SUMMARY.md").write_text("\n".join(report)+"\n")
    print("\n".join(report),flush=True)

if __name__=="__main__":
    main()
