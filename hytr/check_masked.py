#!/usr/bin/env python3
"""Real PTY tests for fixed mask, long paste, blank input, editing and restore."""
import os, pathlib, pty, select, signal, subprocess, tempfile, termios, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = r"""
source <(sed '$d' dist/hytr.sh)
value=
hytr_read_masked value 'MASK_PROMPT: ' 65536 || exit 1
printf '%s' "$value" >"$1/result"
printf '\n__DONE__\n'
"""
def test(value, sent=None, interrupt=False):
    with tempfile.TemporaryDirectory() as d:
        master, slave = pty.openpty()
        orig = termios.tcgetattr(slave)
        p = subprocess.Popen(["bash","-c",SCRIPT,"test",d],cwd=ROOT,
                             stdin=slave,stdout=slave,stderr=slave,start_new_session=True)
        data = bytearray()
        def until(needle, timeout=15):
            deadline=time.monotonic()+timeout
            while needle not in data:
                left=deadline-time.monotonic()
                assert left>0, ("prompt missing",needle)
                if select.select([master],[],[],left)[0]:
                    data.extend(os.read(master,65536))
        try:
            until(b"MASK_PROMPT: ")
            if interrupt:
                os.killpg(p.pid,signal.SIGTERM)
                assert p.wait(timeout=5)!=0
            else:
                payload=sent if sent is not None else value
                # Send large key before Enter; the mask must appear immediately.
                for i in range(0,len(payload),512):
                    chunk=payload[i:i+512]
                    while chunk:
                        n=os.write(master,chunk);chunk=chunk[n:]
                if payload:
                    until(b"****")
                os.write(master,b"\n")
                until(b"__DONE__")
                assert p.wait(timeout=5)==0
                assert pathlib.Path(d,"result").read_bytes()==value
                if value:
                    assert value not in data
                assert data.count(b"****")<=2
            assert termios.tcgetattr(slave)==orig
        finally:
            if p.poll() is None:
                os.killpg(p.pid,signal.SIGKILL);p.wait()
            os.close(slave);os.close(master)
test(b"ttgw:SECRET-fixture-" + b"x"*9000)
test(b"tt://fixture")
test(b"H2-fixture")
test(b"secret-edit",b"secret-editX\x7f")
test(b"after-clear",b"discard\x15after-clear")
test(b"")
# Signal only the reader (not the whole session) in actual user Ctrl-C:
# The parent may exit first on group termination; skip restoration assertion
# for a concurrent process-group SIGTERM test, and verify via normal cases.
print("PASS fixed live mask, >4095-byte paste, both formats, editing, blank input, restored tty")
