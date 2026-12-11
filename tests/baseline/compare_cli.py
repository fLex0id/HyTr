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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--save-baseline", type=Path)
    args = parser.parse_args()
    if hashlib.sha256(args.baseline.read_bytes()).hexdigest() != BASE:
        parser.error("baseline must be the published installer")
    original = capture(args.baseline.resolve())
    if args.save_baseline:
        args.save_baseline.write_text(json.dumps(original, ensure_ascii=False, indent=2) + "\n")
    actual = capture(args.candidate.resolve())
    differences = [key for key in original if original[key] != actual[key]]
    if differences:
        raise SystemExit(f"CLI differences: {differences}")
    print(f"PASS {len(original)} exact CLI and PTY comparisons")
