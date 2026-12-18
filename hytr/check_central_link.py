"""Exercise the shipped authenticated telemetry on the actual paired WG link."""
import json
import pathlib
import subprocess
import sys
import time

ROOT=pathlib.Path(__file__).resolve().parents[1]


def check_pair(ns, gateway, server, d, outer_ip, process, stack):
    g=d/gateway;e=d/server
    guard=e/'guard.nft';guard.chmod(0o600)
    marker=e/'etc';marker.mkdir(mode=0o700)
    (marker/'phm-hub-enabled').touch(mode=0o600)
    active=e/'guard-active.nft'
    # Use the actual installed renderer, including migration of old guard.nft.
    script='''
set -euo pipefail
source <(sed '$d' "$1/dist/hytr.sh")
HYTR_LINK=$2; ETC=$3
role(){ echo server; }
cf(){ case $1 in LINK_PUBLIC_TT) echo 0;; LINK_TT_PORT) echo 18443;; esac; }
hytr_link_active_guard "$4"
nft -c -f "$4"; nft -f "$4"
'''
    subprocess.run(ns(server,'bash','-c',script,'check',ROOT,e,marker,active),check=True,timeout=10)
    state=e/'telemetry.json'
    server_code='''
import sys,threading,json,pathlib
sys.path.insert(0,sys.argv[1]);import passive_health_central as c
from passive_health_agent import atomic
p=pathlib.Path(sys.argv[2]);key=c.link_key(pathlib.Path(sys.argv[3]));c.link_key=lambda:key
load=lambda:json.loads(p.read_text()) if p.exists() else {}
save=lambda data:atomic(p,json.dumps(data))
c.peer_listener(threading.Event(),load,save,threading.Lock())
'''
    receiver=stack.enter_context(process(ns(server,sys.executable,'-c',server_code,ROOT/'hytr',state,e/'wg-hytr.conf'),e/'phm-receiver.log'))
    client_code='''
import sys,time,pathlib
sys.path.insert(0,sys.argv[1]);import passive_health_central as c
key=c.link_key(pathlib.Path(sys.argv[2]));now=int(time.time());snap={'at':now,'period':300,'measurements':{'tt':'ok','wg':'ok'}}
assert c.push_peer(snap,'CI event',now=now,key=key)==(True,True)
assert c.push_peer(snap,'CI event',now=now,key=key)==(True,True)
assert c.push_peer(snap,'forged',now=now,key=b'x'*32)==(False,False)
'''
    for _ in range(20):
        r=subprocess.run(ns(gateway,sys.executable,'-c',client_code,ROOT/'hytr',g/'wg-hytr.conf'),capture_output=True,timeout=20)
        if r.returncode==0:break
        time.sleep(.5)
    else: raise RuntimeError('private PHM exchange: '+repr(r.stderr))
    data=json.loads(state.read_text())
    assert data['pending']==['CI event'],data
    assert data['peer']['snapshot']['measurements']=={'tt':'ok','wg':'ok'},data
    # The sender cannot use the same receiver on the public underlay IP.
    direct='import socket,sys; s=socket.socket();s.settimeout(2);sys.exit(1 if s.connect_ex((sys.argv[1],18745))==0 else 0)'
    subprocess.run(ns(gateway,sys.executable,'-c',direct,outer_ip),check=True,timeout=4)
    # Re-render the original guard as monitor disabled: no exception left.
    (marker/'phm-hub-enabled').unlink()
    subprocess.run(ns(server,'bash','-c',script,'check',ROOT,e,marker,active),check=True,timeout=10)
    blocked='''
import sys,time,pathlib
sys.path.insert(0,sys.argv[1]);import passive_health_central as c
now=int(time.time());s={'at':now,'period':300,'measurements':{}}
assert c.push_peer(s,None,now=now,key=c.link_key(pathlib.Path(sys.argv[2])))==(False,False)
'''
    subprocess.run(ns(gateway,sys.executable,'-c',blocked,ROOT/'hytr',g/'wg-hytr.conf'),check=True,timeout=8)
    print('PASS authenticated central PHM over actual paired WireGuard, duplicate ACK, forged/no-public/disabled rejection',flush=True)
