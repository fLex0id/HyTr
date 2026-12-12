#!/usr/bin/env python3
"""Real default-ACL regression through the exact durable installation kernel."""
import os
from pathlib import Path
import stat
import struct
import tempfile
import types
import unittest
from unittest.mock import Mock
from test_component_runtime import payload


class ComponentMetadataTests(unittest.TestCase):
    def test_default_acl_does_not_make_new_version_writable(self):
        m = types.ModuleType("hytr_metadata_test")
        m.__file__ = __file__
        exec(compile(payload(), __file__, "exec"), m.__dict__)
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", tag, 7, 0xffffffff) for tag in (1, 4, 32))
        self.assertEqual(os.geteuid(), 0)
        with tempfile.TemporaryDirectory(prefix="hytr-metadata-ci-") as raw:
            root = Path(raw)
            os.setxattr(root, "system.posix_acl_default", acl)
            directory = root / "managed"
            directory.mkdir(mode=0o755)
            old_umask = os.umask(0o022)
            try:
                legacy = directory / "legacy"
                legacy.write_text("v1.3.1\n")
                self.assertEqual(stat.S_IMODE(legacy.stat().st_mode), 0o666)
            finally:
                os.umask(old_umask)
            prepared = root / "prepared"
            prepared.write_bytes(b"v1.3.1\n")
            prepared.chmod(0o600)
            service = Mock()
            service.capture.return_value = {}
            for mask in (0o022, 0o000, 0o077):
                sub = directory / str(mask)
                sub.mkdir(mode=0o755)
                path = sub / "VERSION"
                manager = m.DurableComponentTransaction(
                    root / ("journal-" + str(mask)), {"version": (path, 0o644, 0, 0, None)},
                    (), service, lambda: True, "fixture", "a"*64, root=root)
                previous = os.umask(mask)
                try:
                    self.assertTrue(manager.execute({"version": (prepared, m.digest(prepared))}))
                finally:
                    os.umask(previous)
                meta = path.lstat()
                self.assertEqual(stat.S_IMODE(meta.st_mode), 0o644)
                self.assertEqual((meta.st_uid, meta.st_gid, meta.st_nlink), (0, 0, 1))
                self.assertEqual(path.read_bytes(), b"v1.3.1\n")
                self.assertFalse(manager.execute({"version": (prepared, m.digest(prepared))}))
            # The stronger common manager refuses an existing symlink.
            external = root / "unrelated"
            external.write_bytes(b"untouched")
            target = directory / "VERSION"
            target.symlink_to(external)
            manager = m.DurableComponentTransaction(
                root / "link-journal", {"version": (target, 0o644, 0, 0, None)},
                (), service, lambda: True, "fixture", "a"*64, root=root)
            with self.assertRaises((OSError, m.ComponentTransactionError)):
                manager.execute({"version": (prepared, m.digest(prepared))})
            self.assertTrue(target.is_symlink())
            self.assertEqual(external.read_bytes(), b"untouched")
            self.assertEqual(list(directory.rglob(".hytr-component-*")), [])


if __name__ == "__main__":
    unittest.main()
