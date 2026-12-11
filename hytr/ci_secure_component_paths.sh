#!/usr/bin/env bash
# The hosted runner image may make /opt and /usr/local writable by the CI
# account. Only on a disposable Actions runner, tighten these ancestors
# non-recursively; never modify a component directory or weaken product checks.
set -euo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true ]]
for path in /opt /usr/local /usr/local/bin; do
  [[ -d $path && ! -L $path ]] || { echo "Unexpected CI ancestor: $path"; exit 1; }
  stat -c 'D2b runner ancestor before %n uid=%u gid=%g mode=%a' "$path"
  uid=$(stat -c %u "$path")
  mode=$(stat -c %a "$path")
  if [[ $uid != 0 ]] || (( (8#$mode & 022) != 0 )); then
    chown root:root "$path"
    chmod go-w "$path"
    stat -c 'D2b runner ancestor hardened %n uid=%u gid=%g mode=%a' "$path"
  fi
done
