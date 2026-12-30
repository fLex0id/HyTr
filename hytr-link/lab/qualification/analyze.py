#!/usr/bin/env python3
"""Analyze exact endpoint event sets. Never equate library enqueue to delivery."""
import argparse,collections,json,math,pathlib,statistics,struct
REC=struct.Struct("<QQIHBBII")
def records(path):
 with open(path,"rb") as f:
  while True:
   b=f.read(REC.size)
   if not b:return
   if len(b)!=REC.size:raise ValueError("truncated event record")
   yield REC.unpack(b)
def summarize(path,profile,fragmented,addr_bytes):
    p=pathlib.Path(path);n=math.floor(profile["pps"]*profile["marked_s"]);warm=math.floor(profile["pps"]*profile["warmup_s"])
    # The generator uses floor(warm+marked); the difference may be one packet.
    total=math.floor(profile["pps"]*(profile["warmup_s"]+profile["marked_s"]));n=total-warm
    lo=warm+1;hi=total;size=profile["size"];flows=profile["flows"]
    nf=math.ceil((size+addr_bytes)/1088) if fragmented else 1;whole=(1<<nf)-1
    tx=collections.defaultdict(int);rx=collections.defaultdict(int);pending={};first_send={};latencies=[]
    errors=collections.Counter();rx_order=[0]*flows;reorder=dup=0;send_ns=[];late=0;stalls=0;stall_ns=0
    start=profile["start_ns"];pace_late=0;pace_max_ns=0;cutoff=start+int((profile["warmup_s"]+profile["marked_s"]+profile["drain_s"])*1e9)
    mark_end=start+int((profile["warmup_s"]+profile["marked_s"])*1e9)
    byflow=[{"offered":0,"accepted":0,"unique":0,"late":0,"reordered":0} for _ in range(flows)]
    for q in range(lo,hi+1):byflow[(q-1)%flows]["offered"]+=1
    for ns,seq,flow,idx,phase,result,length,resv in records(p/"send.bin"):
      if not lo<=seq<=hi:continue
      if flow!=(seq-1)%flows or idx>=nf:errors["invalid_send"]+=1;continue
      key=(seq,idx)
      if result==0 or result==1:pending[key]=ns
      if result==0 and idx==0:
          send_ns.append(ns);first_send[q]=ns;i=q-1;offset=i/profile["pps"]
          if profile["mode"]=="burst":
            cycle=math.floor(offset/.004);offset=cycle*.004+(offset-cycle*.004)/2
          elif profile["mode"]=="batch":offset=(i//flows)*.04
          err=ns-(start+int(offset*1e9));pace_max_ns=max(pace_max_ns,err)
          if err>2_000_000:pace_late+=1
      if result==2:errors["scheduled_not_offered"]+=1
      if result==3:errors["invalid_send"]+=1
      if result in (4,5):
        d=ns-pending.pop(key,ns)
        if d>=1_000_000:stalls+=1;stall_ns+=d
        if result==4:tx[seq]|=1<<idx
        else:errors["send_api_error"]+=1
    for ns,seq,flow,idx,phase,result,length,resv in records(p/"receive.bin"):
      if result==3:errors["corrupt_or_invalid_rx"]+=1;continue
      if not lo<=seq<=hi:continue
      if flow!=(seq-1)%flows or idx>=nf or ns>cutoff:errors["invalid_rx"]+=1;continue
      if rx[seq]&(1<<idx):dup+=1;continue
      rx[seq]|=1<<idx
      if rx[seq]==whole:
        if seq in first_send:latencies.append((ns-first_send[seq])/1e6)
        if seq<rx_order[flow]:reorder+=1;byflow[flow]["reordered"]+=1
        rx_order[flow]=max(rx_order[flow],seq)
        if ns>=mark_end:late+=1;byflow[flow]["late"]+=1
    accepted=unique=0;rx_not_accepted=0
    for q in range(lo,hi+1):
      f=(q-1)%flows
      if tx[q]==whole:accepted+=1;byflow[f]["accepted"]+=1
      if rx[q]==whole:
        unique+=1;byflow[f]["unique"]+=1
        if tx[q]!=whole:rx_not_accepted+=1
    for v in byflow:v["missing"]=v["offered"]-v["unique"];v["loss_pct"]=100*v["missing"]/max(1,v["offered"])
    gaps=[b-a for a,b in zip(send_ns,send_ns[1:])]
    peak=0;left=0
    for right,t in enumerate(send_ns):
      while send_ns[left]<t-2_000_000:left+=1
      peak=max(peak,right-left+1)
    median_latency=statistics.median(latencies) if latencies else None
    latencies.sort()
    return dict(transit_ms_p50=median_latency,transit_ms_p95=latencies[min(len(latencies)-1,int(.95*len(latencies)))] if latencies else None,transit_delayed_ge5ms=sum(v>=median_latency+5 for v in latencies) if latencies else 0,planned=n,logical_accepted=accepted,unique_rx=unique,missing=n-unique,loss_pct=100*(n-unique)/max(1,n),
      accepted_shortfall_pct=100*(n-accepted)/max(1,n),actual_rx_mbps=unique*size*8/profile["marked_s"]/1e6,
      late_within_drain=late,reorder=reorder,duplicate_frames=dup,
      accepted_frames=sum(v.bit_count() for v in tx.values()),received_unique_frames=sum(v.bit_count() for v in rx.values()),
      incomplete_received=sum(0<v<whole for v in rx.values()),rx_not_accepted=rx_not_accepted,errors=dict(errors),
      send_stalls=stalls,send_stall_us=stall_ns//1000,unfinished_api=len(pending),
      peak_packets_in_2ms=peak,scheduled_late_gt_2ms=pace_late,max_pacing_lateness_ns=pace_max_ns,median_send_gap_ns=statistics.median(gaps) if gaps else None,per_flow=byflow,
      note="Logical sequence set, not transport loss attribution; endpoint late/reorder distinct; qlog and OS evidence required.")
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("position");p.add_argument("--fragmented",action="store_true");p.add_argument("--addr-bytes",type=int,default=7);a=p.parse_args()
 d=pathlib.Path(a.position);v=summarize(d,json.loads((d/"profile.json").read_text()),a.fragmented,a.addr_bytes)
 print(json.dumps(v,indent=2))
