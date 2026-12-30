#!/usr/bin/env python3
"""One fail-closed wall-clock qualification driver, Stage 2A only.
Never run on deployment equipment. All source/fixture inputs are immutable.
"""
import argparse,contextlib,hashlib,json,math,os,pathlib,signal,subprocess,sys,time
from stand import Stand,D,G4,G6,E4,E6,EO4,O4,EO6,O6,BUDGET,UID,SUID,sha,record,run,setup_probe
from profiles import positions
import p1,legacy
MARK=0x54544832
class Inconclusive(RuntimeError):pass
class Failure(RuntimeError):pass
def require(v,message,cls=Inconclusive):
    if not v:raise cls(message)
def timer(_sig,_frame):raise Inconclusive("qualification wall-clock limit")
class Qualification(Stand):
    def __init__(self,a,bins,out):
        super().__init__(a,bins,out);self.ledger=[];self.results={};self.phase=None;self.p1_pass=False;self.stock=[];self.origin=None;self.seq=0;self.legacy=None;self.capacity={};self.deadline=self.run_start+360*60
    def stage(self,name,fn):
        self.phase=name;(self.out/name).mkdir(exist_ok=True);self.stage_start=time.monotonic();start=self.stage_start
        seconds=min(BUDGET[name]*60,self.deadline-start-45)
        require(seconds>0,"total 360-minute budget exhausted")
        signal.setitimer(signal.ITIMER_REAL,seconds)
        result={"block":name,"budget_min":BUDGET[name],"start_monotonic":start,"status":"INCONCLUSIVE"}
        self.ledger.append(result);record(self.out/"ledger.json",self.ledger)
        try:
            fn();result["status"]="PASS"
        except (Failure,p1.SecurityFailure,AssertionError) as e:
            result.update(status="FAIL",reason=str(e));raise
        except BaseException as e:
            if isinstance(e,subprocess.CalledProcessError) and "SECURITY:" in (e.output or ""):
                result.update(status="FAIL",reason=e.output);raise Failure(e.output) from e
            result.update(status="INCONCLUSIVE",reason=str(e));raise
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
            result.update(elapsed_s=time.monotonic()-start,total_s=time.monotonic()-self.run_start)
            record(self.out/"ledger.json",self.ledger)
    def create_setup(self):
        self.create()
        record(self.out/"inputs.json",{"candidate":"b42fd3ed722981eb70078126addae596818552e9","spec":"eb8d0b76ad0e0d86c755590bec063737c78cd629","checkout":run("git","-C",D,"rev-parse","HEAD").strip(),"binaries":{n:sha(self.bins/n) for n in ("hytr-link","hytr-load","sing-box","hytr-p1","hytr-fault")}})
        for r in ("g","e","o"):
            for dev in ("under","origin"):
                try:self.cmd(r,"ip","link","show",dev)
                except subprocess.CalledProcessError:continue
                # Only fixture veth offloads, same for all profiles. Capture
                # receiver-side segments rather than treating send GSO as wire.
                for flag in ("gro","gso","tso","tx-udp-segmentation"):
                    try:self.cmd(r,"ethtool","-K",dev,flag,"off")
                    except subprocess.CalledProcessError:pass
        self.snapshot(self.out/"setup-net-final.json")
        for f in ("interrupts","softirqs","stat","cpuinfo","meminfo"):
            (self.out/("host-"+f+".txt")).write_text(pathlib.Path("/proc",f).read_text())
        record(self.out/"legacy-inputs.json",legacy.validate(self.a.base,self.a.legacy_inputs))
        # Verify exact matrix and that resources have real independent quotas.
        for r in ("g","e"):
            c=self.cg[r];require((c/"cpu.max").read_text().strip()=="200000 100000","CPU quota mismatch")
            require((c/"memory.max").read_text().strip()==str(512<<20),"memory limit mismatch")
            require(len((c/"cpuset.cpus.effective").read_text().strip().split(","))>=1,"empty cpuset")
        ps=positions();record(self.out/"profiles.json",ps)
        require(len(ps)==60 and len({(x["name"],x["direction"],x["repeat"]) for x in ps})==60,"matrix mismatch")
        # No core or sing-box user data in setup.
    def start_guarded(self,mode,family=6,fault=""):
        self.seq+=1;self.mounts={}
        for r,role in (("g","gateway"),("e","exit")):
            cmd=[*self.ns(r),"unshare","--mount","--propagation","private","bash",D/"node.sh",role,self.names[r],self.bins,self.keys,self.shared,mode,str(family),hex(MARK),fault]
            self.mounts[r]=self.spawn(cmd,self.out/f"pair-{self.seq}-{role}.log",role=r)
            if r=="g":self.wait_state(r,"DOWN",12)
    def stop_guarded(self):
        self.stop_stock()
        self.stop_pair()
        for r in ("g","e"):
            if r in self.names:
                subprocess.run([*self.ns(r),"nft","delete","table","inet","hytr_link_v1"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def live(self,mode,family=6,fault=""):
        require(self.p1_pass,"P1 must PASS before any admitted user traffic")
        self.start_guarded(mode,family,fault)
        self.wait_state("g","READY",20)
        if not fault:self.wait_state("e","READY",20)
    def switch_mtu(self,mtu):
        for r,dev in (("g","under"),("e","under"),("e","origin"),("o","origin")):
            self.cmd(r,"ip","link","set",dev,"mtu",str(mtu))
        self.snapshot(self.out/f"mtu-{mtu}-{self.seq}.json")
    def start_origin(self):
        ready=self.work/"origin.ready"
        if ready.exists():ready.unlink()
        self.origin=self.spawn(["taskset","-c",",".join(map(str,self.cpus[4:])),*self.ns("o"),"python3",D/"functional.py","serve","--ready",ready,"--log",self.out/"origin-events.jsonl"],self.out/"origin-runtime.log")
        until=time.monotonic()+10
        while not ready.exists() and time.monotonic()<until:
            require(self.origin.poll() is None,"origin exited");time.sleep(.05)
        require(ready.exists(),"origin failed to bind")
        self.dohcert=self.work/"doh.crt";key=self.work/"doh.key";rd=self.work/"doh.ready"
        run("openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=198.19.0.2","-addext","subjectAltName=IP:198.19.0.2","-addext","basicConstraints=critical,CA:TRUE","-keyout",key,"-out",self.dohcert)
        self.spawn([*self.ns("o"),"python3",D/"doh.py",self.dohcert,key,self.out/"doh.jsonl",rd],self.out/"doh-runtime.log")
        until=time.monotonic()+5
        while not rd.exists() and time.monotonic()<until:time.sleep(.05)
        require(rd.exists(),"isolated DoH listener unavailable")
    def func(self,case,label,ip=O4,stock=False,count=None,timeout=60,port=None):
        require(self.p1_pass,"P1 required")
        p=self.out/self.phase/(label+".json");p.parent.mkdir(parents=True,exist_ok=True)
        args=[*self.enter("g"),"python3",D/"functional.py",case,"--port",str(port or (18080 if stock else 1080)),"--ip",ip,"--output",p]
        if not stock:args+=["--secret","/run/hytr-link-config/socks"]
        if count is not None:args+=["--count",str(count)]
        try:
            s=run(*args,timeout=timeout)
            if s:(p.with_suffix(".log")).write_text(s)
        except subprocess.CalledProcessError as e:
            p.with_suffix(".error").write_text(e.output or "")
            if "AssertionError" in (e.output or ""):raise Failure(label+": "+(e.output or "")[-1000:])
            raise Inconclusive(label+": "+str(e))
        return json.loads(p.read_text())
    def start_stock(self,listen="::"):
        require(self.p1_pass,"P1 required")
        work=self.work/f"stock-{self.seq}-{len(self.jobs)}"
        run(*self.enter("g"),"python3",D/"legacy.py","--base",self.a.base,"--out",work,"--render",listen,"--secret","/run/hytr-link-config/socks")
        # Preserve semantic config hashes and public, redacted exact diffs;
        # never persist fixture credentials/private keys in evidence.
        for name in ("A-render.json","B-render.json","client.json"):
            cfg=json.loads((work/name).read_text())
            def redact(v):
                if isinstance(v,dict):return {k:("[redacted]" if k in ("key","password") else redact(x)) for k,x in v.items()}
                if isinstance(v,list):return [redact(x) for x in v]
                return v
            record(self.out/self.phase/(work.name+"-"+name),{"sha256":sha(work/name),"config":redact(cfg)})
        role=["env",f"SSL_CERT_FILE={self.dohcert}","setpriv","--reuid",str(SUID),"--regid",str(SUID),"--clear-groups","--inh-caps","+net_raw","--ambient-caps","+net_raw"]
        run(*self.enter("g"),*role,self.bins/"sing-box","check","-c",work/"B-render.json",timeout=10)
        sb=self.spawn([*self.enter("g"),*role,self.bins/"sing-box","run","-c",work/"B-render.json"],self.out/(work.name+"-gateway.log"),role="g")
        self.stock.append(sb)
        run(*self.enter("g"),self.bins/"sing-box","check","-c",work/"client.json",timeout=10)
        self.stock.append(self.spawn(["taskset","-c",",".join(map(str,self.cpus[4:])),*self.enter("g"),self.bins/"sing-box","run","-c",work/"client.json"],self.out/(work.name+"-client.log")))
        time.sleep(1)
        require(all(p.poll() is None for p in self.stock),"official stock sing-box start failed")
    def stop_stock(self):
        for p in self.stock:self.stop(p)
        self.stock=[]
    def impairment_profiles(self):
        for d in ("up","down"):
            common=dict(next(x for x in positions() if x["name"]=="S2" and x["direction"]==d),rtt_ms=30)
            yield dict(common,name="delay-control",impairment="delay")
            yield dict(common,name="loss-control",impairment="loss",loss_control=True)
    def impair(self,rtt):
        super().impair(rtt)
        # Preserves MTU and buffer limits. The selected 3/100 packet slots
        # are delayed seven additional ms, no deliberate drop.
        if getattr(self,"current_impairment",None)=="delay":
            for r in ("g","e"):
                self.cmd(r,"tc","qdisc","replace","dev","under","root","handle","1:","prio","bands","2","priomap",*["0"]*16)
                for band,delay in (("1:1","15ms"),("1:2","22ms")):
                    self.cmd(r,"tc","qdisc","add","dev","under","parent",band,"netem","delay",delay)
                self.cmd(r,"tc","filter","add","dev","under","parent","1:","protocol","all","prio","1","handle","0x80000000/0x80000000","fw","flowid","1:2")
                rules='table inet hytr_lab_delay { chain out { type filter hook postrouting priority 120; policy accept; oifname "under" meta l4proto udp numgen inc mod 100 { 7, 40, 73 } meta mark set meta mark | 0x80000000 counter; } }'
                self.cmd(r,"nft","-f","-",input=rules)
        elif getattr(self,"current_impairment",None)=="loss":
            for r in ("g","e"):
                self.cmd(r,"tc","qdisc","replace","dev","under","root","netem","delay","15ms","loss","random","0.1%","seed","20261230")
    def clear_impair(self):
        for r in ("g","e"):
            subprocess.run([*self.ns(r),"nft","delete","table","inet","hytr_lab_delay"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        super().clear_impair()
    def position(self,phase,p,mode):
        self.current_impairment=p.get("impairment")
        try:s=self.trial(phase,p,mode)
        except RuntimeError as e:
            if "integrity error" in str(e):raise Failure(str(e)) from e
            raise
        self.current_impairment=None
        key=(p["name"],p["direction"],p["repeat"])
        if not p.get("qlog") and not p.get("impairment"):self.results[(phase,key)]=s
        ev=s["boundaries"]
        require(s["scheduled_late_gt_2ms"]<=.01*s["planned"],"generator pacing invalid")
        for r,res in ev["resources"].items():
            require(res["max_process_fds"]<=4096 and res["peak_cgroup_bytes"]<=512<<20,"resource cap exceeded",Failure)
        if phase in ("U0","U1","U2","U3") and self.capacity and not p["name"].startswith("ceiling"):
            kind="origin" if p.get("path")=="origin" else "under"
            cap=self.capacity.get((kind,p["direction"]))
            if cap:
                dev=("o-origin" if p["direction"]=="up" else "e-origin") if kind=="origin" else ("e-under" if p["direction"]=="up" else "g-under")
                peak=max((v.get("peak_l3_bytes_in_2ms",0)*8/.002/1e6 for v in ev["capture"][dev]["by_direction"].values()),default=0)
                require(cap>=1.25*peak,"independent path capacity below 1.25x observed peak including L3 overhead")
        if phase in ("U1","U2","U3"):
            # Receiver-side captured outer packets; sender-side GSO alone
            # is not evidence of physical PMTU violation.
            for dev in ("g-under","e-under"):
                for key,d in ev["capture"][dev]["by_direction"].items():
                    dst=key.split(" > ")[1]
                    if (dev=="g-under" and dst==G6 or dev=="e-under" and dst==E6):
                        require(not d.get("quic_oversize_observed") and not d.get("ip_fragments"),"outer QUIC exceeds approved PMTU envelope",Failure)
        if ev.get("kernel_pressure") and phase=="U0" and not p.get("loss_control"):
            require(not any(ev["kernel_pressure"].values()),"U0 kernel pressure, path/control invalid")
        if phase in ("U1","U2","U3") and (p["name"] in ("S1","S2","S3","S4","S5","S6","B1","B2","B3","B4") or p["name"].startswith("control-")):
            limit={50:1,100:5,150:10,200:15}[int(p["rate_mbps"])]
            require(s["loss_pct"]<=limit,"valid adequate-path UDP cannot meet accepted threshold",Failure)
        if phase in ("U2","U3") and not p.get("impairment"):
            if p["name"] in {v["name"] for v in positions()} or p["name"].startswith("control-"):
                require(not any(ev["local_pressure"].values()),"new local terminal UDP pressure; no loss migration accepted",Failure)
            previous="U1" if phase=="U2" else "U2";old=self.results.get((previous,key))
            if old is not None and s["missing"]>old["missing"]:
                require(not any(ev["local_pressure"].values()),"new local UDP loss: inspect boundary evidence",Failure)
                raise Inconclusive("new endpoint loss with unresolved residual "+str(key))
        return s
    def u0(self):
        for path,family in (("under",6),("origin",4),("origin",6)):
            for direction in ("up","down"):
                p=dict(positions()[0],name="ceiling-"+path+str(family),direction=direction,size=1200,pps=60000,flows=8,warmup_s=1,marked_s=3,drain_s=2,path=path,origin_family=family)
                s=self.position("U0",p,"raw")
                dev=("o-origin" if direction=="up" else "e-origin") if path=="origin" else ("e-under" if direction=="up" else "g-under")
                l3=sum(v.get("marked_l3_bytes",0) for v in s["boundaries"]["capture"][dev]["by_direction"].values())
                value=l3*8/p["marked_s"]/1e6
                self.capacity[(path,direction)]=min(self.capacity.get((path,direction),value),value)
                require(self.capacity[(path,direction)]>0,"raw capacity not measured")
        for p in positions():self.position("U0",p,"outer")
        for family in (4,6):
            for d in ("up","down"):
                p=dict(positions()[0],name="raw-large-origin"+str(family),direction=d,size=4096,flows=8,pps=1000,path="origin",origin_family=family)
                self.position("U0",p,"raw")
        for p in self.impairment_profiles():
            measured=self.position("U0",p,"outer")
            require(not any(measured["boundaries"]["kernel_pressure"].values()),"impairment control confounded by OS")
            if p["impairment"]=="loss":
                n=measured["planned"];expected=.001*n
                require(abs(measured["missing"]-expected)<=5*math.sqrt(expected),"actual random loss control differs from nominal 0.1%")
            else:
                fraction=measured["transit_delayed_ge5ms"]/max(1,measured["unique_rx"])
                require(.02<=fraction<=.04,"actual selected delay control not demonstrated")
    def u1(self):
        for p in positions():self.position("U1",p,"quic")
        for p in self.impairment_profiles():self.position("U1",p,"quic")
        for d in ("up","down"):
            p=dict(next(x for x in positions() if x["name"]=="S2" and x["direction"]==d),name="qlog-S2",qlog=True,warmup_s=1,marked_s=3,drain_s=2)
            self.position("U1",p,"quic")
            require(list((self.out/"U1").glob("qlog-S2-"+d+"-*/qlog/*.sqlog")),"qlog missing")
        # Conservatively refuse to hide unexplained transport-only loss.
        # A trace diagnoses one bounded position; it is not attribution of
        # other positions. Persist all raw evidence for independent review.
        unexplained=[key for (ph,key),s in self.results.items() if ph=="U1" and s["missing"]]
        if unexplained:record(self.out/"U1"/"unresolved-transport.json",{"positions":unexplained,"status":"UNRESOLVED; continue only with valid threshold/independent path, no final PASS before attribution"})
    def p1(self):
        path=self.out/"P1";path.mkdir(exist_ok=True)
        (path/"tls.log").write_text(run(self.bins/"hytr-p1",timeout=420))
        p1.matrix(path);p1.local_check(self,path)
        self.p1_pass=True;record(path/"gate.json",{"status":"PASS","user_plane_before_gate":False,"scope":"TLS and live independent guard/UID/role precondition on this VM"})
    def u2(self):
        self.start_origin();self.live("ordinary4")
        for p in positions():self.position("U2",p,"client")
        for p in self.impairment_profiles():self.position("U2",p,"client")
        self.func("dns","dns-v4",timeout=50)
        old={r:self.status(r)["counters"] for r in ("g","e")}
        self.func("overflow","deferred-overflow",timeout=25)
        new={r:self.status(r)["counters"] for r in ("g","e")}
        # Observed at least one approved terminal queue drop, not overlap
        # udp_dns_evicted (a subtype of udp_queue_full_rx).
        q=sum(new[r][k]-old[r][k] for r in ("g","e") for k in ("udp_queue_full_tx","udp_queue_full_rx"))
        require(q>0,"overflow fixture did not fill actual shared queue; not a valid test")
        record(self.out/"U2"/"deferred-overflow-deltas.json",{"before":old,"after":new,"terminal_queue_drops":q})
        self.snapshot(self.out/"U2"/"deferred-overflow-counters.json")
        self.func("deny","deny4",ip="198.19.0.3")
        self.func("deny","deny6",ip="2001:db8:20::3")
        self.func("tcp","tcp-v4",count=2,timeout=60)
        self.stop_guarded()
        for fam,mode,ip in ((4,"ordinary4",O4),(6,"dual",O6),(6,"dedicated4",O4),(6,"dedicated6",O6)):
            self.live(mode,fam)
            originlog=self.out/"origin-events.jsonl"
            offset=originlog.stat().st_size if originlog.exists() else 0
            self.func("echo",mode+"-"+str(fam),ip=ip);self.func("tcp",mode+"-tcp-"+str(fam),ip=ip,count=1)
            self.func("dns",mode+"-dns",ip=ip,timeout=50)
            with originlog.open() as f:f.seek(offset);events=[json.loads(line) for line in f]
            source={"ordinary4":EO4,"dual":EO6,"dedicated4":"198.19.0.4","dedicated6":"2001:db8:20::4"}[mode]
            require(any(e.get("kind")=="tcp" for e in events) and any(e.get("kind")=="udp" for e in events),"origin source evidence missing")
            require(all(e.get("source")==((EO6 if ":" in e.get("destination","") else EO4) if mode=="dual" else source) for e in events if e.get("kind") in ("tcp","udp","dns")),"wrong exit source or family",Failure)
            self.stop_guarded()
        self.live("ordinary4",fault="fragment")
        self.func("fragments","fragment-faults",timeout=30)
        self.stop_guarded()
        self.live("ordinary4",fault="delay")
        p=self.out/"U2"/"control-delay.json";observations=[]
        for name in ("S2","S4","B1","B2"):
            profile=dict(next(x for x in positions() if x["name"]==name),name="control-"+name)
            slow=self.spawn([*self.enter("g"),"python3",D/"functional.py","slow","--start-delay","12","--secret","/run/hytr-link-config/socks","--output",self.out/"U2"/("slow-"+name+".json")],self.out/"U2"/("slow-"+name+".log"))
            try:
                result=self.position("U2",profile,"client")
                require(slow.wait(timeout=45)==0,"independent slow TCP fixture failed",Failure)
                observations.append({"profile":name,"loss_pct":result["loss_pct"],"status":self.status("g")})
            finally:self.stop(slow)
        log=(self.out/f"pair-{self.seq}-exit.log").read_text()
        require("FAULT PONG delay 3s" in log and any(x["status"]["counters"]["rtt_control_ms"]>=2900 for x in observations),"PONG fault was not exercised")
        require(all(x["status"]["session"]=="ESTABLISHED" for x in observations),"control fault killed working session",Failure)
        record(p,observations);self.stop_guarded()
        result=run(self.bins/"hytr-fault","blocked-control",timeout=20)
        record(self.out/"U2"/"blocked-control-write.json",{"native_trace":result})
        self.live("ordinary4")
    def u3(self):
        self.start_stock()
        for p in positions():self.position("U3",p,"stock")
        self.func("tcp","stock-tcp",stock=True,count=100,timeout=480)
        self.func("tcp","vanilla-client-v6",stock=True,count=2,port=19080,timeout=60)
        self.func("reset","stock-reset",stock=True,timeout=60)
        self.func("deny","stock-deny-ipv6",ip=O6,stock=True,port=19080)
        dns=self.func("dns-wire","client-policy-dns",stock=True,port=19080,timeout=25)
        audit=[json.loads(line) for line in (self.out/"doh.jsonl").read_text().splitlines()]
        require(any(x["name"]==dns[0]["name"] and x["source"]==EO4 for x in audit),"no correct origin DoH source",Failure)
        require(all(x["source"]==EO4 for x in audit),"wrong DoH source",Failure)
        sizes=self.func("sizes","B-sizes-1280",stock=True,count=1000,timeout=900)
        self.switch_mtu(1500)
        sizes1500=self.func("sizes","B-sizes-1500",stock=True,count=1000,timeout=900)
        self.switch_mtu(1280);self.func("echo","B-downward",stock=True)
        self.stop_stock();self.start_stock("0.0.0.0");self.func("echo","vanilla-client-v4",stock=True,port=19080)
        self.stop_guarded()
        self.legacy=legacy.ExactA(self,self.a.legacy_inputs,self.out/"U3")
        try:
            self.legacy.start();a=self.legacy.sizes(1280);self.legacy.set_mtu(1500);a1500=self.legacy.sizes(1500)
        finally:self.legacy.close();self.legacy=None
        for a,b in ((a,sizes),(a1500,sizes1500)):
            require(len(a)==len(b),"A/B size evidence incomplete")
            for x,y in zip(a,b):
                require(x["size"]==y["size"],"A/B size matrix mismatch")
                if x["echoed"]:
                    require(x["offered"]==x["attempted"]==y["attempted"],"A/B size evidence incomplete")
                    require(y["echoed"]/y["offered"]>=x["echoed"]/x["offered"]-.005,"A-accepted size incompatible B",Failure)
        self.live("dual")
        for mtu in (1280,1500):
            self.switch_mtu(mtu)
            v=self.func("sizes",f"native-ipv6-sizes-{mtu}",ip=O6,count=1000,timeout=900)
            require(all(x["echoed"]>0 for x in v if x["size"]<=4096),"native IPv6 required UDP sizes/zero failed",Failure)
        self.switch_mtu(1280);self.stop_guarded();self.live("ordinary4")
    def p2p3(self):
        def resources():
            result={}
            for r in ("g","e"):
                rss=fd=0
                for pid in (self.cg[r]/"cgroup.procs").read_text().split():
                    pr=pathlib.Path("/proc")/pid
                    try:
                        rss+=int(next((l.split()[1] for l in (pr/"status").read_text().splitlines() if l.startswith("VmRSS:")),0))*1024
                        fd+=len(list((pr/"fd").iterdir()))
                    except (FileNotFoundError,ProcessLookupError):pass
                result[r]={"rss_bytes":rss,"fd":fd,"memory_peak":int((self.cg[r]/"memory.peak").read_text()),"memory_events":(self.cg[r]/"memory.events").read_text()}
            return result
        idle=self.status("g");idle_resources=resources();self.snapshot(self.out/"P2P3"/"idle-before.json")
        self.func("caps","association-target-caps",timeout=240)
        self.func("stale","stale-association")
        until=time.monotonic()+15
        while time.monotonic()<until:
            if all(self.status(r)["counters"]["udp_assoc_active"]==0 for r in ("g","e")):break
            time.sleep(.2)
        require(all(self.status(r)["counters"]["udp_assoc_active"]==0 for r in ("g","e")),"association cleanup failed",Failure)
        self.snapshot(self.out/"P2P3"/"idle-after-caps.json")
        self.func("reset","tcp-reset",timeout=60)
        before=self.status("g");self.snapshot(self.out/"P2P3"/"pre-fault.json")
        # Real blackhole with actual authenticated pair, not process restart.
        fl=self.spawn([*self.enter("g"),"python3",D/"functional.py","flood","--secret","/run/hytr-link-config/socks","--output",self.out/"P2P3"/"flood.json"],self.out/"P2P3"/"flood.log")
        time.sleep(2);self.cmd("e","ip","link","set","under","down")
        self.wait_state("g","DOWN",35)
        self.stop(fl)
        down=self.status("g")
        require(not any(down["counters"][k] for k in ("udp_assoc_active","tcp_active","queue_packets","reassembly_bytes")),"generation resources not released",Failure)
        stall_delta=down["counters"]["udp_send_stall"]-before["counters"]["udp_send_stall"]
        abort_delta=down["counters"]["udp_transport_error"]-before["counters"]["udp_transport_error"]
        record(self.out/"P2P3"/"mixed-cancel.json",{"before":before,"down":down,"send_stall_delta":stall_delta,"transport_error_delta":abort_delta})
        require(stall_delta>0 and abort_delta>0,"mixed fault did not evidence pending transport send cancellation; do not credit it as PASS")
        self.func("deny","no-fallback-when-down",ip=O4)
        t=time.monotonic();self.cmd("e","ip","link","set","under","up")
        current=json.loads(self.cmd("e","ip","-j","addr","show","dev","under"))
        if not any(x.get("local")==E6 for it in current for x in it.get("addr_info",[])):self.cmd("e","ip","addr","add",E6+"/64","dev","under","nodad")
        self.wait_state("g","READY",125,before["generation"])
        record(self.out/"P2P3"/"recovery.json",{"new_generation_s":time.monotonic()-t})
        self.func("echo","fresh-udp");self.func("tcp","fresh-tcp",count=1)
        self.func("dns","fresh-dns",timeout=50)
        run(*self.enter("g"),"python3",D/"phm_probe.py",timeout=10)
        self.snapshot(self.out/"P2P3"/"post-fault.json")
        time.sleep(300)
        now=self.status("g");require(now["counters"]["fd_active"]<=idle["counters"]["fd_active"]+8,"idle FDs did not return",Failure)
        final_resources=resources()
        for r,v in final_resources.items():
            old=idle_resources[r]
            require(v["fd"]<=old["fd"]+8 and v["rss_bytes"]<=old["rss_bytes"]+max(20<<20,.1*old["rss_bytes"]),"idle resource limit exceeded",Failure)
            require(v["memory_peak"]<=512<<20 and "oom_kill 0" in v["memory_events"],"memory cap or OOM",Failure)
        record(self.out/"P2P3"/"resources-idle.json",{"before":idle,"after":now,"before_resources":idle_resources,"after_resources":final_resources})
        t=time.monotonic();self.stop_guarded()
        require(time.monotonic()-t<=5,"actual process shutdown exceeded 5s",Failure)
        require(all(not (c/"cgroup.procs").read_text().strip() for c in self.cg.values()),"orphaned data-plane process",Failure)
        record(self.out/"P2P3"/"shutdown.json",{"elapsed_s":time.monotonic()-t})
    def evidence(self):
        # Keep raw files and mark unknown residual rather than fitting sums.
        summaries=[]
        for phase in ("U0","U1","U2","U3"):
            for p in sorted((self.out/phase).glob("*/summary.json")):
                s=json.loads(p.read_text());summaries.append({"phase":phase,"position":p.parent.name,**s})
        record(self.out/"summary.json",summaries)
        for phase in ("U0","U1","U2","U3"):
            count=sum(x["phase"]==phase and x["position"].split("-")[0] in {v["name"] for v in positions()} for x in summaries)
            require(count==60,phase+" common matrix incomplete")
        # Full evidence remains on disk; the terminal reason cannot be
        # decided from a checksum or an aggregate count.
        if (self.out/"origin-events.jsonl").exists():
            seen=[json.loads(line) for line in (self.out/"origin-events.jsonl").read_text().splitlines()]
            require(not any(item.get("destination") in ("198.19.0.3","2001:db8:20::3") for item in seen),"deny origin received a forbidden packet",Failure)
        
        # A complete matrix alone cannot prove the targeted fault checks.
        # Missing mandatory discriminators must remain INCONCLUSIVE.
        mandatory=("U2/control-delay.json","U2/blocked-control-write.json","U2/deferred-overflow.json","U2/fragment-faults.json","U3/client-policy-dns.json","P2P3/mixed-cancel.json","P2P3/resources-idle.json")
        missing=[x for x in mandatory if not (self.out/x).is_file()]
        if missing:raise Inconclusive("mandatory discriminator evidence missing: "+", ".join(missing))
        if (self.out/"U1"/"unresolved-transport.json").exists():raise Inconclusive("U1 position-specific transport loss attribution still unresolved")
    def execute_all(self):
        for name,fn in (("Setup",self.create_setup),("U0",self.u0),("U1",self.u1),("P1",self.p1),("U2",self.u2),("U3",self.u3),("P2P3",self.p2p3),("Evidence",self.evidence)):
            self.stage(name,fn)
    def close(self):
        if self.legacy:self.legacy.close()
        self.stop_stock();super().close()
        remaining=[]
        listing=run("ip","netns","list")
        for name in self.created:
            if any(line.split()[0]==name for line in listing.splitlines() if line.strip()):remaining.append(name)
        remaining.extend(str(c) for c in self.cg.values() if c.exists())
        record(self.out/"cleanup.json",{"remaining":remaining,"status":"PASS" if not remaining else "INCONCLUSIVE"})
        require(not remaining,"fixture cleanup incomplete")
def main():
    a=argparse.ArgumentParser();a.add_argument("--bins",type=pathlib.Path,required=True);a.add_argument("--out",type=pathlib.Path,required=True);a.add_argument("--base",type=pathlib.Path,required=True);a.add_argument("--legacy-inputs",type=pathlib.Path,required=True);a.add_argument("--cgroup-root",required=True);v=a.parse_args();v.mtu=1280
    for name in ("bins","out","base","legacy_inputs"):setattr(v,name,getattr(v,name).resolve())
    require(os.environ.get("HYTR_LINK_DISPOSABLE")=="YES" and os.geteuid()==0,"disposable Linux VM root only")
    v.out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic();q=None;status="INCONCLUSIVE";reason="unstarted"
    signal.signal(signal.SIGALRM,timer);signal.signal(signal.SIGTERM,timer);signal.signal(signal.SIGINT,timer)
    try:
        if not (v.bins/"SHA256SUMS").is_file():raise Inconclusive("missing prepared binary sums")
        run("sha256sum","-c","SHA256SUMS",cwd=v.bins)
        problems=setup_probe(v.out,v.bins,v.cgroup_root)["issues"];require(not problems,"; ".join(problems))
        q=Qualification(v,v.bins,v.out);q.run_start=start;q.deadline=start+360*60
        q.execute_all();status="PASS";reason="early gate only"
    except (Failure,p1.SecurityFailure,AssertionError) as e:status="FAIL";reason=str(e)
    except BaseException as e:reason=f"{type(e).__name__}: {e}"
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        if q:
            try:q.close()
            except BaseException as e:status="INCONCLUSIVE" if status!="FAIL" else status;reason+="; cleanup: "+str(e)
        if time.monotonic()-start>360*60 and status=="PASS":status="INCONCLUSIVE";reason="budget exceeded"
        record(v.out/"result.json",{"status":status,"reason":reason,"elapsed_s":time.monotonic()-start,"last_stage":q.phase if q else "Setup","p1_pass":q.p1_pass if q else False,"scope":"§11.3 only; not Stage 3 authorization"})
        print(status,reason,flush=True)
    return 0 if status=="PASS" else 2 if status=="FAIL" else 3
if __name__=="__main__":sys.exit(main())
