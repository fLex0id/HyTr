#!/usr/bin/env python3
"""Real POSIX ACL reproduction of the legacy VERSION creation defect.

No network or component execution. Use the actual canonical function
extracted from the built installer, in a temporary directory only.
"""
import os
from pathlib import Path
import stat
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ComponentMetadataTests(unittest.TestCase):
    def test_default_acl_does_not_make_new_version_writable(self):
        source = (ROOT / "dist/hytr.sh").read_text()
        body = source.split("hytr_write_component_version() {", 1)[1].split("\n}\n", 1)[0]
        shell = "hytr_write_component_version() {" + body + "\n}\n"
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", tag, 7, 0xffffffff) for tag in (1, 4, 32))
        with tempfile.TemporaryDirectory(prefix="hytr-metadata-ci-") as raw:
            root = Path(raw)
            os.setxattr(root, "system.posix_acl_default", acl)
            directory = root / "managed"
            subprocess.run(["install", "-d", "-m", "755", str(directory)], check=True)
            old_umask = os.umask(0o022)
            try:
                legacy = directory / "legacy"
                legacy.write_text("v1.3.1\n")
                self.assertEqual(stat.S_IMODE(legacy.stat().st_mode), 0o666)
            finally:
                os.umask(old_umask)
            # Root is required by the real installation. Hosted CI runs this
            # test under sudo (no system path mutation).
            self.assertEqual(os.geteuid(), 0)
            for mask in ("022", "000", "077"):
                subprocess.run(["bash", "-c", shell + 'umask "$2"; hytr_write_component_version "$1" v1.3.1',
                                "test", str(directory), mask], check=True)
                path = directory / "VERSION"
                meta = path.lstat()
                self.assertEqual(stat.S_IMODE(meta.st_mode), 0o644)
                self.assertEqual((meta.st_uid, meta.st_gid, meta.st_nlink), (0, 0, 1))
                self.assertEqual(path.read_bytes(), b"v1.3.1\n")
            # Atomic replacement never writes through a prior VERSION symlink.
            external = root / "unrelated"
            external.write_bytes(b"untouched")
            (directory / "VERSION").unlink()
            (directory / "VERSION").symlink_to(external)
            subprocess.run(["bash", "-c", shell + 'hytr_write_component_version "$1" v1.3.1',
                            "test", str(directory)], check=True)
            self.assertFalse((directory / "VERSION").is_symlink())
            self.assertEqual(external.read_bytes(), b"untouched")
            self.assertEqual(list(directory.glob(".hytr-version.*")), [])


if __name__ == "__main__":
    unittest.main()
