#!/usr/bin/env bash
# Narrow negative fixture (not the complete P1 matrix).
# No host firewall edits, traffic only on a fresh two-namespace veth.
set -euo pipefail
cd "$(dirname "$0")"
[[ $(id -u) == 0 ]] || { echo "requires disposable root CI runner"; exit 1; }
A=hytr-link-lab-a-$$
B=hytr-link-lab-b-$$
work=$(mktemp -d)
cleanup() { ip netns del "$A" 2>/dev/null || true; ip netns del "$B" 2>/dev/null || true; rm -rf "$work"; }
trap cleanup EXIT
ip netns add "$A"
ip netns add "$B"
# Create the veth in A, never the default namespace.
ip -n "$A" link add va type veth peer name vb netns "$B"
for ns in "$A" "$B"; do ip -n "$ns" link set lo up; done
ip -n "$A" link set va up
ip -n "$B" link set vb up
ip -n "$A" addr add 198.18.0.1/24 dev va
ip -n "$A" addr add 198.18.0.4/24 dev va
ip -n "$B" addr add 198.18.0.2/24 dev vb
ip -n "$B" addr add 198.18.0.3/24 dev vb
# All packets remain inside A/B: no default route, no forwarding/NAT to host.
ip -n "$A" route show
ip -n "$B" route show
cat > "$work/gateway.json" <<'JSON'
{"config_version":1,"transport":"quic","role":"gateway","local_underlay":{"ip":"198.18.0.1","port":24443},"peer_source_cidrs":["198.18.0.2/32"],"socks_port":1080,"relay_first":20000,"relay_last":21023}
JSON
cat > "$work/exit.json" <<'JSON'
{"config_version":1,"transport":"quic","role":"exit","local_underlay":{"ip":"198.18.0.1","port":24443},"peer_endpoint":{"ip":"198.18.0.2","port":24443},"egress_ip":"198.18.0.4","ipv6_egress":false,"deny_cidrs":["198.18.0.3/32"],"infra_ips":[],"resolver_ips":["198.18.0.2"],"dns_first":22000,"dns_last":22255}
JSON
# Exit DNS must use a distinct resolver, not the peer infrastructure IP.
sed -i 's/"resolver_ips":\["198.18.0.2"\]/"resolver_ips":["198.18.0.5"]/' "$work/exit.json"
ip -n "$B" addr add 198.18.0.5/24 dev vb
ip -n "$B" addr add 198.18.0.6/24 dev vb
for role in gateway exit; do
  python3 guard.py render --config "$work/$role.json" --uid 62001 --gid 62001 --sing-uid 62002 --proxy-mark 0x1743 > "$work/$role.nft"
  ip netns exec "$A" nft -c -f "$work/$role.nft"
  ip netns exec "$A" nft -f "$work/$role.nft"
  ip netns exec "$A" nft list table inet hytr_link_v1
  # The receiving process is root in B, untrusted users only send probes in A.
  ip netns exec "$B" python3 - "$role" "$work" <<'PY' &
import json,selectors,socket,sys,time,pathlib
role,work=sys.argv[1:]
sel=selectors.DefaultSelector()
for ip,port in [('198.18.0.2',24443),('198.18.0.3',24443),('198.18.0.2',9000),('198.18.0.3',9000),('198.18.0.5',53),('198.18.0.6',9000)]:
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind((ip,port));sel.register(s,selectors.EVENT_READ)
pathlib.Path(work,role+".ready").touch()
out=[];until=time.monotonic()+3
while time.monotonic()<until:
 for key,_ in sel.select(0.1):
  data,src=key.fileobj.recvfrom(1024)
  out.append([data.decode(),src[0],src[1]])
pathlib.Path(work,role+".received").write_text(json.dumps(out))
PY
  rec=$!
  for _ in {1..100}; do [[ -e "$work/$role.ready" ]] && break; sleep .02; done
  [[ -e "$work/$role.ready" ]]
  ip netns exec "$A" setpriv --reuid=62001 --regid=62001 --clear-groups --no-new-privs python3 - "$role" <<'PY'
import socket,sys
def send(src,sport,dst,dport,label):
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind((src,sport))
 try:s.sendto(label.encode(),(dst,dport))
 except OSError:pass
 s.close()
send("198.18.0.1",24443,"198.18.0.2",24443,"underlay")
send("198.18.0.1",24443,"198.18.0.3",24443,"wrong-peer")
send("198.18.0.1",24443,"198.18.0.2",9000,"wrong-port")
send("198.18.0.1",23000,"198.18.0.3",9000,"denied")
send("198.18.0.1",23001,"198.18.0.6",9000,"primary")
send("198.18.0.4",23002,"198.18.0.6",9000,"dedicated")
send("198.18.0.4",22000,"198.18.0.5",53,"dns")
send("198.18.0.4",22001,"198.18.0.6",9000,"wrong-dns")
PY
  wait "$rec"
  python3 - "$role" "$work/$role.received" <<'PY'
import json,sys
r=json.load(open(sys.argv[2]));print(sys.argv[1],r)
expected={"underlay":("198.18.0.1",24443)}
if sys.argv[1]=="gateway":
 expected["wrong-port"]=("198.18.0.1",24443)
if sys.argv[1]=="exit":
 expected.update(dedicated=("198.18.0.4",23002),dns=("198.18.0.4",22000))
assert len(r)==len(expected) and {x[0]:tuple(x[1:]) for x in r}==expected, (r,expected)
PY
  ip netns exec "$A" nft list table inet hytr_link_v1
  if [[ "$role" == exit ]]; then
    # Controlled late route/NAT mutation inside the isolated namespace;
    # neither altered class nor forbidden post-SNAT source may reach B.
    ip netns exec "$A" nft -f - <<'NFT'
table ip hytr_lab_faults {
 chain out_nat { type nat hook output priority dstnat; policy accept;
   ip daddr 198.18.0.6 udp sport 23003 udp dport 9000 dnat to 198.18.0.3
 }
 chain post_nat { type nat hook postrouting priority srcnat; policy accept;
   ip saddr 198.18.0.4 ip daddr 198.18.0.6 udp sport 23004 snat to 198.18.0.1
 }
}
NFT
    ip netns exec "$B" python3 - "$work" <<'PY2' &
import json,selectors,socket,sys,time,pathlib
work=pathlib.Path(sys.argv[1]);sel=selectors.DefaultSelector()
for ip in ("198.18.0.3","198.18.0.6"):
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind((ip,9000));sel.register(s,selectors.EVENT_READ)
(work/"nat.ready").touch();out=[];until=time.monotonic()+2
while time.monotonic()<until:
 for key,_ in sel.select(.1):out.append(key.fileobj.recvfrom(1024)[0].decode())
(work/"nat.received").write_text(json.dumps(out))
PY2
    natrec=$!
    for _ in {1..100}; do [[ -e "$work/nat.ready" ]] && break; sleep .02; done
    [[ -e "$work/nat.ready" ]]
    ip netns exec "$A" setpriv --reuid=62001 --regid=62001 --clear-groups --no-new-privs python3 - <<'PY2'
import socket
for sport,label in [(23003,"bad-dnat"),(23004,"bad-snat"),(23005,"control")]:
 s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.bind(("198.18.0.4",sport))
 try:s.sendto(label.encode(),("198.18.0.6",9000))
 except OSError:pass
 s.close()
PY2
    wait "$natrec"
    python3 - "$work/nat.received" <<'PY2'
import json,sys;r=json.load(open(sys.argv[1]));print("NAT fixture",r);assert r==["control"],r
PY2
    ip netns exec "$A" nft list table inet hytr_link_v1
    ip netns exec "$A" nft delete table ip hytr_lab_faults
  fi
  ip netns exec "$A" nft delete table inet hytr_link_v1
done
echo "guard smoke passed; NOT full P1"
