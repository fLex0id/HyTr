#!/usr/bin/env python3
"""Stage2 lab orchestrator. Never run on an owner VPS. No host routing/firewall/sysctl changes.

Automated common matrix. Deliberate stop/review boundaries for unresolved
qualification, not an automatic PASS. Smoke qualification is explicitly false.
"""
import argparse, contextlib, hashlib, json, os, pathlib, secrets, shutil, signal, subprocess, sys, tempfile, time, threading
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from profiles import positions,PROFILES
from analyze import summarize
D=pathlib.Path(__file__).resolve().parent
G6="2001:db8:10::1"; E6="2001:db8:10::2"; G4="198.18.0.1"; E4="198.18.0.2"
EO4="198.19.0.1"; O4="198.19.0.2"; EO6="2001:db8:20::1"; O6="2001:db8:20::2"
UID=62001; SUID=62002; MARK=0x1743
P1_CASES=("identity-role-expiry-revocation","ipv4-ipv6-underlay","guard-route-nat-uid","ordinary-dedicated-family","no-local-public-access","deny-origin-dns","cleanup-isolation")
BUDGET={"Setup":20,"U0":45,"U1":55,"P1":40,"U2":65,"U3":65,"P2P3":45,"Evidence":25}
def run(*a,timeout=30,**kw):
    return subprocess.check_output([str(x) for x in a],text=True,stderr=subprocess.STDOUT,timeout=timeout,**kw)
def record(p,o):p.write_text(json.dumps(o,indent=2)+"\n")
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""):h.update(b)
    return h.hexdigest()
def fail(s):raise RuntimeError(s)
def setup_probe(path,bins,cgroup):
    cpus=sorted(os.sched_getaffinity(0));mem=int(next(l.split()[1] for l in pathlib.Path("/proc/meminfo").read_text().splitlines() if l.startswith("MemTotal:")))*1024
    tools={x:shutil.which(x) for x in ("ip","tc","nft","ethtool","tcpdump","setpriv","nsenter","unshare","ss","taskset")}
    fs=shutil.disk_usage(path)
    c=pathlib.Path(cgroup) if cgroup else None
    caps={"uid":os.geteuid(),"kernel":os.uname().release,"machine":os.uname().machine,"cpus":cpus,"mem_bytes":mem,"free_disk":fs.free,"tools":tools,"cgroup_root":str(c) if c else None,"sysctl":{}}
    for key in ("net/core/rmem_max","net/core/wmem_max","net/ipv4/ip_local_port_range"):
        f=pathlib.Path("/proc/sys")/key;caps["sysctl"][key]=f.read_text().strip() if f.exists() else None
    issues=[]
    if len(cpus)<6:issues.append("less than 6 independent CPU slots (2+2 nodes and generator/capture reserve)")
    if mem<4*1024**3:issues.append("insufficient RAM for two nodes and generator")
    if fs.free<40*1024**3:issues.append("less than 40 GiB evidence disk; archive per block before qualification")
    if not all(tools.values()):issues.append("required measurement tools missing")
    if not c or not c.is_dir() or not (c/"cgroup.controllers").exists():issues.append("empty delegated cgroup v2 subtree not supplied")
    elif not {"cpu","memory","cpuset"}<=set((c/"cgroup.subtree_control").read_text().split()):issues.append("delegated subtree controllers not enabled")
    elif (c/"cgroup.procs").read_text().strip():issues.append("delegated cgroup parent occupied")
    try:
        version=run(bins/"hytr-link","version");sb=run(bins/"sing-box","version");caps.update(link_version=version,sing_box_version=sb)
        if "go1.27.5" not in version or "v0.67.0" not in version or "1.14.12" not in sb:issues.append("version mismatch")
        if sha(bins/"sing-box") not in ("e65b2468a3da341e2e12f0497014d3ce8456d512483f512f4e629721e61ebe0c","25f3bfbd90da712229163f835ad8e786cf530453e6ea63bbeba838fd1a0cd586"):issues.append("sing-box binary hash mismatch")
    except Exception as e:issues.append("binary preparation: "+str(e))
    caps["issues"]=issues;record(path/"setup-probe.json",caps);return caps
class Stand:
    def __init__(self,a,bins,out,smoke=False):
        self.a=a;self.bins=bins;self.out=out;self.smoke=smoke;self.names={r:f"hytr-link-lab-{r}-{os.getpid()}" for r in ("g","e","o")};self.created=[];self.jobs=[];self.cg={};self.mounts={};self.cpus=sorted(os.sched_getaffinity(0))
        self.temp=tempfile.TemporaryDirectory(prefix="hytr-link-lab-");self.work=pathlib.Path(self.temp.name);self.work.chmod(0o755)
        # The CI checkout and RUNNER_TEMP may be inaccessible to role UID.
        # Copy only verified executables to our root-owned disposable directory.
        self.bins=self.work/"bin";self.bins.mkdir(mode=0o755)
        for name in ("hytr-link","hytr-load","sing-box","hytr-p1","hytr-fault"):
            dst=self.bins/name;shutil.copyfile(bins/name,dst);dst.chmod(0o755)
            if sha(dst)!=sha(bins/name):fail("fixture executable copy hash mismatch")
        self.stage_start=time.monotonic();self.run_start=self.stage_start
    def ns(self,r):return ["ip","netns","exec",self.names[r]]
    def cmd(self,r,*a,**kw):return run(*self.ns(r),*a,**kw)
    def enter(self,r):return ["nsenter","--mount=/proc/%d/ns/mnt"%self.mounts[r].pid,"--net=/proc/%d/ns/net"%self.mounts[r].pid,"--"]
    def spawn(self,cmd,log,role=None,**kw):
        if role and role in self.cg:
            cmd=["bash","-c",'echo $$ > "$1/cgroup.procs"; shift; exec "$@"',"cg",str(self.cg[role]),*cmd]
        with open(log,"w") as f:
            p=subprocess.Popen([str(x) for x in cmd],stdout=f,stderr=subprocess.STDOUT,start_new_session=True,**kw)
        self.jobs.append(p);return p
    def create(self):
        for r,n in self.names.items():
            run("ip","netns","add",n);self.created.append(n);run("ip","-n",n,"link","set","lo","up")
        for a,b,da,db in (("g","e","under","under"),("e","o","origin","origin")):
            # Kernel peer creation directly in target disposable namespace.
            run("ip","-n",self.names[a],"link","add",da,"type","veth","peer","name",db,"netns",self.names[b])
            for r,d in ((a,da),(b,db)):run("ip","-n",self.names[r],"link","set",d,"mtu",str(self.a.mtu),"up")
        for r,d,ips in (("g","under",[G6,G4]),("e","under",[E6,E4]),("e","origin",[EO4,EO6,"198.19.0.4","2001:db8:20::4"]),("o","origin",[O4,O6,"198.19.0.3","2001:db8:20::3"])):
            for ip in ips:
                args=["ip","-n",self.names[r],"addr","add",ip+("/64" if ":" in ip else "/24"),"dev",d]
                if ":" in ip:args+=["nodad"]
                run(*args)
        for r in self.names:
            for fam in ("-4","-6"):
                if self.cmd(r,"ip",fam,"route","show","default").strip():fail("unexpected default route")
        if not self.smoke:
            base=pathlib.Path(self.a.cgroup_root).resolve()
            if base==pathlib.Path("/sys/fs/cgroup") or not str(base).startswith("/sys/fs/cgroup/"):fail("not dedicated cgroup subtree")
            for r,cs in (("g",self.cpus[:2]),("e",self.cpus[2:4])):
                c=base/f"hytr-link-lab-{r}-{os.getpid()}";c.mkdir();self.cg[r]=c
                (c/"cpuset.mems").write_text((base/"cpuset.mems.effective").read_text().strip())
                (c/"cpuset.cpus").write_text(",".join(map(str,cs)))
                (c/"cpu.max").write_text("200000 100000");(c/"memory.max").write_text(str(512<<20))
        self.keys=self.work/"keys";self.keys.mkdir(mode=0o700)
        for r in ("gateway","exit"):
            run(self.bins/"hytr-link","keygen","--role",r,"--pair-id","000102030405060708090a0b0c0d0e0f","--out",self.keys/r)
        self.snapshot(self.out/"setup-net.json")
        self.shared=self.work/"shared";self.shared.mkdir(mode=0o700)
        (self.shared/"socks").write_text(secrets.token_urlsafe(32));(self.shared/"socks").chmod(0o600)
    def snapshot(self,p):
        v={}
        for r in self.names:
            v[r]={}
            for cmd in (("ip","-s","-j","link"),("ip","-j","addr"),("ip","-j","route"),("tc","-s","qdisc"),("ss","-m","-u","-a"),("cat","/proc/net/snmp"),("cat","/proc/net/snmp6"),("cat","/proc/net/sockstat"),("cat","/proc/net/sockstat6")):
                try:v[r][" ".join(cmd)]=self.cmd(r,*cmd)
                except Exception as e:v[r][" ".join(cmd)]={"unavailable":str(e)}
            for d in ("under","origin"):
                try:v[r]["offload_"+d]=self.cmd(r,"ethtool","-k",d)
                except Exception as e:v[r]["offload_"+d]={"unavailable":str(e)}
            if r in self.cg:
                for f in ("cpu.stat","memory.current","memory.peak","memory.events","memory.stat","pids.current","cgroup.procs"):
                    try:v[r][f]=(self.cg[r]/f).read_text()
                    except Exception as e:v[r][f]={"unavailable":str(e)}
            if r in self.mounts:
                try:v[r]["status"]=json.loads(run(*self.enter(r),self.bins/"hytr-link","status",timeout=10))
                except Exception as e:v[r]["status"]={"unavailable":str(e)}
        v["host_cpu_stat"]=pathlib.Path("/proc/stat").read_text()
        v["monotonic_ns"]=time.monotonic_ns();record(p,v)
    def impair(self,rtt):
        for r in ("g","e"):
            self.cmd(r,"tc","qdisc","replace","dev","under","root","netem","delay",f"{rtt//2}ms")
    def clear_impair(self):
        for r in ("g","e"):
            subprocess.run([*self.ns(r),"tc","qdisc","del","dev","under","root"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def capture(self,r,dev,p):
        # Linux capture preserves actual wire length in pcap record; snaplen
        # only headers. GSO/offload information in adjacent snapshots.
        return self.spawn(["taskset","-c",",".join(map(str,self.cpus[4:])),*self.ns(r),"tcpdump","-n","-i",dev,"-s","128","-w",p/"capture.pcap","udp and portrange 20000-21023" if dev=="lo" else "ip or ip6"],p/"capture.log")
    def stop(self,p,sig=signal.SIGTERM,timeout=5):
        if p.poll() is None:
            try:os.killpg(p.pid,sig)
            except ProcessLookupError:pass
            try:p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
    def close(self):
        for p in reversed(self.jobs):self.stop(p)
        for n in reversed(self.created):
            # Kill only remaining processes in namespace created by this invocation.
            try:
                for pid in run("ip","netns","pids",n).split():os.kill(int(pid),signal.SIGTERM)
            except Exception:pass
            subprocess.run(["ip","netns","del",n],check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for c in self.cg.values():
            try:c.rmdir()
            except OSError as e:print("cgroup cleanup:",e,file=sys.stderr)
        self.temp.cleanup()
    def trial(self,block,p,mode):
        if time.monotonic()-self.run_start>360*60:fail("360-minute total wall budget")
        if time.monotonic()-self.stage_start>BUDGET[block]*60:fail("block budget")
        path=self.out/block/(p["name"]+"-"+p["direction"]+"-"+str(p["repeat"])+"-"+mode);path.mkdir(parents=True,exist_ok=False)
        # Exact same host monotonic clock basis; Unix start passed to both.
        self.snapshot(path/"before.json")
        if p["rtt_ms"]:
            self.impair(p["rtt_ms"])
            if p.get("netem"):
                for r in ("g","e"):
                    self.cmd(r,"tc","qdisc","replace","dev","under","root","netem","delay","15ms",*p["netem"])
        captures=[];procs=[]
        sampler_stop=threading.Event();sampler=None
        if not self.smoke:
            from evidence import process_samples
            sampler=threading.Thread(target=process_samples,args=(self.cg,sampler_stop,path/"resources.jsonl"),daemon=True);sampler.start()
        try:
            if not self.smoke:
                for r,dev in [("g","under"),("e","under"),("e","origin"),("o","origin")]+([("g","lo")] if mode in ("client","stock") else []):
                    cp=path/f"{r}-{dev}";cp.mkdir();captures.append(self.capture(r,dev,cp))
            start=time.time_ns()+int((10 if mode in ("client","stock") else 3)*1e9);p=dict(p,start_ns=start);record(path/"profile.json",p)
            roles=(("e","o") if p.get("path")=="origin" else ("g","e")) if mode in ("raw","outer","quic") else ("g","o")
            # up = Gateway/Client -> Exit/origin. Down uses same reverse connection.
            sender,receiver=roles if p["direction"]=="up" else roles[::-1]
            order=roles # gateway Listen first for QUIC; origin must start first for SOCKS
            if mode in ("client","stock"):order=("o","g")
            for r in order:
                action="send" if r==sender else "receive"
                addr=G6 if r=="g" else E6;peer=E6 if r=="g" else G6
                if p.get("path")=="origin":
                    aa,bb=(EO4,O4) if p.get("origin_family")==4 else (EO6,O6)
                    addr,peer=(aa,bb) if r=="e" else (bb,aa)
                opts=["--action",action,"--out",str(path),"--start",str(start),"--flows",str(p["flows"]),"--size",str(p["size"]),"--pps",str(p["pps"]),"--pacing",p["mode"],"--seed",str(p["seed"]),"--warm",str(p["warmup_s"]),"--marked",str(p["marked_s"]),"--drain",str(p["drain_s"]),"--origin",f"{O4}:30000"]
                if mode in ("raw","outer","quic"):
                    port=24443 if mode=="quic" else 31000
                    args=[*self.ns(r),self.bins/"hytr-load","--mode",mode,"--role","gateway" if r=="g" else "exit","--local",(f"[{addr}]:{port}" if ":" in addr else f"{addr}:{port}"),"--peer",(f"[{peer}]:{port}" if ":" in peer else f"{peer}:{port}"),"--keys",self.keys,*opts]
                    if p.get("qlog"):args=[*self.ns(r),"env",f"QLOGDIR={path}/qlog",*args[len(self.ns(r)):]]
                    if r=="o" and not self.smoke:args=["taskset","-c",",".join(map(str,self.cpus[4:])),*args]
                    proc=self.spawn(args,path/(r+".log"),role=r)
                elif r=="g":
                    args=[*self.enter("g"),self.bins/"hytr-load","--mode","client","--socks","127.0.0.1:"+("18080" if mode=="stock" else "1080"),*opts]
                    if mode=="client":args+=["--secret","/run/hytr-link-config/socks"]
                    # Generator not included in data-plane cgroup.
                    if not self.smoke:args=["taskset","-c",",".join(map(str,self.cpus[4:])),*args]
                    proc=self.spawn(args,path/(r+".log"))
                else:
                    args=[*self.ns(r),self.bins/"hytr-load","--mode","origin","--peer",f"{EO4}:1",*opts]
                    if not self.smoke:args=["taskset","-c",",".join(map(str,self.cpus[4:])),*args]
                    proc=self.spawn(args,path/(r+".log"))
                procs.append(proc)
            for pr in procs:
                if pr.wait(timeout=p["warmup_s"]+p["marked_s"]+p["drain_s"]+15):fail("workload failure; preserve position "+str(path))
        finally:
            for pr in procs:self.stop(pr)
            for cap in captures:self.stop(cap,signal.SIGINT)
            sampler_stop.set()
            if sampler:sampler.join(timeout=3)
            self.snapshot(path/"after.json")
            if p["rtt_ms"]:self.clear_impair()
        summary=summarize(path,p,mode in ("outer","quic"),7);record(path/"summary.json",summary)
        print(block,path.name,json.dumps({k:summary[k] for k in ("planned","logical_accepted","unique_rx","loss_pct","errors")}),flush=True)
        if summary["errors"].get("corrupt_or_invalid_rx") or summary["rx_not_accepted"]:fail("integrity error")
        if summary["accepted_shortfall_pct"]>1:fail("actual offer below required tolerance; not PASS")
        if not self.smoke:
            from evidence import summarize_evidence
            ev=summarize_evidence(path)
            if not ev["capture_valid"]:fail("capture invalid; preserve evidence "+str(path))
            summary["boundaries"]=ev
        if block=="U0" and summary["missing"] and not p.get("loss_control"):fail("raw control has loss, isolate path/host before U1")
        return summary
    def start_pair(self,mode):
        for r,role in (("g","gateway"),("e","exit")):
            cmd=[*self.ns(r),"unshare","--mount","--propagation","private","bash",D/"node.sh",role,self.names[r],self.bins,self.keys,self.shared,mode]
            self.mounts[r]=self.spawn(cmd,self.out/(role+"-runtime.log"),role=r)
            if r=="g":self.wait_state(r,"DOWN",12)
    def status(self,r):
        return json.loads(run(*self.enter(r),self.bins/"hytr-link","status",timeout=10))
    def wait_state(self,r,state,timeout,generation=None):
        deadline=time.monotonic()+timeout
        last=None
        while time.monotonic()<deadline:
            if self.mounts[r].poll() is not None:
                log=self.out/(("gateway" if r=="g" else "exit")+"-runtime.log")
                fail("node exited: "+r+"\n"+log.read_text()[-4000:])
            try:
                last=self.status(r)
                if state=="READY":
                    if last["session"]=="ESTABLISHED" and last["admission"]=="READY" and (generation is None or last["generation"]>generation):return last
                elif last["session"]==state:return last
            except subprocess.SubprocessError:pass
            time.sleep(.25)
        fail(f"{r}: required {state} not reached: {last}")
    def stop_pair(self):
        for r in ("e","g"):
            if r in self.mounts:
                self.stop(self.mounts[r],timeout=10)
        self.mounts={}
    def pair_smoke(self):
        # No user sockets/data. Actual public Go binary, root guard/receipt,
        # mTLS reverse IPv6, PHM, disconnect/reconnect, resource snapshots.
        self.start_pair("ordinary4")
        a=self.wait_state("g","READY",20);b=self.wait_state("e","READY",20)
        print("IPv6 actual guarded pair ESTABLISHED READY",flush=True)
        print(run(*self.enter("g"),"python3",D/"phm_probe.py",timeout=10),flush=True)
        self.snapshot(self.out/"pair-before.json")
        # Drop only fixture link. Wait for old generation to close, then restore.
        run("ip","-n",self.names["e"],"link","set","under","down")
        self.wait_state("g","DOWN",35)
        self.snapshot(self.out/"pair-down.json")
        t=time.monotonic()
        run("ip","-n",self.names["e"],"link","set","under","up")
        current=json.loads(run("ip","-n",self.names["e"],"-j","addr","show","dev","under"))
        if not any(x.get("local")==E6 for it in current for x in it.get("addr_info",[])):
            run("ip","-n",self.names["e"],"addr","add",E6+"/64","dev","under","nodad")
        c=self.wait_state("g","READY",125,a["generation"]);d=self.wait_state("e","READY",125,b["generation"])
        print(run(*self.enter("g"),"python3",D/"phm_probe.py",timeout=10),flush=True)
        self.snapshot(self.out/"pair-recovered.json")
        # Check no user operations or datagrams were sent in this P1 subsection.
        for value in (c,d):
            ctr=value["counters"]
            if any(ctr.get(k,0) for k in ("tcp_user_tx_bytes","tcp_user_rx_bytes","udp_user_tx_packets","udp_user_rx_packets","udp_assoc_active","tcp_active")):fail("unexpected user activity")
        record(self.out/"pair-result.json",{"status":"PASS","scope":"IPv6 actual pair/PHM/reconnect without user data, partial P1","mtu":self.a.mtu,"recovery_s":time.monotonic()-t,"gateway_old":a["generation"],"gateway_new":c["generation"],"exit_old":b["generation"],"exit_new":d["generation"]})
        self.stop_pair()
    def review(self,phase):
        # Qualification uses review barriers with evidence; no simulated PASS.
        # This version stops after each stage. The manifest is not a bypass for
        # P1: U2/U3 require implemented full P1 suite and proof, currently absent.
        record(self.out/(phase+"-awaiting-review.json"),{"stage":phase,"status":"INCONCLUSIVE","reason":"boundary attribution / required targeted scenarios and independent review remain due"})
    def execute(self):
        self.create()
        ps=positions()
        if self.smoke:
            ps=[dict(ps[0],name="fixture",pps=1000,flows=1,warmup_s=1,marked_s=2,drain_s=1)]
        else:
            # Independent capacity check with actual raw bytes; peak+overhead.
            capacity=dict(ps[0],name="ceiling",size=1200,pps=60000,flows=8,warmup_s=1,marked_s=3,drain_s=2)
            self.trial("U0",capacity,"raw")
        for phase,mode in [("U0","raw" if self.smoke else "outer"),("U1","quic")]:
            self.stage_start=time.monotonic()
            for p in ps:self.trial(phase,p,mode)
            if phase=="U0":
                # Matching outer-sized packet lengths, logical grouping.
                for p in ps:self.trial(phase,p,"outer") if self.smoke else None
        self.review("U1")
        if self.smoke:
            self.stage_start=time.monotonic()
            self.pair_smoke()
        # No user-plane traffic: this implementation cannot establish full P1.
        # Never launch U2/U3 based on raw or component success.
        record(self.out/"result.json",{"status":"INCONCLUSIVE","smoke":self.smoke,"blocked":"full P1 and additional §11.3 discriminators/actual attribution pending; U2/U3 NOT RUN"})
def main():
    p=argparse.ArgumentParser();p.add_argument("--bins",required=True,type=pathlib.Path);p.add_argument("--out",required=True,type=pathlib.Path);p.add_argument("--cgroup-root");p.add_argument("--mtu",type=int,choices=[1280,1500],default=1280);p.add_argument("--probe",action="store_true");p.add_argument("--smoke",action="store_true");a=p.parse_args()
    a.bins=a.bins.resolve();a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=False)
    if os.environ.get("HYTR_LINK_DISPOSABLE")!="YES":fail("requires explicit disposable test host, never owner VPS")
    caps=setup_probe(a.out,a.bins,a.cgroup_root)
    if a.probe:print(json.dumps(caps,indent=2));return
    if os.geteuid()!=0:fail("root only for disposable namespaces, not product")
    if caps["issues"] and not a.smoke:record(a.out/"result.json",{"status":"INCONCLUSIVE","stage":"Setup","issues":caps["issues"]});return
    s=Stand(a,a.bins,a.out,a.smoke)
    try:s.execute()
    except Exception as e:record(a.out/"result.json",{"status":"INCONCLUSIVE","reason":str(e)});raise
    finally:s.close()
if __name__=="__main__":
    main()
