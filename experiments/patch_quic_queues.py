#!/usr/bin/env python3
"""Fail-closed experiment: change only the two upstream queue limits."""
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1])
changes = {
    "datagram_queue.go": ("maxDatagramRcvQueueLen", 128),
    "internal/protocol/params.go": ("MaxConnUnprocessedPackets", 256),
}
for filename, (name, old) in changes.items():
    path = root / filename
    text = path.read_text()
    pattern = r"(\b" + name + r"\s*=\s*)" + str(old) + r"\b"
    new, count = re.subn(pattern, lambda m: m[1] + "2048", text)
    if count != 1:
        raise SystemExit(f"Unexpected {filename}: {name}={old} occurs {count} times")
    path.write_text(new)
    print(f"Patched {name} from {old} to 2048 in {filename}")
