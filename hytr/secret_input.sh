# HYTR-only masked terminal input: secret is never printed, never passed
# as a process argument and never stored in the install event log.
# A fixed mask avoids revealing secret length or flooding a VNC console.
hytr_read_masked() {
  local _hm_var=$1 _hm_prompt=$2 _hm_limit=${3:-65536} _hm_value
  [[ -t 0 ]] || return 1
  _hm_value=$(python3 -I -c '
import os, signal, sys, termios
prompt, limit = sys.argv[1], int(sys.argv[2])
fd = sys.stdin.fileno()
original = termios.tcgetattr(fd)
settings = termios.tcgetattr(fd)
settings[3] &= ~(termios.ECHO | termios.ECHONL | termios.ICANON)
settings[0] &= ~termios.IXON
settings[6][termios.VMIN] = 1
settings[6][termios.VTIME] = 0
buf = bytearray()
masked = False
overflow = False
def out(s):
    sys.stderr.write(s)
    sys.stderr.flush()
def abort(signum, frame):
    raise KeyboardInterrupt
for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(sig, abort)
def mask():
    global masked
    if buf and not masked:
        out("****")
        masked = True
    elif not buf and masked:
        out("\b\b\b\b    \b\b\b\b")
        masked = False
try:
    termios.tcsetattr(fd, termios.TCSANOW, settings)
    out(prompt)
    escape = None
    while True:
        ch = os.read(fd, 1)
        if not ch or ch == b"\x04":
            sys.exit(1)
        if ch in (b"\n", b"\r"):
            break
        if escape is not None:
            escape += ch
            # Ignore terminal escape sequences (including bracketed paste
            # delimiters and arrows), never copy them into the secret.
            if len(escape) > 16 or (len(escape) > 1 and 0x40 <= ch[0] <= 0x7e):
                escape = None
            continue
        if ch == b"\x1b":
            escape = bytearray()
            continue
        if ch in (b"\x7f", b"\x08"):
            if buf:
                # Delete a complete UTF-8 character, not just its last byte.
                end = len(buf) - 1
                while end > 0 and buf[end] & 0xc0 == 0x80:
                    end -= 1
                del buf[end:]
            mask()
            continue
        if ch == b"\x15":
            buf.clear()
            overflow = False
            mask()
            continue
        if ch == b"\x03":
            raise KeyboardInterrupt
        if ch[0] < 32:
            continue
        if len(buf) >= limit:
            overflow = True
            continue
        buf.extend(ch)
        mask()
    if overflow:
        out("\nСлишком длинное значение; ввод отклонён.")
        sys.exit(1)
    sys.stdout.buffer.write(buf)
    sys.stdout.buffer.flush()
except KeyboardInterrupt:
    sys.exit(130)
finally:
    termios.tcsetattr(fd, termios.TCSANOW, original)
    out("\n")
' "$_hm_prompt" "$_hm_limit") || return 1
  printf -v "$_hm_var" '%s' "$_hm_value"
}
