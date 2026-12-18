#!/usr/bin/env bash
# Only source after actual disposable-runner installation tests.
(
set -euo pipefail
[[ $EUID == 0 && ${GITHUB_ACTIONS:-} == true ]]
grep -Fxq 'EDITION="hytr"' /etc/tt/tt.conf
fixture=/etc/systemd/system/teleport-hytr-ci.service
[[ ! -e $fixture ]]
cert_fixture=0
cleanup_removal_fixture() {
  systemctl stop teleport-hytr-ci.service 2>/dev/null || true
  rm -f "$fixture"
  systemctl daemon-reload
  if (( cert_fixture )); then
    rm -rf /etc/traefik /var/lib/tp-gateway
    rm -f /usr/local/sbin/tp-gateway-cert
  fi
}
trap cleanup_removal_fixture EXIT
printf "[Unit]\nDescription=Independent management fixture\n[Service]\nExecStart=/bin/sleep infinity\n" >"$fixture"
systemctl daemon-reload
systemctl start teleport-hytr-ci.service
expected=$(sha256sum "$fixture")
if [[ -n ${HYTR_TP_CHECK:-} ]]; then
  "$HYTR_TP_CHECK"
  # Exercise the actual pinned TP unregister API. No public ACME is needed:
  # registrations use TP's canonical payload and the existing test-only PEM.
  for path in /etc/traefik /var/lib/tp-gateway /usr/local/sbin/tp-gateway-cert; do
    [[ ! -e $path && ! -L $path ]] || { echo "Refusing to overwrite TP test fixture: $path"; exit 1; }
  done
  cert_fixture=1
  install -d -m 700 /etc/traefik/{dynamic,consumers.d,hooks.d,certificates} /var/lib/tp-gateway
  install -m 755 "$HYTR_TP_REGISTER" /usr/local/sbin/tp-gateway-cert
  if grep -Fxq 'ROLE="gateway"' /etc/tt/tt.conf; then
    consumer=hytr-ingress; service=sing-box.service; timer=hytr-cert.service; domain=hy-ci.test
  else
    consumer=hytr-server; service=trusttunnel.service; timer=tt-cert.service; domain=hy-server.test
  fi
  python3 -I - "$HYTR_TP_REGISTER" "$HYTR_TP_FIXTURE" "$consumer" "$domain" "$service" "$timer" <<'PY_REG'
import json, os, runpy, shutil, sys
from pathlib import Path
register, fixture, name, domain, service, timer = sys.argv[1:]
payload = runpy.run_path(register)["payload"]
root, src = Path("/etc/traefik"), Path(fixture)
os.umask(0o077)
(Path("/var/lib/tp-gateway") / "managed").write_text("tp-ci.test - a@example.com\n")
for item, host in ((name, domain), ("independent-ci", "independent-ci.test")):
    cfg, route = payload(item, [host])
    (root / "consumers.d" / (item + ".json")).write_text(json.dumps(cfg))
    (root / "dynamic" / ("cert-" + item + ".yml")).write_text(json.dumps(route))
    hook = root / "hooks.d" / item
    hook.write_text(f"#!/bin/sh\nif systemctl is-active --quiet {service}; then\n  systemctl start --no-block {timer}\nfi\n" if item == name else "#!/bin/sh\nexit 0\n")
    hook.chmod(0o700)
    dest = root / "certificates" / item / "current"
    dest.mkdir(parents=True)
    shutil.copyfile(src / "cert.pem", dest / "fullchain.pem")
    shutil.copyfile(src / "key.pem", dest / "privkey.pem")
shutil.copyfile(src / "dynamic/teleport.yml", root / "dynamic/teleport.yml")
shutil.copyfile(src / "consumers.d/teleport.json", root / "consumers.d/teleport.json")
PY_REG
  independent_manifest="$HYTR_TP_FIXTURE/independent-removal.sha256"
  sha256sum /var/lib/tp-gateway/managed /etc/traefik/dynamic/{teleport,cert-independent-ci}.yml \
    /etc/traefik/consumers.d/{teleport,independent-ci}.json /etc/traefik/hooks.d/independent-ci \
    /etc/traefik/certificates/independent-ci/current/{fullchain,privkey}.pem >"$independent_manifest"
fi
conf_before=$(sha256sum /etc/tt/tt.conf)
bash tools/hytr-uninstall.sh --check
bash dist/hytr.sh uninstall --check
/usr/local/sbin/hytr uninstall --check
test -f /etc/tt/tt.conf
printf '1\n0\n' | script -qec 'bash tools/hytr-uninstall.sh' /dev/null > /tmp/hytr-uninstall-menu-ci.log
grep -F 'Проверка и план' /tmp/hytr-uninstall-menu-ci.log
grep -F 'Проверка завершена. Изменений нет.' /tmp/hytr-uninstall-menu-ci.log || { cat /tmp/hytr-uninstall-menu-ci.log; exit 1; }
test -f /etc/tt/tt.conf
printf '2\nNO\n1\n0\n' | script -qec 'bash tools/hytr-uninstall.sh' /dev/null > /tmp/hytr-uninstall-cancel-ci.log
grep -F 'Отменено.' /tmp/hytr-uninstall-cancel-ci.log
grep -F 'Проверка завершена. Изменений нет.' /tmp/hytr-uninstall-cancel-ci.log || { cat /tmp/hytr-uninstall-cancel-ci.log; exit 1; }
test -f /etc/tt/tt.conf
[[ $(sha256sum /etc/tt/tt.conf) == "$conf_before" ]]
# A locked installation must refuse removal without creating a backup.
(
  flock -n 9
  if bash dist/hytr.sh uninstall --yes; then exit 1; fi
) 9>/run/hytr.lock
[[ $(sha256sum /etc/tt/tt.conf) == "$conf_before" ]]
if grep -Fxq 'ROLE="server"' /etc/tt/tt.conf; then
  expected_nginx=$(sha256sum /etc/tt/nginx.conf.orig | cut -d" " -f1)
else expected_nginx=; fi
# Real systemd/nft integration on a disposable runner. A dummy interface
# ensures management traffic is unaffected by the test.
ip link add hytr-ping-ci type dummy
ip link set hytr-ping-ci up
ip route add 198.18.99.0/24 dev hytr-ping-ci
ip rule add pref 21999 to 198.18.99.0/24 lookup main
nft add table inet independent_hytr_ci
/usr/local/sbin/hytr ping off hytr-ping-ci
systemctl is-enabled --quiet hytr-ping-guard.service
nft list table inet hytr_ping | grep -F 'icmp type echo-request'
nft list table inet hytr_ping | grep -F 'icmpv6 type echo-request'
/usr/local/sbin/hytr ping on
! nft list table inet hytr_ping >/dev/null 2>&1
/usr/local/sbin/hytr ping off hytr-ping-ci
if [[ -n $expected_nginx ]]; then
  # Preserve real noninteractive removal coverage on the server.
  bash dist/hytr.sh uninstall --yes
else
  # Actual removal, immediately followed by backup maintenance in the
  # same terminal. A clean runner normally has only the new archive.
  printf '26\n2\nHYTR\n3\nNO\n0\n' | script -qec '/usr/local/sbin/hytr menu' /dev/null > /tmp/hytr-uninstall-return-ci.log
  grep -F 'Удаление HYTR завершено.' /tmp/hytr-uninstall-return-ci.log || { cat /tmp/hytr-uninstall-return-ci.log; exit 1; }
  grep -Eq 'Старых подтверждённых резервных копий нет|Сохраняется:' /tmp/hytr-uninstall-return-ci.log
  [[ $(grep -Fc '=== HYTR — обслуживание и удаление ===' /tmp/hytr-uninstall-return-ci.log) -ge 2 ]]
  ! grep -Eq 'HYTR занят|Выполняется сопряжение|Удаление не завершено' /tmp/hytr-uninstall-return-ci.log
fi
! nft list table inet hytr_ping >/dev/null 2>&1
[[ ! -e /etc/systemd/system/hytr-ping-guard.service ]]
ip -4 route show 198.18.99.0/24 | grep -F 'dev hytr-ping-ci'
ip -4 rule show | grep -F '21999:'
nft list table inet independent_hytr_ci >/dev/null
nft delete table inet independent_hytr_ci
ip rule del pref 21999
ip link delete hytr-ping-ci
[[ ! -e /etc/tt && ! -e /usr/local/sbin/hytr ]]
if (( cert_fixture )); then
  for path in "/etc/traefik/consumers.d/$consumer.json" "/etc/traefik/dynamic/cert-$consumer.yml" \
      "/etc/traefik/hooks.d/$consumer" "/etc/traefik/certificates/$consumer"; do
    [[ ! -e $path && ! -L $path ]] || { echo "HYTR certificate resource remains: $path"; exit 1; }
  done
  sha256sum -c "$independent_manifest"
  echo "PASS: actual TP unregister removed $consumer; unrelated consumer, hook, certificate and TP route preserved"
  "$HYTR_TP_CHECK"
fi
systemctl is-active --quiet teleport-hytr-ci.service
[[ $(sha256sum "$fixture") == "$expected" ]]
if [[ -n $expected_nginx ]]; then
  [[ $(sha256sum /etc/nginx/nginx.conf | cut -d" " -f1) == "$expected_nginx" ]]
  ! systemctl is-active --quiet trusttunnel.service
else
  ! systemctl is-active --quiet sing-box.service
  ! systemctl is-active --quiet trusttunnel-client.service
  ! nft list table inet hytr_guard >/dev/null 2>&1
fi
for p in /etc/systemd/system/hytr-phm.timer /etc/systemd/system/hytr-phm.service /etc/systemd/system/hytr-phm-hub.service /var/lib/tt/phm /etc/tt/telegram.conf; do
  [[ ! -e $p && ! -L $p ]] || { echo "PHM remains: $p"; exit 1; }
done
! systemctl is-active --quiet hytr-phm.timer
! systemctl is-active --quiet hytr-phm-hub.service
backup=$(find /root -maxdepth 1 -type d -name "hytr-uninstall-*" -printf "%T@ %p\n" | sort -nr | sed -n "1p" | cut -d" " -f2-)
[[ -n $backup && $(stat -c %a "$backup") == 700 ]]
tar -tzf "$backup/files.tar.gz" >/dev/null
if bash tools/hytr-uninstall.sh --check; then echo "Missing-owner check failed"; exit 1; fi
printf '2\n0\n' | script -qec 'bash tools/hytr-uninstall.sh' /dev/null > /tmp/hytr-uninstall-refusal-ci.log
grep -F 'Удаление не завершено' /tmp/hytr-uninstall-refusal-ci.log
[[ $(grep -Fc '=== HYTR — обслуживание и удаление ===' /tmp/hytr-uninstall-refusal-ci.log) -ge 2 ]]
# After uninstall, backup maintenance must work without /etc/tt.
old1=/root/hytr-cleanup-20000101-000000-AbCd12
old2=/root/hytr-uninstall-20010101-000000-AbCd12
unrelated=/root/unrelated-backup-hytr-ci
incomplete=/root/hytr-uninstall-20020101-000000-AbCd12
symlink=/root/hytr-uninstall-20030101-000000-AbCd12
for p in "$old1" "$old2" "$unrelated" "$incomplete" "$symlink"; do [[ ! -e $p && ! -L $p ]]; done
mkdir -m 700 "$old1" "$old2" "$unrelated" "$incomplete"
cp "$backup/files.tar.gz" "$old1/files.tar.gz"
cp "$backup/files.tar.gz" "$old2/files.tar.gz"
ln -s "$unrelated" "$symlink"
printf '3\nNO\n0\n' | script -qec 'bash tools/hytr-uninstall.sh' /dev/null > /tmp/hytr-prune-cancel-ci.log
[[ -d $old1 && -d $old2 ]]
printf '3\nPRUNE\n0\n' | script -qec 'bash tools/hytr-uninstall.sh' /dev/null > /tmp/hytr-prune-ci.log
grep -F 'Очистка завершена. Последний архив сохранён.' /tmp/hytr-prune-ci.log
[[ ! -e $old1 && ! -e $old2 && -d $unrelated && -d $incomplete && -L $symlink && -d $backup ]]
tar -tzf "$backup/files.tar.gz" >/dev/null
rm -f -- "$symlink"
rmdir -- "$unrelated" "$incomplete"
echo "PASS HYTR uninstall, backup, unrelated management fixture, ownership refusal, prune confirmation and retention"
)
