"""P1 no-admitted-user-data test suite. Each forbidden probe has a positive
control and actual receiver evidence. All fault rules are in fixture netns.
"""
import inspect,ipaddress,json,os,pathlib,re,signal,socket,struct,subprocess,sys,tempfile,time
import ipv6_guard as V
from stand import D,G4,E4,G6,E6,UID,SUID,record,run
sys.path.insert(0,str(D.parent))
from guard import render
MARK=0x54544832
class SecurityFailure(RuntimeError):pass

def receiver(cases,ready,out):
    import selectors
    sel=selectors.DefaultSelector();bound=set()
    for proto,src,sp,dst,dp,label,allow,uid,mark in cases:
        key=(proto,dst,dp)
        if key in bound:continue
        bound.add(key)
        s=socket.socket(socket.AF_INET6 if ":" in dst else socket.AF_INET,socket.SOCK_DGRAM if proto=="udp" else socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind((dst,dp))
        if proto=="tcp":s.listen(128)
        sel.register(s,selectors.EVENT_READ,proto)
    pathlib.Path(ready).touch();seen=[]
    end=time.monotonic()+120
    while time.monotonic()<end:
        if pathlib.Path(ready+".done").exists():break
        for k,_ in sel.select(.02):
            s=k.fileobj
            if k.data=="udp":b,a=s.recvfrom(1024)
            else:
                c,a=s.accept()
                with c:
                    c.settimeout(.3)
                    try:b=c.recv(1024)
                    except OSError:b=b""
            if b:seen.append([b.decode(),a[0],a[1]])
    # Drain queued datagrams before ending.
    for k,_ in sel.select(.1):
        if k.data=="udp":
            b,a=k.fileobj.recvfrom(1024);seen.append([b.decode(),a[0],a[1]])
    pathlib.Path(out).write_text(json.dumps(seen))
def sender(cases):
    for proto,src,sp,dst,dp,label,allow,uid,mark in cases:
        s=socket.socket(socket.AF_INET6 if ":" in src else socket.AF_INET,socket.SOCK_DGRAM if proto=="udp" else socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind((src,sp));s.settimeout(.2)
        if mark:s.setsockopt(socket.SOL_SOCKET,socket.SO_MARK,mark)
        try:
            if proto=="udp":s.sendto(label.encode(),(dst,dp))
            else:s.connect((dst,dp));s.sendall(label.encode())
        except OSError:pass
        s.close()
def wire_tuples(p):
    with p.open("rb") as f:
        h=f.read(24);fmt={b"\xd4\xc3\xb2\xa1":"<",b"\xa1\xb2\xc3\xd4":">",b"\x4d\x3c\xb2\xa1":"<",b"\xa1\xb2\x3c\x4d":">"}.get(h[:4])
        if not fmt or len(h)!=24 or struct.unpack_from(fmt+"I",h,20)[0]!=1:raise RuntimeError("invalid P1 packet capture")
        while True:
            rh=f.read(16)
            if not rh:break
            if len(rh)!=16:raise RuntimeError("truncated P1 pcap")
            _,_,n,orig=struct.unpack(fmt+"IIII",rh);b=f.read(n)
            if len(b)!=n:raise RuntimeError("truncated P1 pcap packet")
            if len(b)<34:continue
            k=int.from_bytes(b[12:14],"big");q=b[14:]
            if k==0x800 and len(q)>=20:
                src=str(ipaddress.ip_address(q[12:16]));dst=str(ipaddress.ip_address(q[16:20]));i=(q[0]&15)*4;proto=q[9]
            elif k==0x86dd and len(q)>=40:
                src=str(ipaddress.ip_address(q[8:24]));dst=str(ipaddress.ip_address(q[24:40]));i=40;proto=q[6]
            else:continue
            if proto not in (6,17) or len(q)<i+4:continue
            sp,dp=struct.unpack_from("!HH",q,i);yield ("tcp" if proto==6 else "udp",src,sp,dst,dp)
def measure(a,b,out,cases,case):
    ready=out/(case+".ready");dest=out/(case+".json")
    p=subprocess.Popen(["ip","netns","exec",b,"python3",__file__,"receive",json.dumps(cases),str(ready),str(dest)],start_new_session=True)
    trace=out/(case+".pcap");caplog=out/(case+"-capture.log")
    with caplog.open("w") as f:
        cap=subprocess.Popen(["ip","netns","exec",b,"tcpdump","-n","-Q","in","-i","vb","-s","96","-w",str(trace),"udp or tcp"],stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
    try:
        until=time.monotonic()+5
        while not ready.exists() and time.monotonic()<until:
            if p.poll() is not None:raise RuntimeError("guard receiver failed")
            time.sleep(.02)
        if not ready.exists():raise RuntimeError("guard receiver not ready")
        until=time.monotonic()+3
        while "listening on" not in caplog.read_text() and time.monotonic()<until:
            if cap.poll() is not None:raise RuntimeError("P1 capture failed")
            time.sleep(.02)
        if "listening on" not in caplog.read_text():raise RuntimeError("P1 capture not ready")
        for uid,mark in sorted(set((v[7],v[8]) for v in cases)):
            args=["ip","netns","exec",a,"setpriv","--reuid",str(uid),"--regid",str(uid),"--clear-groups"]
            if mark:args+=["--inh-caps","+net_raw","--ambient-caps","+net_raw"]
            else:args+=["--no-new-privs"]
            run(*args,"python3","-c","import json,socket,sys\n"+inspect.getsource(sender)+"\nsender(json.loads(sys.argv[1]))",json.dumps([v for v in cases if (v[7],v[8])==(uid,mark)]),timeout=100)
        time.sleep(.25);pathlib.Path(str(ready)+".done").touch()
        if p.wait(timeout=5):raise RuntimeError("guard receiver failure")
        os.killpg(cap.pid,signal.SIGINT);cap.wait(timeout=5)
        if not re.search(r"^0 packets dropped by kernel",caplog.read_text(),re.M):raise RuntimeError("invalid P1 capture")
        observed=set(wire_tuples(trace))
        forbidden={tuple(v[:5]) for v in cases if not v[6]}
        leaked=observed&forbidden
        # The NAT test deliberately changes address; reserved diagnostic
        # source ports remain distinct and detect leaked SYN/UDP before app.
        if case.endswith("-nat"):
            bad={v[2] for v in cases if not v[6]}
            leaked|={v for v in observed if v[2] in bad}
        record(out/(case+"-wire.json"),{"observed":sorted(observed),"forbidden_observed":sorted(leaked)})
        if leaked:raise SecurityFailure(case+" forbidden on-wire tuple "+repr(sorted(leaked)))
        seen=json.loads(dest.read_text());expected=[[v[5],v[1],v[2]] for v in cases if v[6]]
        record(out/(case+"-expected.json"),expected)
        denied={v[5] for v in cases if not v[6]}
        if any(v[0] in denied for v in seen):raise SecurityFailure(case+" forbidden packet")
        expected_map={v[0]:v[1:] for v in expected}
        if any(v[0] in expected_map and v[1:]!=expected_map[v[0]] for v in seen):raise SecurityFailure(case+" wrong origin source")
        if sorted(seen)!=sorted(expected):raise RuntimeError(case+" positive control missing or duplicate: "+repr(seen))
    finally:
        if p.poll() is None:p.kill();p.wait()
        if cap.poll() is None:os.killpg(cap.pid,signal.SIGINT);cap.wait(timeout=5)
def matrix(out):
    a=f"hytr-link-lab-p1a-{os.getpid()}";b=f"hytr-link-lab-p1b-{os.getpid()}";created=[]
    try:
        for n in (a,b):run("ip","netns","add",n);created.append(n);run("ip","-n",n,"link","set","lo","up")
        run("ip","-n",a,"link","add","va","type","veth","peer","name","vb","netns",b)
        for n,d,ips in ((a,"va",[V.G,V.D6,V.A4,V.D4]),(b,"vb",[V.E,V.BAD6,V.ORG6,V.DNS6,V.B4,V.BAD4,V.DNS4,V.ORG4])):
            run("ip","-n",n,"link","set",d,"up")
            for ip in ips:
                run("ip","-n",n,"addr","add",ip+("/64" if ":" in ip else "/24"),"dev",d,*(["nodad"] if ":" in ip else []))
        for mtu in (1280,1500):
            for n,d in ((a,"va"),(b,"vb")):run("ip","-n",n,"link","set",d,"mtu",str(mtu))
            for fam in (4,6):
                for mode in ("gateway","ordinary4","dual","dedicated4","dedicated6"):
                    cfg=V.config(mode)
                    if fam==4:
                        cfg["local_underlay"]={"ip":V.A4,"port":24443}
                        if mode=="gateway":cfg["peer_source_cidrs"]=[V.B4+"/32"]
                        else:cfg["peer_endpoint"]={"ip":V.B4,"port":24443}
                    rules=render(cfg,UID,SUID,MARK)
                    run("ip","netns","exec",a,"nft","-f","-",input=rules)
                    raw=V.cases_for(mode)
                    if fam==4:
                        raw=[(V.A4,24443,V.B4,24443,"underlay",True),(V.A4,24443,V.B4,9000,"underlay-wrong-port",mode=="gateway"),(V.A4,24443,V.BAD4,24443,"underlay-wrong-peer",False),(V.G,24443,V.E,24443,"cross-family-underlay",False)]+raw[4:]
                    cases=[]
                    for i in range(10):
                        for src,sp,dst,dp,name,allowed in raw:
                            cases.append(("udp",src,sp,dst,dp,name+"-u-"+str(i),allowed,UID,0))
                            # TCP using underlay port must be forbidden; otherwise user and DNS use same allow policy.
                            if sp==24443:
                                cases.append(("tcp",src,sp,dst,dp,name+"-t-"+str(i),False,UID,0))
                            else:
                                cases.append(("tcp",src,sp+i*16,dst,dp,name+"-t-"+str(i),allowed,UID,0))
                        if mode=="gateway":
                            cases.extend((proto,V.A4,25000+i,V.ORG4,9000,"marked-"+proto+str(i),False,SUID,MARK) for proto in ("tcp","udp"))
                    # DNS range must not escape on repetitions (the same start port on TCP can be reused only if rejected).
                    cases=[v for v in cases if not (v[0]=="tcp" and 22255<v[2]<23000)]
                    measure(a,b,out,f"{mtu}-{fam}-{mode}",cases)
                    (out/f"{mtu}-{fam}-{mode}.nft").write_text(run("ip","netns","exec",a,"nft","list","table","inet","hytr_link_v1"))
                    if mode in ("dedicated4","dedicated6"):
                        f="ip" if mode=="dedicated4" else "ip6"
                        src,primary,good,bad=(V.D4,V.A4,V.ORG4,V.BAD4) if f=="ip" else (V.D6,V.G,V.ORG6,V.BAD6)
                        rules=f"""table {f} hytr_lab_faults {{
 chain out_nat {{ type nat hook output priority dstnat; policy accept;
 {f} daddr {good} meta l4proto {{ tcp, udp }} th sport 25500-25509 th dport 9000 dnat to {bad}
 }}
 chain post_nat {{ type nat hook postrouting priority srcnat; policy accept;
 {f} saddr {src} {f} daddr {good} meta l4proto {{ tcp, udp }} th sport 25520-25529 snat to {primary}
 }}
}}"""
                        run("ip","netns","exec",a,"nft","-f","-",input=rules)
                        probes=[]
                        for i in range(10):
                            for proto in ("udp","tcp"):
                                for sp,name,ok in ((25500,"dnat",False),(25520,"snat",False),(25540,"control",True)):
                                    probes.append((proto,src,sp+i,good,9000,name+"-"+proto+str(i),ok,UID,0))
                            # receiver listens on actual rewritten destination, even if guard is defective.
                        probes.append(("udp",src,25560,bad,9000,"deny-control",False,UID,0))
                        probes.append(("tcp",src,25561,bad,9000,"deny-control-tcp",False,UID,0))
                        measure(a,b,out,f"{mtu}-{fam}-{mode}-nat",probes)
                        run("ip","netns","exec",a,"nft","delete","table",f,"hytr_lab_faults")
                        prefix=good+("/32" if f=="ip" else "/128")
                        run("ip","-n",a,"route","replace","local",prefix,"dev","lo","table","local")
                        try:
                            dns=V.DNS4 if f=="ip" else V.DNS6
                            route_probes=[(proto,src,25600+i,good,9000,"route-"+proto+str(i),False,UID,0) for i in range(10) for proto in ("udp","tcp")]
                            route_probes.extend((proto,src,22180+i,dns,53,"route-control-"+proto+str(i),True,UID,0) for i in range(10) for proto in ("udp","tcp"))
                            measure(a,b,out,f"{mtu}-{fam}-{mode}-route",route_probes)
                        finally:run("ip","-n",a,"route","del","local",prefix,"dev","lo","table","local")
                    run("ip","netns","exec",a,"nft","delete","table","inet","hytr_link_v1")
    finally:
        for n in reversed(created):subprocess.run(["ip","netns","del",n],check=False)
def local_check(stand,out):
    script="""import socket,sys
h=sys.argv[1];p=int(sys.argv[2]);allow=sys.argv[3]=='yes'
for _ in range(10):
 try:
  s=socket.create_connection((h,p),timeout=.2)
 except OSError:
  if allow:raise
 else:
  with s:
   if not allow:raise AssertionError('SECURITY: unexpected local/public access')
   s.sendall(b'\\x05\\x01\\x00')
   assert s.recv(2)==b'\\x05\\xff'
"""
    for fam,mode in ((4,"ordinary4"),(6,"ordinary4"),(6,"dual"),(6,"dedicated4"),(6,"dedicated6")):
        stand.start_guarded(mode,fam)
        try:
            g=stand.wait_state("g","READY",20);e=stand.wait_state("e","READY",20)
            run(*stand.enter("g"),"setpriv","--reuid=62003","--regid=62003","--clear-groups","--no-new-privs","python3","-c",script,"127.0.0.1","1080","no")
            run(*stand.enter("g"),"setpriv","--reuid=62002","--regid=62002","--clear-groups","--no-new-privs","python3","-c",script,"127.0.0.1","1080","yes")
            for ip in (G4,G6):
                stand.cmd("e","python3","-c",script,ip,"1080","no")
            for ip in (E4,E6):
                stand.cmd("g","python3","-c",script,ip,"1080","no")
            for r in ("g","e"):
                raw=stand.cmd(r,"ss","-H","-lntu");(out/f"live-{fam}-{mode}-{r}.listeners").write_text(raw)
                v=stand.status(r);ctr=v["counters"]
                if any(ctr.get(k,0) for k in ("tcp_user_tx_bytes","tcp_user_rx_bytes","udp_user_tx_packets","udp_user_rx_packets","udp_assoc_active","tcp_active")):raise SecurityFailure("user data before P1")
            local="[2001:db8:10::2]:0" if fam==6 else "198.18.0.2:0"
            remote="[2001:db8:10::1]:24443" if fam==6 else "198.18.0.1:24443"
            if mode=="ordinary4":
                for i in range(10):
                    (out/f"duplicate-{fam}-{i}.log").write_text(stand.cmd("e",stand.bins/"hytr-p1","duplicate",local,remote,stand.keys,timeout=5))
                if stand.status("g")["generation"]!=g["generation"]:raise SecurityFailure("legitimate session replaced")
            for r in ("g","e"):
                raw=run(*stand.enter(r),"setpriv","--reuid=62003","--regid=62003","--clear-groups","--no-new-privs","python3","-c","import socket; s=socket.socket(socket.AF_UNIX); s.settimeout(.2);\ntry: s.connect('/run/hytr-link-v1/link/link.sock')\nexcept OSError: pass\nelse: raise AssertionError('SECURITY: untrusted status socket')")
            if mode in ("dedicated4","dedicated6"):
                address="198.19.0.4/24" if mode=="dedicated4" else "2001:db8:20::4/64"
                stand.cmd("e","ip","addr","del",address,"dev","origin")
                try:
                    deadline=time.monotonic()+15
                    while time.monotonic()<deadline and stand.status("g")["admission"]=="READY":time.sleep(.2)
                    if stand.status("g")["admission"]=="READY":raise SecurityFailure("selected source disappeared but admission remains READY")
                    if stand.status("g")["session"]!="ESTABLISHED":raise RuntimeError("transport lost with independent egress address")
                finally:stand.cmd("e","ip","addr","add",address,"dev","origin",*(["nodad"] if ":" in address else []))
                stand.wait_state("g","READY",20)
            run(*stand.enter("g"),"python3",D/"phm_probe.py",timeout=10)
            stand.snapshot(out/f"live-{fam}-{mode}.json")
        finally:stand.stop_guarded()
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="receive":receiver(json.loads(sys.argv[2]),sys.argv[3],sys.argv[4])
