#!/usr/bin/env bash
# Real binaries; isolated service fixtures. Network interoperability is tested separately.
set -euo pipefail
old=$(realpath "$1"); new=$(realpath "$2")
source <(sed '$d' dist/hytr.sh)
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
HYTR_HYSTERIA_BIN=$d/hytr-hysteria
LOG=$d/log; touch "$LOG"
hytr_is_link(){ return 0; }
hytr_link_check(){ return 0; }
unit_up(){ return 0; }
restorecon(){ return 0; }
systemctl(){ printf '%s\n' "$*" >>"$d/systemctl"; [[ $1 == restart ]]; }
role_apply(){ [[ ${FAIL_ROLE:-0} == 0 ]]; }
fetch(){ [[ $1 == */hytr-hysteria-v2.14.0-q2048-r1/hysteria-q2048-amd64 ]] && cp "$new" "$2"; }
install -m 755 "$old" "$HYTR_HYSTERIA_BIN"
good=$HYTR_HY_HASH_AMD64
HYTR_HY_HASH_AMD64=$(printf '%064d' 0)
if hytr_link_upgrade_apply; then exit 1; fi
cmp "$old" "$HYTR_HYSTERIA_BIN"
[[ ! -e $d/systemctl ]]
HYTR_HY_HASH_AMD64=$good
FAIL_ROLE=1
if hytr_link_upgrade_apply; then exit 1; fi
cmp "$old" "$HYTR_HYSTERIA_BIN"
[[ $(grep -c '^restart hytr-transport.service$' "$d/systemctl") == 2 ]]
FAIL_ROLE=0
hytr_link_upgrade_apply
cmp "$new" "$HYTR_HYSTERIA_BIN"
hytr_hysteria_matches
hytr_link_upgrade_apply
[[ $(grep -c '^restart hytr-transport.service$' "$d/systemctl") == 3 ]]
echo 'PASS Hysteria2 exact binary replacement, bad hash, rollback and idempotent apply (isolated service fixture)'
