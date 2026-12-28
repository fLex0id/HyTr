#!/usr/bin/env bash
# No network or root needed. Exercise real CLI package dispatch against
# controlled installed/removed/broken inventories and a failing installer.
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
LOG=$tmp/log
export HYTR_INSTALL_LOG=
unset HYTR_ACCEPT_DOWNLOADS
declare -A installed=()
touch "$tmp/calls"
dpkg-query() {
  [[ $1 == -W && $2 == '-f=${Status}' && $3 == -- ]]
  printf '%s\n' "${installed[$4]:-deinstall ok config-files}"
}
rpm() {
  [[ $1 == -q && $2 == -- && ${installed[$3]:-} == 'install ok installed' ]]
}
apply_pkg() {
  printf '%s\n' "$*" >>"$tmp/calls"
  [[ ${fail:-0} == 0 ]] || return 42
  local p
  for p in "$@"; do case $p in -*|update|install|reinstall) continue;; esac
    installed[$p]='install ok installed'
    ln -sf /bin/true "$tmp/$p"
  done
}
apt-get(){ apply_pkg "$@"; }
dnf(){ apply_pkg "$@"; }
PATH=$tmp:$PATH
for PM in apt dnf; do
  installed=([tar]='install ok installed' [coreutils]='install ok installed' [bash]='hold ok installed')
  if [[ $PM == dnf ]]; then installed[bash]='install ok installed'; fi
  : >"$tmp/calls"
  rm -f "$tmp"/fixture*
  pkg_install tar bash
  [[ ! -s $tmp/calls ]]
  installed[fixturebroken]='install ok installed'
  ! pkg_install tar fixturemissing fixturebroken </dev/null
  [[ ! -s $tmp/calls ]]
  export HYTR_ACCEPT_DOWNLOADS=1
  fail=1
  if pkg_install tar fixturemissing fixturebroken; then exit 1; fi
  [[ -s $tmp/calls ]]
  fail=0
  : >"$tmp/calls"
  pkg_install tar fixturemissing fixturebroken
  grep -qw fixturemissing "$tmp/calls"
  grep -qw fixturebroken "$tmp/calls"
  if grep -qw tar "$tmp/calls"; then exit 1; fi
  if [[ $PM == apt ]]; then
    [[ $(grep -c '^update ' "$tmp/calls") == 1 ]]
    grep -q -- '--reinstall fixturebroken' "$tmp/calls"
  else
    grep -q 'reinstall fixturebroken' "$tmp/calls"
  fi
  : >"$tmp/calls"
  unset HYTR_ACCEPT_DOWNLOADS
  pkg_install tar fixturemissing fixturebroken
  [[ ! -s $tmp/calls ]]
  echo "PASS R16 $PM prepared, explicit consent, failure, missing-only, repair and no-op"
done
