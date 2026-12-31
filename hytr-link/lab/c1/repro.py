#!/usr/bin/env python3
"""C1 network component isolation; execute in network namespace with only lo.
Exact stable HY2 inbound is extracted from the pinned renderer, with *only*
the route redirected to a synthetic TCP origin. Not a qualification of exact A.
"""
import contextlib, hashlib, json, os, pathlib, socket, struct, subprocess, sys, threading, time

ROOT=pathlib.Path(sys.argv[1]).resolve(); BIN=pathlib.Path(sys.argv[2]).resolve()
OUT=pathlib.Path(sys.argv[3]).resolve(); OUT.mkdir(parents=True,exist_ok=True)
STABLE="4b2a34fb35838f2325fddd6d52a5bb987a5bea5e"
AUTH="a"*64; OBFS="b"*64
CERT=OUT/"ingress.crt"; KEY=OUT/"ingress.key"
def run(*a,**kw): return subprocess.run(a,check=True,**kw)
def record(path,v):path.write_text(json.dumps(v,indent=2,sort_keys=True)+"\n")
def port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET,kind) as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def sha(b):return hashlib.sha256(b).hexdigest()
def payload(seed,n):return bytes((i^(i>>8)^(i>>16)^seed)&255 for i in range(n))
REQ=payload(0x3c,4<<20); RESP=payload(0x9a,4<<20)
def rexact(s,n):
    b=b""
    while len(b)<n:
        p=s.recv(n-len(b))
        if not p:raise EOFError(f"short SOCKS reply {len(b)}/{n}")
        b+=p
    return b
def connect(socks,dest):
    s=socket.create_connection(("127.0.0.1",socks or dest),timeout=15)
    s.settimeout(15)
    if not socks:return s
    try:
        s.sendall(b"\x05\x01\x00")
        if rexact(s,2)!=b"\x05\x00":raise RuntimeError("SOCKS negotiation")
        s.sendall(b"\x05\x01\x00\x01"+socket.inet_aton("127.0.0.1")+struct.pack("!H",dest))
        h=rexact(s,4)
        if h[:3]!=b"\x05\x00\x00":raise RuntimeError(f"SOCKS response {h.hex()}")
        rexact(s,{1:4,4:16,3:0}[h[3]] or rexact(s,1)[0]);rexact(s,2)
        return s
    except BaseException:s.close();raise
def copy_read(s,slow=False):
    data=bytearray();end="";err=None
    try:
        while True:
            p=s.recv(8192 if slow else 65536)
            if not p:end="EOF";break
            data.extend(p)
            if len(data)>9<<20:raise RuntimeError("oversize")
            if slow:time.sleep(.001)
    except Exception as e:end=type(e).__name__;err=str(e)
    return bytes(data),end,err
def transfer(s,b):
    try:s.sendall(b);s.shutdown(socket.SHUT_WR);return "FIN"
    except Exception as e:return type(e).__name__+": "+str(e)

def case(label,socks,mode):
    req=REQ if mode!="early_fin_slow_reader" else REQ[:4096]
    result={"path":label,"case":mode,"request_expected":len(req),"request_sha_expected":sha(req),"response_expected":len(RESP),"response_sha_expected":sha(RESP)}
    with socket.socket() as l:
        l.bind(("127.0.0.1",0));l.listen(1);l.settimeout(20);dest=l.getsockname()[1]
        def origin():
            try:
                c,_=l.accept()
                with c:
                    c.settimeout(15)
                    def writer():result["origin_write"]=transfer(c,RESP)
                    if mode=="full_duplex":
                        w=threading.Thread(target=writer);w.start()
                    b,end,err=copy_read(c)
                    result.update(origin_bytes=len(b),origin_sha=sha(b),origin_read=end,origin_error=err)
                    if mode!="full_duplex":writer()
                    else:w.join(18)
            except Exception as e:result["origin_exception"]=repr(e)
        o=threading.Thread(target=origin);o.start()
        start=time.monotonic()
        try:
            with connect(socks,dest) as c:
                def writer():result["client_write"]=transfer(c,req)
                w=threading.Thread(target=writer);w.start()
                b,end,err=copy_read(c,mode=="early_fin_slow_reader")
                result.update(client_bytes=len(b),client_sha=sha(b),client_read=end,client_error=err)
                w.join(18)
        except Exception as e:result["client_exception"]=repr(e)
        o.join(22);result["elapsed_s"]=round(time.monotonic()-start,6)
    result["status"]="PASS" if (result.get("origin_bytes")==len(req) and result.get("origin_sha")==sha(req) and result.get("client_bytes")==len(RESP) and result.get("client_sha")==sha(RESP) and result.get("client_read")==result.get("origin_read")=="EOF" and result.get("client_write")==result.get("origin_write")=="FIN") else "FAIL"
    print("C1RESULT "+json.dumps(result,sort_keys=True),flush=True);return result

@contextlib.contextmanager
def process(name,command,ready_port=None):
    with (OUT/(name+".log")).open("w") as log:
        p=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+12
            if ready_port:
                while time.monotonic()<deadline:
                    if p.poll() is not None:raise RuntimeError(f"{name} exited {p.returncode}")
                    try:
                        with socket.create_connection(("127.0.0.1",ready_port),timeout=.2):break
                    except OSError:time.sleep(.1)
                else:raise RuntimeError(f"{name}: listener not ready")
            else:time.sleep(1)
            if p.poll() is not None:raise RuntimeError(f"{name} exited {p.returncode}")
            yield
        finally:
            p.terminate()
            try:p.wait(4)
            except subprocess.TimeoutExpired:p.kill();p.wait()

def sb_config(name,doc):
    f=OUT/(name+".json");record(f,doc);run(str(BIN/"sing-box"),"check","-c",str(f));return [str(BIN/"sing-box"),"run","-c",str(f)]
def hy_config(name,role,doc):
    f=OUT/(name+".yaml");record(f,doc) # JSON is a YAML subset
    return [str(BIN/"hysteria"),role,"-c",str(f)]
def render_inbound(p):
    # No other interfaces exist in this isolated net namespace.
    (OUT/"hy-users.json").write_text(json.dumps({"users":{"lab":AUTH},"obfs":OBFS}))
    os.environ.update(TT_ETC=str(OUT),TT_SB_VERSION="1.14.12")
    source="\n".join(subprocess.check_output(["git","-c","safe.directory="+str(ROOT),"-C",str(ROOT),"show",STABLE+":"+f],text=True) for f in ("src/hytr/py/common.py","src/hytr/py/gateway.py","hytr/ingress.py"))
    scope={"__name__":"c1_pinned_renderer"};exec(compile(source,"HYTR-0.4.7-renderer","exec"),scope)
    cfg=scope["build_singbox"]({"HY_LISTEN":"0.0.0.0","HY_PORT":str(p),"HY_MODE":"salamander","HY_CERT":str(CERT),"HY_KEY":str(KEY),"DOH":"custom","DOH_URL":"https://198.19.0.2:18444/dns-query","RU_DIRECT":"0","UDP_MODE":"tunnel"})
    record(OUT/"stable-render.json",cfg)
    return next(i for i in cfg["inbounds"] if i["tag"]=="hy2-in")
def main():
    interfaces=socket.if_nameindex()
    if [name for _,name in interfaces]!=["lo"]:raise RuntimeError("refusing non-isolated network namespace")
    run("openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1","-nodes","-days","2","-subj","/CN=gw-ci.test","-addext","subjectAltName=DNS:gw-ci.test","-addext","basicConstraints=critical,CA:TRUE","-keyout",str(KEY),"-out",str(CERT))
    results=[];modes=("full_duplex","reply_after_eof","early_fin_slow_reader")
    for mode in modes:results.append(case("direct_tcp",None,mode))
    if any(v["status"]!="PASS" for v in results):raise RuntimeError("direct TCP fixture failed")
    for server in ("stock_sing_box","vanilla_hysteria"):
        p=port(socket.SOCK_DGRAM)
        if server=="stock_sing_box":
            inbound=render_inbound(p)
            cmd=sb_config(server,{"log":{"level":"debug"},"inbounds":[inbound],"outbounds":[{"type":"direct","tag":"origin"}],"route":{"final":"origin"}})
        else:
            cmd=hy_config(server,"server",{"listen":f"127.0.0.1:{p}","tls":{"cert":str(CERT),"key":str(KEY)},"auth":{"type":"password","password":AUTH},"obfs":{"type":"salamander","salamander":{"password":OBFS}}})
        with process(server,cmd):
            for client in ("sing_box","vanilla_hysteria"):
                q=port();label=client+"__"+server
                if client=="sing_box":
                    cc=sb_config(label,{"log":{"level":"debug"},"inbounds":[{"type":"mixed","tag":"local","listen":"127.0.0.1","listen_port":q}],"outbounds":[{"type":"hysteria2","tag":"hy","server":"127.0.0.1","server_port":p,"password":AUTH,"obfs":{"type":"salamander","password":OBFS},"tls":{"enabled":True,"server_name":"gw-ci.test","certificate_path":str(CERT)}}],"route":{"final":"hy"}})
                else:
                    cc=hy_config(label,"client",{"server":f"127.0.0.1:{p}","auth":AUTH,"obfs":{"type":"salamander","salamander":{"password":OBFS}},"tls":{"sni":"gw-ci.test","ca":str(CERT)},"socks5":{"listen":f"127.0.0.1:{q}"}})
                with process(label,cc,q):
                    for mode in modes:results.append(case(label,q,mode))
    record(OUT/"results.json",results)
    # Negative results are evidence, not a workflow infrastructure failure.
    # Require data reached/connection completed on every cross-pair to exclude
    # a configuration/handshake failure being misclassified as half-close.
    for v in results:
        if "origin_bytes" not in v or "client_bytes" not in v:raise RuntimeError("invalid test "+str(v))
if __name__=="__main__":main()
