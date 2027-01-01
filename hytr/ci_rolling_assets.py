"""Supply immutable upstream assets, never live files, to isolated CI nodes."""
import base64
import hashlib
import json
from pathlib import Path
import platform
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import component_registry as reg

OLD_LOCK = "eee801942a8440135ac05f20d46988b68d55726dda0153b79ef2aeb9bd142a2a"
SERVICES = {"hytr-transport": "hysteria2", "trusttunnel": "trusttunnel-server",
            "sing-box": "sing-box", "trusttunnel-client": "hytr-client"}


def kits(root, version):
    arch = platform.machine()
    result = {}
    for label, script, pin in (("0.4.7", "baseline.sh", OLD_LOCK),
                               (version, "candidate.sh", reg.digest(reg.ROOT / "components.lock.json"))):
        raw = (root / script).read_text()
        data = base64.b64decode(re.search(r"^EMBEDDED_LOCK = '([^']+)'$", raw, re.M)[1], validate=True)
        assert hashlib.sha256(data).hexdigest() == pin
        lock = reg.parse_lock(data.decode())
        dst = root / label
        dst.mkdir()
        urls, digests = {}, {}
        for service, name in SERVICES.items():
            c, asset = reg.resolve(lock, name, arch)
            binary = reg.prepare(lock, name, arch, dst / name, cache=dst / "cache", native=True)
            source = dst / "cache" / reg.identity(lock, name, arch) / asset["sha256"]
            reg.verify(source, asset["sha256"])
            urls[asset["url"]] = str(source.relative_to(root))
            digests[service] = reg.digest(binary)
        (dst / "sources.json").write_text(json.dumps(urls))
        result[label] = (pin, digests)
    for service in SERVICES:
        assert (result["0.4.7"][1][service] != result[version][1][service]) == (service in ("trusttunnel",))
    # The candidate can restore the exact original signed upstream archive.
    urls = json.loads((root / version / "sources.json").read_text())
    urls.update(json.loads((root / "0.4.7" / "sources.json").read_text()) | urls)
    (root / version / "sources.json").write_text(json.dumps(urls))
    return result


def verify(node, n, gateway, label, kit, previous=None):
    """Match the actual loaded ELF and durable transaction, before and after."""
    lock, files = kit
    base = "/var/lib/tt/component-transactions/"
    def read(path):
        return json.loads(node(n, "cat", base + path).stdout)
    index = read("index.json")
    assert index["pending"] is None and index["accepted"]
    record = read(index["accepted"] + "/manifest.json")
    # The unaffected gateway keeps its previous accepted generation.
    if previous and n == gateway:
        assert record["lock_sha256"] in (lock, previous[0])
    else:
        assert record["lock_sha256"] == lock
    assert record["generation"] == index["accepted"]
    role = "gateway" if n == gateway else "server"
    assert record["scope"] == role + ":reverse-hy2:" + reg.platform_of(platform.machine())
    entries = {e["key"]: e for e in record["entries"]}
    units = ["hytr-transport"] + (["trusttunnel-client", "sing-box"] if n == gateway else ["trusttunnel"])
    changed = {"trusttunnel-server"} if n != gateway else set()
    if previous and changed:
        assert set(entries) == changed | {"trusttunnel-server-version", "trusttunnel-server-sig"}
    for unit in units:
        pid = int(node(n, "systemctl", "show", unit, "-p", "MainPID", "--value").stdout)
        assert pid > 0
        actual = node(n, "sha256sum", f"/proc/{pid}/exe").stdout.decode().split()[0]
        assert actual == files[unit], (unit, actual, files[unit])
        key = SERVICES[unit]
        if not previous or key in changed:
            assert entries[key]["new"]["sha256"] == actual
            if previous:
                assert entries[key]["old"]["sha256"] == previous[1][unit]
                assert node(n, "sha256sum", base + index["accepted"] + "/old-" + key).stdout.decode().split()[0] == previous[1][unit]
            else:
                assert entries[key]["old"] is None
        if key == "trusttunnel-server":
            target = "/opt/trusttunnel/trusttunnel_endpoint"
            original = label in ("0.4.7", "rollback")
            expected = b"v1.3.1" if original else b"hytr-server-v1.3.1-r1"
            assert node(n, "cat", "/opt/trusttunnel/VERSION").stdout.strip() == expected
            assert (node(n, "test", "-f", target + ".sig", check=False).returncode == 0) == original
        print("LIVE", label, role, unit, pid, actual, flush=True)
    print("PASS journal", label, role, index["accepted"], lock, sorted(entries), flush=True)
    return index
