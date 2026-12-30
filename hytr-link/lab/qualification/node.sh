#!/usr/bin/env bash
# Executed only by the fixture inside named netns + mount-private namespace.
set -euo pipefail
role=$1; ns=$2; bins=$3; keys=$4; shared=$5; mode=$6; underlay=${7:-6}; mark=${8:-0x1743}; fault=${9:-}; rootdir=/run/hytr-link-config
[[ $(id -u) == 0 && ${HYTR_LINK_DISPOSABLE:-} == YES && "$ns" == hytr-link-lab-* ]]
resolver_target=$(readlink -f /etc/resolv.conf)
mount -t tmpfs -o mode=0755 tmpfs /run
mkdir -m 0750 "$rootdir"; chown root:62001 "$rootdir"
other=exit; [[ $role == exit ]] && other=gateway
install -m 0640 -o root -g 62001 "$keys/$role/cert.pem" "$rootdir/cert.pem"
install -m 0640 -o root -g 62001 "$keys/$role/key.pem" "$rootdir/key.pem"
install -m 0640 -o root -g 62001 "$keys/$other/cert.pem" "$rootdir/peer.pem"
# Same one-time lab secret; no secrets in evidence.
install -m 0640 -o root -g 62001 "$shared/socks" "$rootdir/socks"
python3 - "$role" "$mode" "$underlay" <<'PY'
import os,json,pathlib,sys
role,mode,family=sys.argv[1:];r=pathlib.Path("/run/hytr-link-config")
d={"config_version":1,"transport":"quic","role":role,"pair_id":"000102030405060708090a0b0c0d0e0f","cert_file":str(r/"cert.pem"),"key_file":str(r/"key.pem"),"peer_cert_files":[str(r/"peer.pem")],"phm_enabled":True,"policy_generation":"0"*64}
g,e=("2001:db8:10::1","2001:db8:10::2") if family=="6" else ("198.18.0.1","198.18.0.2")
if role=="gateway":
 d.update(local_underlay={"ip":g,"port":24443},peer_source_cidrs=[e+("/128" if family=="6" else "/32")],socks_secret_file=str(r/"socks"))
else:
 selected={"ordinary4":"","dual":"","dedicated4":"198.19.0.4","dedicated6":"2001:db8:20::4"}[mode]
 resolver="2001:db8:20::2" if mode=="dedicated6" else "198.19.0.2"
 d.update(local_underlay={"ip":e,"port":24443},peer_endpoint={"ip":g,"port":24443},egress_ip=selected,ipv6_egress=mode=="dual",deny_cidrs=["198.19.0.3/32","2001:db8:20::3/128"],infra_ips=[],resolver_ips=[resolver])
 (r/"resolv.conf").write_text("nameserver "+resolver+"\noptions timeout:5 attempts:3\n")
 (r/"nsswitch.conf").write_text("hosts: files dns\n")
f=r/"config.json";f.write_text(json.dumps(d));f.chmod(0o640);os.chown(f,0,62001)
PY
if [[ $role == exit ]]; then
 # Bind only in this private mount namespace.
 if [[ "$resolver_target" == /run/* ]]; then mkdir -p "$(dirname "$resolver_target")"; touch "$resolver_target"; fi
 mount --bind "$rootdir/resolv.conf" "$resolver_target"
 mount --bind "$rootdir/nsswitch.conf" /etc/nsswitch.conf
fi
guard=$(realpath "$(dirname "$0")/../guard.py")
args=(--config "$rootdir/config.json" --uid 62001 --gid 62001 --sing-uid 62002 --proxy-mark "$mark")
digest=$(python3 "$guard" manifest "${args[@]}")
python3 - "$rootdir/config.json" "$digest" <<'PY'
import json,pathlib,sys
p=pathlib.Path(sys.argv[1]);d=json.loads(p.read_bytes());d["policy_generation"]=sys.argv[2];p.write_text(json.dumps(d))
PY
rolecmd=(setpriv --reuid=62001 --regid=62001 --clear-groups --no-new-privs)
"${rolecmd[@]}" "$bins/hytr-link" check-config --config "$rootdir/config.json"
set +e
"${rolecmd[@]}" "$bins/hytr-link" run --config "$rootdir/config.json"
rc=$?
set -e
[[ $rc == 78 ]]
python3 "$guard" apply "${args[@]}" --netns "$ns"
# root fixture hub is independent of Link, no user traffic and no Telegram.
if [[ $role == exit ]]; then
 python3 "$(dirname "$0")/hub.py" "$shared/hub.json" &
 hub=$!
 trap 'kill "$hub" 2>/dev/null || true' EXIT
 for _ in {1..100}; do [[ -S /run/hytr-link-v1/hub.sock ]] && break; sleep .02; done
 test -S /run/hytr-link-v1/hub.sock
fi
ulimit -n 4096
export GOMEMLIMIT=128MiB
if [[ "$role" == exit && -n "$fault" ]]; then
 "${rolecmd[@]}" "$bins/hytr-fault" "$rootdir/config.json" "$fault" &
else
 "${rolecmd[@]}" "$bins/hytr-link" run --config "$rootdir/config.json" &
fi
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || true; if [[ -n ${hub:-} ]]; then kill "$hub" 2>/dev/null || true; fi; wait "$pid" 2>/dev/null || true' TERM INT
wait "$pid"
