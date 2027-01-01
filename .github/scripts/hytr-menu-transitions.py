#!/usr/bin/env python3
"""Characterize menu navigation and command dispatch without executing admin actions."""
import argparse
import base64
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess
import tempfile
import termios
import time

BASE = '6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff'
MODES = ('direct-tt', 'direct-hy2', 'reverse-hy2')
PROMPT = '›'.encode()
PAUSE = 'Любая клавиша — назад'.encode()
FIXTURE = r'''
source <(sed '$d' "$1")
CONF=$2; BIN=$3; phase=$4
hy_installed() { [[ $phase == complete ]]; }
systemctl() { return 3; }
py() { if [[ $* == 'hy list' ]]; then printf '%s\n' alice bob; else return 99; fi; }
conf_load
"$5"
'''
STUB = r'''#!/bin/bash
printf 'FIXTURE command:'; printf ' <%s>' "$@"; printf '\n'
[[ $1 != update ]] || exit 1
'''


def choices(*items):
    return [(PROMPT, str(item).encode() + b'\n') for item in items]


def action(*items):
    return choices(*items) + [(PAUSE, b'x')]


def capture(script, conf, stub, phase, menu, term, width, inputs):
    master, slave = pty.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, width, 0, 0))
        env = {'PATH': '/usr/bin:/bin', 'TERM': term, 'LC_ALL': 'C.UTF-8', 'HOME': str(conf.parent)}
        child = subprocess.Popen(['bash', '-c', FIXTURE, 'fixture', str(script), str(conf), str(stub), phase, menu], stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
        os.close(slave); slave = None
        output = bytearray(); cursor = 0; index = 0; deadline = time.monotonic() + 30
        try:
            while True:
                if time.monotonic() > deadline:
                    raise RuntimeError(f'{menu}: timeout after input {index}/{len(inputs)}: {bytes(output[-600:])!r}')
                if not select.select([master], [], [], 0.02)[0]:
                    if child.poll() is not None:
                        break
                    if index < len(inputs) and len(output) > cursor:
                        marker, answer = inputs[index]
                        tail = re.sub(rb'\x1b\[[0-9;]*m|[\x01\x02]', b'', bytes(output[cursor:]))
                        end = marker + (b' ' if marker == PROMPT else b'')
                        if tail.endswith(end):
                            cursor = len(output)
                            os.write(master, answer)
                            index += 1
                    continue
                try:
                    chunk = os.read(master, 65536)
                except OSError as exc:
                    if exc.errno == errno.EIO:
                        break
                    raise
                if not chunk:
                    break
                output.extend(chunk)

            code = child.wait(timeout=2)
            if index != len(inputs) or code != 0:
                raise RuntimeError(f'{menu}: rc={code}, sent {index}/{len(inputs)}: {bytes(output[-600:])!r}')
            return bytes(output)
        finally:
            if child.poll() is None:
                child.kill(); child.wait()
    finally:
        os.close(master)
        if slave is not None:
            os.close(slave)


def scenarios(role, mode, version):
    if role == 'gateway':
        yield 'management', 'hy_menu', 'complete', action(99) + action(1) + action(2, '!', 'alice') + action(3, 'alice') + action(4, 99, 2, 'n') + action(4, 1, 'y') + action(5) + action(6) + action(7) + action(8, 99, '02') + action(9, 'bad', 'off') + action(10) + action(11) + action(12, 0) + action(13, 0) + action(14) + action(15) + action(16) + action(17) + action(18, 'bad', 'n') + action(18, 'y') + action(19) + action(20) + action(21) + (action(22, 0) if version in ('0.4.5', '0.4.6', '0.4.7', '0.4.8') else action(22)) + action(23, 0) + action(24, 0) + action(25, '') + choices(0)
        if version in ('0.4.4', '0.4.5', '0.4.6', '0.4.7', '0.4.8'):
            yield 'routing', 'hy_ru_menu', 'complete', action(99) + sum((action(i) for i in (1, 2, 3, 4, 5, 6)), []) + action(7, '') + action(8, 1) + action(9, 2) + action(10, 1) + action(11, 'example.test') + choices('q')
        else:
            yield 'routing', 'hy_ru_menu', 'complete', action(99) + sum((action(i) for i in (1, 2, 3, 4, 8)), []) + sum((action(i, 'example.test') for i in (5, 6, 7, 13)), []) + action(9, '') + action(10, 1) + action(11, 2) + action(12, 1) + choices('q')
        yield 'certificates', 'hy_cert_menu', 'complete', action(1) + action(2) + action(3) + choices('')
    else:
        yield 'management', 'hy_menu', 'complete', action(99) + action(1) + action(2, '!', 'alice') + action(3, 'alice') + action(4, 'alice') + action(5, 'alice', 'n') + action(5, 'alice', 'y') + action(6, 'alice', 'n') + action(6, 'alice', 'y') + action(7) + action(8) + action(9, 0) + action(10) + action(11) + action(12) + action(13) + action(14) + action(15) + action(16) + action(17, 0) + action(18, 0) + (action(20, 0) if version in ('0.4.5', '0.4.6', '0.4.7', '0.4.8') else []) + choices(0)
        yield 'certificates', 'hy_cert_menu', 'complete', action(1) + action(3) + choices('')
    yield 'incomplete', 'hy_menu', 'incomplete', action(99) + action(1) + action(2) + action(3) + action(4, 0) + choices('Q')
    inputs = action(99) + action(1)
    if mode != 'direct-tt':
        inputs += sum((action(i) for i in (2, 3, 4, 6, 7)), []) + action(5, 'n') + action(5, 'y') + action(9, 'bad', '')
        if role == 'server':
            inputs += action(8)
    yield 'transport', 'hytr_transport_menu', 'complete', inputs + choices(0)
    inputs = action(99) + action(1) + action(2) + action(3, 'n') + action(3, 'y') + action(4)
    if role == 'server':
        inputs += action(5, 'n') + action(5, 'y') + action(6, 'n') + action(6, 'y') + action(7)
    yield 'network', 'hytr_network_menu', 'complete', inputs + choices(0)


def snapshot(script, version, only=None, *, scenario_version=None):
    # The script's literal banner version and the selected input sequence are
    # independent for a patched historical reference.
    if scenario_version is None:
        scenario_version = version
    result = {}
    with tempfile.TemporaryDirectory() as work:
        root = Path(work); conf = root / 'tt.conf'; stub = root / 'command'
        stub.write_text(STUB); stub.chmod(0o700)
        for role in ('server', 'gateway'):
            for mode in MODES:
                conf.write_text(f'EDITION="hytr"\nROLE="{role}"\nLINK_MODE="{mode}"\nLINK_TT_PORT="8443"\nPORT="8443"\nDOMAIN="vpn.example.test"\nHY_HOST="ingress.example.test"\nHY_PORT="4433"\nHY_MODE="none"\nHY_LISTEN="::"\n')
                for name, menu, phase, inputs in scenarios(role, mode, scenario_version):
                    for term, width in (('dumb', 48), ('xterm-256color', 120)):
                        key = f'{role}/{mode}/{name}/{term}/{width}'
                        if only is not None and key not in only:
                            continue
                        raw = capture(script, conf, stub, phase, menu, term, width, inputs)
                        result[key] = base64.b64encode(raw.replace(f'{version} · {role}'.encode(), f'<VERSION> · {role}'.encode())).decode('ascii')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('baseline', type=Path); p.add_argument('candidate', type=Path)
    p.add_argument('--version', default='0.3.6'); p.add_argument('--output', type=Path)
    p.add_argument('--manifest', type=Path)
    args = p.parse_args()
    if os.geteuid() == 0:
        p.error('run as unprivileged user')
    if hashlib.sha256(args.baseline.read_bytes()).hexdigest() != BASE:
        p.error('incorrect reference')
    reference = snapshot(args.baseline.resolve(), '0.3.6')
    hashes = {k: hashlib.sha256(base64.b64decode(v)).hexdigest() for k, v in reference.items()}
    if args.manifest and json.loads(args.manifest.read_text()) != hashes:
        raise SystemExit('reference transition transcript digest mismatch')
    candidate = snapshot(args.candidate.resolve(), args.version)
    # F-D02: preserve the published reference and its optional manifest.
    # Derive only the eight approved MTU transcripts from a disposable
    # reference copy with exactly the reviewed prompt change. Compare raw
    # bytes, not a broad normalization or an ignored transcript.
    allowed = {
        f'{role}/{mode}/transport/{term}/{width}'
        for role in ('server', 'gateway')
        for mode in ('direct-hy2', 'reverse-hy2')
        for term, width in (('dumb', 48), ('xterm-256color', 120))
    }
    old = '      9) local mtu=; ask mtu "MTU (1000–1280; одинаково на обоих VPS)" 1120 "^[0-9]{4}$" "Допустимый диапазон 1000–1280"; "$BIN" transport mtu "$mtu";;'
    new = """      9)
        local mtu=
        note "Укажите одинаковый MTU на обоих VPS."
        ask mtu "MTU (1000–1280)" 1120 "^[0-9]{4}$" "Допустимый диапазон 1000–1280"
        "$BIN" transport mtu "$mtu";;"""
    old_bytes = old.encode()
    baseline_bytes = args.baseline.read_bytes()
    if baseline_bytes.count(old_bytes) != 1:
        raise SystemExit('F-D02 reference prompt not found exactly once')
    with tempfile.TemporaryDirectory() as work:
        corrected = Path(work) / 'reference-mtu-only.sh'
        corrected.write_bytes(baseline_bytes.replace(old_bytes, new.encode(), 1))
        expected_mtu = snapshot(corrected, '0.3.6', only=allowed)
    if expected_mtu.keys() != allowed or any(reference[k] == expected_mtu[k] for k in allowed):
        raise SystemExit('F-D02 expected exactly eight changed MTU captures')
    if reference.keys() != candidate.keys():
        raise SystemExit('menu transition scenario set changed')
    for key, value in candidate.items():
        try:
            base64.b64decode(value).decode('utf-8', errors='strict')
        except UnicodeDecodeError as exc:
            raise SystemExit(f'invalid UTF-8 in {key}: {exc}') from exc
    expected = dict(reference, **expected_mtu)
    if args.version in ('0.4.1', '0.4.2', '0.4.4', '0.4.5', '0.4.6', '0.4.7', '0.4.8'):
        # Re-render the immutable reference with precisely three additive
        # maintenance entries. Existing inputs and raw bytes remain the oracle.
        r08_keys = {k for k in reference if k.split('/')[2] in ('management', 'incomplete')}
        patches = (
            ('mi 4 "Межсерверный транспорт"; mi 0 "Выход"; mpick c',
             'mi 4 "Межсерверный транспорт"; mi 5 "Обслуживание и удаление"; mi 0 "Выход"; mpick c'),
            ('mi 25 "Семейство IP входа"; mi 0 "Выход"',
             'mi 25 "Семейство IP входа"; mi 26 "Обслуживание и удаление"; mi 0 "Выход"'),
            ('mi 18 "Сеть и производительность"; mi 0 "Выход"',
             'mi 18 "Сеть и производительность"; mi 19 "Обслуживание и удаление"; mi 0 "Выход"'),
        )
        patched = baseline_bytes
        for before, after in patches:
            if patched.count(before.encode()) != 1:
                raise SystemExit('R08 expected unique reference menu anchor: ' + before)
            patched = patched.replace(before.encode(), after.encode(), 1)
        with tempfile.TemporaryDirectory() as work:
            updated = Path(work) / 'reference-r08-only.sh'
            updated.write_bytes(patched)
            expected_r08 = snapshot(updated, '0.3.6', only=r08_keys)
        if expected_r08.keys() != r08_keys or any(reference[k] == expected_r08[k] for k in r08_keys):
            raise SystemExit('R08 expected changes absent from reference captures')
        expected.update(expected_r08)
        allowed |= r08_keys
    if args.version in ('0.4.4', '0.4.5', '0.4.6', '0.4.7', '0.4.8'):
        # Reproduce the reviewed routing-menu delta on top of R08. The main
        # gateway menu also visits the routing submenu (action 12, then 0).
        # Preserve its already approved R08 entries and compare the combined
        # raw transcript, not only the standalone routing submenu.
        r11_keys = {k for k in reference if k.split('/')[2] == 'routing'
                    or (k.startswith('gateway/') and k.split('/')[2] == 'management')}
        patches = (
            ('mi 5 "Исключение direct"; mi 6 "Исключение proxy"; mi 7 "Удалить исключение"; mi 8 "Список исключений"; mi 9 "UDP: auto/tunnel/block"; mi 10 "Доменные суффиксы .ru/.su/.рф" "$(cf RU_SUFFIX 1)"; mi 11 "GeoIP при неизвестном домене" "$(cf RU_GEOIP 0)"; mi 12 "Защитный список" "$(cf RU_GUARD 1)"; mi 13 "Почему выбран маршрут домена";',
             'mi 5 "Список российского выхода"; mi 6 "Список зарубежного выхода"; mi 7 "UDP: auto/tunnel/block"; mi 8 "Доменные суффиксы .ru/.su/.рф" "$(cf RU_SUFFIX 1)"; mi 9 "GeoIP при неизвестном домене" "$(cf RU_GEOIP 0)"; mi 10 "Защитный список" "$(cf RU_GUARD 1)"; mi 11 "Почему выбран маршрут домена";'),
            ('      5|6|7) d=; ask d "Домен" "" "" ""; case $c in 5) "$BIN" ru add-direct "$d" ;; 6) "$BIN" ru add-proxy "$d" ;; 7) "$BIN" ru del "$d" ;; esac ;;\n      8) "$BIN" ru exceptions ;;\n      9) d=; choose d "UDP"',
             '      5) "$BIN" ru edit-direct ;;\n      6) "$BIN" ru edit-proxy ;;\n      7) d=; choose d "UDP"'),
            ('      13) d=; ask d "Домен" "" "" ""; "$BIN" ru explain "$d" ;;\n      10|11|12) d=; local default key\n        case $c in 10) default=$(cf RU_SUFFIX 1); key=suffix;; 11) default=$(cf RU_GEOIP 0); key=geoip;; 12) default=$(cf RU_GUARD 1); key=guard;; esac',
             '      11) d=; ask d "Домен" "" "" ""; "$BIN" ru explain "$d" ;;\n      8|9|10) d=; local default key\n        case $c in 8) default=$(cf RU_SUFFIX 1); key=suffix;; 9) default=$(cf RU_GEOIP 0); key=geoip;; 10) default=$(cf RU_GUARD 1); key=guard;; esac'),
        )
        # 'patched' retains exactly the R08 changes above.
        for before, after in patches:
            if patched.count(before.encode()) != 1:
                raise SystemExit('R11 expected unique reference menu anchor: ' + before)
            patched = patched.replace(before.encode(), after.encode(), 1)
        with tempfile.TemporaryDirectory() as work:
            updated = Path(work) / 'reference-r08-r11.sh'
            updated.write_bytes(patched)
            expected_r11 = snapshot(updated, '0.3.6', only=r11_keys, scenario_version='0.4.4')
        if expected_r11.keys() != r11_keys or any(reference[k] == expected_r11[k] for k in r11_keys):
            raise SystemExit('R11 expected changes absent from reference captures')
        expected.update(expected_r11)
        allowed |= r11_keys
    if args.version in ('0.4.5', '0.4.6', '0.4.7', '0.4.8'):
        phm_keys = {k for k in reference if k.split('/')[2] == 'management'}
        patches = (
            ('mi 22 "Уведомления Telegram"', 'mi 22 "Мониторинг и Telegram"'),
            ('22) "$BIN" notify ;;', '22) hytr_monitor_menu ;;'),
            ('mi 19 "Обслуживание и удаление"; mi 0 "Выход"',
             'mi 19 "Обслуживание и удаление"; mi 20 "Мониторинг и Telegram"; mi 0 "Выход"'),
            ('18) hytr_network_menu ;;', '18) hytr_network_menu ;; 20) hytr_monitor_menu ;;'),
        )
        for before, after in patches:
            if patched.count(before.encode()) != 1:
                raise SystemExit('PHM expected unique reference menu anchor: ' + before)
            patched = patched.replace(before.encode(), after.encode(), 1)
        # Independent expected menu for the exact entry/exit transcript.
        oracle = """
hytr_monitor_menu() {
    section "Пассивный мониторинг HYTR"
    mi 1 "Настроить Telegram и включить"
    mi 2 "Состояние"
    mi 3 "Отправить отчёт"
    mi 4 "Тест Telegram"
    mi 5 "Включить с сохранёнными настройками"
    mi 6 "Отключить мониторинг"
    mi 7 "Интервал 5 минут"
    mi 8 "Интервал 2 минуты"
    mi 9 "Контроль Telegram: 15 минут"
    mi 10 "Контроль Telegram: 30 минут"
    mi 11 "Контроль Telegram: 60 минут"
    mi 12 "Выключить внешний контроль"
    mi 0 "Назад"
    local c
    mpick c
    [[ $c == 0 ]]
}
"""
        if args.version in ('0.4.6', '0.4.7', '0.4.8'):
            oracle = oracle.replace('section "Пассивный мониторинг HYTR"', 'section "Мониторинг HYTR"')
            oracle = oracle.replace('mi 1 "Настроить Telegram и включить"', 'if [[ $(role) == server ]]; then mi 1 "Настроить Telegram и включить"; else mi 1 "Включить телеметрию VPS-1"; fi')
            oracle = oracle.replace('mi 4 "Тест Telegram"', 'if [[ $(role) == server ]]; then mi 4 "Тест Telegram"; else mi 4 "Тест связи с VPS-2"; fi')
            oracle = oracle.replace('mi 9 "Контроль Telegram: 15 минут"', 'if [[ $(role) == server ]]; then\n    mi 9 "Контроль Telegram: 15 минут"').replace('mi 12 "Выключить внешний контроль"', 'mi 12 "Выключить внешний контроль"\n    fi')
        with tempfile.TemporaryDirectory() as work:
            updated = Path(work) / 'reference-r08-r11-phm.sh'
            # Last line is main invocation; the fixture strips it before sourcing.
            head, last = patched.rstrip(b'\n').rsplit(b'\n', 1)
            updated.write_bytes(head + b'\n' + oracle.encode() + b'\n' + last + b'\n')
            expected_phm = snapshot(updated, '0.3.6', only=phm_keys, scenario_version=args.version)
        if expected_phm.keys() != phm_keys:
            raise SystemExit('PHM missing management scenarios')
        expected.update(expected_phm)
        allowed |= phm_keys
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
        for name, data in [('reference', reference), ('candidate', candidate), ('hashes', hashes), ('approved-mtu', expected_mtu)]:
            (args.output / (name + '.json')).write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    differences = [k for k in expected if expected[k] != candidate[k]]
    changed = {k for k in reference if reference[k] != candidate[k]}
    if differences or changed != allowed:
        # Keep the byte comparison strict; expose the first differing byte
        # and a bounded raw context for the next diagnosis.
        for key in differences:
            wanted = base64.b64decode(expected[key])
            actual = base64.b64decode(candidate[key])
            offset = next((i for i, (x, y) in enumerate(zip(wanted, actual)) if x != y), min(len(wanted), len(actual)))
            print(f'{key}: first differing byte {offset}; lengths {len(wanted)}/{len(actual)}', flush=True)
            print(f'  expected: {wanted[max(0, offset-32):offset+96]!r}', flush=True)
            print(f'  actual:   {actual[max(0, offset-32):offset+96]!r}', flush=True)
        raise SystemExit(f'menu transition regression: {differences}; unexpected delta: {sorted(changed ^ allowed)}')
    print(f'PASS {len(reference)} complete fixture menu transition transcripts: {len(reference) - len(allowed)} unchanged, {len(allowed)} exact approved deltas, all UTF-8')


if __name__ == '__main__':
    main()
