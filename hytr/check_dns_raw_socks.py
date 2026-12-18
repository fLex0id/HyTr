#!/usr/bin/env python3
"""Sequential exact release update on two independent, disposable systemd nodes.
No external network or real Telegram credentials; the client actually uses HY2,
TT and WG and the updater executes the candidate's real apply on each node.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
BASE_HASH = 'f729cb5a140db37182b4518f2b7be3bdea6a06a1fde92bb6ea27200fa72ce613'
G, E = 'hytr-roll-gw', 'hytr-roll-exit'
O = 'hytr-roll-origin'
ORIGIN = '93.184.216.34'
MARK = b'hytr rolling upgrade\n'


def run(*args, timeout=120, data=None, check=True):
    p = sp.run(list(map(str, args)), input=data, capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError(f'{args[:4]} failed rc={p.returncode}: {p.stdout[-3000:]!r} {p.stderr[-3000:]!r}')
    return p


def node(n, *args, **kw):
    return run('docker', 'exec', '-i', n, *args, **kw)


def script(n, *args, **kw):
    return node(n, 'bash', '/ci/node.sh', *args, **kw)


def wait_for(fn, limit=125):
    until = time.monotonic() + limit
    while time.monotonic() < until:
        try:
            if fn():
                return
        except (sp.TimeoutExpired, RuntimeError):
            pass
        time.sleep(1)
    raise RuntimeError('timed out waiting for condition')


def probe():
    p = node(G, 'curl', '-q', '--noproxy', '', '--proxy', 'socks5h://127.0.0.1:11080',
             '-fsS', '--connect-timeout', '2', '--max-time', '4',
             f'http://{ORIGIN}:18081/marker', check=False, timeout=8)
    return p.returncode == 0 and p.stdout == MARK


def udp_probe():
    assert node(G, 'python3', '-c', "import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout(8); s.sendto(b'udp-ci',('127.0.0.1',1054)); assert s.recv(64)==b'udp-ci'", timeout=12).returncode == 0


def dns_probe(origin):
    # DNS sniffing is intentional: the installed gateway must send this to
    # its configured DoH resolver through TrustTunnel, not to the UDP echo.
    # A unique name ensures that no cached answer can satisfy a later phase.
    qname=f"roll-{time.monotonic_ns()}.rolling-ci.test"
    dns = node(G,'dig','@127.0.0.1','-p','1054',qname,'A','+short','+noedns','+tries=1','+time=8',timeout=12,check=False)
    audit = [line for line in (origin/'doh.log').read_text().splitlines() if qname in line.split()]
    # A wrong exit or an incorrect DNS answer is an integrity failure, not
    # a retryable outage. Never accept an answer without the matching audit.
    assert all(line == f"93.184.216.35 {qname} A" for line in audit), f'wrong DoH source: {audit}'
    if dns.returncode:
        # Passive diagnostics only: inspect socket state; never restart services.
        for n in (G, E):
            p = node(n,'ss','-tnopi',check=False,timeout=3)
            print(f'HISTORY DNS timeout {n} sockets: '+p.stdout.decode(errors='replace')[-3500:],flush=True)
        raise RuntimeError(f'DNS probe rc={dns.returncode}: {dns.stdout[-500:]!r} {dns.stderr[-500:]!r}; origin audit={audit}')
    assert dns.stdout.strip()==b'203.0.113.42', dns.stdout
    assert audit, 'DoH request did not originate on VPS-2'


def bulk_probe():
    bulk = node(G,'curl','-q','--noproxy','','--proxy','socks5h://127.0.0.1:11080','-fsS','--connect-timeout','3','--max-time','30',f'http://{ORIGIN}:18081/bulk',timeout=35)
    assert len(bulk.stdout)==1048576 and hashlib.sha256(bulk.stdout).hexdigest()==hashlib.sha256(bytes(range(256))*4096).hexdigest()


def traffic(label,origin):
    wait_for(probe)
    udp_probe()
    dns_probe(origin)
    bulk_probe()
    print('PASS rolling upgrade TCP/UDP, DNS fixture and SHA256 bulk', label, flush=True)


def recovery_traffic(origin, started, limit=125):
    # The complete client path must converge within a single bounded window.
    # A TCP marker alone cannot establish that the DNS transport recovered.
    deadline = started + limit

    def stage(name, fn, max_attempt):
        attempt = 0
        while time.monotonic() + max_attempt <= deadline:
            attempt += 1
            try:
                if fn() is False:
                    raise RuntimeError('probe did not return expected marker')
            except (RuntimeError, sp.TimeoutExpired) as exc:
                print(f'RECOVERY {name} attempt={attempt} elapsed={time.monotonic()-started:.2f}s: {exc}', flush=True)
                time.sleep(1)
            else:
                print(f'PASS RECOVERY {name} attempts={attempt} elapsed={time.monotonic()-started:.2f}s', flush=True)
                return attempt
        raise RuntimeError(f'{name} did not recover within {limit}s total recovery budget')

    stage('TCP', probe, 8)
    udp_attempts = stage('UDP', udp_probe, 12)
    dns_attempts = stage('DoH', lambda: dns_probe(origin), 12)
    bulk_attempts = stage('SHA256 bulk', bulk_probe, 35)
    # Verify a fresh complete suite once DNS is back; no restarts, cached
    # DNS results or fallback are allowed. Integrity assertions fail directly.
    stage('TCP confirmation', probe, 8)
    stage('UDP confirmation', udp_probe, 12)
    stage('fresh DoH confirmation', lambda: dns_probe(origin), 12)
    elapsed = time.monotonic()-started
    assert elapsed <= limit, 'full client recovery exceeded deadline'
    result = dict(udp_attempts=udp_attempts, dns_attempts=dns_attempts, bulk_attempts=bulk_attempts, elapsed=round(elapsed, 2))
    print(f'RECOVERY DIAGNOSTIC {result}', flush=True)
    return result


def fault_recovery(label, origin):
    print(f'BEGIN transport fault recovery: {label}', flush=True)
    node(E,'systemctl','stop','hytr-transport.service')
    assert not probe(), 'direct fallback after link failure'
    started = time.monotonic()
    node(E,'systemctl','start','hytr-transport.service')
    result = recovery_traffic(origin, started)
    print(f'RECOVERY COMPARISON {label}: {result}', flush=True)
    return result


def version(n):
    return node(n, 'hytr', 'version').stdout.decode().strip()


def upgrade(n, candidate):
    # Sample actual client connections during the whole update; recovery is
    # mandatory, continuous availability is measured rather than assumed.
    wait_for(probe)
    attempts = []
    done = threading.Event()
    def sampler():
        while not done.is_set():
            start = time.monotonic()
            try:
                ok = probe()
            except (sp.TimeoutExpired, RuntimeError):
                ok = False
            attempts.append((start, time.monotonic(), ok))
            done.wait(.5)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(sampler)
        try:
            script(n, 'update', timeout=240)
            assert version(n) == f'hytr {candidate}'
            wait_for(probe)
        finally:
            done.set()
            future.result(timeout=12)
    bad = [x for x in attempts if not x[2]]
    outage = 0.0
    if bad:
        # Conservative observed failure span (including probe duration).
        outage = bad[-1][1] - bad[0][0]
    print(f'PASS rolling self_update {n}: probes={len(attempts)}, failed={len(bad)}, observed failure span={outage:.2f}s', flush=True)


def protect(n, extra):
    paths = ['/etc/tt/tt.conf', '/etc/tt/telegram.conf', '/etc/tt/phm-period',
             '/etc/hytr-link/meta.json', '/etc/hytr-link/wg.conf', '/etc/wireguard/wg-hytr.conf', '/etc/hytr-link/hysteria.json'] + extra
    return node(n, 'sha256sum', *paths).stdout


RAW_CLIENT = "import base64, http.client, socket, ssl, struct, sys\ndef exactly(s,n):\n    out=b''\n    while len(out)<n:\n        b=s.recv(n-len(out))\n        if not b: raise EOFError('SOCKS connection closed')\n        out+=b\n    return out\ns=socket.create_connection(('127.0.0.1',1080),timeout=8)\ns.sendall(b'\\x05\\x01\\x00')\nassert exactly(s,2)==b'\\x05\\x00'\ns.sendall(b'\\x05\\x01\\x00\\x01'+socket.inet_aton('93.184.216.34')+struct.pack('!H',18444))\nh=exactly(s,4)\nassert h[:3]==b'\\x05\\x00\\x00', h\nlength={1:4,4:16}.get(h[3])\nif h[3]==3: length=exactly(s,1)[0]\nassert length is not None\nexactly(s,length+2)\ns=ssl.create_default_context(cafile='/ci/doh-ca.crt').wrap_socket(s,server_hostname='93.184.216.34')\ns.settimeout(8)\nprint('READY',flush=True)\nfor command in sys.stdin:\n    name=command.strip()\n    if name=='quit': break\n    try:\n        labels=b''.join(bytes([len(x)])+x.encode('ascii') for x in name.split('.'))+b'\\0'\n        body=struct.pack('!HHHHHH',0x1234,0x0100,1,0,0,0)+labels+struct.pack('!HH',1,1)\n        path='/dns-query?dns='+base64.urlsafe_b64encode(body).decode().rstrip('=')\n        s.sendall(('GET '+path+' HTTP/1.1\\r\\nHost: 93.184.216.34:18444\\r\\nAccept: application/dns-message\\r\\n\\r\\n').encode())\n        response=http.client.HTTPResponse(s)\n        response.begin()\n        data=response.read()\n        if response.status!=200 or data[:2]!=b'\\x12\\x34' or data[-4:]!=bytes([203,0,113,42]):\n            raise ValueError(f'wrong response status={response.status} bytes={len(data)}')\n        print('OK',flush=True)\n    except Exception as e:\n        print(f'ERR {type(e).__name__}: {e}',flush=True)\n        break\ns.close()\n"

def raw_read(p, timeout=12):
    import select
    if not select.select([p.stdout], [], [], timeout)[0]:
        raise RuntimeError('raw SOCKS probe process did not reply')
    line=p.stdout.readline().strip()
    if not line:
        raise RuntimeError('raw SOCKS probe process exited: '+p.stderr.read(1000))
    return line


def raw_open():
    p=sp.Popen(['docker','exec','-i',G,'python3','-u','-c',RAW_CLIENT], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, text=True, bufsize=1)
    try:
        assert raw_read(p)=='READY', 'unexpected raw SOCKS startup'
        return p
    except BaseException:
        p.kill(); p.wait()
        raise


def raw_query(p, origin):
    qname=f'raw-{time.monotonic_ns()}.rolling-ci.test'
    p.stdin.write(qname+'\n');p.stdin.flush()
    result=raw_read(p)
    audit = [line for line in (origin/'doh.log').read_text().splitlines() if qname in line.split()]
    assert all(line == f"93.184.216.35 {qname} A" for line in audit), audit
    if result == 'OK':
        assert audit, 'raw reply did not use exit'
    print(f'RAW SOCKS result={result} query={qname} origin_audit={audit}',flush=True)
    return result == 'OK'


def raw_close(p):
    if p.poll() is None:
        p.terminate()
        try: p.wait(timeout=3)
        except sp.TimeoutExpired: p.kill();p.wait()


def raw_transport_trial(label, origin):
    # Raw SOCKS5 + verified TLS/HTTP, no sing-box data path.
    p=raw_open()
    try:
        assert raw_query(p, origin), 'raw baseline query failed'
        assert raw_query(p, origin), 'persistent raw baseline query failed'
        node(E,'systemctl','stop','hytr-transport.service')
        assert not probe(), 'direct fallback after link failure'
        node(E,'systemctl','start','hytr-transport.service')
        wait_for(probe)
        udp_probe()
        old_ok=raw_query(p, origin)
    finally:
        raw_close(p)
    fresh=raw_open()
    try:
        fresh_ok=raw_query(fresh, origin)
    finally:
        raw_close(fresh)
    assert fresh_ok, 'fresh raw connection not working'
    print(f'RAW DIAGNOSIS {label}: persistent_after_fault={old_ok} fresh_after_fault={fresh_ok}',flush=True)
    return old_ok

def main():
    assert os.geteuid() == 0 and os.environ.get('GITHUB_ACTIONS') == 'true'
    bins, baseline = map(lambda x: Path(x).resolve(), sys.argv[1:3])
    assert len(sys.argv) == 5, 'history test requires exact version and SHA256'
    historical_version, expected_hash = sys.argv[3:5]
    assert hashlib.sha256(baseline.read_bytes()).hexdigest() == expected_hash
    candidate = (ROOT / 'hytr/VERSION').read_text().strip()
    assert historical_version in ('0.4.0','0.4.1','0.4.2','0.4.4','0.4.5','0.4.6')
    print(f'HISTORY exact version={historical_version} sha256={expected_hash} close={os.getenv("HYTR_DOH_CLOSE", "0")}', flush=True)
    image = 'hytr-rolling-ci:local'
    existing = run('docker','ps','-a','--format','{{.Names}}').stdout.decode().splitlines()
    assert not {G,E}.intersection(existing), 'refusing to overwrite container'
    with tempfile.TemporaryDirectory(prefix='hytr-rolling-ci-') as tmp:
        d = Path(tmp); d.chmod(0o755)
        shutil.copy2(baseline,d/'baseline.sh')
        shutil.copy2(ROOT/'dist/hytr.sh',d/'candidate.sh')
        print('Pinned baseline SHA256',expected_hash,'candidate SHA256',hashlib.sha256((d/'candidate.sh').read_bytes()).hexdigest(),flush=True)
        shutil.copy2(ROOT/'hytr/check_rolling_upgrade_node.sh',d/'node.sh')
        shutil.copy2(bins.parent/'tt-server/trusttunnel_endpoint.sig', d/'endpoint.sig')
        (d/'bins').mkdir()
        for name in ('hysteria','sing-box','trusttunnel_endpoint','trusttunnel_client-hytr'):
            shutil.copy2(bins/name,d/'bins'/name)
        # Do not place artifacts or credentials in the Docker build context.
        ctx = d/'image'; ctx.mkdir()
        (ctx/'Dockerfile').write_text('''FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive container=docker
RUN apt-get update && apt-get install -y --no-install-recommends systemd systemd-sysv dbus python3 python3-venv openssl ca-certificates curl gnupg nginx nftables iproute2 wireguard-tools dnsutils qrencode util-linux libcap2-bin procps iputils-ping && rm -rf /var/lib/apt/lists/*
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
''')
        print('Building disposable systemd image',flush=True)
        sp.run(['docker','build','-t',image,str(ctx)],timeout=600,check=True)
        nodes=[]
        origin_created=False
        origins=[]
        try:
            for n in (G,E):
                run('docker','run','-d','--name',n,'--privileged','--cgroupns=private',
                    '--network=none','--tmpfs','/run','--tmpfs','/run/lock',
                    '-e','GITHUB_ACTIONS=true','-v',f'{d}:/ci:ro',image)
                nodes.append(n)
                wait_for(lambda: node(n,'systemctl','is-active','--quiet','multi-user.target',check=False).returncode==0,90)
            # Veth-only lab: separate gateway, exit and synthetic external origin.
            # No public requests, no Docker bridge, and no host routing changes.
            pg,pe=[run('docker','inspect','-f','{{.State.Pid}}',n).stdout.decode().strip() for n in (G,E)]
            run('ip','link','add','hyrwg0','type','veth','peer','name','hyrwe0')
            run('ip','link','set','hyrwg0','netns',pg)
            run('ip','link','set','hyrwe0','netns',pe)
            for n,iface,local,peer,ip6 in ((G,'hyrwg0','8.8.8.8','8.8.8.9','2606:4700:abcd::1'),(E,'hyrwe0','8.8.8.9','8.8.8.8','2606:4700:abcd::2')):
                node(n,'ip','addr','add',local+'/24','dev',iface)
                node(n,'ip','link','set',iface,'up')
                node(n,'ip','-6','addr','add',ip6+'/64','dev',iface,'nodad')
                node(n,'ip','route','add','default','via',peer)
            assert O not in run('ip','netns','list').stdout.decode().split(), 'existing origin namespace'
            run('ip','netns','add',O); origin_created=True
            run('ip','link','add','hyrwo0','type','veth','peer','name','hyrwo1')
            run('ip','link','set','hyrwo0','netns',pe)
            run('ip','link','set','hyrwo1','netns',O)
            node(E,'ip','addr','add','93.184.216.35/24','dev','hyrwo0')
            node(E,'ip','link','set','hyrwo0','up')
            node(E,'sysctl','-w','net.ipv4.ip_forward=1')
            run('ip','netns','exec',O,'ip','link','set','lo','up')
            run('ip','netns','exec',O,'ip','addr','add',ORIGIN+'/24','dev','hyrwo1')
            run('ip','netns','exec',O,'ip','link','set','hyrwo1','up')
            run('ip','netns','exec',O,'ip','route','add','default','via','93.184.216.35')
            # Trust an isolated CI CA, not an external resolver. The DoH
            # server has the external origin's IP SAN and a separate leaf key.
            origin=d/'origin';origin.mkdir()
            (origin/'marker').write_bytes(MARK)
            (origin/'bulk').write_bytes(bytes(range(256))*4096)
            (origin/'doh.log').touch()
            (origin/'doh.ext').write_text('subjectAltName=IP:93.184.216.34\nextendedKeyUsage=serverAuth\nbasicConstraints=critical,CA:FALSE\n')
            run('openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN=HYTR CI DoH CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign','-keyout',d/'doh-ca.key','-out',d/'doh-ca.crt')
            run('openssl','req','-new','-newkey','rsa:2048','-nodes','-subj','/CN=93.184.216.34','-keyout',origin/'doh.key','-out',origin/'doh.csr')
            run('openssl','x509','-req','-in',origin/'doh.csr','-CA',d/'doh-ca.crt','-CAkey',d/'doh-ca.key','-CAcreateserial','-days','2','-extfile',origin/'doh.ext','-out',origin/'doh.crt')
            (d/'doh-ca.key').unlink()
            # Do not serve the TLS private key as an HTTP fixture file.
            private=d/'doh-private';private.mkdir(mode=0o700)
            for name in ('doh.key','doh.crt','doh.csr','doh.ext'):
                (origin/name).rename(private/name)
            trace = d/'doh-trace.log'
            with trace.open('wb') as trace_out:
                origins.append(sp.Popen(['ip','netns','exec',O,sys.executable,str(ROOT/'hytr/check_rolling_doh.py'),str(private/'doh.crt'),str(private/'doh.key'),str(origin/'doh.log')],stdout=trace_out,stderr=trace_out))
            script(G,'initialize','gateway')
            token=node(G,'cat','/etc/hytr-link/code').stdout
            script(E,'initialize','server',data=token)
            script(E,'server')
            key=node(E,'hytr','key','ci').stdout
            assert key.startswith(b'ttgw:')
            script(G,'gateway',data=key,timeout=180)
            for n in (G,E):
                assert version(n)==f'hytr {historical_version}'
                if os.getenv('HYTR_HISTORY_MONITOR') == '1':
                    script(n,'monitor')
            origins.append(sp.Popen(['ip','netns','exec',O,sys.executable,'-m','http.server','18081','--bind',ORIGIN,'--directory',str(origin)],stdout=sp.DEVNULL,stderr=sp.DEVNULL))
            echo=f'''import socket
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(('{ORIGIN}',18083))
while True:
 d,a=s.recvfrom(65535)
 if d==b'udp-ci': s.sendto(d,a)
'''
            origins.append(sp.Popen(['ip','netns','exec',O,sys.executable,'-c',echo],stdout=sp.DEVNULL,stderr=sp.DEVNULL))
            users=json.loads(node(G,'cat','/etc/tt/hy-users.json').stdout)
            cfg={'log':{'level':'warn'},'inbounds':[{'type':'mixed','tag':'local','listen':'127.0.0.1','listen_port':11080},{'type':'direct','tag':'udp-test','listen':'127.0.0.1','listen_port':1054,'override_address':ORIGIN,'override_port':18083}], 'outbounds':[{'type':'hysteria2','tag':'hy','server':'127.0.0.1','server_port':18446,'password':users['users']['ci'],'obfs':{'type':'salamander','password':users['obfs']},'tls':{'enabled':True,'server_name':'gw-ci.test','certificate_path':'/etc/tt/fixture/cert.pem'}}],'route':{'final':'hy'}}
            node(G,'bash','-c','umask 077; cat >/tmp/rolling-client.json',data=json.dumps(cfg).encode())
            run('docker','exec','-d',G,'/usr/local/bin/sing-box','run','-c','/tmp/rolling-client.json')
            traffic(historical_version, origin)
            results = []
            for cycle in range(1,4):
                results.append(raw_transport_trial(f'{historical_version}/{cycle}', origin))
            print(f'RAW DIAGNOSIS SUMMARY {historical_version}: persistent={results}',flush=True)
            assert all(results), 'existing raw SOCKS/TLS connection failed after transport recovery'
        except BaseException:
            for n in nodes:
                # Only test-generated config/credentials; do not dump secrets.
                for command in [('systemctl','--failed','--no-pager'),('journalctl','-u','hytr-transport','-u','trusttunnel','-u','trusttunnel-client','-u','sing-box','-u','hytr-phm-hub','-n','60','--no-pager')]:
                    try:
                        p=node(n,*command,check=False,timeout=10)
                        print(n,p.stdout.decode(errors='replace')[-10000:],flush=True)
                    except Exception: pass
            raise
        finally:
            if 'trace' in locals() and trace.exists():
                print('HISTORY DoH origin connection trace (synthetic requests only)', flush=True)
                print(trace.read_text(errors='replace')[-24000:], flush=True)
            for p in origins:
                if p.poll() is None: p.terminate();p.wait(timeout=10)
            for n in reversed(nodes): run('docker','rm','-f',n,check=False)
            if origin_created: run('ip','netns','del',O,check=False)
            for iface in ('hyrwg0','hyrwe0','hyrwo0','hyrwo1'): run('ip','link','del',iface,check=False)
            run('docker','image','rm',image,check=False)


if __name__=='__main__':
    main()
