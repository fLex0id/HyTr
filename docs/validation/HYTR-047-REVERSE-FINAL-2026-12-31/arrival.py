#!/usr/bin/env python3
"""Read header-only tcpdump captures and derive arrival timing distributions."""
from pathlib import Path
import math
import struct
import sys
import json

FORMATS={
    bytes.fromhex('d4c3b2a1'):('<',1000), bytes.fromhex('a1b2c3d4'):('>',1000),
    bytes.fromhex('4d3cb2a1'):('<',1), bytes.fromhex('a1b23c4d'):('>',1),
}

def quantile(values,fraction):
    if not values:
        return None
    values=sorted(values)
    position=(len(values)-1)*fraction
    lower=int(position)
    upper=math.ceil(position)
    return values[lower]+(values[upper]-values[lower])*(position-lower)

def summarize(path):
    data=path.read_bytes()
    endian,unit=FORMATS[data[:4]]
    _,_,_,_,snaplen,linktype=struct.unpack_from(endian+'HHIIII',data,4)
    if snaplen!=42 or (linktype&0xffff)!=1:
        raise ValueError(f'Unexpected capture framing {snaplen}/{linktype}')
    times=[]
    body=24
    while body<len(data):
        seconds,frac,caplen,original=struct.unpack_from(endian+'IIII',data,body)
        begin=body+16
        end=begin+caplen
        if not (caplen==42 and original==1102 and end<=len(data)):
            raise ValueError(f'Unexpected captured packet {caplen}/{original}')
        if data[begin+12:begin+14]!=b'\x08\x00' or data[begin+23]!=17:
            raise ValueError('Expected Ethernet UDP/IPv4')
        if data[begin+26:begin+30]!=bytes((93,184,216,34)) or data[begin+34:begin+36]!=struct.pack('!H',18085):
            raise ValueError('Unexpected packet source')
        times.append(seconds*1_000_000_000+frac*unit)
        body=end
    if len(times)<100:
        raise ValueError('Capture too short')
    gaps=[(b-a)/1000 for a,b in zip(times,times[1:])]
    if min(gaps)<0:
        raise ValueError('Capture timestamp order')
    result={'packets':len(times),'sample_pps':round((len(times)-1)*1e9/(times[-1]-times[0]),2),
            'gap_us_p50':round(quantile(gaps,.5),3),'gap_us_p95':round(quantile(gaps,.95),3),
            'gap_us_p99':round(quantile(gaps,.99),3),
            'gap_at_most_10us_pct':round(100*sum(g<=10 for g in gaps)/len(gaps),2)}
    for usec in (100,1000):
        width=usec*1000
        bins=[0]*(times[-1]//width-times[0]//width+1)
        for t in times:
            bins[t//width-times[0]//width]+=1
        bins=bins[1:-1]
        result[f'pkts_per_{usec}us']=dict(p50=quantile(bins,.5),p95=quantile(bins,.95),
                                         p99=quantile(bins,.99),peak=max(bins),empty_pct=round(100*bins.count(0)/len(bins),2))
    return result

if __name__=='__main__':
    for name in sys.argv[1:]:
        path=Path(name)
        print(path, json.dumps(summarize(path),ensure_ascii=False))
