#!/usr/bin/env bash
# Target the exact firewall section of the canonical uninstaller, not a copy.
# Native firewall commands on a disposable runner only.
set -Eeuo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true ]]
backend=${1:?}
[[ $backend == firewalld || $backend == ufw ]]
[[ ! -e /etc/tt && ! -L /etc/tt && ! -e /etc/hytr-link && ! -L /etc/hytr-link ]]
work=$(mktemp -d)
ci_zone=hytr-ci
started=0
cleanup() {
  if (( started )); then
    if [[ $backend == firewalld ]]; then
      firewall-cmd --permanent --delete-zone="$ci_zone" >/dev/null 2>&1 || true
      systemctl stop firewalld
    else ufw --force disable >/dev/null; fi
  fi
  rm -rf /etc/tt /etc/hytr-link "$work"
}
trap cleanup EXIT
mkdir -m 700 /etc/tt /etc/hytr-link
sed -n '/^# Delete owned firewall entries/,/^if (( link_owned )) && ip link show/{ /^if (( link_owned )) && ip link show/d; p; }' tools/hytr-uninstall.sh >"$work/cleanup.sh"
grep -q '^fw()' "$work/cleanup.sh"
grep -q '^ufw_tags()' "$work/cleanup.sh"
bash -n "$work/cleanup.sh"
preserve() { echo "Unexpected preservation: $*" >&2; exit 1; }
for port in 45678 45679 45680; do [[ -z $(ss -H -lun "sport = :$port") ]]; done
if [[ $backend == firewalld ]]; then
  ! LC_ALL=C ufw status 2>/dev/null | grep -q '^Status: active' || exit 1
  systemctl start firewalld
  started=1
  firewall-cmd --permanent --new-zone="$ci_zone"
  firewall-cmd --reload
  owned='rule family="ipv4" source address="10.77.0.1/32" destination address="10.77.0.2/32" port port="45678" protocol="udp" accept'
  independent='rule family="ipv4" source address="10.77.0.1/32" destination address="10.77.0.2/32" port port="45679" protocol="udp" accept'
  for scope in runtime permanent; do
    cmd=(firewall-cmd --zone="$ci_zone")
    [[ $scope == runtime ]] || cmd+=(--permanent)
    for port in 45678/udp 45679/udp 80/tcp 443/tcp; do "${cmd[@]}" --add-port="$port"; done
    "${cmd[@]}" --add-rich-rule="$owned"
    "${cmd[@]}" --add-rich-rule="$independent"
    for port in 45678/udp 80/tcp 443/tcp; do
      printf 'firewalld-%s %s %s\n' "$(if [[ $scope == runtime ]]; then echo runtime; else echo perm; fi)" "$ci_zone" "$port" >>/etc/tt/hytr-firewall
    done
    printf '%s|%s|%s\n' "$scope" "$ci_zone" "$owned" >>/etc/hytr-link/firewall
  done
  source "$work/cleanup.sh"
  for scope in runtime permanent; do
    cmd=(firewall-cmd --zone="$ci_zone")
    [[ $scope == runtime ]] || cmd+=(--permanent)
    if "${cmd[@]}" --query-port=45678/udp; then exit 1; fi
    if "${cmd[@]}" --query-rich-rule="$owned"; then exit 1; fi
    for port in 45679/udp 80/tcp 443/tcp; do "${cmd[@]}" --query-port="$port"; done
    "${cmd[@]}" --query-rich-rule="$independent"
  done
  # The offline path must also remove an owned permanent rule.
  firewall-cmd --permanent --zone="$ci_zone" --add-port=45678/udp
  systemctl stop firewalld
  source "$work/cleanup.sh"
  if firewall-offline-cmd --zone="$ci_zone" --query-port=45678/udp; then exit 1; fi
  firewall-offline-cmd --zone="$ci_zone" --query-port=45679/udp
  firewall-offline-cmd --delete-zone="$ci_zone"
  started=0
  echo 'PASS R08 native firewalld runtime/permanent/offline cleanup, rich rules and independent/TP ports preserved'
else
  ! systemctl is-active --quiet firewalld
  LC_ALL=C ufw status | grep -q '^Status: inactive'
  started=1
  ufw --force enable
  ufw allow 45678/udp comment hytr-45678-udp
  ufw allow 45679/udp comment independent-ci
  ufw allow 45680/udp comment hytr-overlay
  ufw allow 443/tcp comment hytr-443-tcp
  printf '%s\n' 'ufw - 45678/udp' 'ufw - 443/tcp' >/etc/tt/hytr-firewall
  source "$work/cleanup.sh"
  status=$(LC_ALL=C ufw status numbered)
  ! grep -Eq '# (hytr-45678-udp|hytr-overlay)$' <<<"$status" || exit 1
  grep -F 'independent-ci' <<<"$status"
  grep -F 'hytr-443-tcp' <<<"$status"
  echo 'PASS R08 native UFW numbered owned rules and overlay removed, independent/TP rules preserved'
fi
