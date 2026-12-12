#!/usr/bin/env bash
# Exact verified old/new native binaries, isolated service fixture. Actual
# systemd and end-to-end both-role transactions are tested separately.
set -euo pipefail
python3 -I - "$(realpath "$1")" "$(realpath "$2")" <<'PY'
import base64, os, pathlib, shutil, sys, tempfile, types
from unittest.mock import Mock
m = types.ModuleType("hytr_transport_upgrade_test")
m.__file__ = str(pathlib.Path("dist/hytr.sh").resolve())
payload = pathlib.Path(m.__file__).read_text().split("cat <<'HYTR_COMPONENT_PY_EOF'\n", 1)[1].split("\nHYTR_COMPONENT_PY_EOF\n", 1)[0]
exec(compile(payload, m.__file__, "exec"), m.__dict__)
lock = m.approved_lock(base64.b64decode(m.EMBEDDED_LOCK), m.EMBEDDED_LOCK_SHA256)
old, new = map(pathlib.Path, sys.argv[1:])
expected = m.resolve(lock, "hysteria2", m.platform.machine())[1]["sha256"]
assert m.digest(new) == expected
assert m.digest(old) != expected
with tempfile.TemporaryDirectory() as d:
    root = pathlib.Path(d)
    live = root / "hytr-hysteria"
    prepared = root / "prepared"
    shutil.copyfile(old, live); live.chmod(0o755)
    shutil.copyfile(new, prepared); prepared.chmod(0o755)
    unit = "hytr-transport.service"
    service = Mock()
    states = {unit: {"active": True, "enabled": False}}
    service.capture.return_value = states
    health = Mock(return_value=True)
    manager = m.DurableComponentTransaction(
        root / "journal", {"hysteria2": (live, 0o755, os.geteuid(), os.getegid(), unit)},
        (unit,), service, health, "fixture", m.EMBEDDED_LOCK_SHA256, root=root, owner=os.geteuid())
    try:
        manager.execute({"hysteria2": (prepared, "0"*64)})
        raise AssertionError("bad prepared hash accepted")
    except m.ComponentTransactionError:
        pass
    assert m.digest(live) == m.digest(old)
    service.activate.assert_not_called()
    health.side_effect = [True, False, True]
    try:
        manager.execute({"hysteria2": (prepared, expected)})
        raise AssertionError("failed activation accepted")
    except m.ComponentTransactionError as exc:
        assert "previous state restored" in str(exc)
    assert m.digest(live) == m.digest(old)
    service.restore.assert_called_once_with((unit,), states)
    health.side_effect = None
    assert manager.execute({"hysteria2": (prepared, expected)})
    assert m.digest(live) == expected
    assert not manager.execute({"hysteria2": (prepared, expected)})
    assert service.activate.call_count == 2
print("PASS Hysteria2 exact binary replacement, bad hash, rollback and idempotent apply (unified isolated service fixture)")
PY
