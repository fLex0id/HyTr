#!/usr/bin/env bash
# Candidate actual binary admission preflight: no user-data traffic.
set -euo pipefail
binary=$(realpath "$1")
guard=$(realpath "$(dirname "$0")/guard.py")
if [[ ${2:-} != inside ]]; then
 [[ $(id -u) == 0 ]] || exit 1
 ns=hytr-link-lab-preflight-$$
 trap 'ip netns del "$ns" 2>/dev/null || true' EXIT
 ip netns add "$ns"
 ip -n "$ns" link set lo up
 ip -n "$ns" addr add 198.18.0.1/32 dev lo
 ip netns exec "$ns" unshare --mount --propagation private bash "$(realpath "$0")" "$binary" inside "$ns"
 exit
fi
ns=$3
mount -t tmpfs -o mode=0755 tmpfs /run
root=/run/hytr-link-config
mkdir -m 0750 "$root"
chown root:62001 "$root"
pair=000102030405060708090a0b0c0d0e0f
"$binary" keygen --role gateway --pair-id "$pair" --out "$root/gateway"
"$binary" keygen --role exit --pair-id "$pair" --out "$root/exit"
# Public leaf and private own key only; no secrets shared with role.
chmod 0750 "$root/gateway" "$root/exit"
chown root:62001 "$root/gateway" "$root/exit"
# Find stable keygen filenames explicitly. Reject unexpected missing paths.
test -f "$root/gateway/cert.pem"
test -f "$root/gateway/key.pem"
test -f "$root/exit/cert.pem"
chown root:62001 "$root/gateway/key.pem" "$root/gateway/cert.pem" "$root/exit/cert.pem"
chmod 0640 "$root/gateway/key.pem" "$root/gateway/cert.pem" "$root/exit/cert.pem"
chmod 0600 "$root/exit/key.pem"
python3 - "$root" "$pair" <<'PY'
import os,json,pathlib,secrets,sys
r=pathlib.Path(sys.argv[1])
s=r/"socks";s.write_text(secrets.token_urlsafe(32));s.chmod(0o640);os.chown(s,0,62001)
d={"config_version":1,"role":"gateway","pair_id":sys.argv[2],"transport":"quic","local_underlay":{"ip":"198.18.0.1","port":24443},"cert_file":str(r/"gateway/cert.pem"),"key_file":str(r/"gateway/key.pem"),"peer_cert_files":[str(r/"exit/cert.pem")],"phm_enabled":False,"socks_secret_file":str(s),"policy_generation":"0"*64}
f=r/"config.json";f.write_text(json.dumps(d));f.chmod(0o640);os.chown(f,0,62001)
PY
cfg="$root/config.json"
gargs=(--config "$cfg" --uid 62001 --gid 62001 --sing-uid 62002 --proxy-mark 0x1743)
digest=$(python3 "$guard" manifest "${gargs[@]}")
python3 - "$cfg" "$digest" <<'PY'
import json,sys,pathlib
p=pathlib.Path(sys.argv[1]);d=json.loads(p.read_bytes());d["policy_generation"]=sys.argv[2];p.write_text(json.dumps(d))
PY
role=(setpriv --reuid=62001 --regid=62001 --clear-groups --no-new-privs)
"${role[@]}" "$binary" check-config --config "$cfg"
set +e
"${role[@]}" "$binary" run --config "$cfg"
rc=$?
set -e
[[ $rc == 78 ]] || { echo "guard absent did not block: $rc"; exit 1; }
python3 "$guard" apply "${gargs[@]}" --netns "$ns"
"${role[@]}" "$binary" run --config "$cfg" &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
for _ in {1..100}; do [[ -S /run/hytr-link-v1/link/link.sock ]] && break; sleep .03; done
sleep .1
"$binary" status | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["session"],d["admission"]); assert d["session"]=="DOWN" and d["admission"]=="NOT_READY"'
# Unauthorized local connect must not reach the listener; authorised diagnostics
# can reach the listener but get no-auth rejection (no user operation).
setpriv --reuid=62003 --regid=62003 --clear-groups --no-new-privs python3 - <<'PY'
import socket
try:
 s=socket.create_connection(("127.0.0.1",1080),timeout=.3)
except OSError: pass
else:
 s.close();raise AssertionError("foreign UID reached SOCKS")
PY
setpriv --reuid=62002 --regid=62002 --clear-groups --no-new-privs python3 - <<'PY'
import socket
s=socket.create_connection(("127.0.0.1",1080),timeout=1);s.sendall(b"\x05\x01\x00");assert s.recv(2)==b"\x05\xff";s.close()
PY
kill -TERM "$pid";wait "$pid"
trap - EXIT
test ! -S /run/hytr-link-v1/link/link.sock
echo "guard receipt, fail-closed start, local UID and shutdown smoke passed; NOT full P1"
