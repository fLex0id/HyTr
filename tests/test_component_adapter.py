"""D2b production adapter contracts, using exact embedded code."""
import base64
import hashlib
import os
import struct
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch

from test_component_runtime import payload


class AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = types.ModuleType("hytr_adapter_test")
        cls.m.__file__ = __file__
        exec(compile(payload(), __file__, "exec"), cls.m.__dict__)
        cls.lock = cls.m.approved_lock(base64.b64decode(cls.m.EMBEDDED_LOCK), cls.m.EMBEDDED_LOCK_SHA256)

    def test_link_bootstrap_reuses_only_complete_accepted_generation(self):
        from unittest.mock import Mock
        m = self.m
        role, mode, arch = "gateway", "reverse-hy2", "amd64"
        manager = Mock()
        manager.manifest, units = m.component_role_manifest(self.lock, role, mode, arch)
        manager.units = tuple(units)
        manager.removable_sidecars = frozenset()
        manager._index.return_value = {"accepted": "g-" + "0"*32, "pending": None}
        entries = []
        for name in m.selected_components(self.lock, role, mode, arch):
            component, asset = m.resolve(self.lock, name, arch)
            entries.append({"key": name, "new": {"sha256": m.executable_digest(component, asset)}})
        manager._record.return_value = (None, {"lock_sha256": m.EMBEDDED_LOCK_SHA256, "entries": entries})
        manager._matches.return_value = True
        self.assertTrue(m.component_reuse_link_bootstrap(self.lock, role, mode, arch, manager))
        manager._check_health.assert_called_once()
        manager._record.return_value = (None, {"lock_sha256": m.EMBEDDED_LOCK_SHA256, "entries": entries[:-1]})
        self.assertFalse(m.component_reuse_link_bootstrap(self.lock, role, mode, arch, manager))
        manager._record.return_value = (None, {"lock_sha256": m.EMBEDDED_LOCK_SHA256, "entries": entries})
        manager._matches.return_value = False
        self.assertFalse(m.component_reuse_link_bootstrap(self.lock, role, mode, arch, manager))
        self.assertFalse(m.component_reuse_link_bootstrap(self.lock, role, "direct-tt", arch, manager))
        manager._matches.return_value = True
        manager._index.return_value = {"accepted": None, "pending": None}
        self.assertFalse(m.component_reuse_link_bootstrap(self.lock, role, mode, arch, manager))

    def test_prior_identity_binds_architecture_and_complete_live_set(self):
        from unittest.mock import Mock
        m = self.m
        for arch in m.PLATFORMS:
            manager = Mock()
            manager._index.return_value = {"accepted": "g-" + "0"*32}
            manager.manifest, _ = m.component_role_manifest(self.lock, "gateway", "reverse-hy2", arch)
            live = {}
            for name in m.selected_components(self.lock, "gateway", "reverse-hy2", arch):
                sha = m.PRIOR_ELF[arch].get(name, m.executable_digest(*m.resolve(self.lock, name, arch)))
                live[manager.manifest[name][0]] = dict(sha256=sha, mode=0o755, uid=0, gid=0)
            manager._metadata.side_effect = lambda path: live[path]
            manager._matches.side_effect = m.DurableComponentTransaction._matches
            new = dict(live[manager.manifest["hysteria2"][0]], size=1, xattrs=None)
            live[manager.manifest["hysteria2"][0]] = new.copy()
            record = {"lock_sha256": m.PRIOR_LOCK, "entries": [{"key":"hysteria2", "new":new}]}
            manager._record.return_value = (None, record)
            args = manager, self.lock, "gateway", "reverse-hy2", arch
            self.assertEqual(m.component_accepted(*args), record)
            live[manager.manifest["sing-box"][0]]["sha256"] = "0"*64
            with self.assertRaisesRegex(m.ComponentTransactionError, "dependency"):
                m.component_accepted(*args)
            new["sha256"] = "0"*64
            with self.assertRaisesRegex(m.ComponentTransactionError, "prior component"):
                m.component_accepted(*args)
            record["lock_sha256"] = m.EMBEDDED_LOCK_SHA256
            with self.assertRaisesRegex(m.ComponentTransactionError, "generation drift"):
                m.component_accepted(*args, preapply=True)

    def test_local_import_is_pinned_before_execution_and_leaves_source_alone(self):
        m = self.m
        import copy
        lock = copy.deepcopy(self.lock)
        asset = m.resolve(lock, "sing-box", "amd64")[1]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            local = root / "external"
            local.write_bytes(b"fixture")
            local.chmod(0o755)
            with patch.object(m, "smoke") as smoke:
                with self.assertRaisesRegex(m.RegistryError, "SHA256 mismatch"):
                    m.prepare(lock, "sing-box", "amd64", root / "unapproved", local=local, native=True)
                smoke.assert_not_called()
                asset["executable_sha256"] = m.digest(local)
                imported = m.prepare(lock, "sing-box", "amd64", root / "approved", local=local, native=True,
                                     downloader=lambda *a: self.fail("unexpected download"))
                self.assertEqual(m.digest(local), m.digest(imported))
                self.assertNotEqual(local.stat().st_ino, imported.stat().st_ino)
                self.assertEqual(smoke.call_count, 1)
                self.assertNotEqual(smoke.call_args.args[0], local)

    def test_fixed_role_manifests(self):
        m = self.m
        for arch in ("amd64", "arm64"):
            files, units = m.component_role_manifest(self.lock, "server", "direct-tt", arch)
            self.assertEqual(set(files), {"trusttunnel-server", "trusttunnel-server-sig", "trusttunnel-server-version"})
            self.assertEqual(tuple(units), ("trusttunnel.service",))
            self.assertEqual(files["trusttunnel-server"][0], Path("/opt/trusttunnel/trusttunnel_endpoint"))
            files, units = m.component_role_manifest(self.lock, "gateway", "reverse-hy2", arch)
            self.assertEqual(set(files), {"hytr-client", "sing-box", "hysteria2", "hytr-client-unit"})
            self.assertEqual(tuple(units), ("hytr-transport.service", "trusttunnel-client.service", "sing-box.service"))
            self.assertEqual(files["hytr-client"][0], Path("/opt/trusttunnel_client/trusttunnel_client-hytr-1.3.0-r2"))

    def test_disabled_gateway_with_active_link(self):
        m = self.m
        active = {"active": True, "enabled": True}
        stopped = {"active": False, "enabled": False}
        states = {"hytr-transport.service": active, "trusttunnel-client.service": stopped, "sing-box.service": stopped}
        m.component_lifecycle(states)
        with self.assertRaises(m.ComponentTransactionError):
            m.component_lifecycle({**states, "sing-box.service": active})
        with self.assertRaises(m.ComponentTransactionError):
            m.component_lifecycle({**states, "hytr-transport.service": stopped,
                                    "trusttunnel-client.service": active, "sing-box.service": active})

    def test_service_state_and_restart_order(self):
        m = self.m
        unit = "trusttunnel.service"
        path = Path("/opt/trusttunnel/trusttunnel_endpoint")
        backend = m.SystemdComponentServices({unit: path})
        info = ("LoadState=loaded\nActiveState=active\nUnitFileState=enabled\nMainPID=23\n"
                "FragmentPath=/etc/systemd/system/trusttunnel.service\n"
                "ExecStart={ path=" + str(path) + " ; argv[]=ignored ; }\n")
        with patch.object(m, "component_systemctl", return_value=info) as ctl:
            states = backend.capture((unit,))
            self.assertEqual(states[unit], {"active": True, "enabled": True})
            backend.activate((unit,), states)
            ctl.assert_called_with("restart", unit)
            ctl.reset_mock()
            backend.activate((unit,), {unit: {"active": False, "enabled": False}})
            ctl.assert_not_called()
            ctl.return_value = info.replace(str(path), "/bin/false")
            with self.assertRaisesRegex(m.ComponentTransactionError, "unexpected ExecStart"):
                backend.capture((unit,))

    def test_auth_failure_does_not_execute_transaction(self):
        m = self.m
        from unittest.mock import Mock
        manager = Mock()
        manager.manifest, _ = m.component_role_manifest(self.lock, "server", "direct-tt", "amd64")
        with tempfile.TemporaryDirectory() as d, patch.object(m, "prepare", side_effect=m.RegistryError("bad signature")):
            with self.assertRaises(m.RegistryError):
                m.component_prepare_update(self.lock, "server", "direct-tt", "amd64", None, Path(d), manager)
            manager.recover.assert_not_called()
            manager.execute.assert_not_called()

    def test_dependency_download_failure_leaves_live_generation_untouched(self):
        m = self.m
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            manifest, units = m.component_role_manifest(self.lock, "gateway", "reverse-hy2", "amd64")
            manager = Mock()
            manager.journal = root / "transactions"
            manager._index.return_value = {"accepted": None, "pending": None}
            manager.manifest = manifest
            manager.services = Mock()
            manager._metadata.return_value = {"sha256": hashlib.sha256(b"fixture-approved").hexdigest(),
                                               "mode": 0o755, "uid": 0, "gid": 0}
            called = []
            def prepared(lock, name, arch, output, **kwargs):
                called.append(name)
                output.mkdir()
                p = output / name
                if name == "hytr-client":
                    p.write_bytes(b"partial")
                    raise m.RegistryError("download interrupted")
                p.write_bytes(b"fixture-approved")
                return p
            with patch.object(m, "component_manager", return_value=manager), \
                    patch.object(m, "prepare", side_effect=prepared):
                with self.assertRaisesRegex(m.RegistryError, "download interrupted"):
                    m.component_update(self.lock, "gateway", "reverse-hy2", "amd64")
            self.assertEqual(called, ["hysteria2", "hytr-client"])
            manager.recover.assert_called_once_with()
            manager.execute.assert_not_called()
            manager.services.activate.assert_not_called()
            manager.services.restore.assert_not_called()
            self.assertFalse(list((root / "component-staging").iterdir()))

    def test_no_unknown_prior_binary_execution(self):
        m = self.m
        from unittest.mock import Mock
        manager = Mock()
        manager.manifest, _ = m.component_role_manifest(self.lock, "server", "direct-tt", "amd64")
        manager._metadata.return_value = {"sha256": "0"*64}
        with tempfile.TemporaryDirectory() as d:
            binary = Path(d) / "prepared"
            binary.write_bytes(b"approved fixture")
            with patch.object(m, "prepare", return_value=binary):
                with self.assertRaisesRegex(m.ComponentTransactionError, "unknown installed identity"):
                    m.component_prepare_update(self.lock, "server", "direct-tt", "amd64", None, Path(d), manager)
        manager.execute.assert_not_called()

    def test_all_dependencies_prepared_before_selection_applied(self):
        m = self.m
        from unittest.mock import Mock
        manager = Mock()
        manager.manifest, _ = m.component_role_manifest(self.lock, "gateway", "reverse-hy2", "amd64")
        data = b"fixture-approved"
        manager._metadata.return_value = {"sha256": hashlib.sha256(data).hexdigest(),
                                          "mode": 0o755, "uid": 0, "gid": 0}
        with tempfile.TemporaryDirectory() as d:
            def prepared(lock, name, arch, output, **kwargs):
                output.mkdir()
                p = output / name
                p.write_bytes(data)
                return p
            with patch.object(m, "prepare", side_effect=prepared) as prep, patch.object(m.subprocess, "run") as run:
                result = m.component_prepare_update(self.lock, "gateway", "reverse-hy2", "amd64",
                                                    "hytr-client", Path(d), manager)
                self.assertEqual(set(result), {"hytr-client"})
                self.assertEqual([x.args[1] for x in prep.call_args_list], ["hysteria2", "hytr-client", "sing-box"])
                run.assert_called_once()

    def test_recovery_allows_transient_failed_activation(self):
        m = self.m
        unit = "trusttunnel.service"
        path = Path("/opt/trusttunnel/trusttunnel_endpoint")
        backend = m.SystemdComponentServices({unit: path})
        info = ("LoadState=loaded\nActiveState=activating\nUnitFileState=enabled\nMainPID=0\n"
                "FragmentPath=/etc/systemd/system/trusttunnel.service\n"
                "ExecStart={ path=" + str(path) + " ; argv[]=ignored ; }\n")
        with patch.object(m, "component_systemctl", return_value=info):
            with self.assertRaises(m.ComponentTransactionError):
                backend.capture((unit,))
            self.assertEqual(backend.state(unit, recovery=True)[1], "activating")

    def test_prepared_official_sidecars_have_explicit_private_modes(self):
        m = self.m
        from unittest.mock import Mock
        manager = Mock()
        import copy
        lock = copy.deepcopy(self.lock)
        lock["components"]["trusttunnel-server"] = m.ORIGINAL_TT_SERVER
        manager.manifest, _ = m.component_role_manifest(lock, "server", "direct-tt", "amd64")
        data = b"fixture-approved"
        manager._metadata.return_value = {"sha256": hashlib.sha256(data).hexdigest(),
                                          "mode": 0o755, "uid": 0, "gid": 0}
        with tempfile.TemporaryDirectory() as d:
            def prepared(lock, name, arch, output, **kwargs):
                output.mkdir()
                p = output / "trusttunnel_endpoint"
                p.write_bytes(data)
                sig = p.with_name(p.name + ".sig")
                sig.write_bytes(b"fixture-authenticated-signature")
                sig.chmod(0o666)
                return p
            with patch.object(m, "prepare", side_effect=prepared):
                result = m.component_prepare_update(lock, "server", "direct-tt", "amd64",
                                                    None, Path(d), manager)
            for name in ("trusttunnel-server-sig", "trusttunnel-server-version"):
                path, expected = result[name]
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected)
        manager.execute.assert_not_called()

    def test_recovery_keeps_matching_running_executable(self):
        m = self.m
        unit = "hytr-transport.service"
        backend = m.SystemdComponentServices({unit: Path("/usr/local/bin/hytr-hysteria")})
        saved = {unit: {"active": True, "enabled": True}}
        with patch.object(backend, "state", return_value=(saved[unit], "active")), \
                patch.object(m, "disk_identity", return_value={"state":"present","sha256":"a"*64}), \
                patch.object(m, "running_identity", return_value={"state":"running","service_state":"active","sha256":"a"*64}), \
                patch.object(m, "component_systemctl") as ctl:
            backend.restore((unit,), saved)
            ctl.assert_not_called()
            self.assertTrue(backend.verify_running())

    def test_recovery_restarts_running_new_executable(self):
        m = self.m
        unit = "hytr-transport.service"
        backend = m.SystemdComponentServices({unit: Path("/usr/local/bin/hytr-hysteria")})
        saved = {unit: {"active": True, "enabled": True}}
        with patch.object(backend, "state", return_value=(saved[unit], "active")), \
                patch.object(m, "disk_identity", return_value={"state":"present","sha256":"a"*64}), \
                patch.object(m, "running_identity", return_value={"state":"running","service_state":"active","sha256":"b"*64}), \
                patch.object(m, "component_systemctl") as ctl:
            backend.restore((unit,), saved)
            ctl.assert_called_once_with("restart", unit)

    def test_bounded_transport_convergence_requires_real_probe(self):
        m = self.m
        now = [0.0]
        attempts = []
        def clock():
            return now[0]
        def pause(seconds):
            now[0] += seconds
        def probe(remaining):
            attempts.append(remaining)
            return now[0] >= 60
        self.assertTrue(m.component_wait_health(probe, 150, clock, pause))
        self.assertEqual(now[0], 60)
        self.assertGreater(len(attempts), 1)
        self.assertTrue(all(x > 0 for x in attempts))
        now[0] = 0
        attempts.clear()
        self.assertFalse(m.component_wait_health(lambda remaining: False, 150, clock, pause))
        self.assertEqual(now[0], 150)

    def test_probe_that_finishes_after_deadline_is_not_accepted(self):
        m = self.m
        now = [0.0]
        def probe(remaining):
            self.assertEqual(remaining, 150)
            now[0] += 151
            return True
        self.assertFalse(m.component_wait_health(probe, 150, lambda: now[0], lambda _: None))

    def test_running_identity_budget_is_propagated(self):
        m = self.m
        unit = "trusttunnel.service"
        path = Path("/opt/trusttunnel/trusttunnel_endpoint")
        backend = m.SystemdComponentServices({unit: path})
        deadline = m.time.monotonic() + 10
        with patch.object(backend, "state", return_value=({"active":True,"enabled":True}, "active")) as state, \
                patch.object(m, "disk_identity", return_value={"state":"present","sha256":"a"*64}) as disk, \
                patch.object(m, "running_identity", return_value={"state":"running","service_state":"active","sha256":"a"*64}) as running:
            self.assertTrue(backend.verify_running(deadline=deadline))
            state.assert_called_once_with(unit, recovery=True, deadline=deadline)
            disk.assert_called_once_with(path, deadline=deadline)
            running.assert_called_once_with(unit, deadline=deadline)
        self.assertFalse(backend.verify_running(deadline=m.time.monotonic()-1))

    def test_transport_convergence_window_only_after_actual_restart(self):
        m = self.m
        unit = "hytr-transport.service"
        backend = m.SystemdComponentServices({unit: Path("/usr/local/bin/hytr-hysteria")})
        self.assertFalse(backend.take_transport_restart())
        with patch.object(m, "component_systemctl") as ctl:
            backend.activate((unit,), {unit: {"active": False, "enabled": False}})
            self.assertFalse(backend.take_transport_restart())
            ctl.assert_not_called()
            backend.activate((unit,), {unit: {"active": True, "enabled": True}})
            ctl.assert_called_once_with("restart", unit)
            self.assertTrue(backend.take_transport_restart())
            self.assertFalse(backend.take_transport_restart())

    def test_historical_version_regeneration_and_fail_closed(self):
        m = self.m
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            live = root / "live"
            live.mkdir(mode=0o755)
            stage = root / "stage"
            stage.mkdir(mode=0o700)
            name = "trusttunnel-server"
            binary = live / "trusttunnel_endpoint"
            sig = live / "trusttunnel_endpoint.sig"
            version = live / "VERSION"
            binary.write_bytes(b"approved binary")
            sig.write_bytes(b"verified signature")
            binary.chmod(0o755)
            sig.chmod(0o644)
            version.write_bytes(b"untrusted version")
            version.chmod(0o666)
            owner, group = os.geteuid(), os.getegid()
            if owner != group:
                self.skipTest("fixture needs matching owner/group IDs")
            manifest = {
                name: (binary, 0o755, owner, group, None),
                name + "-sig": (sig, 0o644, owner, group, None),
                name + "-version": (version, 0o644, owner, group, None),
            }
            replacements = {}
            for key, (path, _, _, _, _) in manifest.items():
                target = stage / key
                target.write_bytes(b"v1.3.1\n" if key.endswith("-version") else path.read_bytes())
                target.chmod(0o600)
                replacements[key] = (target, m.digest(target))
            service = Mock()
            service.capture.return_value = {}
            manager = m.DurableComponentTransaction(
                root / "journal", manifest, (), service, lambda: True,
                "fixture", "a"*64, root=root, owner=owner)
            # Untrusted version text is not used to identify the binary.
            binary.write_bytes(b"unknown executable")
            with self.assertRaisesRegex(m.ComponentTransactionError, "unknown executable"):
                m.component_version_migration(manager, replacements)
            self.assertEqual(version.read_bytes(), b"untrusted version")
            self.assertEqual(version.stat().st_mode & 0o777, 0o666)
            binary.write_bytes(b"approved binary")
            # Refuse unsafe path types and never alter the linked target.
            alias = live / "alias"
            os.link(version, alias)
            with self.assertRaises(m.ComponentTransactionError):
                m.component_version_migration(manager, replacements)
            alias.unlink()
            version.unlink()
            alias.write_bytes(b"other")
            alias.chmod(0o666)
            version.symlink_to(alias)
            with self.assertRaises((OSError, m.ComponentTransactionError)):
                m.component_version_migration(manager, replacements)
            self.assertEqual(alias.read_bytes(), b"other")
            version.unlink()
            version.write_bytes(b"not a trusted version")
            version.chmod(0o666)
            live.chmod(0o777)
            with self.assertRaises(m.ComponentTransactionError):
                m.component_version_migration(manager, replacements)
            live.chmod(0o755)
            # Real ACL with a write-capable named user, as inherited on CI.
            acl = struct.pack("<I", 2) + b"".join(
                struct.pack("<HHI", tag, perm, ident) for tag, perm, ident in
                ((1,6,0xffffffff), (2,6,12345), (4,6,0xffffffff),
                 (16,6,0xffffffff), (32,6,0xffffffff)))
            os.setxattr(version, "system.posix_acl_access", acl)
            os.setxattr(version, "user.hytr-fixture", b"preserved")
            before = version.stat().st_ino
            m.component_version_migration(manager, replacements)
            self.assertEqual(version.read_bytes(), b"v1.3.1\n")
            self.assertEqual(version.stat().st_mode & 0o777, 0o644)
            self.assertNotEqual(version.stat().st_ino, before)
            self.assertEqual(os.getxattr(version, "user.hytr-fixture"), b"preserved")
            self.assertFalse(manager.journal.exists())
            inode = version.stat().st_ino
            m.component_version_migration(manager, replacements)
            self.assertEqual(version.stat().st_ino, inode)
            self.assertFalse(manager.execute(replacements))

    def test_bootstrap_admits_only_clean_absent_unit_and_does_not_start_it(self):
        m = self.m
        unit = "hytr-ci-absent-fixture.service"
        path = Path("/opt/trusttunnel/trusttunnel_endpoint")
        # Exact Ubuntu systemd output in 48946893316: no ExecStart field
        # whatsoever for a nonexistent unit, not an empty assignment.
        info = ("MainPID=0\nLoadState=not-found\nActiveState=inactive\nFragmentPath=\n"
                "UnitFileState=\n")
        backend = m.SystemdComponentServices({unit: path}, bootstrap=True)
        with patch.object(m, "component_systemctl", return_value=info) as ctl:
            states = backend.capture((unit,))
            self.assertEqual(states[unit], {"active": False, "enabled": False})
            backend.activate((unit,), states)
            backend.restore((unit,), states)
            self.assertTrue(all(call.args[0] == "show" for call in ctl.call_args_list))
            with self.assertRaises(m.ComponentTransactionError):
                m.SystemdComponentServices({unit: path}).capture((unit,))
            for invalid in (info.replace("MainPID=0", "MainPID=23"),
                            info.replace("LoadState=not-found", "LoadState=loaded"),
                            info + "ExecStart={ path=/bin/false ; }\n",
                            info.replace("FragmentPath=\n", "")):
                ctl.return_value = invalid
                with self.assertRaises(m.ComponentTransactionError):
                    backend.capture((unit,))

    def test_bootstrap_missing_binary_requires_absent_unit(self):
        m = self.m
        from unittest.mock import Mock
        manager = Mock()
        manager.manifest, _ = m.component_role_manifest(self.lock, "server", "direct-tt", "amd64")
        manager._metadata.return_value = None
        manager.services.state.return_value = ({"active": False, "enabled": False}, "not-found")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            def prepared(lock, name, arch, output, **kwargs):
                output.mkdir()
                p = output / "trusttunnel_endpoint"
                p.write_bytes(b"approved fixture")
                p.with_name(p.name + ".sig").write_bytes(b"verified fixture signature")
                return p
            with patch.object(m, "prepare", side_effect=prepared):
                result = m.component_prepare_update(self.lock, "server", "direct-tt", "amd64",
                                                    None, root / "first", manager, bootstrap=True)
                self.assertEqual(set(result), set(manager.manifest))
                manager.services.state.return_value = ({"active": False, "enabled": False}, "inactive")
                with self.assertRaisesRegex(m.ComponentTransactionError, "missing installed component"):
                    m.component_prepare_update(self.lock, "server", "direct-tt", "amd64",
                                               None, root / "second", manager, bootstrap=True)

    def test_historical_client_unit_stage_is_exact_token_transition(self):
        m = self.m
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            unit = root / "trusttunnel-client.service"
            new = Path("/opt/trusttunnel_client/trusttunnel_client-hytr-1.3.0-r2")
            raw = ("[Service]\nUser=ttclient\nExecStart=" + str(m.LEGACY_CLIENT_PATH)
                   + " --config " + m.CLIENT_CONFIG_PATH + "\nRestart=on-failure\n").encode()
            unit.write_bytes(raw)
            unit.chmod(0o644)
            owner, group = os.geteuid(), os.getegid()
            service = Mock()
            manager = m.DurableComponentTransaction(
                root / "journal", {"hytr-client-unit": (unit, 0o644, owner, group, None)},
                (), service, lambda: True, "fixture", "a"*64, root=root, owner=owner)
            stage = root / "stage"
            stage.mkdir(mode=0o700)
            target, checksum = m.component_stage_client_unit(manager, new, stage)
            self.assertEqual(target.read_bytes(), raw.replace(str(m.LEGACY_CLIENT_PATH).encode(),
                                                              str(new).encode()))
            self.assertEqual(m.digest(target), checksum)
            self.assertEqual(unit.read_bytes(), raw)
            unit.write_bytes(raw + b"ExecStart=/bin/false\n")
            with self.assertRaisesRegex(m.ComponentTransactionError, "unrecognized historical"):
                m.component_stage_client_unit(manager, new, stage)

    def test_historical_client_running_identity_requires_exact_prior_hash(self):
        m = self.m
        unit = m.CLIENT_UNIT
        new = Path("/opt/trusttunnel_client/trusttunnel_client-hytr-1.3.0-r2")
        backend = m.SystemdComponentServices({unit: new})
        info = ("LoadState=loaded\nActiveState=active\nUnitFileState=enabled\nMainPID=23\n"
                "FragmentPath=/etc/systemd/system/" + unit + "\nExecStart={ path="
                + str(m.LEGACY_CLIENT_PATH) + " ; argv[]=ignored ; }\n")
        with patch.object(m, "component_systemctl", return_value=info):
            with self.assertRaisesRegex(m.ComponentTransactionError, "unexpected ExecStart"):
                backend.capture((unit,))
            backend.legacy_client = (m.LEGACY_CLIENT_PATH, "a"*64)
            self.assertTrue(backend.legacy_client_loaded())
            with patch.object(m, "disk_identity", return_value={"state":"present","sha256":"a"*64}) as disk, \
                    patch.object(m, "running_identity", return_value={"state":"running","service_state":"active","sha256":"a"*64}):
                self.assertTrue(backend.verify_running())
                disk.assert_called_with(m.LEGACY_CLIENT_PATH, deadline=None)
                disk.return_value = {"state":"present","sha256":"b"*64}
                self.assertFalse(backend.verify_running())

    def test_historical_singbox_archive_is_prior_only(self):
        m = self.m
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            def extract(archive, directory, names):
                self.assertEqual(names, ["sing-box"])
                (directory / "sing-box").write_bytes(b"historical")
            with patch.object(m, "acquire") as acquire, patch.object(m, "extract_selected", side_effect=extract):
                self.assertTrue(m.component_legacy_singbox("amd64", root, hashlib.sha256(b"historical").hexdigest()))
                self.assertEqual(acquire.call_args.args[1], m.LEGACY_SB_SHA["linux-x86_64"])
                self.assertIn("/v1.14.6/", acquire.call_args.args[0])
            self.assertEqual(self.lock["components"]["sing-box"]["version"], "1.14.12")

    def test_health_rejects_clean_exit_and_transient_restart_of_active_client(self):
        m = self.m
        unit = m.CLIENT_UNIT
        path = Path("/opt/trusttunnel_client/trusttunnel_client-hytr-1.3.0-r2")
        backend = m.SystemdComponentServices({unit: path})
        active = ({"active": True, "enabled": False}, "active")
        with patch.object(backend, "state", return_value=active) as state, \
                patch.object(m, "disk_identity", return_value={"state":"present","sha256":"a"*64}), \
                patch.object(m, "running_identity", return_value={"state":"running","service_state":"active","sha256":"a"*64}):
            backend.capture((unit,))
            self.assertTrue(backend.verify_running())
            for activity in ("inactive", "activating", "deactivating", "failed"):
                state.return_value = ({"active": False, "enabled": False}, activity)
                self.assertFalse(backend.verify_running(), activity)
            state.return_value = active
            self.assertTrue(backend.verify_running())
            # A deliberately stopped pre-state is still legitimate.
            state.return_value = ({"active": False, "enabled": False}, "inactive")
            backend.capture((unit,))
            self.assertTrue(backend.verify_running())
            # A changed enable state is never accepted during health.
            state.return_value = ({"active": False, "enabled": True}, "inactive")
            self.assertFalse(backend.verify_running())

    def test_running_mismatch_refused(self):
        m = self.m
        backend = m.SystemdComponentServices({"trusttunnel.service": Path("/opt/trusttunnel/trusttunnel_endpoint")})
        with patch.object(backend, "state", return_value=({"active":True,"enabled":True}, "active")), \
                patch.object(m, "disk_identity", return_value={"state":"present","sha256":"a"*64}), \
                patch.object(m, "running_identity", return_value={"state":"running","sha256":"b"*64}):
            self.assertFalse(backend.verify_running())


if __name__ == "__main__":
    unittest.main()
