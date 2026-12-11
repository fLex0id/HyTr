"""D2b production adapter contracts, using exact embedded code."""
import base64
import hashlib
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

    def test_fixed_role_manifests(self):
        m = self.m
        for arch in ("amd64", "arm64"):
            files, units = m.component_role_manifest(self.lock, "server", "direct-tt", arch)
            self.assertEqual(set(files), {"trusttunnel-server", "trusttunnel-server-sig", "trusttunnel-server-version"})
            self.assertEqual(tuple(units), ("trusttunnel.service",))
            self.assertEqual(files["trusttunnel-server"][0], Path("/opt/trusttunnel/trusttunnel_endpoint"))
            files, units = m.component_role_manifest(self.lock, "gateway", "reverse-hy2", arch)
            self.assertEqual(set(files), {"hytr-client", "sing-box", "hysteria2"})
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
        manager.manifest, _ = m.component_role_manifest(self.lock, "server", "direct-tt", "amd64")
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
                result = m.component_prepare_update(self.lock, "server", "direct-tt", "amd64",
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
            state.assert_called_once_with(unit, deadline=deadline)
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

    def test_running_mismatch_refused(self):
        m = self.m
        backend = m.SystemdComponentServices({"trusttunnel.service": Path("/opt/trusttunnel/trusttunnel_endpoint")})
        with patch.object(backend, "state", return_value=({"active":True,"enabled":True}, "active")), \
                patch.object(m, "disk_identity", return_value={"state":"present","sha256":"a"*64}), \
                patch.object(m, "running_identity", return_value={"state":"running","sha256":"b"*64}):
            self.assertFalse(backend.verify_running())


if __name__ == "__main__":
    unittest.main()
