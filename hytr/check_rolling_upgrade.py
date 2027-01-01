#!/usr/bin/env python3
"""Sequential exact release update on two independent, disposable systemd nodes.
No external network or real Telegram credentials; the client actually uses HY2,
TT and WG and the updater executes the candidate's real apply on each node.
"""
import concurrent.futures
import ci_rolling_assets as assets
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
BASE_HASH = '83c4c23fddf6c3443067e1158b0b4499e3035abb4110a7576a6a059074d98cda'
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
    assert all(line == f"93.184.216.36 {qname} A" for line in audit), f'wrong DoH source: {audit}'
    if dns.returncode:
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
    # HTTP server and UDP echo report observed source, independently of config.
    assert "93.184.216.36" in (origin/"http.log").read_text()
    assert "93.184.216.36" in (origin/"udp.log").read_text().splitlines()
    rules=json.loads(node(G,"nft","-j","list","table","inet","hytr048_observe").stdout)["nftables"]
    counts=[expr["counter"]["packets"] for item in rules if "rule" in item
            for expr in item["rule"]["expr"] if "counter" in expr]
    assert len(counts)==1 and counts[0]>0,counts
    assert b"ipv6_available = false" in node(E,"cat","/opt/trusttunnel/vpn.toml").stdout
    print("PASS observed IPv6 transport packets",counts,"and TCP/UDP/DNS dedicated IPv4 egress",flush=True)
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


def main(benchmark=None):
    assert os.geteuid() == 0 and os.environ.get('GITHUB_ACTIONS') == 'true'
    baseline = Path(sys.argv[1]).resolve()
    assert sys.argv[2:] in ([], ["--rollback"])
    assert hashlib.sha256(baseline.read_bytes()).hexdigest() == BASE_HASH
    candidate = (ROOT / 'hytr/VERSION').read_text().strip()
    assert tuple(map(int, candidate.split('.'))) >= (0, 4, 6)
    image = 'hytr-rolling-ci:local'
    existing = run('docker','ps','-a','--format','{{.Names}}').stdout.decode().splitlines()
    assert not {G,E}.intersection(existing), 'refusing to overwrite container'
    with tempfile.TemporaryDirectory(prefix='hytr-rolling-ci-') as tmp:
        d = Path(tmp); d.chmod(0o755)
        shutil.copy2(baseline,d/'baseline.sh')
        shutil.copy2(ROOT/'dist/hytr.sh',d/'candidate.sh')
        print('Pinned baseline SHA256', hashlib.sha256(baseline.read_bytes()).hexdigest(),
              'candidate SHA256',
              hashlib.sha256((d/'candidate.sh').read_bytes()).hexdigest(),flush=True)
        shutil.copy2(ROOT/'hytr/check_rolling_upgrade_node.sh',d/'node.sh')
        selected = 'candidate' if benchmark and benchmark.label == 'B' else 'baseline'
        initial = candidate if selected == 'candidate' else '0.4.7'
        kits = benchmark.kits(d, candidate) if benchmark else assets.kits(d, candidate)
        shutil.copy2(ROOT/'hytr/ci_rolling_curl.py', d/'curl.py')
        # Do not place artifacts or credentials in the Docker build context.
        ctx = d/'image'; ctx.mkdir()
        (ctx/'Dockerfile').write_text('''FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive container=docker
RUN apt-get update && apt-get install -y --no-install-recommends systemd systemd-sysv dbus python3 python3-venv openssl ca-certificates curl gnupg nginx nftables iproute2 wireguard-tools dnsutils qrencode util-linux libcap2-bin procps iputils-ping && rm -rf /var/lib/apt/lists/*
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
''')
        if benchmark:
            imagefile = ctx/'Dockerfile'
            imagefile.write_text(imagefile.read_text().replace('iputils-ping &&', 'iputils-ping iperf3 &&'))
        if os.environ.get('HYTR_CI_ROCKY') == '10':
            image = 'hytr-rocky10-ci:local'
        else:
            print('Building disposable systemd image',flush=True)
            sp.run(['docker','build','-t',image,str(ctx)],timeout=600,check=True)
        nodes=[]
        origin_created=False
        origins=[]
        try:
            for n in (G,E):
                run('docker','run','-d','--name',n,'--privileged','--cgroupns=private',
                    '--network=none','--tmpfs','/run','--tmpfs','/run/lock',
                    '-e','GITHUB_ACTIONS=true','-e','HYTR_ACCEPT_DOWNLOADS=1','-v',f'{d}:/ci:ro',image)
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
            node(G,'ip','addr','add','8.8.8.10/24','dev','hyrwg0')
            assert O not in run('ip','netns','list').stdout.decode().split(), 'existing origin namespace'
            run('ip','netns','add',O); origin_created=True
            run('ip','link','add','hyrwo0','type','veth','peer','name','hyrwo1')
            run('ip','link','set','hyrwo0','netns',pe)
            run('ip','link','set','hyrwo1','netns',O)
            node(E,'ip','addr','add','93.184.216.35/24','dev','hyrwo0')
            node(E,'ip','addr','add','93.184.216.36/24','dev','hyrwo0')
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
            h2 = os.environ.get('HYTR_H2_ORIGIN')
            resolver = [h2] if h2 else [sys.executable, str(ROOT/'hytr/check_rolling_doh.py')]
            with (d/'protocol.log').open('wb') as trace:
                origins.append(sp.Popen(['ip','netns','exec',O,*resolver,str(private/'doh.crt'),str(private/'doh.key'),str(origin/'doh.log')],stdout=trace,stderr=trace))
            script(G,'initialize','gateway',selected)
            token=node(G,'cat','/etc/hytr-link/code').stdout
            script(E,'initialize','server',selected,data=token)
            script(E,'server')
            key=node(E,'hytr','key','ci').stdout
            assert key.startswith(b'ttgw:')
            script(G,'gateway',data=key,timeout=180)
            # Observe packets, not configuration text. Both Reverse/Direct
            # fixtures must exchange outer IPv6 packets between the actual nodes.
            node(G,'nft','-f','-',data=b'table inet hytr048_observe { chain incoming { type filter hook input priority -195; policy accept; iifname "hyrwg0" ip6 saddr 2606:4700:abcd::2 ip6 daddr 2606:4700:abcd::1 meta l4proto udp counter; }\n}\n')
            for n in (G,E):
                script(n,'monitor')
                assert version(n)=='hytr ' + initial
                assets.verify(node, n, G, initial, kits[initial])
            origins.append(sp.Popen(['ip','netns','exec',O,sys.executable,'-m','http.server','18081','--bind',ORIGIN,'--directory',str(origin)],stdout=(origin/'http.log').open('ab'),stderr=sp.STDOUT))
            echo=f'''import socket
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(('{ORIGIN}',18083))
while True:
 d,a=s.recvfrom(65535)
 if d==b'udp-ci':
  print(a[0],flush=True); s.sendto(d,a)
'''
            origins.append(sp.Popen(['ip','netns','exec',O,sys.executable,'-c',echo],stdout=(origin/'udp.log').open('ab'),stderr=sp.STDOUT))
            users=json.loads(node(G,'cat','/etc/tt/hy-users.json').stdout)
            cfg={'log':{'level':'warn'},'inbounds':[{'type':'mixed','tag':'local','listen':'127.0.0.1','listen_port':11080},{'type':'direct','tag':'udp-test','listen':'127.0.0.1','listen_port':1054,'override_address':ORIGIN,'override_port':18083}], 'outbounds':[{'type':'hysteria2','tag':'hy','server':'8.8.8.10','server_port':18446,'password':users['users']['ci'],'obfs':{'type':'salamander','password':users['obfs']},'tls':{'enabled':True,'server_name':'gw-ci.test','certificate_path':'/etc/tt/fixture/cert.pem'}}],'route':{'final':'hy'}}
            if benchmark:
                benchmark.client(cfg)
            node(G,'bash','-c','umask 077; cat >/tmp/rolling-client.json',data=json.dumps(cfg).encode())
            generator = '/ci/0.4.7/sing-box/sing-box' if benchmark else '/usr/local/bin/sing-box'
            run('docker','exec','-d',G,generator,'run','-c','/tmp/rolling-client.json')
            if benchmark:
                return benchmark.exercise(origin)
            traffic('0.4.7 / 0.4.7',origin)
            baseline_recovery = fault_recovery('0.4.7 / 0.4.7', origin)
            gp=['/etc/tt/ru-direct.list','/etc/tt/ru-proxy.list','/etc/tt/hy-users.json','/etc/tt/endpoint.json','/etc/tt/endpoint.ip','/etc/tt/fixture/cert.pem','/etc/tt/fixture/key.pem','/etc/hytr-link/cert.pem','/etc/hytr-link/key.pem']
            ep=['/opt/trusttunnel/credentials.toml','/etc/tt/certs/vpn-ci.test/fullchain.pem','/etc/tt/certs/vpn-ci.test/privkey.pem']
            before={G:protect(G,gp),E:protect(E,ep)}
            accepted = {}
            upgrade(E,candidate)
            accepted[E] = assets.verify(node, E, G, candidate, kits[candidate], kits['0.4.7'])
            assets.verify(node, G, G, '0.4.7', kits['0.4.7'])
            assert version(G)=='hytr 0.4.7'
            assert protect(E,ep)==before[E] and protect(G,gp)==before[G]
            node(E,'systemctl','is-active','--quiet','hytr-phm-hub.service')
            traffic('0.4.7 / candidate',origin)
            upgrade(G,candidate)
            accepted[G] = assets.verify(node, G, G, candidate, kits[candidate], kits['0.4.7'])
            installed_dns = json.loads(node(G,'cat','/etc/sing-box/config.json').stdout)['dns']
            assert installed_dns['rules'][-3:] == [
                {'action':'evaluate','server':'dns-remote','timeout':'3s'},
                {'match_response':True,'action':'respond'},
                {'action':'route','server':'dns-remote','timeout':'7s'},
            ], 'new retry rules not installed by real updater'
            remote_dns = next(x for x in installed_dns['servers'] if x['tag']=='dns-remote')
            assert remote_dns['detour']=='proxy'
            assert remote_dns['headers']=={'Connection':'close'}, 'single-use external HTTPS not installed by real updater'
            traffic('candidate / candidate',origin)
            for n,paths in ((G,gp),(E,ep)):
                assert protect(n,paths)==before[n]
                node(n,'systemctl','is-active','--quiet','hytr-phm.timer')
                upgrade(n,candidate)  # real same-version update must be a no-op
                node(n,'hytr','components','update', timeout=180)
                assert accepted[n] == assets.verify(node, n, G, candidate, kits[candidate], kits['0.4.7'])
                assert protect(n,paths)==before[n]
            # New hub is reachable on the actual private interface, and must
            # store a fresh sample from the real migrated VPS-1 timer.
            def telemetry():
                node(G,'systemctl','start','hytr-phm.service',check=False,timeout=100)
                p=node(E,'cat','/var/lib/tt/phm/hub.json',check=False)
                if p.returncode: return False
                return bool(json.loads(p.stdout).get('peer',{}).get('snapshot'))
            wait_for(telemetry,180)
            print('PASS rolling update real central telemetry',flush=True)
            candidate_recovery = fault_recovery('candidate / candidate', origin)
            print(f'RECOVERY A/B baseline={baseline_recovery} candidate={candidate_recovery}', flush=True)
            # Do not relax the original acceptance criteria. Additional
            # retries only diagnose recovery and compare the two revisions.
            assert candidate_recovery['udp_attempts'] == 1, 'candidate UDP did not recover on the original first attempt'
            assert candidate_recovery['dns_attempts'] == 1, 'candidate DNS exceeded the original 8s query timeout'
            assert candidate_recovery['bulk_attempts'] == 1, 'candidate bulk transfer did not pass on the original first attempt'
            # The inherited stale-connection fault was intermittent in the
            # historical lab. Exercise two additional genuine interruptions
            # after rolling update; each uses the original hard criteria.
            for cycle in (2, 3):
                result = fault_recovery(f'candidate / candidate cycle={cycle}', origin)
                assert all(result[k] == 1 for k in ('udp_attempts', 'dns_attempts', 'bulk_attempts')), f'first-attempt recovery failed in cycle {cycle}: {result}'
            print('PASS three original-budget Link recovery cycles after rolling update', flush=True)
            # Valid negative replies are not a transport failure and must
            # never trigger a second DNS transaction.
            neg=f'negative-{time.monotonic_ns()}.negative-ci.test'
            p=node(G,'dig','@127.0.0.1','-p','1054',neg,'A','+noedns','+tries=1','+time=8',timeout=12)
            assert b'status: NXDOMAIN' in p.stdout, p.stdout
            assert [x for x in (origin/'doh.log').read_text().splitlines() if neg in x.split()] == [f'93.184.216.36 {neg} A']
            print('PASS valid NXDOMAIN returned without duplicate DoH transaction',flush=True)
            cached = f'cache-{time.monotonic_ns()}.rolling-ci.test'
            for _ in range(2):
                reply = node(G,'dig','@127.0.0.1','-p','1054',cached,'A','+short','+noedns','+tries=1','+time=8',timeout=12)
                assert reply.stdout.strip() == b'203.0.113.42'
            assert [x for x in (origin/'doh.log').read_text().splitlines() if cached in x.split()] == [f'93.184.216.36 {cached} A']
            if h2:
                trace = [s for s in (d/'protocol.log').read_text().splitlines() if s.startswith('H2QUERY ')]
                peers = [s.split()[1] for s in trace]
                assert len(trace) == len((origin/'doh.log').read_text().splitlines()) >= 7
                assert len(set(peers)) == len(peers) and all(' HTTP/2.0 ' in s for s in trace)
                print('PASS HTTP/2 single-use connections', len(peers), flush=True)
            print('PASS cache: two replies, one origin request. User lists retained. Protocol',
                  'HTTP/2' if h2 else 'HTTP/1.1', flush=True)
            print('PASS original recovery criteria and isolated baseline comparison', flush=True)
            if '--rollback' in sys.argv:
                # The candidate manager stays installed. Restore only the
                # retained v0.4.7 executables, then reapply the approved set.
                old = (kits[candidate][0], kits['0.4.7'][1])
                for n, paths in ((E, ep),):
                    node(n, 'hytr', 'components', 'rollback', timeout=240)
                    assets.verify(node, n, G, 'rollback', old, kits[candidate])
                    assert protect(n, paths) == before[n]
                traffic('retained 0.4.7 binaries', origin)
                for n, paths in ((E, ep),):
                    node(n, 'hytr', 'components', 'update', timeout=240)
                    assets.verify(node, n, G, 'reapply', kits[candidate], old)
                    assert protect(n, paths) == before[n]
                traffic('reapplied candidate', origin)
                print('PASS explicit server rollback and reapply, gateway untouched, original credentials intact', flush=True)
            print('PASS exact release rolling upgrade, unchanged keys/config, mixed versions, real TCP/UDP, monitor migration and no direct fallback',flush=True)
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
            for p in origins:
                if p.poll() is None: p.terminate();p.wait(timeout=10)
            for n in reversed(nodes): run('docker','rm','-f',n,check=False)
            if origin_created: run('ip','netns','del',O,check=False)
            for iface in ('hyrwg0','hyrwe0','hyrwo0','hyrwo1'): run('ip','link','del',iface,check=False)
            if not benchmark:
                run('docker','image','rm',image,check=False)


if __name__=='__main__':
    main()
