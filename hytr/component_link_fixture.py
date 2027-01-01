"""D2b actual systemd + paired network test; disposable runner only.

Systemd sees real host-mounted network namespaces, each target's actual fixed
component paths, and real native binaries. The peer and origin use the existing
isolated check_link fixture. No production service/config or user is touched.
"""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
import types

from check_trusttunnel import run


# The pinned sing-box 1.14.8 uses sing-quic 9b628e33ef1b:
# Gecko/SAL disable stateless reset and its default QUIC idle timeout is 30 s.
# Long-lived test ingress clients can need that entire interval before dialing
# the newly restarted listener. Use the existing production role health budget
# (125 s) only for the actual ingress PID transition; ordinary probes remain
# 30 s, and the 150 s interserver-transport budget remains untouched.
FIXTURE_INGRESS_RECOVERY = 125
FIXTURE_ORDINARY_HEALTH = 30


class LinkTransactionFixture:
    def __init__(self, root, bins, mode, role):
        assert os.geteuid() == 0 and os.environ.get("GITHUB_ACTIONS") == "true"
        self.role, self.mode, self.bins = role, mode, bins
        self.root = root
        self.started_at = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()) + " UTC"
        self.m = types.ModuleType("hytr_component_link_test")
        installer = root / "dist/hytr.sh"
        self.m.__file__ = str(installer)
        script = installer.read_text()
        payload = script.split("cat <<'HYTR_COMPONENT_PY_EOF'\n", 1)[1].split("\nHYTR_COMPONENT_PY_EOF\n", 1)[0]
        exec(compile(payload, str(installer), "exec"), self.m.__dict__)
        self.lock = self.m.approved_lock(base64.b64decode(self.m.EMBEDDED_LOCK), self.m.EMBEDDED_LOCK_SHA256)
        self.arch = self.m.platform.machine()
        self.files, self.executables = self.m.component_role_manifest(self.lock, role, mode, self.arch)
        self.services = self.m.SystemdComponentServices(self.executables)
        self.directories = [Path("/var/lib/tt"),
                            Path("/opt/trusttunnel") if role == "server" else Path("/opt/trusttunnel_client")]
        if role == "gateway":
            self.directories += [Path("/etc/sing-box"), Path("/var/lib/sing-box")]
        self.binaries = [Path("/usr/local/bin/hytr-hysteria")] if mode != "direct-tt" else []
        if role == "gateway":
            self.binaries += [Path("/usr/local/bin/sing-box")]
        self.unit_files = [Path("/etc/systemd/system") / unit for unit in self.executables]
        self.created_dirs, self.created_binaries, self.created_units = [], [], []
        self.lock_fd = None

    def setup(self):
        for path in self.directories + self.binaries + self.unit_files:
            assert not os.path.lexists(path), "refusing to overwrite runner path " + str(path)
        # Ensure no unrelated installed unit is shadowed even by a new file.
        for unit in self.executables:
            result = subprocess.run(["systemctl", "show", unit, "-p", "LoadState", "--value"],
                                    capture_output=True, text=True, timeout=15)
            assert result.stdout.strip() == "not-found", "refusing to shadow installed unit " + unit
        self.lock_fd = os.open("/run/hytr.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for path in self.directories:
            path.mkdir(mode=0o755)
            self.created_dirs.append(path)

    def gateway_config(self, source):
        path = Path("/etc/sing-box/config.json")
        shutil.copy2(source, path)
        st = source.stat()
        os.chown(path, st.st_uid, st.st_gid)
        return path

    def start(self, unit, namespace, source, args, user=None, target_override=None, prepared_existing=False):
        target = target_override or self.executables[unit]
        if target in self.binaries:
            self.created_binaries.append(target)
        if prepared_existing:
            assert self.m.digest(target) == self.m.digest(source)
        else:
            assert not os.path.lexists(target)
            shutil.copy2(source, target)
            target.chmod(0o755)
        if unit == "trusttunnel.service" and not prepared_existing:
            _, _ = self.m.resolve(self.lock, "trusttunnel-server", self.arch)
            signature = self.bins.parent / "tt-server" / "trusttunnel_endpoint.sig"
            if self.lock["components"]["trusttunnel-server"]["verification"] == "sha256+gpg":
                shutil.copyfile(signature, target.with_name(target.name + ".sig"))
                target.with_name(target.name + ".sig").chmod(0o644)
            version = target.parent / "VERSION"
            version.write_text(self.lock["components"]["trusttunnel-server"]["tag"] + "\n")
            version.chmod(0o644)
        values = [str(target), *map(str, args)]
        assert all(not any(c.isspace() or c in '"\\' for c in value) for value in values)
        unit_path = Path("/etc/systemd/system") / unit
        self.created_units.append(unit)
        content = "[Unit]\nDescription=Disposable HYTR D2b CI fixture\n[Service]\n"
        content += "Type=exec\nNetworkNamespacePath=/run/netns/" + namespace + "\n"
        if user:
            content += "User=" + user + "\n"
        if prepared_existing:
            if unit == "hytr-transport.service":
                content += "AmbientCapabilities=CAP_NET_BIND_SERVICE\n"
            elif unit == "sing-box.service":
                content += "AmbientCapabilities=CAP_NET_ADMIN CAP_NET_BIND_SERVICE\n"
        content += "Environment=HYSTERIA_DISABLE_UPDATE_CHECK=1\n"
        content += "ExecStart=" + " ".join(values) + "\n"
        if unit == "trusttunnel-client.service":
            # The real unit uses Restart=always: TT can exit successfully
            # after an unsuccessful initial tunnel connection. A fixture
            # using on-failure strands both r1 and r2 when the outer link
            # reconnects after that exit. Read the actual shipped policy.
            template = (self.root / "config/systemd/trusttunnel-client.service.in").read_text()
            policy = [line for line in template.splitlines()
                      if line.startswith(("Restart=", "RestartSec="))]
            assert policy == ["Restart=always", "RestartSec=3"], policy
            content += "WorkingDirectory=" + str(target.parent) + "\n"
            content += "\n".join(policy) + "\n"
        else:
            content += "Restart=on-failure\nRestartSec=1\n"
        content += "[Install]\nWantedBy=multi-user.target\n"
        unit_path.write_text(content)
        unit_path.chmod(0o644)
        run("systemctl", "daemon-reload")
        run("systemctl", "start", unit)
        if unit == "hytr-transport.service":
            run("systemctl", "enable", unit)

    def cleanup(self):
        for unit in reversed(self.created_units):
            subprocess.run(["systemctl", "disable", "--now", unit], capture_output=True, timeout=30)
            (Path("/etc/systemd/system") / unit).unlink(missing_ok=True)
        if self.created_units:
            subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=30)
        for path in self.created_binaries:
            path.unlink(missing_ok=True)
        for path in reversed(self.created_dirs):
            shutil.rmtree(path)
        if self.lock_fd is not None:
            os.close(self.lock_fd)
            self.lock_fd = None

    def diagnostics(self):
        for unit in self.created_units:
            if unit == "trusttunnel-client.service":
                # Do not lose the startup failure beneath DNS cleanup lines.
                # This is a disposable synthetic lab, never production logs.
                subprocess.run(["journalctl", "-u", unit, "--since", self.started_at,
                                "--grep", "(?i)error|warn|failed|connect|deactivated|scheduled restart|started|stopped|main process exited",
                                "--no-pager", "-n", "180"], timeout=15)
                self.client_state("failure")
            else:
                subprocess.run(["journalctl", "-u", unit, "-n", "30", "--no-pager"], timeout=15)

    def client_state(self, label):
        unit = "trusttunnel-client.service"
        if unit not in self.created_units:
            return
        props = ("LoadState", "ActiveState", "SubState", "MainPID", "ExecStart",
                 "ExecMainCode", "ExecMainStatus", "Result", "Restart", "RestartUSec", "NRestarts")
        out = subprocess.check_output(["systemctl", "show", unit,
                                       *("-p" + p for p in props)], text=True, timeout=8)
        path = Path(self.m.CLIENT_CONFIG_PATH)
        config_hash = self.m.digest(path) if path.is_file() else "fixture-specific path"
        sockets = subprocess.run(["ip", "netns", "exec", "hytr-ci-gw", "ss", "-H", "-ltn",
                                  "sport = :1080"], capture_output=True, text=True, timeout=5)
        print("D3 client state", label, out.strip().replace("\n", " "),
              "config_sha256=" + config_hash, "SOCKS_listening=" + str(bool(sockets.stdout.strip())),
              flush=True)

    @staticmethod
    def hashes(paths):
        return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths if p.is_file()}

    def exercise(self, through, through6, private, upstream, udp, retry, marker, protected, legacy_migration=False, bootstrap=False):
        m, lock, role, mode, arch, svc = self.m, self.lock, self.role, self.mode, self.arch, self.services
        if mode == "direct-tt":
            assert bootstrap and role == "gateway"
            paths = [*protected, Path("/etc/sing-box/config.json")]
            before = self.hashes(paths)
            states = svc.capture(tuple(self.executables))
            assert all(v["active"] for v in states.values())
            pids = {u: m.service_snapshot(u)[1] for u in self.executables}
            def health():
                return (svc.verify_running() and all(subprocess.run(c,capture_output=True,timeout=12).stdout == marker
                        for c in (through, through6)) and subprocess.run(udp,capture_output=True,timeout=12).returncode == 0)
            assert health()
            assert not m.component_update(lock,role,mode,arch,services=svc,health=health)
            assert self.hashes(paths) == before and svc.capture(tuple(self.executables)) == states
            assert {u: m.service_snapshot(u)[1] for u in self.executables} == pids and health()
            print("PASS D3 actual Direct gateway bootstrap; official TT client, no transport, IPv4/IPv6 TCP+UDP and no-op",flush=True)
            return
        unit = "hytr-transport.service"
        binary = self.files["hysteria2"][0]
        old_digest = m.digest(binary)
        new_digest = m.resolve(lock, "hysteria2", arch)[1]["sha256"]
        assert (old_digest == new_digest) if bootstrap else (old_digest != new_digest)
        old_meta = (binary.stat().st_mode, binary.stat().st_uid, binary.stat().st_gid,
                    {n: os.getxattr(binary, n) for n in os.listxattr(binary)})
        protected = list(protected)
        if role == "gateway":
            protected.append(Path("/etc/sing-box/config.json"))
        if legacy_migration:
            assert role == "gateway"
            m.component_manager(lock, role, mode, arch, services=svc)
            assert svc.legacy_client_loaded()
            protected.extend((m.LEGACY_CLIENT_PATH, Path(m.CLIENT_CONFIG_PATH)))
        baseline = self.hashes(protected)
        initial = svc.capture(tuple(self.executables))
        assert initial[unit] == {"active": True, "enabled": True}
        assert all(s["active"] for s in initial.values())
        assert all(not s["enabled"] for u, s in initial.items() if u != unit)
        other_pids = {u: m.service_snapshot(u)[1] for u in initial if u != unit}

        ingress_pid = m.service_snapshot("sing-box.service")[1] if role == "gateway" else None

        def path_health(checks):
            nonlocal ingress_pid
            restarted = svc.take_transport_restart()
            ingress_restarted = False
            if role == "gateway":
                pid = m.service_snapshot("sing-box.service")[1]
                ingress_restarted = pid != ingress_pid and pid > 0
                ingress_pid = pid
            budget = (m.COMPONENT_LINK_CONVERGENCE if restarted else
                      FIXTURE_INGRESS_RECOVERY if ingress_restarted else FIXTURE_ORDINARY_HEALTH)
            start = time.monotonic()
            last_failure = None
            upstream_checked = False

            def check(command, expected, deadline):
                left = deadline - time.monotonic()
                if left <= 0:
                    return "deadline"
                try:
                    result = subprocess.run(command, capture_output=True, timeout=min(10, left))
                except subprocess.TimeoutExpired:
                    return "timeout"
                if result.returncode:
                    return "exit=%d" % result.returncode
                if expected is not None and result.stdout != expected:
                    return "unexpected response"
                return None

            def report_failure(stage, failure, deadline):
                nonlocal last_failure, upstream_checked
                key = (stage, failure)
                if key != last_failure:
                    print("D2b health probe", role, stage, failure,
                          "elapsed=%.2f" % (time.monotonic() - start),
                          "budget=%d" % budget, flush=True)
                    last_failure = key
                if ingress_restarted and not upstream_checked and stage.startswith("ingress"):
                    # Diagnostic only. Prove the private TT/SOCKS path separately
                    # from the persistent ingress sessions. Never substitute this
                    # check for the required IPv4/IPv6/UDP end-to-end checks.
                    upstream_checked = True
                    failure = check(upstream, marker, deadline)
                    print("D2b ingress diagnostic direct TT SOCKS",
                          "healthy" if failure is None else failure,
                          "elapsed=%.2f" % (time.monotonic() - start), flush=True)

            def probe(remaining):
                deadline = time.monotonic() + remaining
                if not svc.verify_running(deadline=deadline):
                    report_failure("running identity", "not verified", deadline)
                    return False
                for stage, command, expected in checks:
                    failure = check(command, expected, deadline)
                    if failure is not None:
                        report_failure(stage, failure, deadline)
                        return False
                return True

            ok = m.component_wait_health(probe, budget)
            elapsed = time.monotonic() - start
            if restarted:
                print("D2b real transport convergence", role, "healthy" if ok else "FAILED",
                      "seconds=%.2f" % elapsed, flush=True)
            if ingress_restarted:
                print("D2b persistent ingress convergence", role, "healthy" if ok else "FAILED",
                      "seconds=%.2f" % elapsed, "budget=%d" % budget,
                      "old-30s-boundary=%s" % ("exceeded" if elapsed > 30 else "within"),
                      flush=True)
            if not ok:
                print("D2b health deadline exhausted", role, "last=%r" % (last_failure,),
                      "seconds=%.2f" % elapsed, flush=True)
            return ok

        def health():
            return path_health((("ingress IPv4 TCP", through, marker),
                                ("ingress IPv6 TCP", through6, marker),
                                ("ingress UDP", udp, None)))

        def update(**kw):
            return m.component_update(lock, role, mode, arch, "hysteria2", services=svc,
                                      health=kw.pop("health", health), **kw)

        assert health()
        if bootstrap:
            pids = {u: m.service_snapshot(u)[1] for u in self.executables}
            assert not m.component_update(lock, role, mode, arch, services=svc, health=health)
            assert self.hashes(protected) == baseline and svc.capture(tuple(self.executables)) == initial and health()
            assert {u: m.service_snapshot(u)[1] for u in self.executables} == pids
            print("PASS D3 actual clean paired bootstrap", role, "all services active; approved no-op, full TCP/IPv4+IPv6/UDP", flush=True)
            return
        if legacy_migration:
            self.exercise_legacy(health, protected, baseline, initial)
            return
        # Real interruption after the durable on-disk replacement, before
        # service activation. Recovery must not require network downloads.
        if role == "gateway":
            before_recovery_pids = {u: m.service_snapshot(u)[1] for u in self.executables}
            def fault(phase, key=None):
                if phase == "after-replace" and key == "hysteria2":
                    os.kill(os.getpid(), signal.SIGKILL)
            pid = os.fork()
            if pid == 0:
                try:
                    update(fault=fault)
                finally:
                    os._exit(10)
            _, status = os.waitpid(pid, 0)
            assert os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGKILL
            assert m.digest(binary) == new_digest
            manager = m.component_manager(lock, role, mode, arch, services=svc, health=health)
            assert manager.recover()
            assert m.digest(binary) == old_digest and health()
            assert manager._index()["pending"] is None
            assert {u: m.service_snapshot(u)[1] for u in self.executables} == before_recovery_pids
            print("PASS D2b real service interrupted before activation; offline recovery, all PIDs preserved and full network", flush=True)

        calls = 0
        def fail_post_activation():
            nonlocal calls
            calls += 1
            ok = health()
            return ok and calls != 2
        try:
            update(health=fail_post_activation)
            raise AssertionError("post-activation failure unexpectedly accepted")
        except m.ComponentTransactionError as exc:
            assert "previous state restored" in str(exc), str(exc)
        assert calls == 3 and m.digest(binary) == old_digest
        assert svc.capture(tuple(self.executables)) == initial and health()
        assert self.hashes(protected) == baseline
        assert old_meta == (binary.stat().st_mode, binary.stat().st_uid, binary.stat().st_gid,
                            {n: os.getxattr(binary,n) for n in os.listxattr(binary)})
        print("PASS D2b real systemd " + role + " health-rejection rollback; TCP/UDP IPv4/IPv6", flush=True)
        pid = m.service_snapshot(unit)[1]
        assert update()
        assert m.digest(binary) == new_digest and m.service_snapshot(unit)[1] != pid and health()
        assert svc.capture(tuple(self.executables)) == initial
        assert {u: m.service_snapshot(u)[1] for u in other_pids} == other_pids
        assert self.hashes(protected) == baseline
        assert old_meta == (binary.stat().st_mode, binary.stat().st_uid, binary.stat().st_gid,
                            {n: os.getxattr(binary,n) for n in os.listxattr(binary)})
        pid = m.service_snapshot(unit)[1]
        assert not update() and m.service_snapshot(unit)[1] == pid
        assert health()
        print("PASS D2b real systemd " + role + " official prior -> approved binary, no-op, untouched credentials/certs/config/pairing", flush=True)

        # The emergency snapshot of upstream Hysteria is not a permitted
        # explicit rollback target under the frozen approved lock.
        manager = m.component_manager(lock, role, mode, arch, services=svc, health=health)
        accepted = manager._index()
        try:
            m.component_explicit_rollback(lock, role, mode, arch, services=svc, health=health)
            raise AssertionError("unapproved historical rollback unexpectedly accepted")
        except m.ComponentTransactionError as exc:
            assert "not authorized" in str(exc), str(exc)
        assert manager._index() == accepted and m.digest(binary) == new_digest
        assert m.service_snapshot(unit)[1] == pid and health()
        assert list((m.COMPONENT_JOURNAL.parent / "component-staging").iterdir()) == []
        print("PASS D2b explicit rollback rejects non-approved emergency snapshot", flush=True)

        if role == "gateway":
            # Exercise multi-component commit through the same manager. Both
            # primary binaries keep their approved content but need a real
            # atomic mode correction and restart; the transport must not restart.
            pids = {u: m.service_snapshot(u)[1] for u in self.executables}
            for name in ("hytr-client", "sing-box"):
                path = self.files[name][0]
                path.chmod(0o700)
                st = path.stat()
                print("D2b primary metadata", name, "mode=%04o" % (st.st_mode & 0o777),
                      "uid=%d gid=%d" % (st.st_uid, st.st_gid),
                      "xattrs=" + ",".join(sorted(os.listxattr(path))), flush=True)
            assert m.component_update(lock, role, mode, arch, services=svc, health=health)
            assert m.service_snapshot(unit)[1] == pids[unit]
            for u in ("trusttunnel-client.service", "sing-box.service"):
                assert m.service_snapshot(u)[1] != pids[u]
            assert all(self.files[n][0].stat().st_mode & 0o777 == 0o755
                       for n in ("hytr-client", "sing-box"))
            assert svc.capture(tuple(self.executables)) == initial and health()
            assert self.hashes(protected) == baseline
            print("PASS D2b real multi-component gateway commit; only affected primary units restarted", flush=True)
            # The shipped disable leaves the interserver transport running.
            # Test this legitimate mixed lifecycle with a real private TLS
            # request through the remaining link, not an external exit probe.
            run("systemctl", "stop", "sing-box.service", "trusttunnel-client.service")
            stopped = svc.capture(tuple(self.executables))
            assert stopped[unit]["active"] and not stopped["sing-box.service"]["active"]
            assert not stopped["trusttunnel-client.service"]["active"]
            binary.chmod(0o700)
            def link_only_health():
                return path_health((("private TLS", private, marker),))
            assert update(health=link_only_health)
            assert svc.capture(tuple(self.executables)) == stopped and link_only_health()
            assert binary.stat().st_mode & 0o777 == 0o755
            assert self.hashes(protected) == baseline
            print("PASS D2b real disabled gateway preserved; active link updated, private TLS healthy", flush=True)

    def exercise_legacy(self, health, protected, baseline, initial):
        """Actual r1/1.14.6/official transport -> approved generation.
        Verify interrupted commit, failed activation, successful migration,
        no-op and refusal to authorize historical explicit rollback.
        """
        m, lock, role, mode, arch, svc = self.m, self.lock, self.role, self.mode, self.arch, self.services
        def manager():
            return m.component_manager(lock, role, mode, arch, services=svc, health=health)
        def update(**kw):
            return m.component_update(lock, role, mode, arch, services=svc,
                                      health=kw.pop("health", health), **kw)
        def pids():
            return {u: m.service_snapshot(u)[1] for u in self.executables}
        keys = ("hytr-client-unit", "sing-box", "hysteria2")
        before = {k: manager()._metadata(self.files[k][0]) for k in keys}
        unit_path = self.files["hytr-client-unit"][0]
        old_unit = unit_path.read_bytes()
        assert b"Restart=always\nRestartSec=3\n" in old_unit
        self.client_state("historical pre-state")
        new_client = self.files["hytr-client"][0]
        assert not new_client.exists()
        def restored():
            assert not new_client.exists() and svc.legacy_client_loaded()
            assert all(manager()._metadata(self.files[k][0]) == before[k] for k in keys)
            assert self.hashes(protected) == baseline and svc.capture(tuple(self.executables)) == initial
            assert manager()._index()["pending"] is None and health()
        original = pids()
        def fault(phase, key=None):
            if phase == "after-replace" and key == "hytr-client-unit":
                os.kill(os.getpid(), signal.SIGKILL)
        pid = os.fork()
        if pid == 0:
            try:
                update(fault=fault)
            finally:
                os._exit(10)
        _, status = os.waitpid(pid, 0)
        assert os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGKILL
        assert new_client.exists() and manager()._index()["pending"] is not None
        assert manager().recover()
        restored()
        assert pids() == original
        self.client_state("interruption recovered")
        print("PASS D3 actual r1 unit migration interrupted before activation; no restart", flush=True)
        calls = 0
        def reject():
            nonlocal calls
            calls += 1
            self.client_state("legacy health phase %d before" % calls)
            ok = health()
            self.client_state("legacy health phase %d after" % calls)
            return ok and calls != 2
        try:
            update(health=reject)
            raise AssertionError("legacy activation unexpectedly accepted")
        except m.ComponentTransactionError as exc:
            assert "previous state restored" in str(exc), str(exc)
        assert calls == 3
        restored()
        self.client_state("rollback verified")
        print("PASS D3 actual r1/1.14.6 migration failed health; prior unit, bytes, metadata and network restored", flush=True)
        previous = pids()
        assert update()
        assert not svc.legacy_client_loaded()
        assert unit_path.read_bytes() == old_unit.replace(str(m.LEGACY_CLIENT_PATH).encode(), str(new_client).encode(), 1)
        for key, source in (("hytr-client", "trusttunnel_client-hytr"), ("sing-box", "sing-box"), ("hysteria2", "hysteria")):
            assert m.digest(self.files[key][0]) == m.digest(self.bins / source)
        assert all(pids()[u] != previous[u] for u in previous)
        assert self.hashes(protected) == baseline and svc.capture(tuple(self.executables)) == initial and health()
        after = pids()
        assert not update() and pids() == after
        accepted = manager()._index()
        try:
            m.component_explicit_rollback(lock, role, mode, arch, services=svc, health=health)
            raise AssertionError("historical generation unexpectedly authorized")
        except m.ComponentTransactionError:
            pass
        assert manager()._index() == accepted and pids() == after and health()
        assert not list((m.COMPONENT_JOURNAL.parent / "component-staging").iterdir())
        self.client_state("approved generation verified")
        print("PASS D3 actual r1/1.14.6 -> approved r2/1.14.12; exact unit transition, IPv4/IPv6 TCP+UDP, no-op, historical rollback refused", flush=True)

    def bootstrap_before_start(self):
        m, lock, role, mode, arch = self.m, self.lock, self.role, self.mode, self.arch
        svc = m.SystemdComponentServices(self.executables, bootstrap=True)
        self.services = svc
        for path in self.binaries:
            self.created_binaries.append(path)
        # No service can be activated by preparing component bytes.
        def unexpected_health():
            raise AssertionError("all-absent bootstrap must not claim network health")
        def manager():
            return m.component_manager(lock, role, mode, arch, services=svc,
                                       health=unexpected_health, bootstrap=True)
        def update(**kw):
            return m.component_update(lock, role, mode, arch, services=svc,
                                      health=unexpected_health, bootstrap=True, **kw)
        absent = {u: {"active": False, "enabled": False} for u in self.executables}
        assert svc.capture(tuple(self.executables)) == absent
        assert all(not path.exists() for path, *_ in self.files.values())
        def fault(phase, key=None):
            if phase == "after-replace":
                os.kill(os.getpid(), signal.SIGKILL)
        pid = os.fork()
        if pid == 0:
            try:
                update(fault=fault)
            finally:
                os._exit(10)
        _, status = os.waitpid(pid, 0)
        assert os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGKILL
        assert manager()._index()["pending"] is not None
        assert manager().recover()
        assert all(not path.exists() for path, *_ in self.files.values())
        assert svc.capture(tuple(self.executables)) == absent
        assert update()
        assert svc.capture(tuple(self.executables)) == absent
        assert manager()._index()["pending"] is None
        assert not list((m.COMPONENT_JOURNAL.parent / "component-staging").iterdir())
        # Exercise the actual shell gate used by gw_stage before the first
        # primary unit exists. No mock of systemctl or executable identity.
        if role == "gateway" and mode != "direct-tt":
            script = 'source <(sed "$d" "$1"); CFG[LINK_MODE]="$2"; hytr_client_prepare'
            # sed removes only the final main entry; protect the literal $d.
            script = script.replace('sed "$d"', "sed '$d'")
            subprocess.run(["bash","-c",script,"fixture",str(m.__file__),mode],check=True,timeout=30)
        print("PASS D3 real absent-unit bootstrap", role, "SIGKILL before first unit, recovered and resumed without activation", flush=True)

    def bootstrap_partial(self):
        m, lock, role, mode, arch, svc = self.m, self.lock, self.role, self.mode, self.arch, self.services
        unit = "hytr-transport.service"
        states = svc.capture(tuple(self.executables))
        assert states[unit] == {"active": True, "enabled": True}
        assert all(not v["active"] and not v["enabled"] for u, v in states.items() if u != unit)
        pid = m.service_snapshot(unit)[1]
        # At first pairing only local transport identity is observable. The
        # subsequent real peer+primary data-path test is the end-to-end gate.
        def partial():
            return m.component_wait_health(lambda left: svc.verify_running(time.monotonic() + left), 30)
        assert not m.component_update(lock, role, mode, arch, services=svc, health=partial, bootstrap=True)
        assert svc.capture(tuple(self.executables)) == states
        assert m.service_snapshot(unit)[1] == pid
        print("PASS D3 real partial pairing", role, "active transport preserved, primary units absent", flush=True)
