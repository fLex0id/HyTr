#!/usr/bin/env bash
# Called by a dedicated systemd service in a disposable VM, not by SSH on VPS.
set -euo pipefail
[[ $EUID == 0 && ${HYTR_LINK_DISPOSABLE:-} == YES ]]
rel=$(awk -F: '$1=="0" {print $3}' /proc/self/cgroup)
[[ "$rel" == /system.slice/hytr-link-qual-*.service ]]
cg="/sys/fs/cgroup$rel"
[[ -d $cg ]]
mapfile -t pids < "$cg/cgroup.procs"
[[ ${#pids[@]} == 1 && ${pids[0]} == $$ ]]
mkdir "$cg/manager"
echo $$ > "$cg/manager/cgroup.procs"
echo '+cpu +memory +cpuset' > "$cg/cgroup.subtree_control"
exec python3 "$(dirname "$(realpath "$0")")/qualify.py" --cgroup-root "$cg" "$@"
