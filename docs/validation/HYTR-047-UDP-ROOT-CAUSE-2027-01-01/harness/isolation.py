from datetime import datetime, timezone
from drive import *
from provision import shared
import secrets

def deploy():
    secret = secrets.token_urlsafe(27) + "\n"
    for role in ("gw", "client"):
        run(role,"bash","-c",f"umask 077; cat > {BASE}/lan-secret",stdin=secret)
    def upload(role):
        shared(role,'isolate-role.sh')
        for name in ('role.sh','observe.py'):
            run(role,'bash','-c',f'cat > {BASE}/{name}',stdin=(ROOT/'stage'/role/name).read_text())
    parallel(upload)

def configure(stage):
    def stage_role(role):
        p = action(role,'isolate',stage,check=False,timeout=40)
        if p.returncode:
            raise RuntimeError(f'{stage} {role}: {p.stderr}')
    parallel(stage_role)
    if stage == 'A5':
        action('gw','start-gateway','http2',timeout=40)
        path_tests(RAW)
    if stage in ('A1','A2','A3','A4'):
        address = '198.18.47.2' if stage in ('A1','A2') else '10.77.0.2'
        p = ns('gw','timeout','8s','openssl','s_client','-connect',f'{address}:18443','-servername','vpn-ci.test',
               '-verify_hostname','vpn-ci.test','-verify_return_error','-CAfile',f'{BASE}/A/forward-to-exit/tt.pem',
               '-alpn','h2','-brief',stdin='',check=False)
        if p.returncode or 'Verification: OK' not in p.stderr:
            raise RuntimeError(f'{stage} TLS verification: {p.stderr}')
    require_health()

def sample(role, stage):
    def cmd(*args):
        p = ns(role,*args,check=False)
        return p.stdout if not p.returncode else p.stderr
    service_names = {'gw':['gw-tt','gw-hy','gw-sb'], 'exit':['exit-tt','exit-hy'], 'client':['client-sb']}[role]
    services={}
    for name in service_names:
        pid = run(role,'python3',f'{BASE}/process.py','pid',f'{BASE}/pid/{name}',check=False).stdout.strip()
        if pid.isdigit():
            services[name] = run(role,'sha256sum',f'/proc/{pid}/exe',check=False).stdout.split()
    return dict(services=services, udp=cmd('cat','/proc/net/snmp','/proc/net/snmp6'),
                links=cmd('ip','-s','-br','link'), nft=cmd('nft','-j','list','table','inet','r18_path'),
                nft_diag=cmd('nft','-j','list','table','inet','hytr_ud_diag'),
                wg=cmd('wg','show','wg-hytr','transfer') if stage in ('A3','A4','A5') and role!='client' else '',
                qdisc=cmd('tc','qdisc','show'), route=cmd('ip','route','show'),
                tcp=cmd('sysctl','net.ipv4.tcp_congestion_control'))

def position(stage, rate, attempt):
    budget(45)
    out = RAW / f'{stage}-{rate}-{attempt}'
    out.mkdir()
    dump(out/'case.json',dict(stage=stage,rate=rate,payload=1060,warmup_s=2,measured_s=15,window_bytes=212992,pace_us=1000))
    before = parallel(lambda role:sample(role,stage))
    dump(out/'before.json',before)
    http2_before = metrics()
    (out/'metrics-before.txt').write_text(http2_before)
    collectors = parallel(lambda role:observe(role,out,21))
    driver = None
    error = None
    try:
        parallel(lambda role:action(role,'lease'),('exit','client'))
        action('exit','exit-perf')
        with (out/'iperf-ssh.stderr').open('w') as err:
            driver = sp.Popen(ssh('client','bash',f'{BASE}/role.sh','client','client-perf','A',rate,1060,1000),stdout=sp.DEVNULL,stderr=err)
        while driver.poll() is None:
            parallel(lambda role:action(role,'lease'),('exit','client'))
            time.sleep(.65)
        for p in collectors.values():
            if p.wait(timeout=8):
                raise RuntimeError('Observer failed')
    except (RuntimeError,sp.TimeoutExpired,sp.CalledProcessError) as e:
        error = str(e)
    finally:
        for role,src,dst in [('exit','log/exit-perf.log','iperf-server.json'),
                             ('client','A/iperf.json','iperf-client.json'),
                             ('client','A/iperf.err','iperf-client.stderr')]:
            (out/dst).write_text(run(role,'cat',f'{BASE}/{src}',check=False).stdout)
        parallel(lambda role:action(role,'load-stop',check=False),('exit','client'))
        for p in (driver,*collectors.values()):
            if p is not None and p.poll() is None:
                p.terminate()
    after = parallel(lambda role:sample(role,stage))
    dump(out/'after.json',after)
    http2_after = metrics()
    (out/'metrics-after.txt').write_text(http2_after)
    a,b = proto_bytes(http2_before),proto_bytes(http2_after)
    delta = {k:b.get(k,0)-a.get(k,0) for k in a.keys()|b.keys()}
    data = {}
    try:
        data = json.loads((out/'iperf-client.json').read_text())
    except json.JSONDecodeError:
        error = error or 'Incomplete iperf JSON'
    tx = data.get('end',{}).get('sum_sent',{})
    rx = data.get('end',{}).get('sum_received',{})
    tx_mbps = (tx.get('bits_per_second') or 0)/1e6
    rx_mbps = (rx.get('bits_per_second') or 0)/1e6
    protocol_ok = stage == 'A0' or (delta.get('HTTP2',0)>0 and all(
        v<=0 for k,v in delta.items() if k!='HTTP2'))
    def counters(mib):
        lines=[l.split()[1:] for l in mib.splitlines() if l.startswith('Udp:')]
        return dict(zip(*lines)) if len(lines)==2 else {}
    rec_drop = int(counters(after['client']['udp'])['RcvbufErrors'])-int(counters(before['client']['udp'])['RcvbufErrors'])
    stable_services=all(before[r]['services']==after[r]['services'] for r in HOSTS)
    valid = (driver is not None and driver.returncode==0 and rx.get('seconds',0)>=14 and abs(tx_mbps/rate-1)<=.01
             and not error and not data.get('error') and protocol_ok and rec_drop==0 and stable_services)
    result = dict(valid=valid,error=error or data.get('error'),stage=stage,rate=rate,tx_mbps=tx_mbps,
                  rx_mbps=rx_mbps,loss_pct=rx.get('lost_percent'),rx_packets=rx.get('packets'),
                  lost_packets=rx.get('lost_packets'),receiver_drops=rec_drop,
                  protocol_deltas=delta,stable_services=stable_services)
    dump(out/'result.json',result)
    print(out.name,json.dumps(result),flush=True)
    require_health()
    return result

def measured(stage, rate, suffix):
    for attempt in (suffix,suffix+'-retry'):
        result_file=RAW/f'{stage}-{rate}-{attempt}'/'result.json'
        value=json.loads(result_file.read_text()) if result_file.exists() else position(stage,rate,attempt)
        if value['valid']:
            return value
    raise RuntimeError(f'{stage} {rate}: failed to qualify twice')

def deteriorated(left,right):
    return right['loss_pct']-left['loss_pct']>=5 and left['rx_mbps']-right['rx_mbps']>=.05*left['rate']

def main():
    deploy()
    started=window()['start_unix']
    previous=[]
    steps=('A0','A1','A2','A3','A4','A5')
    for stage in steps:
        configure(stage)
        current=[measured(stage,rate,'p1') for rate in (100,200)]
        rates=[r['rate'] for l,r in zip(previous,current) if deteriorated(l,r)]
        if rates:
            earlier=steps[steps.index(stage)-1]
            repeat_right={rate:measured(stage,rate,'repeat-ba') for rate in rates}
            configure(earlier)
            repeat_left={rate:measured(earlier,rate,'repeat-ba') for rate in rates}
            confirmed=[rate for rate in rates if deteriorated(repeat_left[rate],repeat_right[rate])]
            dump(RAW/f'boundary-{earlier}-{stage}.json',dict(earlier=earlier,later=stage,
                 candidate_rates=rates,confirmed_rates=confirmed,initial_left=previous,
                 initial_right=current,repeat_left=repeat_left,repeat_right=repeat_right))
            if confirmed:
                print(f'Confirmed boundary {earlier} -> {stage} at {confirmed}',flush=True)
                break
        previous=current
    dump(RAW/'isolation-ended.json',dict(ended_unix=clock(),seconds=clock()-started,last_stage=stage))

if __name__=='__main__':
    main()
