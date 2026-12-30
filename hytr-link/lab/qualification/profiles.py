"""Immutable stage1 common workload. Only fixture profiles have shorter durations."""
from dataclasses import dataclass,asdict
@dataclass(frozen=True)
class Profile:
    name:str
    size:int
    flows:int
    pps:float
    mode:str
    rate_mbps:float
    rtt_ms:int=0
def rate(name,size,n,mb,mode="steady"):
    return Profile(name,size,n,mb*1e6/(size*8),mode,mb)
PROFILES=[rate(f"S{i+1}",1060,1,r) for i,r in enumerate((50,100,150,200))]
PROFILES += [rate("S5",1060,8,100),rate("S6",1060,8,200)]
PROFILES += [rate("B1",1060,1,100,"burst"),rate("B2",1060,1,200,"burst"),rate("B3",1060,8,100,"burst"),rate("B4",1060,8,200,"burst")]
PROFILES += [Profile("M1",64,1,100e6/(1060*8),"steady",64*100/1060),
             Profile("M2",64,8,200e6/(1060*8),"burst",64*200/1060)]
PROFILES += [rate("L1",4096,1,100),rate("L2",4096,8,200,"burst"),Profile("Q1",64,64,1600,"batch",.8192,20)]
def positions():
    return [dict(asdict(p),direction=d,repeat=r,warmup_s=5,marked_s=15,drain_s=10,seed=20261230) for p in PROFILES for d in ("up","down") for r in (1,2)]
if __name__=="__main__":
    import json
    print(json.dumps(positions(),indent=2))
