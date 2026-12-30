"""Loss evidence from actual endpoint events, kernel snapshots and pcap.
Counts at different layers are intentionally never added as if equivalent.
"""
import collections,hashlib,ipaddress,json,math,pathlib,re,struct,threading,time
from analyze import records
from stand import record

def snmp(text):
    if not isinstance(text,str):return {}
    d={}
    lines=text.splitlines()
    for a,b in zip(lines[::2],lines[1::2]):
        k,*ks=a.split();k2,*vs=b.split()
        if k==k2:
            d.update({k.rstrip(":")+"."+n:int(v) for n,v in zip(ks,vs)})
    return d

def snmp6(text):
    if not isinstance(text,str):return {}
    return {k:int(v) for k,v in (s.split() for s in text.splitlines())}

def delta(a,b):
    return {k:v-a[k] for k,v in b.items() if k in a and isinstance(v,int) and isinstance(a[k],int)}

def pcap(path,profile=None,markers=None):
    counts=collections.Counter(); by=collections.defaultdict(collections.Counter); peaks=collections.defaultdict(collections.deque);peak_bytes=collections.Counter()
    with path.open("rb") as f:
        h=f.read(24)
        if len(h)!=24:raise ValueError("short pcap")
        fmt={b"\xd4\xc3\xb2\xa1":"<",b"\xa1\xb2\xc3\xd4":">",b"\x4d\x3c\xb2\xa1":"<",b"\xa1\xb2\x3c\x4d":">"}.get(h[:4])
        if not fmt or struct.unpack_from(fmt+"I",h,20)[0]!=1:raise ValueError("expected Ethernet pcap")
        while True:
            rh=f.read(16)
            if not rh:break
            if len(rh)!=16:raise ValueError("truncated pcap record")
            sec,part,n,orig=struct.unpack(fmt+"IIII",rh)
            ts=sec*1_000_000_000+part*(1 if h[:4] in (b"\x4d\x3c\xb2\xa1",b"\xa1\xb2\x3c\x4d") else 1000)
            b=f.read(n)
            if len(b)!=n or n>orig:raise ValueError("truncated pcap payload")
            if n<14:continue
            kind=int.from_bytes(b[12:14],"big"); off=14
            while kind in (0x8100,0x88a8) and n>=off+4:
                kind=int.from_bytes(b[off+2:off+4],"big");off+=4
            if kind==0x0800 and n>=off+20:
                q=b[off:];ihl=(q[0]&15)*4;length=int.from_bytes(q[2:4],"big");proto=q[9]
                src=str(ipaddress.ip_address(q[12:16]));dst=str(ipaddress.ip_address(q[16:20]))
                frag=int.from_bytes(q[6:8],"big")
                fragmented=bool(frag&0x3fff); nonfirst=bool(frag&0x1fff); i=ihl
            elif kind==0x86dd and n>=off+40:
                q=b[off:];length=int.from_bytes(q[4:6],"big")+40;proto=q[6]
                src=str(ipaddress.ip_address(q[8:24]));dst=str(ipaddress.ip_address(q[24:40]))
                i=40;fragmented=False;nonfirst=False
                while proto in (0,43,44,60) and len(q)>=i+8:
                    nxt=q[i]
                    if proto==44:
                        frag=int.from_bytes(q[i+2:i+4],"big");fragmented=True;nonfirst=bool(frag&0xfff8);i+=8
                    else:i+=(q[i+1]+1)*8
                    proto=nxt
            else:continue
            c=by[src+" > "+dst];c["packets"]+=1;c["l3_bytes"]+=length
            if profile and profile["start_ns"]+profile["warmup_s"]*1e9<=ts<profile["start_ns"]+(profile["warmup_s"]+profile["marked_s"])*1e9:
                c["marked_l3_bytes"]+=length;c["marked_packets"]+=1
                key=src+" > "+dst;dq=peaks[key];dq.append((ts,length));peak_bytes[key]+=length
                while dq and dq[0][0]<ts-2_000_000:peak_bytes[key]-=dq.popleft()[1]
                c["peak_l3_bytes_in_2ms"]=max(c["peak_l3_bytes_in_2ms"],peak_bytes[key])
            if fragmented:c["ip_fragments"]+=1
            if proto==17 and not nonfirst and len(q)>=i+8:
                sp,dp,u,_=struct.unpack_from("!HHHH",q,i)
                if markers is not None and profile:
                    data=q[i+8:]
                    # Only clear SOCKS UDP payload or actual origin marker.
                    # Never scan encrypted QUIC bytes or store SOCKS TCP auth.
                    direction=None;j=0
                    if path.parent.name=="g-lo":
                        if 20000<=dp<=21023:direction="up"
                        elif 20000<=sp<=21023:direction="down"
                        if direction and len(data)>=4 and data[:3]==b"\0\0\0":
                            j={1:10,4:22}.get(data[3],7+data[4] if len(data)>=5 and data[3]==3 else -1)
                        else:j=-1
                    elif path.parent.name in ("e-origin","o-origin"):
                        if 30000<=dp<30064:direction="up"
                        elif 30000<=sp<30064:direction="down"
                    if direction and j>=0 and len(data)>=j+24 and data[j:j+4]==b"HL2!":
                        seq,flow,seed=struct.unpack_from("!QIQ",data,j+4)
                        lo=math.floor(profile["pps"]*profile["warmup_s"])+1
                        hi=math.floor(profile["pps"]*(profile["warmup_s"]+profile["marked_s"]))
                        if seed==profile["seed"] and lo<=seq<=hi and flow==(seq-1)%profile["flows"]:
                            markers.setdefault(path.parent.name+":"+direction,set()).add(seq)
                c["udp_packets"]+=1;c["udp_payload_bytes"]+=max(0,u-8)
                if sp==24443 or dp==24443:
                    c["quic_udp"]+=1;c["quic_max_udp"]=max(c["quic_max_udp"],u-8)
                    if u>1208:c["quic_oversize_observed"]+=1
            counts["packets"]+=1
    return {"by_direction":{k:dict(v) for k,v in by.items()},"decoded":counts["packets"]}

def capture_report(path,markers):
    result={};profile=json.loads((path/"profile.json").read_text())
    for f in path.glob("*/capture.pcap"):
        log=(f.parent/"capture.log").read_text()
        m=re.search(r"(\d+) packets dropped by kernel",log)
        result[f.parent.name]={"kernel_drops":int(m[1]) if m else None,**pcap(f,profile,markers)}
    return result

def process_samples(cgroups,stop,filename):
    with filename.open("w") as out:
        while not stop.is_set():
            item={"monotonic_ns":time.monotonic_ns(),"roles":{}}
            for role,path in cgroups.items():
                samples={}
                try:
                    for pid in (path/"cgroup.procs").read_text().split():
                        pr=pathlib.Path("/proc")/pid
                        try:
                            status=dict((x.split(":",1)[0],x.split(":",1)[1].strip()) for x in (pr/"status").read_text().splitlines() if ":" in x)
                            samples[pid]={"rss_kib":int(status.get("VmRSS","0 kB").split()[0]),"fd":len(list((pr/"fd").iterdir())),"name":status.get("Name")}
                        except (FileNotFoundError,ProcessLookupError):pass
                    item["roles"][role]={"memory_current":int((path/"memory.current").read_text()),"cpu_stat":(path/"cpu.stat").read_text(),"memory_events":(path/"memory.events").read_text(),"processes":samples}
                except (FileNotFoundError,ProcessLookupError):pass
            out.write(json.dumps(item)+"\n");out.flush()
            stop.wait(1)

def qlog_report(path):
    out={}
    for f in (path/"qlog").glob("*.sqlog"):
        c=collections.Counter()
        with f.open() as stream:
            for line in stream:
                line=line.lstrip("\x1e").strip()
                if not line:continue
                try:v=json.loads(line)
                except json.JSONDecodeError:raise ValueError("invalid qlog JSON sequence")
                name=v.get("name")
                if name:
                    c[name]+=1;d=v.get("data",{})
                    if name.endswith("_dropped") or name.endswith("_lost"):
                        c[name+":"+str(d.get("trigger",d.get("reason","unknown")))]+=1
        out[f.name]=dict(c)
    return out

def summarize_evidence(path):
    a=json.loads((path/"before.json").read_text());b=json.loads((path/"after.json").read_text())
    markers={}
    res={"kernel":{},"core":{},"capture":capture_report(path,markers),"cause":"unknown","scope":"whole position including warmup/drain, not marked-only"}
    for r in ("g","e","o"):
        x,y=a[r],b[r]
        sa=snmp(x.get("cat /proc/net/snmp"))|snmp6(x.get("cat /proc/net/snmp6"))
        sb=snmp(y.get("cat /proc/net/snmp"))|snmp6(y.get("cat /proc/net/snmp6"))
        res["kernel"][r]=delta(sa,sb)
        if isinstance(x.get("status"),dict) and isinstance(y.get("status"),dict):
            res["core"][r]=delta(x["status"].get("counters",{}),y["status"].get("counters",{}))
    kernel={r:{k:v for k,v in d.items() if v and any(x in k for x in ("RcvbufErrors","SndbufErrors","InErrors","InDiscards","ReasmFails"))} for r,d in res["kernel"].items()}
    res["kernel_pressure"]=kernel
    reasons=("udp_queue_full_tx","udp_queue_full_rx","udp_queue_expired","udp_dns_evicted","udp_transport_error","udp_socket_error","udp_reassembly_limit","udp_reassembly_expired","udp_local_truncated")
    res["local_pressure"]={r:{k:v for k,v in d.items() if k in reasons and v} for r,d in res["core"].items()}
    profile=json.loads((path/"profile.json").read_text())
    expected="origin" if profile.get("path")=="origin" else "under"
    res["capture_valid"]=len(res["capture"])==(5 if path.name.endswith(("-client","-stock")) else 4) and all(d["kernel_drops"]==0 and (d["decoded"]>0 if expected in k else True) for k,d in res["capture"].items())
    # No counter-only causal verdict. Keep full sequence/capture for review.
    res["qlog"]=qlog_report(path)
    if path.name.endswith(("-client","-stock")):
        d=profile["direction"];lo=math.floor(profile["pps"]*profile["warmup_s"])+1;hi=math.floor(profile["pps"]*(profile["warmup_s"]+profile["marked_s"]))
        sent={q for ns,q,*x in records(path/"send.bin") if lo<=q<=hi and x[3]==4}
        rx={q for ns,q,*x in records(path/"receive.bin") if lo<=q<=hi and x[3]==0}
        local=markers.get("g-lo:"+d,set());origin=markers.get("e-origin:"+d,set());remote=markers.get("o-origin:"+d,set())
        order=[("endpoint-send",sent),("socks-boundary",local),("exit-origin-link",origin),("origin-peer",remote),("endpoint-receive",rx)] if d=="up" else [("endpoint-send",sent),("origin-peer",remote),("exit-origin-link",origin),("socks-boundary",local),("endpoint-receive",rx)]
        def detail(s):
            a=sorted(s);return {"count":len(a),"sha256":hashlib.sha256(b"".join(struct.pack("!Q",q) for q in a)).hexdigest(),"sample":a[:32]}
        if not local or not origin or not remote:res["capture_valid"]=False
        res["logical_marker_boundaries"]=[{"boundary":n,**detail(s)} for n,s in order]
        res["logical_marker_deltas"]=[{"from":a,"to":b,"not_seen_next":detail(x-y),"unexpected_next":detail(y-x)} for (a,x),(b,y) in zip(order,order[1:])]
        # First fragment observation is not proof of complete IP delivery.
        res["marker_scope"]="marked logical ID observed in clear first fragment, full application integrity decided by endpoint event sets"
    # Node utilization, RSS, FD and socket/kernel event data separated.
    resource={}
    for line in (path/"resources.jsonl").read_text().splitlines():
        item=json.loads(line)
        for r,v in item["roles"].items():
            m=resource.setdefault(r,{"peak_cgroup_bytes":0,"peak_rss_kib":0,"max_process_fds":0,"samples":0})
            m["samples"]+=1;m["peak_cgroup_bytes"]=max(m["peak_cgroup_bytes"],v["memory_current"])
            m["peak_rss_kib"]=max(m["peak_rss_kib"],sum(p["rss_kib"] for p in v["processes"].values()))
            m["max_process_fds"]=max(m["max_process_fds"],max((p["fd"] for p in v["processes"].values()),default=0))
    res["resources"]=resource
    res["outer_marked_l3_bytes"]=sum(d.get("marked_l3_bytes",0) for d in res["capture"].get("g-under",{}).get("by_direction",{}).values())
    record(path/"boundaries.json",res)
    return res
