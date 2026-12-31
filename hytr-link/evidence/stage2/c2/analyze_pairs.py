#!/usr/bin/env python3
"""Analyze paired C1/C2 result rows from the matched job.
Input JSONL: {"name": profile, "rep": integer, "label": "A"/"B",
"result": C2RESULT object, "resource": {"wall","user","sys","rss_kib"}}.
Profiles with insufficient offered load, invalid/duplicate payload or missing
paired resource/result rows are not credited. This is diagnostic only;
unchanged acceptance thresholds live in the approved audit/specification.
"""
import argparse,json,statistics,collections
from pathlib import Path
BUCKETS=[250,500,1000,2000,4000,8000,16000,32000,64000,250000,None]

def quantile_bucket(hist,q):
    if not sum(hist):return None
    target=sum(hist)*q;seen=0
    for limit,n in zip(BUCKETS,hist):
        seen+=n
        if seen>=target:return limit

def valid(row):
    r=row.get("result") or {};s=r.get("Sink",{})
    return bool(row.get("resource")) and r.get("Planned",0)>0 and r["Offered"]>=.99*r["Planned"] and not r.get("SendErrors") and not s.get("Invalid") and not s.get("Duplicate") and r["Gateway"].get("queue_packets")==0 and r["Gateway"].get("reassembly_bytes")==0

def metric(row):
    r=row["result"];g=r["Gateway"];x=r.get("Exit") or {};sink=r["Sink"];rr=row["resource"]
    n=r["Offered"];rx=g.get("udp_fragment_rx",0);full=g.get("udp_queue_full_rx",0);w=g.get("udp_user_rx_packets",0)
    out={"offer_pct":100*n/r["Planned"],"delivered_mbps":r["DeliveredMbps"],"e2e_loss_pct":100*(n-sink["Unique"])/n,
         "rx_full":full,"rx_full_pct":100*full/rx if rx and r["Profile"]["Size"]==1060 else None,
         "sink_drops":r["SinkDrops"],"middle_drops":r.get("MiddleDrops",0),"exit_socket_drops":r["ExitSocketDrops"],
         "post_write_gap":w-sink["Unique"],"queue_expired":g.get("udp_queue_expired",0),
         "p95_bucket_us":quantile_bucket(sink.get("LatencyBuckets",[]),.95),"p99_bucket_us":quantile_bucket(sink.get("LatencyBuckets",[]),.99),
         "max_latency_us":sink.get("MaxLatencyUS"),"cpu_s":rr["user"]+rr["sys"],"rss_kib":rr["rss_kib"],"wall_s":rr["wall"]}
    if r["Profile"]["Size"]==1060 and r["Profile"]["Path"]!="inject":
        xt=x.get("udp_user_tx_packets",0);xf=x.get("udp_fragment_tx",0)
        out.update({"origin_to_exit_read_gap":n-xt,"exit_tx_gap":xt-xf,"transport_gap":xf-rx,
                    "gateway_rx_gap":rx-w,"post_socket_unexplained":w-sink["Unique"]-r["SinkDrops"]-r.get("MiddleDrops",0)})
    return out

def analyze(rows):
    by=collections.defaultdict(dict)
    for row in rows:
        if row["name"]=="profile":continue
        by[row["name"]][row["rep"],row["label"]]=row
    result={}
    for name,pairs in by.items():
        reps=sorted({rep for rep,_ in pairs})
        good=[];invalid=[]
        for rep in reps:
            a=pairs.get((rep,"A"));b=pairs.get((rep,"B"))
            if not a or not b or not valid(a) or not valid(b):
                invalid.append(rep);continue
            good.append((metric(a),metric(b)))
        summ={"eligible_pairs":len(good),"invalid_or_missing_reps":invalid,"summary":{}}
        if good:
            for k in good[0][0]:
                v=[(a[k],b[k]) for a,b in good if a[k] is not None and b[k] is not None]
                if not v:continue
                summ["summary"][k]={"A_median":statistics.median(a for a,b in v),"B_median":statistics.median(b for a,b in v),
                    "A_range":[min(a for a,b in v),max(a for a,b in v)],"B_range":[min(b for a,b in v),max(b for a,b in v)],
                    "paired_delta_B_A_median":statistics.median(b-a for a,b in v),
                    "B_lt_A":sum(b<a for a,b in v),"B_eq_A":sum(b==a for a,b in v),"B_gt_A":sum(b>a for a,b in v)}
        result[name]=summ
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("rows",type=Path);a=p.parse_args()
    print(json.dumps(analyze([json.loads(l) for l in a.rows.read_text().splitlines() if l.strip()]),indent=2,sort_keys=True))
