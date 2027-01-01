"""Compare read-only CLI and terminal rendering to the exact 0.3.6 release."""
import argparse
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import termios
import time

BASE = "6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}
MENU = """
source <(sed '$d' "$1")
hytr_initial_menu
for mode in direct-tt reverse-hy2 direct-hy2; do
    hytr_install_intro "$mode" fixture
done
"""


def terminal(script, term, width, setup=MENU, args=(), answer=None):
    master, slave = pty.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, width, 0, 0))
        with subprocess.Popen(
            ["bash", "-c", setup, "fixture", script, *args], env=dict(ENV, TERM=term),
            stdin=slave, stdout=slave, stderr=slave,
        ) as process:
            os.close(slave)
            slave = None
            chunks = []
            prompt_tail = b""
            deadline = time.monotonic() + 10
            try:
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                        raise TimeoutError("PTY renderer")
                    try:
                        chunk = os.read(master, 8192)
                    except OSError as exc:
                        if exc.errno != errno.EIO:
                            raise
                        break
                    if not chunk:
                        break
                    chunks.append(chunk)
                    prompt_tail = (prompt_tail + chunk)[-8192:]
                    if answer is not None and "Выбор".encode() in prompt_tail:
                        os.write(master, answer)
                        answer = None
                process.wait(timeout=2)
                if process.returncode:
                    raise RuntimeError(f"PTY renderer exited {process.returncode}")
            finally:
                if process.poll() is None:
                    process.kill()
        return b"".join(chunks).decode()
    finally:
        if slave is not None:
            os.close(slave)
        os.close(master)


def capture(script):
    result = {}
    for arg in ("help", "--help", "-h", "version", "--version"):
        p = subprocess.run(["bash", script, arg], env=ENV, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=10)
        result[arg] = [p.returncode, p.stdout.decode(), p.stderr.decode()]
    for term in ("dumb", "xterm-256color"):
        for width in (48, 80, 120):
            result[f"{term}/{width}"] = terminal(script, term, width)
    return result


def expected_r08_cli(cli, version):
    """Apply exact approved R08/R10 deltas; never modify the frozen reference."""
    if version not in ("0.4.1", "0.4.2", "0.4.4", "0.4.5", "0.4.6", "0.4.7", "0.4.8"):
        return cli
    result = dict(cli)
    anchor = "  cert [status|select|renew]   источник TLS-сертификатов и продление\n"
    addition = "  uninstall [--check|--yes|--help]   обслуживание и удаление HYTR\n"
    for key in ("help", "--help", "-h"):
        value = list(cli[key])
        if value[1].count(anchor) != 1:
            raise ValueError("R08 help anchor mismatch")
        value[1] = value[1].replace(anchor, addition + anchor, 1)
        if version in ("0.4.2", "0.4.4", "0.4.5", "0.4.6", "0.4.7", "0.4.8"):
            value[1] = value[1].replace("ingress [status|ipv4|ipv6|dual] [IPv6]", "ingress [status|ipv4|ipv6|dual] [IP]", 1)
        if version in ("0.4.4", "0.4.5", "0.4.6", "0.4.7", "0.4.8"):
            before = "           ru add-direct DOMAIN | add-proxy DOMAIN | del DOMAIN | exceptions\n"
            if value[1].count(before) != 1:
                raise ValueError("R11 help anchor mismatch")
            value[1] = value[1].replace(before, before + "           ru edit-direct | edit-proxy   редактирование пользовательских списков\n", 1)
        if version in ("0.4.5", "0.4.6", "0.4.7", "0.4.8"):
            value[1] = value[1].replace(anchor, "  monitor setup|status|enable|disable|report|test|period 2|5\n  monitor reference 0|15|30|60   внешний контроль Telegram (минуты)\n" + anchor, 1)
        result[key] = value
    if version in ("0.4.2", "0.4.4", "0.4.5", "0.4.6", "0.4.7", "0.4.8"):
        # Exact approved R10 delta, preserving original color and spacing.
        for key, value in cli.items():
            if isinstance(value, list):
                continue
            lines = value.split("\r\n")
            start = next(i for i, line in enumerate(lines) if "Новая установка" in line)
            def change(line, before, after):
                if before not in line:
                    raise ValueError("R10 reference anchor: " + before)
                return line.replace(before, after, 1)
            def entry(line, number, name, new_number, new_name):
                return change(change(line, f"{number:2d}", f"{new_number:2d}"), f"{name:30}", f"{new_name:30}")
            def note(i, old, new):
                return change(lines[start+i], old, new)
            old = lines[start:start+17]
            expected = [
                note(0, "Новая установка", "Основной режим"),
                entry(old[5], 2, "Reverse interserver link", 1, "Reverse Link (рекомендуется)"),
                note(6, "Обратное межсерверное соединение", "VPS-2 инициирует соединение с VPS-1."),
                note(7, "Начните с VPS-1", "Начните с VPS-1; TrustTunnel в приватном канале."),
                note(8, "VPS-1 (п. 2)", "VPS-1 (п. 1)"),
                "",
                note(0, "Новая установка", "Альтернативные режимы"),
                entry(old[9], 3, "Direct interserver link", 2, "Direct Link"),
                note(10, "Прямое соединение через межсерверный транспорт", "VPS-1 инициирует соединение с VPS-2."),
                note(11, "Начните с VPS-2", "Начните с VPS-2; TrustTunnel в приватном канале."),
                note(12, "VPS-2 (п. 3)", "VPS-2 (п. 2)"),
                entry(old[1], 1, "Direct TrustTunnel", 3, "Direct TrustTunnel"),
                old[2], old[3],
                old[4].replace("(п. 1,", "(п. 3,"),
                "", note(14, "Продолжение установки", "Сопряжение и выход"),
                entry(old[15], 4, "Join by pairing code", 4, "Подключить второй VPS"),
                old[16],
            ]
            lines[start:start+17] = expected
            result[key] = "\r\n".join(lines).replace("→ пункт 1 → роль шлюза", "→ пункт 3 → роль шлюза", 1)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--save-baseline", type=Path)
    parser.add_argument("--version", default="0.3.6", help="exact expected candidate version")
    args = parser.parse_args()
    if hashlib.sha256(args.baseline.read_bytes()).hexdigest() != BASE:
        parser.error("baseline must be the published installer")
    original = capture(args.baseline.resolve())
    if args.save_baseline:
        args.save_baseline.write_text(json.dumps(original, ensure_ascii=False, indent=2) + "\n")
    actual = capture(args.candidate.resolve())
    # Only the version banner is an approved E difference. Never rewrite the
    # frozen reference, and require the expected literal version, not a regex
    # matching any version or a global replacement.
    for key, value in actual.items():
        if isinstance(value, list):
            token = "hytr " + args.version + (" ·" if key in ("help", "--help", "-h") else "\n")
            if not value[1].startswith(token):
                raise SystemExit(f"Unexpected candidate version in {key}")
            value[1] = "hytr 0.3.6" + value[1][len("hytr " + args.version):]
        else:
            token = "HYTR " + args.version
            if value.count(token) != 1:
                raise SystemExit(f"Unexpected candidate version in {key}")
            actual[key] = value.replace(token, "HYTR 0.3.6", 1)
    expected = expected_r08_cli(original, args.version)
    differences = [key for key in expected if expected[key] != actual[key]]
    if differences:
        raise SystemExit(f"CLI differences: {differences}")
    print(f"PASS {len(original)} CLI and PTY comparisons (only approved version and exact R08/R10 deltas)")
