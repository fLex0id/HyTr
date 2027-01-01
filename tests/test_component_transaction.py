"""D2a: real Linux filesystem and process interruption; service backend is a fixture."""
import hashlib
import json
import os
from pathlib import Path
import signal
import struct
import tempfile
import types
import unittest

from test_component_runtime import payload


class FixtureServices:
    def __init__(self, active=True):
        self.states = {"a.service": {"active": active, "enabled": True},
                       "b.service": {"active": active, "enabled": False}}
        self.activations = []
        self.restorations = []
        self.fail_restore = False

    def capture(self, units):
        return {unit: dict(self.states[unit]) for unit in units}

    def activate(self, changed, saved):
        self.activations.extend(unit for unit in changed if saved[unit]["active"])

    def restore(self, changed, saved):
        if self.fail_restore:
            raise RuntimeError("fixture restore failure")
        self.restorations.extend(unit for unit in changed if saved[unit]["active"])
        self.states = {unit: dict(state) for unit, state in saved.items()}


class DurableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = types.ModuleType("hytr_transaction_test")
        cls.m.__file__ = __file__
        exec(compile(payload(), __file__, "exec"), cls.m.__dict__)

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.live = self.root / "live"
        self.live.mkdir()
        self.stage = self.root / "stage"
        self.stage.mkdir(mode=0o700)
        self.journal = self.root / "journal"
        self.a, self.b = self.live / "a", self.live / "b"
        self.a.write_bytes(b"old-a")
        self.a.chmod(0o750)
        self.secret = self.live / "untouched"
        self.secret.write_bytes(b"synthetic-keys-users-certs-pairing")
        self.secret.chmod(0o600)
        self.service = FixtureServices()
        self.health = lambda: True
        self.manifest = {
            "a": (self.a, 0o755, os.geteuid(), os.getegid(), "a.service"),
            "b": (self.b, 0o755, os.geteuid(), os.getegid(), "b.service"),
        }

    def transaction(self, fault=None):
        return self.m.DurableComponentTransaction(
            self.journal, self.manifest, ("a.service", "b.service"), self.service,
            self.health, "fixture", "a" * 64, root=self.root, owner=os.geteuid(), fault=fault)

    def test_only_prior_accepted_lock_can_cross_the_boundary(self):
        manager = self.transaction()
        manager.lock_sha = self.m.PRIOR_LOCK
        manager.execute(self.replacements())
        generation = self.index()["accepted"]
        current = self.transaction()
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "incompatible"):
            current._record(generation, accepted=True)
        current.prior_lock = self.m.PRIOR_LOCK
        self.assertEqual(current._record(generation, accepted=True)[1]["lock_sha256"], self.m.PRIOR_LOCK)
        # A previous pending journal must be recovered by its original manager.
        current._write_json(self.journal / "index.json",
                            {"schema": 1, "pending": generation, "accepted": None})
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "incompatible"):
            current.recover()
        self.assertEqual(self.a.read_bytes(), b"new-a")
        self.assertFalse(self.service.restorations)

    def test_cross_lock_activation_failure_restores_prior_evidence(self):
        old = self.transaction()
        old.lock_sha = self.m.PRIOR_LOCK
        old.execute(self.replacements())
        index = self.index()
        def fail(phase, key=None):
            if phase == "after-replace":
                raise RuntimeError("interruption")
        current = self.transaction(fail)
        current.prior_lock = self.m.PRIOR_LOCK
        replacements = {"a": self.prepared("candidate", b"v047")}
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "previous state restored"):
            current.execute(replacements)
        self.assertEqual(index, self.index())
        old._record(index["accepted"])
        self.assertEqual(self.a.read_bytes(), b"new-a")
        current.fault = lambda *a: None
        self.assertTrue(current.execute(replacements))
        accepted = current._record(self.index()["accepted"])[1]
        self.assertEqual(accepted["lock_sha256"], current.lock_sha)
        self.assertEqual(accepted["entries"][0]["old"]["sha256"], hashlib.sha256(b"new-a").hexdigest())

    def prepared(self, name, data):
        path = self.stage / name
        path.write_bytes(data)
        path.chmod(0o755)
        return path, hashlib.sha256(data).hexdigest()

    def replacements(self):
        return {"a": self.prepared("a", b"new-a"), "b": self.prepared("b", b"new-b")}

    def index(self):
        return json.loads((self.journal / "index.json").read_text())

    def assert_old(self):
        self.assertEqual(self.a.read_bytes(), b"old-a")
        self.assertEqual(self.a.stat().st_mode & 0o777, 0o750)
        self.assertFalse(self.b.exists())
        self.assertEqual(self.secret.read_bytes(), b"synthetic-keys-users-certs-pairing")

    def test_prepare_digest_failure_writes_nothing(self):
        replacements = self.replacements()
        path, _ = replacements["b"]
        replacements["b"] = (path, "0" * 64)
        with self.assertRaises(self.m.ComponentTransactionError):
            self.transaction().execute(replacements)
        self.assert_old()
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.service.activations, [])

    def test_success_and_noop_preserve_lifecycle(self):
        replacements = self.replacements()
        self.assertTrue(self.transaction().execute(replacements))
        self.assertEqual(self.a.read_bytes(), b"new-a")
        self.assertEqual(self.b.read_bytes(), b"new-b")
        first = self.index()
        self.assertIsNone(first["pending"])
        self.assertIsNotNone(first["accepted"])
        before = (self.journal / "index.json").stat().st_mtime_ns
        self.assertFalse(self.transaction().execute(replacements))
        self.assertEqual(self.index(), first)
        self.assertEqual((self.journal / "index.json").stat().st_mtime_ns, before)
        self.assertEqual(self.service.activations, ["a.service", "b.service"])
        self.assertEqual(self.secret.read_bytes(), b"synthetic-keys-users-certs-pairing")

    def test_mode_change_reconciles_real_extended_acl_and_preserves_rollback(self):
        # Linux ACL_MASK governs group mode bits. Replaying a mode-0700 ACL
        # verbatim after chmod 0755 returns the file to 0700.
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", tag, perm, ident) for tag, perm, ident in
            ((1,7,0xffffffff), (2,7,12345), (4,7,0xffffffff),
             (16,0,0xffffffff), (32,0,0xffffffff)))
        name = "system.posix_acl_access"
        os.setxattr(self.a, name, acl)
        os.setxattr(self.a, "user.hytr-fixture", b"unchanged")
        self.assertEqual(self.a.stat().st_mode & 0o777, 0o700)
        original = self.a.stat().st_mtime_ns
        calls = iter((True, False, True))
        self.health = lambda: next(calls)
        replacements = self.replacements()
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "previous state restored"):
            self.transaction().execute(replacements)
        self.assertEqual(os.getxattr(self.a, name), acl)
        self.assertEqual(self.a.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.a.stat().st_mtime_ns, original)
        self.assertFalse(self.b.exists())
        self.health = lambda: True
        self.assertTrue(self.transaction().execute(replacements))
        self.assertEqual(self.a.stat().st_mode & 0o777, 0o755)
        actual = dict((tag, perm) for tag, perm, ident in struct.iter_unpack(
            "<HHI", os.getxattr(self.a, name)[4:]))
        self.assertEqual(actual[16], 5)
        self.assertEqual(actual[2] & actual[16], 0)
        self.assertEqual(actual[4] & actual[16], 0)
        self.assertEqual(os.getxattr(self.a, "user.hytr-fixture"), b"unchanged")
        self.assertFalse(self.transaction().execute(replacements))

    def test_mid_commit_failure_restores_all(self):
        def fault(phase, key=None):
            if (phase, key) == ("after-replace", "a"):
                raise RuntimeError("fixture rename interruption")
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "previous state restored"):
            self.transaction(fault).execute(self.replacements())
        self.assert_old()
        self.assertIsNone(self.index()["pending"])

    def test_health_failure_restores_metadata_and_services(self):
        calls = iter((True, False, True))
        self.health = lambda: next(calls)
        os.setxattr(self.a, "user.hytr-fixture", b"old-label")
        original = self.a.stat().st_mtime_ns
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "previous state restored"):
            self.transaction().execute(self.replacements())
        self.assert_old()
        self.assertEqual(os.getxattr(self.a, "user.hytr-fixture"), b"old-label")
        self.assertEqual(self.a.stat().st_mtime_ns, original)
        self.assertEqual(self.service.restorations, ["a.service", "b.service"])

    def test_rollback_failure_retains_pending_and_blocks(self):
        def fault(phase, key=None):
            if phase == "after-replace":
                raise RuntimeError("fixture interruption")
        self.service.fail_restore = True
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "pending journal retained"):
            self.transaction(fault).execute(self.replacements())
        generation = self.index()["pending"]
        self.assertIsNotNone(generation)
        with self.assertRaises(RuntimeError):
            self.transaction().execute(self.replacements())
        self.assertEqual(self.index()["pending"], generation)
        self.service.fail_restore = False
        self.assertTrue(self.transaction().recover())
        self.assert_old()
        self.assertIsNone(self.index()["pending"])

    def test_stopped_role_does_not_start_services(self):
        self.service = FixtureServices(active=False)
        old = self.service.capture(("a.service", "b.service"))
        self.health = lambda: self.fail("inactive role must not run active health")
        self.assertTrue(self.transaction().execute(self.replacements()))
        self.assertEqual(self.service.capture(("a.service", "b.service")), old)
        self.assertEqual(self.service.activations, [])

    def test_partial_role_fails_before_mutation(self):
        self.service.states["b.service"]["active"] = False
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "partial role"):
            self.transaction().execute(self.replacements())
        self.assertFalse(self.journal.exists())
        self.assert_old()

    def test_symlink_live_path_refused(self):
        self.a.unlink()
        self.a.symlink_to(self.secret)
        with self.assertRaises((OSError, self.m.ComponentTransactionError)):
            self.transaction().execute(self.replacements())
        self.assertTrue(self.a.is_symlink())
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.secret.read_bytes(), b"synthetic-keys-users-certs-pairing")

    def test_recover_before_replacement_keeps_exact_live_inode(self):
        before = self.a.stat()
        self.kill_child("prepared")
        self.assertTrue(self.transaction().recover())
        after = self.a.stat()
        self.assertEqual((before.st_dev, before.st_ino, before.st_mtime_ns),
                         (after.st_dev, after.st_ino, after.st_mtime_ns))
        self.assert_old()

    def test_world_writable_ancestor_is_rejected_without_normalization(self):
        self.live.chmod(0o777)
        with self.assertRaisesRegex(self.m.ComponentTransactionError,
                                    r"unsafe directory in transaction path: .*mode=0777"):
            self.transaction().execute(self.replacements())
        self.assertEqual(self.live.stat().st_mode & 0o777, 0o777)
        self.assertFalse(self.journal.exists())
        self.assert_old()

    def test_unsafe_live_file_diagnostic_and_no_mutation(self):
        self.a.chmod(0o777)
        with self.assertRaisesRegex(self.m.ComponentTransactionError,
                                    r"unsafe transaction file: .*mode=0777.*links=1"):
            self.transaction().execute(self.replacements())
        self.assertEqual(self.a.read_bytes(), b"old-a")
        self.assertEqual(self.a.stat().st_mode & 0o777, 0o777)
        self.assertFalse(self.b.exists())
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.service.activations, [])

    def test_hardlinked_live_file_is_rejected_without_mutation(self):
        alias = self.live / "alias"
        os.link(self.a, alias)
        with self.assertRaisesRegex(self.m.ComponentTransactionError,
                                    r"unsafe transaction file: .*links=2"):
            self.transaction().execute(self.replacements())
        self.assertEqual(alias.read_bytes(), b"old-a")
        self.assertEqual(self.a.stat().st_nlink, 2)
        self.assertFalse(self.journal.exists())
        self.assert_old()

    def kill_child(self, phase, key=None):
        replacements = self.replacements()
        def fault(actual, item=None):
            if (actual, item) == (phase, key):
                os.kill(os.getpid(), signal.SIGKILL)
        pid = os.fork()
        if pid == 0:
            try:
                self.transaction(fault).execute(replacements)
            finally:
                os._exit(10)
        _, status = os.waitpid(pid, 0)
        self.assertTrue(os.WIFSIGNALED(status))
        self.assertEqual(os.WTERMSIG(status), signal.SIGKILL)
        self.assertIsNotNone(self.index()["pending"])

    def test_sigkill_after_durable_prepare(self):
        self.kill_child("prepared")
        self.assert_old()
        self.assertTrue(self.transaction().recover())
        self.assert_old()
        self.assertFalse(self.transaction().recover())

    def test_sigkill_mid_commit(self):
        self.kill_child("after-replace", "a")
        self.assertEqual(self.a.read_bytes(), b"new-a")
        self.assertTrue(self.transaction().recover())
        self.assert_old()
        self.assertIsNone(self.index()["pending"])

    def test_corrupt_snapshot_blocks_before_restore(self):
        self.kill_child("after-replace", "a")
        generation = self.index()["pending"]
        snapshot = self.journal / generation / "old-a"
        snapshot.write_bytes(b"tamper")
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "snapshot checksum mismatch"):
            self.transaction().recover()
        self.assertEqual(self.a.read_bytes(), b"new-a")
        self.assertEqual(self.index()["pending"], generation)

    def test_untrusted_journal_key_rejected(self):
        self.kill_child("after-replace", "a")
        generation = self.index()["pending"]
        manifest = self.journal / generation / "manifest.json"
        value = json.loads(manifest.read_text())
        value["entries"][0]["key"] = "../untouched"
        manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "untrusted journal destination"):
            self.transaction().recover()
        self.assertEqual(self.secret.read_bytes(), b"synthetic-keys-users-certs-pairing")
        self.assertEqual(self.index()["pending"], generation)

    def test_superseded_accepted_pruned_but_failed_evidence_retained(self):
        self.assertTrue(self.transaction().execute(self.replacements()))
        first = self.index()["accepted"]
        orphan = self.journal / ("g-" + "f"*32)
        orphan.mkdir(mode=0o700)
        self.assertTrue(self.transaction().execute({"a": self.prepared("a", b"next-a")}))
        self.assertFalse((self.journal / first).exists())
        self.assertTrue(orphan.exists())
        self.assertTrue((self.journal / self.index()["accepted"] / "old-a").exists())

    def test_pending_generation_cannot_be_reinterpreted_under_new_lock(self):
        self.kill_child("after-replace", "a")
        manager = self.transaction()
        manager.lock_sha = "b"*64
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "incompatible transaction journal/lock"):
            manager.recover()
        self.assertEqual(self.a.read_bytes(), b"new-a")
        self.assertIsNotNone(self.index()["pending"])

    def test_explicit_rollback_requires_complete_authorization(self):
        # Both files present in the retained generation, unlike an install.
        self.b.write_bytes(b"old-b")
        self.b.chmod(0o755)
        self.assertTrue(self.transaction().execute(self.replacements()))
        index = self.index()
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "not authorized"):
            self.transaction().rollback(lambda record, files: False)
        self.assertEqual(self.index(), index)
        self.assertEqual(self.a.read_bytes(), b"new-a")
        self.assertTrue(self.transaction().rollback(lambda record, files:
                        set(files) == {"a", "b"} and all(
                            hashlib.sha256(path.read_bytes()).hexdigest() == checksum
                            for path, checksum in files.values())))
        self.assertEqual(self.a.read_bytes(), b"old-a")
        self.assertEqual(self.b.read_bytes(), b"old-b")
        self.assertIsNone(self.index()["pending"])

    def test_signature_sidecar_removal_and_rollback(self):
        self.b.write_bytes(b"old-signature")
        self.b.chmod(0o755)
        manager = self.transaction()
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "unauthorized sidecar removal"):
            manager.execute({"b": (None, None)})
        manager.removable_sidecars = frozenset({"b"})
        self.assertTrue(manager.execute({"a": self.prepared("candidate", b"patched"), "b": (None, None)}))
        self.assertFalse(self.b.exists())
        self.assertTrue(manager.rollback(lambda record, files: True))
        self.assertEqual(self.b.read_bytes(), b"old-signature")
        self.assertTrue(manager.rollback(lambda record, files: True))
        self.assertFalse(self.b.exists())
        self.assertEqual(self.a.read_bytes(), b"patched")
        self.assertIsNone(self.index()["pending"])

    def test_signature_sidecar_recovery_on_failure(self):
        self.b.write_bytes(b"old-signature")
        self.b.chmod(0o755)
        def fail(phase, key=None):
            if phase == "after-replace" and key == "b":
                raise RuntimeError("failed activation")
        manager = self.transaction(fail)
        manager.removable_sidecars = frozenset({"b"})
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "previous state restored"):
            manager.execute({"a": self.prepared("candidate", b"patched"), "b": (None, None)})
        self.assertEqual(self.b.read_bytes(), b"old-signature")
        self.assertEqual(self.a.read_bytes(), b"old-a")

    def test_explicit_rollback_does_not_remove_initially_absent_dependency(self):
        self.assertTrue(self.transaction().execute(self.replacements()))
        with self.assertRaisesRegex(self.m.ComponentTransactionError, "absent component"):
            self.transaction().rollback(lambda record, files: True)
        self.assertEqual(self.b.read_bytes(), b"new-b")

    def test_stale_staging_cleaned_only_inside_private_namespace(self):
        base = self.root / "component-staging"
        base.mkdir(mode=0o700)
        stale = base / ("stage-" + "f"*32)
        stale.mkdir(mode=0o700)
        (stale / "fixture").write_bytes(b"stale")
        with self.m.component_work(self.transaction()) as work:
            self.assertFalse(stale.exists())
            self.assertEqual(work.stat().st_mode & 0o777, 0o700)
            (work / "fixture").write_bytes(b"new")
        self.assertEqual(list(base.iterdir()), [])
        unsafe = base / ("stage-" + "a"*32)
        unsafe.symlink_to(self.live, target_is_directory=True)
        with self.assertRaises(self.m.ComponentTransactionError):
            with self.m.component_work(self.transaction()):
                self.fail("unsafe staging traversed")
        self.assertEqual(self.secret.read_bytes(), b"synthetic-keys-users-certs-pairing")

    def test_accepted_snapshot_is_not_implicit_rollback(self):
        self.assertTrue(self.transaction().execute(self.replacements()))
        self.assertFalse(self.transaction().recover())
        self.assertEqual(self.a.read_bytes(), b"new-a")


if __name__ == "__main__":
    unittest.main()
