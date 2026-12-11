"""Positive release-version control and negative observable-behaviour control."""
import subprocess
import sys
import tempfile
from pathlib import Path

checker = Path(__file__).with_name("contracts.py")
reference = Path(sys.argv[1]).resolve()
source = reference.read_text()
with tempfile.TemporaryDirectory() as work:
    candidate = Path(work) / "hytr.sh"
    version = "0.4.0-qa-fixture"
    old = "SELF_VERSION=0.3.6"
    assert source.count(old) == 1
    updated = source.replace(old, "SELF_VERSION=" + version)
    candidate.write_text(updated)
    args = [sys.executable, checker, reference, candidate, "--version", version]
    subprocess.run(args, check=True, timeout=90)
    marker = "allow_private_network_connections = false"
    assert updated.count(marker) == 1
    candidate.write_text(updated.replace(marker, "allow_private_network_connections = true"))
    result = subprocess.run(args, capture_output=True, text=True, timeout=90)
    if result.returncode != 1 or "+    " not in result.stdout or marker not in result.stdout:
        raise SystemExit("changed server policy was not reported by the comparator")
    print("PASS isolated version change accepted and server policy change detected")
