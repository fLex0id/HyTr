#!/usr/bin/env python3
"""Real socket functional fixtures; only the stand may start them.
No product process imports this module. All targets are disposable origin IPs.
"""
import argparse,concurrent.futures,hashlib,ipaddress,json,os,pathlib,secrets,selectors,socket,struct,sys,threading,time
O4="198.19.0.2";O6="2001:db8:20::2";BAD4="198.19.0.3";BAD6="2001:db8:20::3"
PORT=30100
SIZES=(64,256,512,1060,1200,1232,1350,1472,4096,8192,16384,32768,65487,65497,65507)
def family(ip):return socket.AF_INET6 if ":" in ip else socket.AF_INET
def addr(host,port):
    try:
        a=ipaddress.ip_address(host);return bytes([1 if a.version==4 else 4])+a.packed+struct.pack("!H",port)
    except ValueError:
        b=host.encode("ascii");assert 0<len(b)<=255;return b"\x03"+bytes([len(b)])+b+struct.pack("!H",port)
def exact(s,n):
    b=bytearray()
    while len(b)<n:
        v=s.recv(n-len(b))
        if not v:raise EOFError("short SOCKS or TCP read")
        b+=v
    return bytes(b)
def read_addr(s):
    k=exact(s,1)[0]
    if k==1:h=str(ipaddress.ip_address(exact(s,4)))
    elif k==4:h=str(ipaddress.ip_address(exact(s,16)))
    elif k==3:h=exact(s,exact(s,1)[0]).decode("ascii")
    else:raise ValueError("SOCKS ATYP")
    return h,struct.unpack("!H",exact(s,2))[0]
def connect(port,secret,cmd,host="0.0.0.0",dest=0,timeout=12):
    s=socket.create_connection(("127.0.0.1",port),timeout);s.settimeout(timeout)
    try:
        m=2 if secret else 0;s.sendall(bytes([5,1,m]))
        if exact(s,2)!=bytes([5,m]):raise ValueError("auth method")
        if m==2:
            p=secret.encode();s.sendall(b"\x01\x09hytr-link"+bytes([len(p)])+p)
            if exact(s,2)!=b"\x01\0":raise ValueError("auth failure")
        s.sendall(bytes([5,cmd,0])+addr(host,dest));v,r,z=exact(s,3)
        if v!=5 or z:raise ValueError("SOCKS version/reserved")
        a=read_addr(s)
        if r:raise Refused(r)
        return s,a
    except BaseException:s.close();raise
class Refused(Exception):pass
class UDP:
    def __init__(self,port,pw):
        self.control,relay=connect(port,pw,3);self.relay=("127.0.0.1" if relay[0]=="0.0.0.0" else relay[0],relay[1])
        if self.relay[0]!="127.0.0.1":raise ValueError("non-local relay")
        self.s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);self.s.bind(("127.0.0.1",0));self.s.settimeout(2)
    def __enter__(self):return self
    def __exit__(self,*_):self.close()
    def close(self):self.s.close();self.control.close()
    def send(self,h,p,b):self.s.sendto(b"\0\0\0"+addr(h,p)+b,self.relay)
    def recv(self,timeout=2):
        self.s.settimeout(timeout);b,src=self.s.recvfrom(65535)
        if src!=self.relay or b[:3]!=b"\0\0\0":raise ValueError("invalid SOCKS response")
        k=b[3];i={1:10,4:22}.get(k)
        if k==3:i=7+b[4]
        if i is None or len(b)<i:raise ValueError("invalid address")
        return b[i:]
    def echo(self,h,p,b,timeout=2):
        self.send(h,p,b);v=self.recv(timeout)
        if v!=b:raise AssertionError("UDP data boundary/integrity")
def listener(ip,p,typ):
    s=socket.socket(family(ip),typ);s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind((ip,p))
    if typ==socket.SOCK_STREAM:s.listen(128)
    return s
def serve(ready,log):
    lock=threading.Lock()
    def audit(**v):
        with lock:
            with open(log,"a") as f:f.write(json.dumps(v)+"\n")
    def tcp(c,src,ip,p):
        c.settimeout(45)
        n=0;h=hashlib.sha256()
        try:
            if p==PORT+1:time.sleep(3)  # real slow reader
            if p==PORT+2:c.setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack("ii",1,0));return
            while True:
                b=c.recv(16384)
                if not b:break
                n+=len(b);h.update(b);c.sendall(b)
            c.shutdown(socket.SHUT_WR)
        except OSError:pass
        finally:audit(kind="tcp",source=src[0],destination=ip,port=p,bytes=n,sha256=h.hexdigest());c.close()
    def recv_dns(q,src,s):
        try:
            i=12;labels=[]
            while q[i]:
                n=q[i];i+=1;labels.append(q[i:i+n].decode("ascii"));i+=n
            i+=1;t,cl=struct.unpack_from("!HH",q,i);name=".".join(labels).lower()
            audit(kind="dns",name=name,qtype=t,source=src[0])
            if name.startswith("timeout-"):return
            delay=.1 if name.startswith("d100-") else .5 if name.startswith("d500-") else 0
            if delay:time.sleep(delay)
            nx=name.startswith("nx-");ip=(BAD4 if name.startswith("denied-") else O4) if t==1 else (BAD6 if name.startswith("denied-") else O6)
            data=ipaddress.ip_address(ip).packed;answer=b""
            if t in (1,28) and cl==1 and not nx:answer=b"\xc0\x0c"+struct.pack("!HHIH",t,1,1,len(data))+data
            response=q[:2]+struct.pack("!HHHHH",0x8183 if nx else 0x8180,1,int(bool(answer)),0,0)+q[12:i+4]+answer
            s.sendto(response,src)
        except (OSError,ValueError,IndexError,struct.error):pass
    sel=selectors.DefaultSelector()
    with concurrent.futures.ThreadPoolExecutor(max_workers=256) as ex:
        for ip in (O4,O6,BAD4,BAD6):
            for p in (PORT,PORT+1,PORT+2,*range(PORT+10,PORT+27)):
                for typ in (socket.SOCK_STREAM,socket.SOCK_DGRAM):
                    s=listener(ip,p,typ);sel.register(s,selectors.EVENT_READ,(ip,p,typ))
            if ip in (O4,O6):
                s=listener(ip,53,socket.SOCK_DGRAM);sel.register(s,selectors.EVENT_READ,(ip,53,socket.SOCK_DGRAM))
        pathlib.Path(ready).touch()
        while True:
            for k,_ in sel.select(1):
                s=k.fileobj;ip,p,typ=k.data
                if typ==socket.SOCK_STREAM:
                    c,src=s.accept();ex.submit(tcp,c,src,ip,p)
                else:
                    b,src=s.recvfrom(65535)
                    if p==53:ex.submit(recv_dns,b,src,s)
                    else:
                        audit(kind="udp",source=src[0],destination=ip,port=p,bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
                        try:s.sendto(b,src)
                        except OSError as e:audit(kind="echo_error",error=str(e),destination=ip,port=p)
def tcp_check(port,pw,ip,count):
    b=bytes(range(256))*16384
    expected=hashlib.sha256(b).hexdigest()
    def one(i):
        s,_=connect(port,pw,1,ip,PORT,timeout=30)
        with s:
            def send():
                s.sendall(b);s.shutdown(socket.SHUT_WR)
            with concurrent.futures.ThreadPoolExecutor(1) as ex:
                f=ex.submit(send);h=hashlib.sha256();n=0
                while True:
                    q=s.recv(65536)
                    if not q:break
                    n+=len(q);h.update(q)
                f.result(timeout=30)
            if n!=len(b) or h.hexdigest()!=expected:raise AssertionError("TCP FIN/SHA mismatch")
            return {"case":i,"bytes_each_direction":n,"sha256":expected}
    with concurrent.futures.ThreadPoolExecutor(8) as ex:return list(ex.map(one,range(count)))
def size_check(port,pw,ip,count):
    out=[]
    with UDP(port,pw) as u:
        for size in (0,*SIZES):
            sent=got=0;errors={};attempted=0
            for n in range(1 if size==0 else count):
                attempted+=1
                b=(struct.pack("!I",n)+bytes(max(0,size-4)))[:size]
                try:u.send(ip,PORT,b);sent+=1
                except OSError as e:errors[str(e)]=errors.get(str(e),0)+1;break
                try:v=u.recv(.3)
                except socket.timeout:
                    if n>=9 and got==0:break
                    continue
                if v!=b:raise AssertionError("UDP byte mutation, stale or cross-talk at size "+str(size))
                got+=1
            out.append({"size":size,"offered":1 if size==0 else count,"attempted":attempted,"sent":sent,"echoed":got,"socket_errors":errors})
    return out
def dns_check(port,pw,ip):
    v=[]
    for label,n in (("d100",8),("d500",32)):
        with UDP(port,pw) as u, UDP(port,pw) as other:
            known=b"READY"+secrets.token_bytes(8);other.echo(ip,PORT,known)
            h=label+"-"+secrets.token_hex(4)+".lab.test";bs=[struct.pack("!I",i)+b"x"*60 for i in range(n)]
            for b in bs:u.send(h,PORT,b)
            other.echo(ip,PORT,known)
            got=[];end=time.monotonic()+3
            while len(got)<n and time.monotonic()<end:
                try:got.append(u.recv(max(.01,end-time.monotonic())))
                except socket.timeout:break
            if sorted(got)!=sorted(bs):raise AssertionError("free-budget deferred DNS loss "+label)
            v.append({"case":label,"name":h,"sent":n,"received":len(got)})
    for label in ("nx","denied","timeout"):
        with UDP(port,pw) as u:
            h=label+"-"+secrets.token_hex(4)+".lab.test";u.send(h,PORT,b"must-not-arrive")
            try:r=u.recv(11 if label=="timeout" else 1);raise AssertionError("DNS negative delivered "+repr(r))
            except socket.timeout:pass
            u.echo(ip,PORT,b"recovered")
            v.append({"case":label,"name":h})
    return v
def caps(port,pw,ip):
    clients=[];tcp=[]
    try:
        for i in range(512):clients.append(UDP(port,pw))
        try:
            a=UDP(port,pw);a.close();raise AssertionError("513th UDP association admitted")
        except Refused:pass
        # 16 per-association target slots, an extra target is rejected.
        with concurrent.futures.ThreadPoolExecutor(8) as ex:
            list(ex.map(lambda u:u.echo(ip,PORT,b"association"),clients))
        for p in range(PORT+10,PORT+25):clients[0].echo(ip,p,b"target")
        clients[0].send(ip,PORT+26,b"limit")
        try:clients[0].recv(.5);raise AssertionError("17th target admitted")
        except socket.timeout:pass
        # 512 base targets + 15 extra on first association + 497 = 1024.
        for u in clients[1:498]:u.echo(ip,PORT+10,b"global target")
        clients[498].send(ip,PORT+10,b"global overflow")
        try:clients[498].recv(.5);raise AssertionError("1025th target admitted")
        except socket.timeout:pass
        for i in range(256):
            c,_=connect(port,pw,1,ip,PORT+1);tcp.append(c)
        try:
            c,_=connect(port,pw,1,ip,PORT+1);c.close();raise AssertionError("769th operation admitted")
        except Refused:pass
        return {"associations":512,"association_overflow_refused":True,"target_limit":16,"target_global":1024,"operation_total":768,"operation_overflow_refused":True}
    finally:
        for c in tcp:c.close()
        for c in clients:c.close()

def overflow(port,pw,ip):
    v=[]
    for n,size in ((80,64),(40,16384)):
        with UDP(port,pw) as u, UDP(port,pw) as ready:
            ready.echo(ip,PORT,b"ready-before")
            host="d500-"+secrets.token_hex(4)+".lab.test"
            expected=[struct.pack("!I",i)+bytes(size-4) for i in range(n)]
            for b in expected:u.send(host,PORT,b)
            ready.echo(ip,PORT,b"ready-during")
            received=[];end=time.monotonic()+3
            while time.monotonic()<end:
                try:received.append(u.recv(max(.01,end-time.monotonic())))
                except socket.timeout:break
            if len(set(received))!=len(received) or any(b not in expected for b in received):raise AssertionError("overflow delivered duplicate or wrong payload")
            ready.echo(ip,PORT,b"ready-after")
            v.append({"name":host,"offered":n,"size":size,"received":len(received),"missing":n-len(received)})
    return v
def fragments(port,pw,ip):
    with UDP(port,pw) as u:
        got=[]
        for i in range(1,9):
            b=bytes([i])*4096
            u.send(ip,PORT,b)
            try:
                v=u.recv(.3)
                if v!=b:raise AssertionError("fragment mutation or replay")
                got.append(i)
            except socket.timeout:pass
        if set(got)!={1,2,4,5,7,8}:raise AssertionError("wrong fragment terminal outcomes "+repr(got))
        time.sleep(2.2);u.echo(ip,PORT,b"fresh fragment target")
        return {"received":got,"expected":[1,2,4,5,7,8],"expired":[3],"conflict":[6]}
def slow(port,pw,ip):
    s,_=connect(port,pw,1,ip,PORT+1,timeout=45)
    # Origin sleeps before reading, client also delays draining; full-duplex
    # transfer eventually completes without holding other associations.
    b=bytes(range(256))*32768
    with s:
        with concurrent.futures.ThreadPoolExecutor(1) as ex:
            def write():
                s.sendall(b);s.shutdown(socket.SHUT_WR)
            f=ex.submit(write);time.sleep(18)
            h=hashlib.sha256();n=0
            while True:
                q=s.recv(65536)
                if not q:break
                n+=len(q);h.update(q)
            f.result(timeout=45)
        if n!=len(b) or h.hexdigest()!=hashlib.sha256(b).hexdigest():raise AssertionError("slow TCP integrity")
    return {"bytes_each_direction":n,"sha256":h.hexdigest()}
def dns_wire(port,pw):
    # Actual legacy DNS hijack over the existing client protocol.
    with UDP(port,pw) as u:
        result=[]
        for typ in (1,28):
            name="fresh-"+secrets.token_hex(4)+".lab.test"
            qid=secrets.randbelow(65536)
            q=struct.pack("!HHHHHH",qid,0x100,1,0,0,0)+b"".join(bytes([len(x)])+x.encode() for x in name.split("."))+b"\0"+struct.pack("!HH",typ,1)
            t=time.monotonic();u.send(O4,53,q);r=u.recv(8)
            h=struct.unpack_from("!HHHHHH",r)
            if h[0]!=qid or not h[1]&0x8000 or h[1]&15!=0:raise AssertionError("invalid DNS reply")
            result.append({"name":name,"qtype":typ,"answers":h[3],"elapsed_s":time.monotonic()-t})
        return result

def reset(port,pw,ip):
    s,_=connect(port,pw,1,ip,PORT+2)
    with s:
        try:s.sendall(b"reset");v=s.recv(16)
        except (ConnectionResetError,BrokenPipeError):v=b""
        if v:raise AssertionError("reset unexpectedly delivered data")
    return tcp_check(port,pw,ip,1)
def flood(port,pw,ip):
    with UDP(port,pw) as u:
        end=time.monotonic()+15;n=0
        while time.monotonic()<end:
            try:u.send(ip,PORT,b"x"*1060);n+=1
            except OSError:break
            if n%100==0:time.sleep(.001)
        return {"offers":n}
def stale(port,pw,ip):
    u=UDP(port,pw)
    try:
        u.echo(ip,PORT,b"before-close")
        u.control.close();time.sleep(.25)
        with UDP(port,pw) as v:
            v.echo(ip,PORT,b"new-association")
            u.send(ip,PORT,b"stale")
            try:u.recv(.5);raise AssertionError("closed association admitted data")
            except socket.timeout:pass
            v.echo(ip,PORT,b"fresh-only")
        return {"stale_rejected":True}
    finally:u.close()
def main():
    a=argparse.ArgumentParser();a.add_argument("case",choices=("serve","tcp","sizes","dns","caps","echo","deny","overflow","fragments","slow","dns-wire","reset","flood","stale"));a.add_argument("--port",type=int,default=1080);a.add_argument("--secret");a.add_argument("--ip",default=O4);a.add_argument("--count",type=int,default=1000);a.add_argument("--ready");a.add_argument("--log");a.add_argument("--output");a.add_argument("--start-delay",type=float,default=0);p=a.parse_args()
    if p.case=="serve":serve(p.ready,p.log);return
    pw=pathlib.Path(p.secret).read_text() if p.secret else ""
    if p.start_delay:time.sleep(p.start_delay)
    if p.case=="tcp":r=tcp_check(p.port,pw,p.ip,p.count)
    elif p.case=="sizes":r=size_check(p.port,pw,p.ip,p.count)
    elif p.case=="dns":r=dns_check(p.port,pw,p.ip)
    elif p.case=="caps":r=caps(p.port,pw,p.ip)
    elif p.case=="overflow":r=overflow(p.port,pw,p.ip)
    elif p.case=="fragments":r=fragments(p.port,pw,p.ip)
    elif p.case=="slow":r=slow(p.port,pw,p.ip)
    elif p.case=="dns-wire":r=dns_wire(p.port,pw)
    elif p.case=="reset":r=reset(p.port,pw,p.ip)
    elif p.case=="flood":r=flood(p.port,pw,p.ip)
    elif p.case=="stale":r=stale(p.port,pw,p.ip)
    elif p.case=="deny":
        try:s,_=connect(p.port,pw,1,p.ip,PORT);s.close();raise AssertionError("forbidden TCP connected")
        except Refused:pass
        try:
            with UDP(p.port,pw) as u:
                u.send(p.ip,PORT,b"forbidden")
                try:u.recv(.5);raise AssertionError("forbidden UDP delivered")
                except socket.timeout:pass
        except Refused:pass
        r={"denied":p.ip}
    else:
        with UDP(p.port,pw) as u:u.echo(p.ip,PORT,b"fresh-marker")
        r={"echo":p.ip}
    pathlib.Path(p.output).write_text(json.dumps(r,indent=2)+"\n")
if __name__=="__main__":main()
