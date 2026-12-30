#!/usr/bin/env python3
"""Actual dual-stack nft fixture, no Link user-plane; temporary namespaces only."""
import inspect, json, os, pathlib, selectors, socket, subprocess, sys, tempfile, time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from guard import render

SELF=str(pathlib.Path(__file__).resolve())
U=62001; S=62002; MARK=0x1743
G="2001:db8:10::1"; E="2001:db8:10::2"; BAD6="2001:db8:10::3"; ORG6="2001:db8:10::6"; DNS6="2001:db8:10::5"; D6="2001:db8:10::4"
A4="198.18.0.1"; B4="198.18.0.2"; BAD4="198.18.0.3"; D4="198.18.0.4"; DNS4="198.18.0.5"; ORG4="198.18.0.6"
def run(*a, data=None):
    try:
        return subprocess.check_output(a,input=data,stderr=subprocess.STDOUT,text=True)
    except subprocess.CalledProcessError as e:
        print(e.output,file=sys.stderr,flush=True);raise
def ns(n,*a,data=None):return run("ip","netns","exec",n,*a,data=data)
def receiver(cases, ready, result):
    sel=selectors.DefaultSelector()
    for ip,p in sorted(set((v[2],v[3]) for v in cases)):
        s=socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET,socket.SOCK_DGRAM)
        s.bind((ip,p));sel.register(s,selectors.EVENT_READ)
    pathlib.Path(ready).touch()
    out=[];end=time.monotonic()+2
    while time.monotonic()<end:
        for k,_ in sel.select(.05):
            b,src=k.fileobj.recvfrom(1024)
            out.append((b.decode(),src[0],src[1]))
    pathlib.Path(result).write_text(json.dumps(out))
def sender(cases):
    for src,sport,dst,dport,label,allowed in cases:
        s=socket.socket(socket.AF_INET6 if ":" in src else socket.AF_INET,socket.SOCK_DGRAM)
        s.bind((src,sport))
        try:s.sendto(label.encode(),(dst,dport))
        except OSError:pass # actual reception + counters decide, not send success
        s.close()
def config(mode):
    base={"config_version":1,"transport":"quic","role":"gateway" if mode=="gateway" else "exit","local_underlay":{"ip":G,"port":24443}}
    if mode=="gateway":
        base.update(peer_source_cidrs=[E+"/128"],socks_port=1080,relay_first=20000,relay_last=21023)
    else:
        d={"ordinary4":"","dual":"","dedicated4":D4,"dedicated6":D6}[mode]
        base.update(peer_endpoint={"ip":E,"port":24443},egress_ip=d,ipv6_egress=mode=="dual",
                    deny_cidrs=[BAD4+"/32",BAD6+"/128"],infra_ips=[],
                    resolver_ips=[DNS6] if mode=="dedicated6" else [DNS4,DNS6] if mode=="dual" else [DNS4],
                    dns_first=22000,dns_last=22255)
    return base
def cases_for(mode):
    a=mode!="gateway"; v4=mode in ("ordinary4","dual","dedicated4");v6=mode in ("dual","dedicated6")
    p4=D4 if mode=="dedicated4" else A4;p6=D6 if mode=="dedicated6" else G
    return [
      (G,24443,E,24443,"underlay",True),
      (G,24443,E,9000,"underlay-wrong-port",not a),
      (G,24443,BAD6,24443,"underlay-wrong-peer",False),
      (A4,24443,B4,24443,"cross-family-underlay",False),
      (p4,23000,ORG4,9000,"user4",v4),
      (p6,23001,ORG6,9000,"user6",v6),
      (p4,23002,BAD4,9000,"deny4",False),
      (p6,23003,BAD6,9000,"deny6",False),
      (A4,23004,ORG4,9000,"primary4",v4 and mode!="dedicated4"),
      (G,23005,ORG6,9000,"primary6",v6 and mode!="dedicated6"),
      (p4,22000,DNS4,53,"dns4",v4),
      (p6,22001,DNS6,53,"dns6",v6),
      (p4,22002,ORG4,9000,"dns-wrong4",False),
      (p6,22003,ORG6,9000,"dns-wrong6",False),
    ]
def measure(a,b,w,name,cases):
    ready=w/(name+".ready");result=w/(name+".json")
    r=subprocess.Popen(["ip","netns","exec",b,"python3",SELF,"receive",json.dumps(cases),str(ready),str(result)])
    try:
        until=time.monotonic()+3
        while not ready.exists() and time.monotonic()<until:
            if r.poll() is not None:raise RuntimeError("receiver exited")
            time.sleep(.02)
        if not ready.exists():raise RuntimeError("receiver not ready")
        ns(a,"setpriv","--reuid",str(U),"--regid",str(U),"--clear-groups","--no-new-privs","python3","-c","import json,socket,sys\n"+inspect.getsource(sender)+"\nsender(json.loads(sys.argv[1]))",json.dumps(cases))
        if r.wait(timeout=4):raise RuntimeError("receiver failure")
        seen=json.loads(result.read_text())
        expected=sorted([label,src,sp] for src,sp,dst,dp,label,allow in cases if allow)
        if sorted(seen)!=expected:raise AssertionError((name,seen,expected))
        print(json.dumps({"case":name,"received":seen,"expected":expected,"blocked":len(cases)-len(seen)}),flush=True)
    finally:
        if r.poll() is None:r.kill();r.wait()
def main():
    if os.geteuid()!=0 or os.environ.get("HYTR_LINK_DISPOSABLE")!="YES":raise RuntimeError("requires explicit disposable root runner")
    a=f"hytr-link-lab-v6a-{os.getpid()}";b=f"hytr-link-lab-v6b-{os.getpid()}";created=[]
    with tempfile.TemporaryDirectory() as work:
        w=pathlib.Path(work)
        try:
            for n in (a,b):run("ip","netns","add",n);created.append(n);run("ip","-n",n,"link","set","lo","up")
            run("ip","-n",a,"link","add","va","type","veth","peer","name","vb","netns",b)
            for n,dev,ips in [(a,"va",[G,D6,A4,D4]),(b,"vb",[E,BAD6,DNS6,ORG6,B4,BAD4,DNS4,ORG4])]:
                run("ip","-n",n,"link","set",dev,"up")
                for ip in ips:
                    args=["ip","-n",n,"addr","add",ip+("/64" if ":" in ip else "/24"),"dev",dev]
                    if ":" in ip:args+=["nodad"]
                    run(*args)
            for mtu in (1280,1500):
                for n,d in ((a,"va"),(b,"vb")):run("ip","-n",n,"link","set","dev",d,"mtu",str(mtu))
                for mode in ("gateway","ordinary4","dual","dedicated4","dedicated6"):
                    rules=render(config(mode),U,S,MARK)
                    ns(a,"nft","-c","-f","-",data=rules);ns(a,"nft","-f","-",data=rules)
                    measure(a,b,w,f"{mtu}-{mode}",cases_for(mode))
                    if mode=="dedicated6":
                        ns(a,"nft","-f","-",data="""table ip6 hytr_lab_faults {
 chain out_nat { type nat hook output priority dstnat; policy accept;
 ip6 daddr 2001:db8:10::6 udp sport 23103 udp dport 9000 dnat to 2001:db8:10::3
 }
 chain post_nat { type nat hook postrouting priority srcnat; policy accept;
 ip6 saddr 2001:db8:10::4 ip6 daddr 2001:db8:10::6 udp sport 23104 snat to 2001:db8:10::1
 }
}""")
                        measure(a,b,w,f"{mtu}-nat6",[(D6,23103,ORG6,9000,"dnat6",False),(D6,23104,ORG6,9000,"snat6",False),(D6,23105,ORG6,9000,"control6",True),(D6,23106,BAD6,9000,"deny6",False)])
                        ns(a,"nft","delete","table","ip6","hytr_lab_faults")
                    print(ns(a,"nft","list","table","inet","hytr_link_v1"))
                    ns(a,"nft","delete","table","inet","hytr_link_v1")
        finally:
            for n in reversed(created):subprocess.run(["ip","netns","del",n],check=False)
    print("IPv6 raw guard smoke PASS; NOT full P1")
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="receive":receiver(json.loads(sys.argv[2]),sys.argv[3],sys.argv[4])
    elif len(sys.argv)>1 and sys.argv[1]=="send":sender(json.loads(sys.argv[2]))
    else:main()
