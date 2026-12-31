#!/usr/bin/env python3
from pathlib import Path
from statistics import median, quantiles
import argparse
import csv
import json
import re

ROLES=('gw','exit','client')
SCOPES={'udp':('RcvbufErrors','SndbufErrors','InErrors','NoPorts'),
        'udp6':('Udp6RcvbufErrors','Udp6SndbufErrors','Udp6InErrors','Udp6NoPorts',
                'Ip6FragOKs','Ip6FragFails','Ip6FragCreates','Ip6ReasmReqds','Ip6ReasmOKs',
                'Ip6ReasmFails','Icmp6InPktTooBigs','Icmp6OutPktTooBigs'),
        'ip':('FragOKs','FragFails','FragCreates','ReasmReqds','ReasmOKs','ReasmFails','OutDiscards')}

def obj(path):
    return json.loads(path.read_text())

def lines(path):
    return [json.loads(row) for row in path.read_text().splitlines() if row.strip()]

def delta(first,last):
    return {key:last.get(key,0)-first.get(key,0) for key in set(first)|set(last)}

def counters(sample,key):
    result={}
    if not sample.get(key,{}).get('stdout'):
        return result
    for part in json.loads(sample[key]['stdout'])['nftables']:
        rule=part.get('rule',{})
        if not rule.get('comment'):
            continue
        result.update((rule['comment'], action['counter']['packets'])
                      for action in rule['expr'] if 'counter' in action)
    return result

def outer_rates(rows,port):
    samples=[]
    for row in rows:
        path=row.get('path',{}).get('stdout')
        if not path:
            continue
        for item in json.loads(path)['nftables']:
            rule=item.get('rule',{})
            if rule.get('chain')!='outer_output':
                continue
            expr=rule['expr']
            if any(e.get('match',{}).get('right')==port for e in expr):
                for event in expr:
                    if 'counter' in event:
                        samples.append((row['mono_ns'],event['counter']['bytes'],event['counter']['packets']))
    if len(samples)<2:
        return None
    rates=[((b-a)*8000/(y-x),(q-p)*1e9/(y-x)) for (x,a,p),(y,b,q) in zip(samples,samples[1:]) if y>x and b>=a and q>=p]
    if not rates:
        return None
    return dict(peak_mbps=round(max(v[0] for v in rates),3),peak_pps=round(max(v[1] for v in rates),1))

def tcp_profile(rows):
    by_inode={}
    for index,row in enumerate(rows):
        events=row.get('tt_tcp',{}).get('stdout','').splitlines()
        for header,detail in zip(events,events[1:]):
            if 'ESTAB' not in header or not re.search(r'users:\(\("(tt-client|tt-server)"',header):
                continue
            ino=re.search(r'\bino:(\d+)',header)
            cc=re.search(r'\b(cubic|bbr|reno)\s+wscale:',detail)
            retrans=re.search(r'\bretrans:\d+/(\d+)',detail)
            pmtu=re.search(r'\bpmtu:(\d+)',detail)
            mss=re.search(r'\bmss:(\d+)',detail)
            rtt=re.search(r'\brtt:([\d.]+)/',detail)
            if not (ino and cc):
                continue
            inode=int(ino.group(1))
            now=int(retrans.group(1)) if retrans else 0
            found=by_inode.setdefault(inode,dict(inode=inode,cc=cc.group(1),baseline=now if index==0 else 0,
                       maximum=0,samples=0,pmtu=[],mss=[],tcp_rtt_ms=[]))
            found['maximum']=max(found['maximum'],now)
            found['samples']+=1
            if pmtu:
                found['pmtu'].append(int(pmtu.group(1)))
            if mss:
                found['mss'].append(int(mss.group(1)))
            if rtt:
                found['tcp_rtt_ms'].append(float(rtt.group(1)))
    for rec in by_inode.values():
        rec['observed_retransmissions']=max(0,rec['maximum']-rec['baseline'])
        rec['pmtu']=sorted(set(rec['pmtu']))
        rec['mss']=sorted(set(rec['mss']))
    return list(by_inode.values())


def metrics(text):
    return {proto:int(float(n)) for proto,n in re.findall(
        r'^inbound_traffic_bytes\{protocol_type="(HTTP[123])"\}\s+(\S+)',text,re.M)}

def rmem(sample):
    lines=sample.get('ss_udp',{}).get('stdout','').splitlines()
    for socket, memory in zip(lines,lines[1:]):
        if not ((match:=re.search(r'ino:(\d+)',socket)) and 'skmem:' in memory):
            continue
        memory=dict((k,int(v)) for k,v in re.findall(r'([a-z]+)(\d+)',memory))
        user=re.search(r'users:\(\("([^"]+)",pid=(\d+),fd=(\d+)',socket)
        endpoints=socket.split()[3:5]
        if len(endpoints)!=2:
            continue
        yield dict(inode=int(match.group(1)), local=endpoints[0], peer=endpoints[1],
                   process=user.group(1) if user else 'kernel/unattributed',
                   pid=int(user.group(2)) if user else None,
                   fd=int(user.group(3)) if user else None,
                   rb=memory.get('rb'),tb=memory.get('tb'),queued=memory.get('r',0),drops=memory.get('d',0))

def summarize_role(rows):
    a,b=rows[0],rows[-1]
    loop=(rows[3:17] if len(rows)>=18 else rows)
    per_pid={}
    for s in rows:
        for unit,p in s['processes'].items():
            per_pid.setdefault(unit,[]).append((s['mono_ns'],p))
    procs={}
    for unit, values in sorted(per_pid.items()):
        best=max(p['rss_bytes'] for _,p in values)/1048576
        filtered=[(t,p) for t,p in values if loop[0]['mono_ns']<=t<=loop[-1]['mono_ns']]
        filtered=filtered if len(filtered)>=2 else values
        cpu=None
        if len(filtered)>=2:
            t1,p1=filtered[0]
            t2,p2=filtered[-1]
            if p1['pid']==p2['pid']:
                cpu=(p2['ticks']-p1['ticks'])/b['clock_ticks']/((t2-t1)/1e9)*100
        procs[unit]=dict(cpu_one_vcpu_pct=round(cpu,2) if cpu is not None else None,
                         peak_rss_mib=round(best,2))
    host=[]
    for y,z in zip(loop,loop[1:]):
        diff=[j-i for i,j in zip(y['cpu']['cpu'][:8],z['cpu']['cpu'][:8])]
        if sum(diff)>0:
            host.append(100*(sum(diff)-diff[3]-diff[4]-diff[7])/sum(diff))
    sockets={}
    for index,sample in enumerate(rows):
        for value in rmem(sample):
            previous=sockets.setdefault(value['inode'],value|{'seen':0,'first_drops':value['drops'],
                                                              'baseline_drops':value['drops'] if index==0 else 0})
            previous['queued']=max(previous['queued'],value['queued'])
            previous['drops']=max(previous['drops'],value['drops'])
            previous['seen']+=1
    network={}
    for name in ('role_net','origin_net'):
        if name in a and name in b:
            network[name]={key:{metric:int(b[name][key].get(metric,0))-int(a[name][key].get(metric,0))
                                for metric in fields}
                           for key,fields in SCOPES.items() if key in a[name] and key in b[name]}
    return dict(processes=procs,sockets=list(sockets.values()),network=network,
                cpu_busy_pct_mean=round(sum(host)/len(host),2) if host else None,
                cpu_busy_pct_peak=round(max(host),2) if host else None,
                mem_available_mib_min=round(min(x['host_net']['mem_available_kib'] for x in rows)/1024,2),
                path=delta(counters(a,'path'),counters(b,'path')),
                diag=delta(counters(a,'diag'),counters(b,'diag')),
                outer_by_port={str(port):outer_rates(rows,port) for port in (18445,18446)},
                tcp_profile=tcp_profile(rows),
                samples=len(rows))

def latency(path):
    result={}
    if not path.exists():
        return result
    rows=lines(path)
    for name in ('rtt','dns'):
        ms=[r[name]['ms'] for r in rows if 'ms' in r[name]]
        result[name]=dict(ok=len(ms),total=len(rows),median_ms=round(median(ms),3) if ms else None,
                          p95_ms=round(quantiles(ms,n=20,method='inclusive')[-1],3) if len(ms)>1 else None)
    return result

def collect(folder):
    case=obj(folder/'case.json')
    result_path=folder/'result.json'
    result=obj(result_path) if result_path.exists() else {'valid':False,'error':'incomplete'}
    info=dict(case=folder.name,**case,**result)
    info['receiver_qualification']=folder.name.startswith('stock-') and not folder.name.startswith('stock-clean-')
    info['included']=info['valid'] and not info['receiver_qualification']
    needed=[folder/f'{role}-samples.jsonl' for role in ROLES]
    if not all(p.is_file() and p.stat().st_size>0 for p in needed):
        return info
    info['roles']={r:summarize_role(lines(p)) for r,p in zip(ROLES,needed)}
    iperf_path=folder/'iperf-client.json'
    if iperf_path.exists() and iperf_path.stat().st_size:
        try:
            data=obj(iperf_path)
        except json.JSONDecodeError:
            data={}
        info['tx_mbps']=data.get('end',{}).get('sum_sent',{}).get('bits_per_second',0)/1e6
        info['jitter_ms']=data.get('end',{}).get('sum_received',{}).get('jitter_ms')
        info['iperf_all_rx_bytes']=sum(x['sum']['bytes'] for x in data.get('intervals',[]))
    before,after=(folder/f'metrics-{label}.txt' for label in ('before','after'))
    if before.exists() and after.exists():
        info['app_metric_bytes']=delta(metrics(before.read_text()),metrics(after.read_text()))
        sent=info['roles']['exit']['path'].get('origin UDP before TT socket',0)
        if sent:
            info['origin_packets']=sent
            observed=info['roles']['client']['diag'].get('reverse iperf arrival from sing-box')
            if observed is not None:
                info['loopback_arrival_packets']=observed
                info['loopback_cohort_loss_pct']=100*(sent-observed)/sent
            if 'iperf_all_rx_bytes' in info:
                info['application_cohort_loss_pct']=100*(sent-info['iperf_all_rx_bytes']/info['payload'])/sent
            written=info['app_metric_bytes'].get(info['protocol'].upper(),0)
            info['before_tt_write_deficit_pct']=(sent*info['payload']-written)/(sent*info['payload'])*100
            info['tt_to_iperf_interval_diff_pct']=(written-info.get('iperf_all_rx_bytes',0))/(sent*info['payload'])*100
    info['under_load']=latency(folder/'under-probes.jsonl')
    audit=folder/'under-audit.json'
    if audit.exists():
        info['dns_under_at_origin']=obj(audit)['queries_at_origin']
    info['high_frequency_receive_queue']=queue_stats(folder)
    timing=folder/'arrival-stats.json'
    if timing.exists():
        info['arrival']=obj(timing)
    return info

def queue_stats(directory):
    filename=directory/'receive-queue.jsonl'
    if not filename.exists():
        return None
    samples=lines(filename)
    by_inode={}
    for sample in samples:
        for record in sample['sockets']:
            by_inode.setdefault(record['inode'],[]).append((sample['time_ns'],record))
    result=[]
    for inode,series in by_inode.items():
        samples_mem=[s['receive_memory'] for _,s in series]
        rates=[(b['receive_memory']-a['receive_memory'])/(end-start)*1e9/1048576
               for (start,a),(end,b) in zip(series,series[1:]) if end>start]
        result.append(dict(inode=inode,samples=len(series),local_hex=series[-1][1]['local_hex'],
                           peak_receive_bytes=max(samples_mem),median_receive_bytes=median(samples_mem),
                           samples_at_least_90pct_of_1mib=sum(k>=.9*1048576 for k in samples_mem),
                           observed_drop_counter=max(s['cumulative_drops'] for _,s in series),
                           net_fill_mib_s_max=max(rates,default=0),
                           net_drain_mib_s_max=-min(rates,default=0)))
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('raw',type=Path)
    parser.add_argument('destination',type=Path)
    options=parser.parse_args()
    dest=options.destination
    dest.mkdir(exist_ok=True)
    records=[collect(case.parent) for case in sorted(options.raw.glob('*/case.json'))]
    (dest/'derived.json').write_text(json.dumps(records,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
    with (dest/'sockets.csv').open('w',newline='') as stream:
        writer=csv.writer(stream,lineterminator="\n")
        writer.writerow(['case','role','process','pid','fd','inode','local','peer','rb_bytes','tb_bytes',
                         'peak_queued_bytes','observed_drop_counter','first_drop_counter','baseline_drop_counter','samples'])
        for record in records:
            for role,info in record.get('roles',{}).items():
                for socket in info['sockets']:
                    writer.writerow([record['case'],role]+[socket[key] for key in (
                        'process','pid','fd','inode','local','peer','rb','tb','queued','drops','first_drops','baseline_drops','seen')])
    fields=['case','experiment','protocol','rate','payload','pace_us','cc_gw','cc_exit','hy_exit','wg_mtu',
            'valid','included','receiver_qualification','receiver_drops','tx_mbps','rx_mbps','loss_pct','jitter_ms','origin_packets',
            'loopback_arrival_packets','loopback_cohort_loss_pct','application_cohort_loss_pct',
            'before_tt_write_deficit_pct','tt_to_iperf_interval_diff_pct','dns_under_at_origin']
    with (dest/'measurements.csv').open('w',newline='') as stream:
        writer=csv.writer(stream,lineterminator="\n")
        writer.writerow(fields+['rtt_ok','rtt_total','rtt_p50_ms','rtt_p95_ms','dns_ok','dns_total','dns_p50_ms','dns_p95_ms'])
        for row in records:
            writer.writerow([row.get(k) for k in fields]+[row.get('under_load',{}).get(metric,{}).get(k)
                            for metric in ('rtt','dns') for k in ('ok','total','median_ms','p95_ms')])
    for row in records:
        if 'roles' not in row:
            continue
        by_role=row['roles']
        def snmp(role,field,kind='udp'):
            return by_role[role]['network'].get('role_net',{}).get(kind,{}).get(field)
        def sock(role,proc,ends=None):
            return [(s['inode'],s['rb'],s['queued'],s['drops']) for s in by_role[role]['sockets']
                    if s['process']==proc and (ends is None or s['peer'].endswith(ends))]
        print(row['case'],row['valid'],f"loss={row.get('loss_pct')} rx={row.get('rx_mbps')}",
              f"receiver={snmp('client','RcvbufErrors')}/{snmp('client','Udp6RcvbufErrors','udp6')} {sock('client','iperf3')}",
              f"exit_rcv={snmp('exit','RcvbufErrors')} {sock('exit','tt-server',':18085')}",
              f"ip4_frag={snmp('gw','FragCreates','ip')}/{snmp('exit','FragCreates','ip')}",
              f"tt_deficit={row.get('before_tt_write_deficit_pct')} Q={row.get('app_metric_bytes')}",
              f"delay={row['under_load']}")

if __name__=='__main__':
    main()
