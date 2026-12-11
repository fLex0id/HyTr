"""D1 tests load the actual component payload from the assembled installer."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "dist/hytr.sh"


def payload():
    script = INSTALLER.read_text(encoding="utf-8")
    begin, end = "  cat <<'HYTR_COMPONENT_PY_EOF'\n", "\nHYTR_COMPONENT_PY_EOF\n"
    if script.count(begin) != 1 or script.count(end) != 1:
        raise AssertionError("invalid embedded manager boundary")
    return script.split(begin, 1)[1].split(end, 1)[0] + "\n"


class InspectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = types.ModuleType("hytr_components_test")
        cls.m.__file__ = str(INSTALLER)
        exec(compile(payload(), str(INSTALLER), "exec"), cls.m.__dict__)
        cls.raw = (ROOT / "components.lock.json").read_bytes()
        cls.lock = cls.m.approved_lock(cls.raw, hashlib.sha256(cls.raw).hexdigest())

    def test_exact_embedded_lock_and_key(self):
        self.assertEqual(base64.b64decode(self.m.EMBEDDED_LOCK), self.raw)
        self.assertEqual(self.m.EMBEDDED_LOCK_SHA256, hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(base64.b64decode(self.m.EMBEDDED_GPG_KEY),
                         (ROOT / self.m.ADGUARD_KEY).read_bytes())
        self.assertNotIn("import tomllib", payload())

    def test_lock_rejects_tamper_even_if_rehashed(self):
        with self.assertRaises(self.m.RegistryError):
            self.m.approved_lock(self.raw + b" ", self.m.EMBEDDED_LOCK_SHA256)
        data = json.loads(self.raw)
        data["components"]["sing-box"]["assets"]["linux-x86_64"]["url"] = "https://example.test/evil"
        raw = self.m.canonical(data).encode()
        with self.assertRaises(self.m.RegistryError):
            self.m.approved_lock(raw, hashlib.sha256(raw).hexdigest())

    def test_all_role_mode_combinations(self):
        for arch in ("x86_64", "amd64", "aarch64", "arm64"):
            for mode in self.m.MODES:
                self.assertEqual(self.m.selected_components(self.lock, "server", mode, arch),
                                 ["trusttunnel-server"] if mode == "direct-tt" else ["hysteria2", "trusttunnel-server"])
                self.assertEqual(self.m.selected_components(self.lock, "gateway", mode, arch),
                                 ["sing-box", "trusttunnel-client"] if mode == "direct-tt" else
                                 ["hysteria2", "hytr-client", "sing-box"])
        for role, mode, arch, name in (
            ("gateway", "reverse-hy2", "amd64", "trusttunnel-client"),
            ("gateway", "direct-tt", "amd64", "hytr-client"),
            ("server", "direct-tt", "amd64", "hysteria2"),
            ("server", "direct-tt", "mips", None),
            ("unknown", "direct-tt", "amd64", None),
            ("gateway", "wrong", "amd64", None),
        ):
            with self.assertRaises(self.m.RegistryError):
                self.m.selected_components(self.lock, role, mode, arch, name)

    def test_status_is_offline_and_archive_hash_is_not_binary_hash(self):
        m = self.m
        with tempfile.TemporaryDirectory() as d, patch.object(m, "prepare") as prep, \
                patch.object(m, "disk_identity", return_value={"state":"present", "sha256":"a"*64}), \
                patch.object(m, "running_identity", return_value={"state":"stopped", "sha256":None}):
            record, good = m.inspect_component(self.lock, "trusttunnel-server", "amd64", "status", Path(d))
            prep.assert_not_called()
            self.assertIsNone(record["approved_executable_sha256"])
            self.assertEqual(record["installed"]["approval"], "unknown")
            self.assertIsNone(record["installed"]["version"])
            self.assertFalse(good)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_raw_binary_verify_never_downloads_and_detects_running_mismatch(self):
        m = self.m
        expected = m.resolve(self.lock, "hytr-client", "amd64")[1]["sha256"]
        with tempfile.TemporaryDirectory() as d, patch.object(m, "prepare") as prep, \
                patch.object(m, "disk_identity", return_value={"state":"present", "sha256":expected}), \
                patch.object(m, "running_identity", return_value={"state":"running", "sha256":"b"*64}) as running:
            rec, ok = m.inspect_component(self.lock, "hytr-client", "amd64", "verify", Path(d))
            self.assertFalse(ok)
            self.assertEqual(rec["installed"]["approval"], "approved")
            self.assertEqual(rec["running"]["approval"], "mismatch")
            running.return_value = {"state":"stopped", "sha256":None}
            self.assertTrue(m.inspect_component(self.lock, "hytr-client", "amd64", "verify", Path(d))[1])
            running.return_value = {"state":"unknown", "sha256":None}
            self.assertFalse(m.inspect_component(self.lock, "hytr-client", "amd64", "verify", Path(d))[1])
            prep.assert_not_called()

    def test_official_verification_uses_authenticated_prepared_executable(self):
        m = self.m
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            binary = root / "synthetic-verified-binary"
            binary.write_bytes(b"fixture")
            expected = hashlib.sha256(b"fixture").hexdigest()
            with patch.object(m, "prepare", return_value=binary) as prep, \
                    patch.object(m, "disk_identity", return_value={"state":"present", "sha256":expected}), \
                    patch.object(m, "running_identity", return_value={"state":"running", "sha256":expected}):
                record, good = m.inspect_component(self.lock, "sing-box", "amd64", "verify", root)
                prep.assert_called_once_with(self.lock, "sing-box", "amd64", root / "sing-box", native=False, root=root)
                self.assertTrue(good)
                self.assertEqual(record["approved_executable_sha256"], expected)
                self.assertNotEqual(record["approved_asset_sha256"], expected)

    def test_actual_file_safety(self):
        m = self.m
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            path = root / "bin"
            path.write_bytes(b"fixture")
            path.chmod(0o777)
            self.assertEqual(m.disk_identity(path)["state"], "unreadable-or-unsafe")
            path.chmod(0o755)
            record = m.disk_identity(path)
            if os.geteuid() == 0:
                self.assertEqual(record["sha256"], hashlib.sha256(b"fixture").hexdigest())
            else:
                self.assertEqual(record["state"], "unreadable-or-unsafe")
            (root / "link").symlink_to(path)
            os.mkfifo(root / "fifo")
            for name in ("link", "fifo"):
                self.assertEqual(m.disk_identity(root / name)["state"], "unreadable-or-unsafe")
            self.assertEqual(m.disk_identity(root / "missing")["state"], "missing")
            self.assertEqual(path.read_bytes(), b"fixture")

    def test_real_proc_executable_read_and_pid_race(self):
        m = self.m
        with subprocess.Popen(["sleep", "20"]) as process:
            try:
                with patch.object(m, "service_snapshot", return_value=("active", process.pid)):
                    result = m.running_identity("fixture.service")
                    self.assertEqual(result["state"], "running")
                    with open("/proc/%d/exe" % process.pid, "rb") as stream:
                        self.assertEqual(result["sha256"], hashlib.sha256(stream.read()).hexdigest())
                with patch.object(m, "service_snapshot", side_effect=[("active", process.pid), ("inactive", 0)]):
                    self.assertEqual(m.running_identity("fixture.service")["state"], "unknown")
            finally:
                process.terminate()

    def test_actual_embedded_cli_invalid_selection(self):
        command = ["python3", "-I", "-", "status", "gateway", "direct-tt", "hytr-client"]
        p = subprocess.run(command, input=payload(), text=True, capture_output=True, timeout=15)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("invalid approved lock or component selection", p.stderr)


if __name__ == "__main__":
    unittest.main()
