#!/usr/bin/env python3
"""Independent Hysteria2 TCP half-close reproducer; only loopback, no HYTR.
Usage: sudo unshare --net bash -c 'ip link set lo up; python3 "$1" "$2" "$3"' -- ./repro-half-close.py /path/to/sing-box /path/to/hysteria
"""
import hashlib,json,pathlib,socket,struct,subprocess,sys,tempfile,threading,time
SB,HY=map(lambda p:str(pathlib.Path(p).resolve()),sys.argv[1:3])
assert [n for _,n in socket.if_nameindex()]==["lo"],"isolated loopback namespace required"
AUTH="a"*64; OBFS="b"*64
REQ=bytes((i^(i>>8)^(i>>16)^0x3c)&255 for i in range(4<<20))
RESP=bytes((i^(i>>8)^(i>>16)^0x9a)&255 for i in range(4<<20))
def sha(b):return hashlib.sha256(b).hexdigest()
def recvn(c,n):
    b=b""
    while len(b)<n:
        p=c.recv(n-len(b))
        if not p:raise EOFError("short SOCKS reply")
        b+=p
    return b
def port(kind):
    with socket.socket(socket.AF_INET,kind) as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def read_all(c):
    b=bytearray()
    try:
        while True:
            p=c.recv(65536)
            if not p:return bytes(b),"EOF"
            b.extend(p)
            if len(b)>len(RESP):raise ValueError("oversize")
    except Exception as e:return bytes(b),repr(e)
def trial(name,socks):
    result={"path":name,"request_expected":len(REQ),"response_expected":len(RESP),"request_expected_sha":sha(REQ),"response_expected_sha":sha(RESP)}
    with socket.socket() as l:
        l.bind(("127.0.0.1",0));l.listen(1);l.settimeout(15);dest=l.getsockname()[1]
        def origin():
            try:
                c,_=l.accept()
                with c:
                    c.settimeout(15);b,end=read_all(c)
                    result.update(origin_bytes=len(b),origin_sha=sha(b),origin_terminal=end)
                    if end!="EOF":return
                    c.sendall(RESP);c.shutdown(socket.SHUT_WR)
                    result["origin_write"]="FIN"
            except Exception as e:result["origin_write_error"]=repr(e)
        th=threading.Thread(target=origin);th.start()
        try:
            with socket.create_connection(("127.0.0.1",socks or dest),timeout=15) as c:
                c.settimeout(15)
                if socks:
                    c.sendall(b"\x05\x01\x00");assert recvn(c,2)==b"\x05\x00"
                    c.sendall(b"\x05\x01\x00\x01"+socket.inet_aton("127.0.0.1")+struct.pack("!H",dest))
                    h=recvn(c,4);assert h[:3]==b"\x05\x00\x00"
                    recvn(c,{1:4,4:16,3:0}[h[3]] or recvn(c,1)[0]);recvn(c,2)
                c.sendall(REQ);c.shutdown(socket.SHUT_WR)
                b,end=read_all(c);result.update(client_bytes=len(b),client_sha=sha(b),client_terminal=end)
        except Exception as e:result["client_error"]=repr(e)
        th.join(20)
    result["pass"]=result.get("origin_sha")==sha(REQ) and result.get("client_sha")==sha(RESP) and result.get("origin_terminal")==result.get("client_terminal")=="EOF" and result.get("origin_write")=="FIN"
    print(json.dumps(result,sort_keys=True),flush=True)
    if "origin_bytes" not in result or "client_bytes" not in result:raise RuntimeError("invalid fixture: handshake/origin incomplete")
    return result
def launch(cmd):
    p=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return p
def stop(p):
    p.terminate()
    try:p.wait(4)
    except subprocess.TimeoutExpired:p.kill();p.wait()
def write(d,n,v):
    f=d/n;f.write_text(json.dumps(v));return str(f)
with tempfile.TemporaryDirectory(prefix="hy2-half-close-") as tmp:
    d=pathlib.Path(tmp);cert=str(d/"cert.pem");key=str(d/"key.pem")
    subprocess.run(["openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1","-nodes","-days","1","-subj","/CN=halfclose.test","-addext","subjectAltName=DNS:halfclose.test","-addext","basicConstraints=critical,CA:TRUE","-keyout",key,"-out",cert],check=True,stdout=subprocess.DEVNULL)
    assert trial("direct TCP",None)["pass"],"direct control failed"
    for server in ("sing-box","hysteria"):
        p=port(socket.SOCK_DGRAM);q=port(socket.SOCK_STREAM)
        if server=="sing-box":
            sin={"type":"hysteria2","listen":"127.0.0.1","listen_port":p,"users":[{"name":"lab","password":AUTH}],"obfs":{"type":"salamander","password":OBFS},"tls":{"enabled":True,"min_version":"1.3","certificate_path":cert,"key_path":key}}
            sc=write(d,"server.json",{"log":{"level":"warn"},"inbounds":[sin],"outbounds":[{"type":"direct","tag":"origin"}],"route":{"final":"origin"}})
            cout={"type":"hysteria2","tag":"remote","server":"127.0.0.1","server_port":p,"password":AUTH,"obfs":{"type":"salamander","password":OBFS},"tls":{"enabled":True,"server_name":"halfclose.test","certificate_path":cert}}
            cc=write(d,"client.json",{"log":{"level":"warn"},"inbounds":[{"type":"mixed","listen":"127.0.0.1","listen_port":q}],"outbounds":[cout],"route":{"final":"remote"}})
            for f in (sc,cc):subprocess.run([SB,"check","-c",f],check=True)
            server_cmd=[SB,"run","-c",sc];client_cmd=[SB,"run","-c",cc]
        else:
            sc=write(d,"server.yaml",{"listen":f"127.0.0.1:{p}","tls":{"cert":cert,"key":key},"auth":{"type":"password","password":AUTH},"obfs":{"type":"salamander","salamander":{"password":OBFS}}})
            cc=write(d,"client.yaml",{"server":f"127.0.0.1:{p}","auth":AUTH,"obfs":{"type":"salamander","salamander":{"password":OBFS}},"tls":{"sni":"halfclose.test","ca":cert},"socks5":{"listen":f"127.0.0.1:{q}"}})
            server_cmd=[HY,"server","-c",sc];client_cmd=[HY,"client","-c",cc]
        s=launch(server_cmd)
        try:
            time.sleep(.6);assert s.poll() is None,"server failed"
            c=launch(client_cmd)
            try:
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    assert c.poll() is None,"client failed"
                    try:
                        with socket.create_connection(("127.0.0.1",q),timeout=.2):break
                    except OSError:time.sleep(.1)
                else:raise RuntimeError("client not ready")
                trial(server+" client/server",q)
            finally:stop(c)
        finally:stop(s)
