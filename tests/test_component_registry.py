"""Registry, component-scoped identities and failure-closed acquisition."""
import copy
import hashlib
import io
import os
import shutil
import subprocess
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import component_registry as reg


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.lock = reg.load()
        self.plain = reg.read_registry(reg.ROOT / "components.toml")

    def test_exact_lock(self):
        self.assertEqual(reg.canonical(reg.derive(self.plain)), (reg.ROOT / "components.lock.json").read_text())
        self.assertEqual(len(self.lock["components"]), 5)

    def test_aliases_and_isolation(self):
        self.assertEqual(reg.identity(self.lock, "sing-box", "amd64"), reg.identity(self.lock, "sing-box", "x86_64"))
        data = copy.deepcopy(self.plain)
        data["components"]["sing-box"]["assets"]["linux-x86_64"]["sha256"] = "a" * 64
        new = reg.derive(data)
        self.assertEqual(reg.changed(self.lock, new), [{"component": "sing-box", "platform": "linux-x86_64"}])
        data = copy.deepcopy(self.plain)
        data["components"]["hytr-client"]["source_inputs"].append("new-patch-input")
        self.assertEqual(reg.changed(self.lock, reg.derive(data)), [
            {"component": "hytr-client", "platform": arch} for arch in reg.PLATFORMS])
        self.assertEqual(reg.changed(self.lock, self.lock), [])


    def test_workflow_selection_on_real_git_diff(self):
        # Exercise the actual workflow code with local synthetic Git history.
        # No production registry or approved digest is changed, no fetch occurs.
        workflow = (reg.ROOT / ".github/workflows/hytr-components.yml").read_text()
        script = workflow.split("python3 - <<'PY'\n", 1)[1].split("\n          PY", 1)[0]
        script = "\n".join(line[10:] for line in script.splitlines()) + "\n"
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "build").mkdir()
            for filename in ("component_registry.py", "component_common.py"):
                shutil.copyfile(reg.ROOT / "build" / filename, root / "build" / filename)
            for filename in ("components.toml", "components.lock.json"):
                shutil.copyfile(reg.ROOT / filename, root / filename)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, text=True, stderr=subprocess.STDOUT).strip()

            def commit():
                git("add", ".")
                git("commit", "-qm", "synthetic selection fixture")
                return git("rev-parse", "HEAD")

            def selected(before, event="push"):
                output = root / ".git/matrix-output"
                output.write_text("")
                env = dict(os.environ, BEFORE=before, EVENT=event,
                           RUNNER_TEMP=str(root / ".git"), GITHUB_OUTPUT=str(output))
                subprocess.run([sys.executable, "-c", script], cwd=root, env=env, check=True)
                return json.loads(output.read_text().split("matrix=", 1)[1])

            git("init", "-q")
            git("config", "user.name", "HYTR synthetic QA")
            git("config", "user.email", "qa@example.invalid")
            (root / ".gitignore").write_text("__pycache__/\n")
            before = commit()
            self.assertEqual(len(selected(before, "workflow_dispatch")), 10)
            self.assertEqual(selected(before), [])
            old_hash = self.plain["components"]["sing-box"]["assets"]["linux-x86_64"]["sha256"]
            registry_path = root / "components.toml"
            text = registry_path.read_text()
            self.assertEqual(text.count(old_hash), 1)
            registry_path.write_text(text.replace(old_hash, "a" * 64))
            (root / "components.lock.json").write_text(reg.canonical(reg.derive(reg.read_registry(registry_path))))
            changed = commit()
            self.assertEqual(selected(before), [{"component": "sing-box", "arch": "x86_64", "runner": "ubuntu-24.04"}])
            self.assertEqual(selected(changed), [])
            (root / "build/component_registry.py").write_text((root / "build/component_registry.py").read_text() + "\n# synthetic change\n")
            commit()
            self.assertEqual(len(selected(changed)), 10)

    def test_schema_rejections(self):
        variants = []
        for field, value in (("schema", True), ("platforms", ["linux-mips"])):
            data = copy.deepcopy(self.plain)
            data[field] = value
            variants.append(data)
        for name, field, value in (
            ("trusttunnel-server", "verification", "sha256"),
            ("hytr-client", "kind", "official"),
            ("hysteria2", "source_commit", "latest"),
            ("sing-box", "role_modes", {"server": reg.MODES}),
            ("sing-box", "tag", "../x"),
            ("sing-box", "unknown", "bad"),
        ):
            data = copy.deepcopy(self.plain)
            data["components"][name][field] = value
            variants.append(data)
        data = copy.deepcopy(self.plain)
        data["components"]["sing-box"]["assets"].pop("linux-aarch64")
        variants.append(data)
        data = copy.deepcopy(self.plain)
        data["components"]["sing-box"]["assets"]["linux-x86_64"]["sha256"] = "bad"
        variants.append(data)
        for data in variants:
            with self.subTest(data=data), self.assertRaises(reg.RegistryError):
                reg.derive(data)
        with self.assertRaises(reg.RegistryError):
            reg.resolve(self.lock, "unknown", "amd64")
        with self.assertRaises(reg.RegistryError):
            reg.resolve(self.lock, "sing-box", "mips")

    def test_lock_tamper(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "components.toml").write_bytes((reg.ROOT / "components.toml").read_bytes())
            path = root / "components.lock.json"
            data = copy.deepcopy(self.lock)
            data["components"]["sing-box"]["assets"]["linux-x86_64"]["url"] = "https://example.test/evil"
            path.write_text(reg.canonical(data))
            with self.assertRaises(reg.RegistryError):
                reg.load(root)
            data = copy.deepcopy(self.plain)
            data["components"]["sing-box"]["assets"]["linux-x86_64"]["sha256"] = "a" * 64
            path.write_text(reg.canonical(reg.derive(data)))
            with self.assertRaises(reg.RegistryError):
                reg.load(root)

    def test_cache_and_bad_download(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            payload = b"approved fixture"
            expected = hashlib.sha256(payload).hexdigest()
            calls = []
            def fake(url, path):
                calls.append(url)
                path.write_bytes(payload)
            cache = root / "cache"
            reg.acquire("https://example.test", expected, root / "first", cache, fake)
            reg.acquire("https://example.test", expected, root / "second", cache, fake)
            self.assertEqual(len(calls), 1)
            self.assertEqual((root / "second").read_bytes(), payload)
            (cache / expected).write_bytes(b"corrupt")
            with self.assertRaises(reg.RegistryError):
                reg.acquire("https://example.test", expected, root / "third", cache, fake)
            self.assertFalse((root / "third").exists())
            with self.assertRaises(reg.RegistryError):
                reg.acquire("https://example.test", "a" * 64, root / "bad", None, fake)
            self.assertFalse((root / "bad").exists())

    def test_extract_paths_and_duplicates(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            def archive(name, members):
                path = root / name
                with tarfile.open(path, "w:gz") as tar:
                    for member, body in members:
                        item = tarfile.TarInfo(member)
                        item.size = len(body)
                        tar.addfile(item, io.BytesIO(body))
                return path
            good = archive("good.tgz", [("dir/bin", b"test"), ("dir/LICENSE", b"license")])
            out = root / "good"
            out.mkdir()
            reg.extract_selected(good, out, ["bin"])
            self.assertEqual((out / "bin").read_bytes(), b"test")
            self.assertFalse((out / "LICENSE").exists())
            for i, members in enumerate(([("../bin", b"bad")], [("/bin", b"bad")],
                                         [("a/bin", b"a"), ("b/bin", b"b")], [("x", b"missing")])):
                out = root / str(i)
                out.mkdir()
                with self.assertRaises(reg.RegistryError):
                    reg.extract_selected(archive(str(i) + ".tgz", members), out, ["bin"])

    def test_prepare_failure_does_not_publish(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            def wrong(url, target):
                target.write_bytes(b"not approved")
            with self.assertRaises(reg.RegistryError):
                reg.prepare(self.lock, "hysteria2", "amd64", root / "output", downloader=wrong)
            self.assertFalse((root / "output").exists())

    def test_legacy_compatibility_boundary(self):
        self.assertEqual(len(reg.legacy_bindings(self.lock)), 5)
        data = copy.deepcopy(self.plain)
        data["components"]["sing-box"]["assets"]["linux-x86_64"]["name"] = "other.tar.gz"
        with self.assertRaises(reg.RegistryError):
            reg.legacy_bindings(reg.derive(data))

    def test_legacy_manifests(self):
        self.assertEqual(reg.legacy_manifest(self.lock, "hytr-client"), (reg.ROOT / "hytr/client-checksums-r2.txt").read_text())
        self.assertEqual(reg.legacy_manifest(self.lock, "hysteria2"), (reg.ROOT / "hytr/hysteria-checksums.txt").read_text())


if __name__ == "__main__":
    unittest.main()
