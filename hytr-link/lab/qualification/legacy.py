"""Exact A-size parity input and stock B config from the pinned HYTR renderer.
Preparation downloads/builds immutable inputs only, on disposable VM.
Containers run only when invoked by the qualification driver inside U3.
"""
import argparse,hashlib,importlib.util,json,os,pathlib,shutil,subprocess,sys,time
from stand import D,G4,G6,O4,UID,SUID,record,run,sha
STABLE="4b2a34fb35838f2325fddd6d52a5bb987a5bea5e"
INSTALLER="83c4c23fddf6c3443067e1158b0b4499e3035abb4110a7576a6a059074d98cda"
IMAGE="hytr-link-qual-a:0.4.7"
SERVICES={"hytr-transport":"hysteria2","trusttunnel":"trusttunnel-server","sing-box":"sing-box","trusttunnel-client":"hytr-client"}
def require_source(base):
    if run("git","-C",base,"rev-parse","HEAD").strip()!=STABLE or run("git","-C",base,"status","--porcelain","--untracked-files=no").strip():raise RuntimeError("A source must be pristine pinned 0.4.7")
def prepare(base,out):
    require_source(base);out.mkdir(mode=0o755)
    run("python3",base/"hytr/build.py",cwd=base,timeout=120)
    script=base/"dist/hytr.sh"
    if sha(script)!=INSTALLER:raise RuntimeError("stable installer SHA mismatch")
    shutil.copyfile(script,out/"candidate.sh")
    for p,n in (("hytr/check_rolling_upgrade_node.sh","node.sh"),("hytr/ci_rolling_curl.py","curl.py")):shutil.copyfile(base/p,out/n)
    (out/"0.4.6").mkdir() # original CI initializer expects existing fixture dir; no old component used
    sys.path.insert(0,str(base/"build"))
    import component_registry as reg
    import platform
    lock=reg.load();machine=platform.machine();dst=out/"0.4.7";dst.mkdir()
    urls={};hashes={}
    for service,name in SERVICES.items():
        c,asset=reg.resolve(lock,name,machine)
        bin=reg.prepare(lock,name,machine,dst/name,cache=dst/"cache",native=True)
        source=dst/"cache"/reg.identity(lock,name,machine)/asset["sha256"]
        reg.verify(source,asset["sha256"]);urls[asset["url"]]=str(source.relative_to(out));hashes[service]=reg.digest(bin)
    record(dst/"sources.json",urls)
    # Certificate only for isolated synthetic DoH trust; no external credentials.
    run("openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","2","-subj","/CN=HYTR isolated A root","-addext","basicConstraints=critical,CA:TRUE","-keyout",out/"doh-ca.key","-out",out/"doh-ca.crt")
    (out/"doh-ca.key").unlink()
    image_dir=out/"image";image_dir.mkdir()
    (image_dir/"Dockerfile").write_text("""FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive container=docker
RUN apt-get update && apt-get install -y --no-install-recommends systemd systemd-sysv dbus python3 python3-venv openssl ca-certificates curl gnupg nginx nftables iproute2 wireguard-tools dnsutils qrencode util-linux libcap2-bin procps iputils-ping && rm -rf /var/lib/apt/lists/*
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
""")
    run("docker","build","-t",IMAGE,image_dir,timeout=900)
    image=run("docker","image","inspect","-f","{{.Id}}",IMAGE).strip()
    record(out/"inputs.json",{"stable":STABLE,"installer":INSTALLER,"lock":sha(base/"components.lock.json"),"image_id":image,"component_elf":hashes,"files":{str(p.relative_to(out)):sha(p) for p in out.rglob("*") if p.is_file()}})
def validate(base,out):
    require_source(base);v=json.loads((out/"inputs.json").read_text())
    if v["stable"]!=STABLE or v["installer"]!=INSTALLER or v["lock"]!=sha(base/"components.lock.json"):raise RuntimeError("A input provenance")
    for n,h in v["files"].items():
        p=out/n
        if not p.is_file() or sha(p)!=h:raise RuntimeError("A artifact mismatch: "+n)
    if run("docker","image","inspect","-f","{{.Id}}",IMAGE).strip()!=v["image_id"]:raise RuntimeError("A container image mismatch")
    return v
def render_stock(base,work,listen,secret):
    require_source(base)
    work.mkdir(mode=0o750);os.chown(work,0,SUID)
    users={"users":{"lab":os.urandom(32).hex()},"obfs":os.urandom(32).hex()}
    record(work/"hy-users.json",users)
    run("openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1","-nodes","-days","2","-subj","/CN=gw-ci.test","-addext","subjectAltName=DNS:gw-ci.test","-keyout",work/"ingress.key","-out",work/"ingress.crt")
    # Execute exact baseline sources as composed by its Python renderer.
    env=dict(os.environ,TT_ETC=str(work),TT_SB_VERSION="1.14.12")
    source="\n".join((base/p).read_text() for p in ("src/hytr/py/common.py","src/hytr/py/gateway.py","hytr/ingress.py"))
    scope={"__name__":"hytr_legacy_renderer"}
    saved=dict(os.environ)
    try:
        os.environ.update(env);exec(compile(source,"HYTR-0.4.7-renderer","exec"),scope)
        cfg=scope["build_singbox"]({"HY_LISTEN":listen,"HY_PORT":"18446","HY_MODE":"salamander","HY_CERT":str(work/"ingress.crt"),"HY_KEY":str(work/"ingress.key"),"DOH":"custom","DOH_URL":"https://198.19.0.2:18444/dns-query","RU_DIRECT":"0","UDP_MODE":"tunnel"})
    finally:os.environ.clear();os.environ.update(saved)
    # The only backend differences are local RFC1929 credentials. Mark and
    # port already present in A. No fabricated test-in or route rewrite.
    original=json.loads(json.dumps(cfg));proxy=next(x for x in cfg["outbounds"] if x["tag"]=="proxy")
    assert proxy["server_port"]==1080 and proxy["routing_mark"]==0x54544832
    proxy.update(username="hytr-link",password=secret)
    for name,value in (("A-render.json",original),("B-render.json",cfg)):
        record(work/name,value);os.chmod(work/name,0o640);os.chown(work/name,0,SUID)
    client={"log":{"level":"warn"},"inbounds":[{"type":"mixed","tag":"local","listen":"127.0.0.1","listen_port":19080}],"outbounds":[{"type":"hysteria2","tag":"hy","server":"127.0.0.1" if listen=="0.0.0.0" else "::1","server_port":18446,"password":users["users"]["lab"],"obfs":{"type":"salamander","password":users["obfs"]},"tls":{"enabled":True,"server_name":"gw-ci.test","certificate_path":str(work/"ingress.crt")}}],"route":{"final":"hy"}}
    record(work/"client.json",client);os.chmod(work/"client.json",0o600)
    return cfg
class ExactA:
    def __init__(self,stand,inputs,out):
        self.stand=stand;self.inputs=inputs;self.out=out;self.names={r:f"hytr-qual-A-{r}-{os.getpid()}" for r in ("g","e")};self.origin=f"hytr-link-lab-A-o-{os.getpid()}";self.containers=[];self.net=False;self.jobs=[]
    def node(self,r,*a,**kw):return run("docker","exec","-i",self.names[r],*a,**kw)
    def start(self):
        for r,cs in (("g",self.stand.cpus[:2]),("e",self.stand.cpus[2:4])):
            run("docker","run","-d","--name",self.names[r],"--privileged","--cgroupns=private","--network=none","--cpuset-cpus",",".join(map(str,cs)),"--cpus","2","--memory","512m","--memory-swap","512m","--tmpfs","/run","--tmpfs","/run/lock","-e","GITHUB_ACTIONS=true","-e","HYTR_ACCEPT_DOWNLOADS=1","-v",f"{self.inputs}:/ci:ro","-v",f"{D}:/qual:ro",IMAGE)
            self.containers.append(self.names[r])
        deadline=time.monotonic()+90
        for r in ("g","e"):
            while time.monotonic()<deadline:
                try:self.node(r,"systemctl","is-active","--quiet","multi-user.target");break
                except subprocess.CalledProcessError:time.sleep(1)
            else:raise RuntimeError("A systemd not ready")
        pg,pe=[run("docker","inspect","-f","{{.State.Pid}}",self.names[r]).strip() for r in ("g","e")]
        # Keep identical isolated veth topology, legacy test fixture addresses.
        run("ip","link","add","qa-g"+str(os.getpid()),"type","veth","peer","name","qa-e"+str(os.getpid()))
        for r,pid,tmp,dev,ip,peer,ip6 in (("g",pg,"qa-g"+str(os.getpid()),"hyrwg0","8.8.8.8","8.8.8.9","2606:4700:abcd::1"),("e",pe,"qa-e"+str(os.getpid()),"hyrwe0","8.8.8.9","8.8.8.8","2606:4700:abcd::2")):
            run("ip","link","set",tmp,"netns",pid);self.node(r,"ip","link","set",tmp,"name",dev)
            self.node(r,"ip","addr","add",ip+"/24","dev",dev);self.node(r,"ip","link","set",dev,"mtu",str(self.stand.a.mtu),"up");self.node(r,"ip","-6","addr","add",ip6+"/64","dev",dev,"nodad")
            self.node(r,"ip","route","add","default","via",peer)
        run("ip","netns","add",self.origin);self.net=True
        run("ip","netns","exec",self.origin,"ip","link","set","lo","up")
        a="qa-o"+str(os.getpid());b="qa-x"+str(os.getpid())
        run("ip","link","add",a,"type","veth","peer","name",b)
        run("ip","link","set",a,"netns",pe);run("ip","link","set",b,"netns",self.origin)
        self.node("e","ip","link","set",a,"name","hyrwo0")
        for ip in ("93.184.216.35/24","198.19.0.1/24","2001:db8:20::1/64"):
            self.node("e","ip","addr","add",ip,"dev","hyrwo0",*(["nodad"] if ":" in ip else []))
        self.node("e","ip","link","set","hyrwo0","mtu",str(self.stand.a.mtu),"up")
        self.node("e","sysctl","-w","net.ipv4.ip_forward=1")
        for ip in ("93.184.216.34/24","198.19.0.2/24","198.19.0.3/24","2001:db8:20::2/64","2001:db8:20::3/64"):
            run("ip","-n",self.origin,"addr","add",ip,"dev",b,*(["nodad"] if ":" in ip else []))
        run("ip","-n",self.origin,"link","set",b,"mtu",str(self.stand.a.mtu),"up");run("ip","-n",self.origin,"route","add","default","via","93.184.216.35")
        # No external path. Original stable installer CI fixture, no component substitution.
        self.node("g","bash","/ci/node.sh","initialize","gateway","candidate",timeout=180)
        token=self.node("g","cat","/etc/hytr-link/code")
        self.node("e","bash","/ci/node.sh","initialize","server","candidate",input=token,timeout=180)
        self.node("e","bash","/ci/node.sh","server",timeout=180)
        key=self.node("e","hytr","key","ci")
        self.node("g","bash","/ci/node.sh","gateway",input=key,timeout=180)
        manifest=json.loads((self.inputs/"inputs.json").read_text())
        actual={}
        for r,units in (("g",("sing-box","hytr-transport","trusttunnel-client")),("e",("hytr-transport","trusttunnel"))):
            if self.node(r,"hytr","version").strip()!="hytr 0.4.7":raise RuntimeError("A version mismatch")
            if self.node(r,"sha256sum","/usr/local/sbin/hytr").split()[0]!=INSTALLER:raise RuntimeError("A installed script mismatch")
            for u in units:
                pid=self.node(r,"systemctl","show",u,"-p","MainPID","--value").strip()
                h=self.node(r,"sha256sum","/proc/"+pid+"/exe").split()[0]
                if h!=manifest["component_elf"][u]:raise RuntimeError("A live ELF mismatch "+u)
                actual[r+"/"+u]=h
        record(self.out/"A-live.json",actual)
        ready=self.out/"A-origin.ready";log=self.out/"A-origin.jsonl"
        p=self.stand.spawn(["ip","netns","exec",self.origin,"python3",D/"functional.py","serve","--ready",ready,"--log",log],self.out/"A-origin.log");self.jobs.append(p)
        until=time.monotonic()+10
        while not ready.exists() and time.monotonic()<until:time.sleep(.1)
        if not ready.exists():raise RuntimeError("A origin failed")
    def set_mtu(self,mtu):
        self.node("g","ip","link","set","hyrwg0","mtu",str(mtu))
        self.node("e","ip","link","set","hyrwe0","mtu",str(mtu))
        self.node("e","ip","link","set","hyrwo0","mtu",str(mtu))
        run("ip","-n",self.origin,"link","set","qa-x"+str(os.getpid()),"mtu",str(mtu))
    def sizes(self,mtu=1280):
        # Original stock test-in; exact same user datagrams; no patched A.
        result=self.node("g","python3","/qual/functional.py","sizes","--port","18080","--ip",O4,"--count","1000","--output","/tmp/A-sizes.json",timeout=900)
        v=json.loads(self.node("g","cat","/tmp/A-sizes.json"));record(self.out/f"A-sizes-{mtu}.json",v);return v
    def close(self):
        for p in self.jobs:self.stand.stop(p)
        for n in self.containers:subprocess.run(["docker","rm","-f",n],check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30)
        if self.net:subprocess.run(["ip","netns","del",self.origin],check=False)
def main():
    p=argparse.ArgumentParser();p.add_argument("--base",required=True,type=pathlib.Path);p.add_argument("--out",required=True,type=pathlib.Path);p.add_argument("--render",choices=("0.0.0.0","::"));p.add_argument("--secret");a=p.parse_args()
    if os.environ.get("HYTR_LINK_DISPOSABLE")!="YES":raise RuntimeError("disposable VM only")
    if a.render:render_stock(a.base.resolve(),a.out.resolve(),a.render,pathlib.Path(a.secret).read_text())
    else:prepare(a.base.resolve(),a.out.resolve())
if __name__=="__main__":main()
