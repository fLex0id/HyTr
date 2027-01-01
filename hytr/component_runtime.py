"""Read-only VPS component inspection; assembled with component_common.py.

The installer supplies exact approved lock bytes and the pinned signing key.
Neither installed binaries nor system configuration are executed or modified.
"""
import base64
import platform
import time

# Component names are resolved from the approved role/mode matrix, never from
# arbitrary user-supplied paths. Patched client path is versioned as before.
def component_path(name, component):
    if name == "hytr-client":
        return Path("/opt/trusttunnel_client") / component["binary"]
    return {
        "trusttunnel-server": Path("/opt/trusttunnel/trusttunnel_endpoint"),
        "trusttunnel-client": Path("/opt/trusttunnel_client/trusttunnel_client"),
        "sing-box": Path("/usr/local/bin/sing-box"),
        "hysteria2": Path("/usr/local/bin/hytr-hysteria"),
    }[name]


def approved_lock(raw, checksum):
    require(sha(checksum) and hashlib.sha256(raw).hexdigest() == checksum,
            "embedded lock SHA256 mismatch")
    return parse_lock(raw.decode("utf-8"))


def selected_components(lock, role, mode, arch, name=None):
    require(role in ("server", "gateway") and mode in MODES, "invalid HYTR role or mode")
    platform_of(arch)
    names = sorted(n for n, c in lock["components"].items()
                   if mode in c["role_modes"].get(role, []))
    require(bool(names), "no compatible approved components")
    if name is not None:
        require(name in names, "component not approved for this role/mode")
        return [name]
    return names


def component_remaining(deadline, ceiling=None):
    if deadline is None:
        return ceiling
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("component health deadline exceeded")
    return min(remaining, ceiling) if ceiling is not None else remaining


def stream_digest(fd, deadline=None):
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_size <= MAX_ASSET,
                "unsafe executable")
        h = hashlib.sha256()
        while True:
            component_remaining(deadline)
            block = stream.read(1024 * 1024)
            if not block:
                break
            h.update(block)
        component_remaining(deadline)
        end = os.fstat(stream.fileno())
        require((st.st_size, st.st_mtime_ns, st.st_ctime_ns) ==
                (end.st_size, end.st_mtime_ns, end.st_ctime_ns), "executable changed during read")
        return h.hexdigest(), st


def disk_identity(path, deadline=None):
    try:
        # O_NONBLOCK prevents waiting on a malicious FIFO. O_NOFOLLOW rejects
        # symlinks at the executable path; only read a regular, root-owned file.
        checksum, st = stream_digest(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), deadline)
        require(st.st_uid == 0 and not st.st_mode & 0o6022 and st.st_mode & 0o111,
                "unsafe executable owner or mode")
        now = path.lstat()
        require((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns) ==
                (now.st_dev, now.st_ino, now.st_mtime_ns, now.st_ctime_ns),
                "installed executable changed during read")
        return {"sha256": checksum, "state": "present"}
    except FileNotFoundError:
        return {"state": "missing", "sha256": None}
    except (OSError, ValueError):
        return {"state": "unreadable-or-unsafe", "sha256": None}


def service_for(name):
    return {
        "trusttunnel-server": "trusttunnel.service",
        "trusttunnel-client": "trusttunnel-client.service",
        "hytr-client": "trusttunnel-client.service",
        "sing-box": "sing-box.service",
        "hysteria2": "hytr-transport.service",
    }[name]


def service_snapshot(service, deadline=None):
    raw = subprocess.check_output(
        ["systemctl", "show", service, "--property=MainPID", "--property=ActiveState"],
        text=True, timeout=component_remaining(deadline, 8), stderr=subprocess.DEVNULL)
    values = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
    return values["ActiveState"], int(values["MainPID"])


def running_identity(service, deadline=None):
    try:
        state, pid = service_snapshot(service, deadline=deadline)
        if pid == 0:
            return {"state": "stopped" if state in ("inactive", "failed") else "unknown",
                    "service_state": state, "sha256": None}
        require(pid > 0, "invalid service PID")
        checksum, st = stream_digest(os.open("/proc/%d/exe" % pid, os.O_RDONLY | os.O_NONBLOCK), deadline)
        require(service_snapshot(service, deadline=deadline) == (state, pid), "service changed during read")
        now = os.stat("/proc/%d/exe" % pid)
        require((st.st_dev, st.st_ino) == (now.st_dev, now.st_ino), "process executable changed")
        return {"state": "running", "service_state": state, "pid": pid, "sha256": checksum}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {"state": "unknown", "sha256": None}


def inspect_component(lock, name, arch, action, work):
    component, asset = resolve(lock, name, arch)
    path = component_path(name, component)
    result = {"name": name, "approved_version": component["version"],
              "approved_asset_sha256": asset["sha256"],
              "verification": component["verification"], "path": str(path)}
    expected = asset["sha256"] if component["format"] == "binary" else None
    result["kind"] = component["kind"]
    if action in ("check", "verify") and (action == "check" or expected is None):
        # Official archive SHA is NOT an installed binary SHA. Derive the
        # expected executable from a fresh authenticated approved archive.
        prepared = prepare(lock, name, arch, work / name, native=action == "check", root=work)
        expected = digest(prepared)
    result["approved_executable_sha256"] = expected
    if action == "check":
        result["availability"] = "verified"
        return result, True
    disk = disk_identity(path)
    running = running_identity(service_for(name))
    for item in (disk, running):
        if item["sha256"] is not None and expected is not None:
            item["approval"] = "approved" if item["sha256"] == expected else "mismatch"
        else:
            item["approval"] = "unknown"
        item["version"] = component["runtime_version"] if item["approval"] == "approved" else None
    result.update(installed=disk, running=running)
    # A stopped service is not a binary-integrity failure. A running service
    # must match the verified bytes, and unknown runtime state cannot pass.
    good = disk["approval"] == "approved" and (
        running["state"] == "stopped" or running["approval"] == "approved")
    return result, good


def inspect_main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="HYTR approved component inspection")
    parser.add_argument("action", choices=("status", "check", "verify"))
    parser.add_argument("role", choices=("server", "gateway"))
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args(argv)
    try:
        lock = approved_lock(base64.b64decode(EMBEDDED_LOCK, validate=True), EMBEDDED_LOCK_SHA256)
        arch = platform.machine()
        names = selected_components(lock, args.role, args.mode, arch, args.name)
        # Temporary files only; no persistent cache or live configuration
        # writes during read-only inspection. Signatures use the existing key.
        with tempfile.TemporaryDirectory(prefix="hytr-inspect-") as directory:
            work = Path(directory)
            key = work / ADGUARD_KEY
            key.parent.mkdir(parents=True)
            key.write_bytes(base64.b64decode(EMBEDDED_GPG_KEY, validate=True))
            ok = True
            records = []
            for name in names:
                try:
                    record, good = inspect_component(lock, name, arch, args.action, work)
                except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, tarfile.TarError):
                    # No credentials or raw subprocess output in inspection logs.
                    record, good = {"name": name, "state": "verification-unavailable"}, False
                records.append(record)
                ok = ok and good
            print(json.dumps({"role": args.role, "mode": args.mode, "architecture": platform_of(arch),
                              "lock_sha256": EMBEDDED_LOCK_SHA256, "components": records},
                             ensure_ascii=False, indent=2, sort_keys=True))
            return 0 if args.action == "status" or ok else 1
    except (OSError, ValueError, KeyError, TypeError):
        print("HYTR: invalid approved lock or component selection", file=__import__("sys").stderr)
        return 1


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["_transaction-update"]:
        raise SystemExit(component_transaction_main(sys.argv[2:]))
    if sys.argv[1:2] == ["_transaction-rollback"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "rollback"))
    if sys.argv[1:2] == ["_transaction-bootstrap"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "bootstrap"))
    if sys.argv[1:2] == ["_transaction-recover"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "recover"))
    if sys.argv[1:2] == ["_transaction-pending"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "pending"))
    raise SystemExit(inspect_main())
