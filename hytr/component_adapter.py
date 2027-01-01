"""Approved live component adapter. The canonical shell holds /run/hytr.lock.

D2 transaction semantics remain unchanged. D3 exposes the existing manager
and narrowly normalizes historical derived VERSION metadata before snapshot.
Production paths are fixed; Python-only fixture injection is not a CLI option.
"""
import contextlib
import fcntl
import platform
import signal
import sys
import time

COMPONENT_JOURNAL = Path("/var/lib/tt/component-transactions")
COMPONENT_INSTALLER = Path("/usr/local/sbin/hytr")
COMPONENT_CONF = Path("/etc/tt/tt.conf")
COMPONENT_LOCK = Path("/run/hytr.lock")
# Existing link UDP session timeout 120s plus WireGuard keepalive 25s
# and a small scheduling margin. Actual CI reconnect was observed at ~60s.
# This is a synchronous acceptance deadline after an actual restart only.
COMPONENT_LINK_CONVERGENCE = 150
# Historical upstream 2.14.0, already exercised in both upgrade orders by CI.
# This is a prior-state authorization, NEVER an install source or rollback target.
LEGACY_HY_MANIFEST_URL = "https://github.com/HyNetworks/hysteria/releases/download/app%2Fv2.14.0/hashes.txt"
LEGACY_HY_MANIFEST_SHA = "ab844879a3323b948c2fcd338c4d06a888255e44963b985ac98cd4b32e8a5627"
# Frozen historical v0.3.0 source 4a225ddecfd5f21aa130388a6be6dda6c5dfc6ee:
# hytr/client-checksums.txt and src/lib/gateway.sh. Prior state only.
LEGACY_CLIENT_PATH = Path("/opt/trusttunnel_client/trusttunnel_client-hytr-1.3.0-r1")
LEGACY_CLIENT_SHA = {
    "linux-x86_64": "8a1c256d70264d64e6cc37b56db0a3fba21c197f5bc6cf4916da775c582001c7",
    "linux-aarch64": "f420e49865be094bec3b8a1effa3c4f697d6512f8e73a9e6a9e8fcd44c5d8b33",
}
LEGACY_SB_SHA = {
    "linux-x86_64": "273e16c1c7881bee94d71e2e38f5bbb5e14971995fd8dd4e145394bf6d23311b",
    "linux-aarch64": "7c38264607307de3d2d715f231833b329d84720da4cfd820400ff7ec7ca0d5ea",
}
CLIENT_UNIT = "trusttunnel-client.service"
CLIENT_UNIT_PATH = Path("/etc/systemd/system") / CLIENT_UNIT
CLIENT_CONFIG_PATH = "/opt/trusttunnel_client/trusttunnel_client.toml"


# Prior state only, from v0.4.6 and the verified 52348928368 native kits.
PRIOR_LOCK = "26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53"
PRIOR_LOCK_047 = "eee801942a8440135ac05f20d46988b68d55726dda0153b79ef2aeb9bd142a2a"
# Original signed server: exact v0.4.7 asset, for migration/rollback only.
ORIGINAL_TT_SERVER = {'assets': {'linux-aarch64': {'executable_sha256': 'f089cbc3a16600a5d04431b0baaae8d603b41ccd13952da9a52366e4bd603ae9', 'name': 'trusttunnel-v1.3.1-linux-aarch64.tar.gz', 'sha256': 'b82795893d50ea1ffe92fe5712d14282a024e87ee968cca25afdc4cb0aae6238', 'url': 'https://github.com/TrustTunnel/TrustTunnel/releases/download/v1.3.1/trusttunnel-v1.3.1-linux-aarch64.tar.gz'}, 'linux-x86_64': {'executable_sha256': '70e0349a55d977f6df8b14e476f8897aa2c1d8d5d441c3cba14f2039b8e35767', 'name': 'trusttunnel-v1.3.1-linux-x86_64.tar.gz', 'sha256': '29fd330eafab37eb8ab668dcbd57aa8f99b46e26b268e5dc9b416a483fadca97', 'url': 'https://github.com/TrustTunnel/TrustTunnel/releases/download/v1.3.1/trusttunnel-v1.3.1-linux-x86_64.tar.gz'}}, 'binary': 'trusttunnel_endpoint', 'evidence': 'https://github.com/fLex0id/HyTr/actions/runs/48844387525', 'format': 'tar.gz', 'gpg_fingerprint': '28645AC9776EC4C00BCE2AFC0FE641E7235E2EC6', 'gpg_key': 'src/keys/adguard-trusttunnel.asc', 'kind': 'official', 'release_repo': 'TrustTunnel/TrustTunnel', 'role_modes': {'server': ['direct-tt', 'direct-hy2', 'reverse-hy2']}, 'runtime_version': '1.3.1', 'source_commit': '113cdc89559b9d2698e1477b3d0af89e95c0b7cf', 'source_repo': 'TrustTunnel/TrustTunnel', 'tag': 'v1.3.1', 'verification': 'sha256+gpg', 'version': '1.3.1', 'version_arg': '--version'}

def original_server_digest(arch):
    return ORIGINAL_TT_SERVER["assets"][platform_of(arch)]["executable_sha256"]

PRIOR_ELF = {
    "linux-x86_64": {
        "hysteria2": "8e525e23ef6edbb94a282577f9f00025e0b52c1daadbdbf9d207bfaa8acb128e",
        "sing-box": "f2cee371635fc99156d6c86258d9edad03caa36091f62c96eef9817aa7aad48c",
    },
    "linux-aarch64": {
        "hysteria2": "c484b682f3b1cc88241b30247ade4026a5431cf6f5d4644d7cc3200d6d36a045",
        "sing-box": "32d94b9b72efc4b0427992f0f0f3ed8be5cecfb969edc07e6e1e2370f16362f2",
    },
}


def component_accepted(manager, lock, role, mode, arch, *, preapply=False):
    """Only accepted v0.4.6 evidence may cross the lock boundary.
    Pending records, recovery, new writes and rollback reads stay current-only.
    """
    generation = manager._index()["accepted"]
    if generation is None:
        return None
    _, record = manager._record(generation, accepted=True)
    historical = record["lock_sha256"] in (PRIOR_LOCK, PRIOR_LOCK_047)
    if historical or preapply:
        expected = {n: executable_digest(*resolve(lock, n, arch))
                    for n in selected_components(lock, role, mode, arch)}
        prior = dict(PRIOR_ELF[platform_of(arch)] if record["lock_sha256"] != PRIOR_LOCK_047 else {})
        if "trusttunnel-server" in expected:
            prior["trusttunnel-server"] = original_server_digest(arch)
        # A transaction may describe only a delta. Authenticate the other
        # executable dependencies too, before role_apply can execute them.
        live = {}
        for entry in record["entries"]:
            key = entry["key"]
            if historical and key in expected:
                tx_require(entry["new"]["sha256"] == prior.get(key, expected[key]),
                           "unapproved prior component: " + key)
            if historical or key in expected:
                path = manager.manifest[key][0]
                manager._dir(path.parent)
                live[key] = manager._metadata(path, missing=True) if entry["new"] is None else manager._metadata(path)
                tx_require(manager._matches(live[key], entry["new"], timestamp=False),
                           "accepted generation drift: " + key)
        for key in expected:
            if key not in live:
                path = manager.manifest[key][0]
                manager._dir(path.parent)
                live[key] = manager._metadata(path)
            meta = live[key]
            allowed = {prior.get(key, expected[key])}
            if not historical:  # current lock can also hold an explicit rollback
                allowed.add(expected[key])
            tx_require(meta["sha256"] in allowed
                       and (meta["uid"], meta["gid"], meta["mode"]) == (0, 0, 0o755),
                       "unapproved component dependency: " + key)
    return record


def component_role_manifest(lock, role, mode, arch):
    names = selected_components(lock, role, mode, arch)
    files, executables = {}, {}
    for name in names:
        component, _ = resolve(lock, name, arch)
        path, unit = component_path(name, component), service_for(name)
        files[name] = (path, 0o755, 0, 0, unit)
        executables[unit] = path
        if component["verification"] == "sha256+gpg" or name == "trusttunnel-server":
            files[name + "-sig"] = (path.with_name(path.name + ".sig"), 0o644, 0, 0, None)
            files[name + "-version"] = (path.parent / "VERSION", 0o644, 0, 0, None)
    # The versioned r1 -> r2 ExecStart transition is a managed journal
    # member, not an independent configuration rewrite. Keep this key in
    # subsequent manifests so retained generations remain recoverable.
    if "hytr-client" in names:
        files["hytr-client-unit"] = (CLIENT_UNIT_PATH, 0o644, 0, 0, CLIENT_UNIT)
    order = ("hytr-transport.service", "trusttunnel.service", "trusttunnel-client.service", "sing-box.service")
    return files, {unit: executables[unit] for unit in order if unit in executables}


def component_lifecycle(states):
    active = {unit: state["active"] for unit, state in states.items()}
    primary = [value for unit, value in active.items() if unit != "hytr-transport.service"]
    tx_require(len(set(primary)) <= 1, "partial primary role service state")
    tx_require(not any(primary) or active.get("hytr-transport.service", True),
               "active primary role requires active interserver transport")


def component_systemctl(*args, capture=False, timeout=90):
    return subprocess.run(["systemctl", *args], check=True, timeout=timeout,
                          text=True, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                          stderr=subprocess.PIPE).stdout


def component_wait_health(probe, seconds, clock=time.monotonic, pause=time.sleep):
    """Bounded synchronous convergence; no service or network repair actions.

    probe receives remaining seconds and must perform a real health check,
    not merely a status/version check. It may return False for a transient
    failure. The deadline is never extended by successive failures.
    """
    deadline = clock() + seconds
    while True:
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        if probe(remaining):
            return clock() <= deadline
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        pause(min(2.0, remaining))


class SystemdComponentServices:
    """Managed units; installation may explicitly admit not-yet-created units.

    Never creates a unit, changes its command, or starts an absent service.
    """
    def __init__(self, executables, bootstrap=False):
        self.executables = dict(executables)
        self.bootstrap = bootstrap
        self.legacy_client = None
        self._loaded_exec = {}
        self._health_states = None
        self._transport_restarted = False

    def restart(self, unit):
        if unit == "hytr-transport.service":
            self._transport_restarted = True
        component_systemctl("restart", unit)

    def take_transport_restart(self):
        value = self._transport_restarted
        self._transport_restarted = False
        return value

    def state(self, unit, recovery=False, deadline=None):
        tx_require(unit in self.executables, "unmanaged unit")
        properties = ("LoadState", "ActiveState", "UnitFileState", "MainPID", "FragmentPath", "ExecStart")
        try:
            raw = component_systemctl("show", unit, *("--property=" + p for p in properties),
                                      capture=True, timeout=component_remaining(deadline, 15))
        except subprocess.CalledProcessError as exc:
            if not self.bootstrap or not exc.stdout:
                raise
            raw = exc.stdout
            tx_require("LoadState=not-found" in raw.splitlines(), "unit query failed: " + unit)
        value = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
        # Actual systemd omits ExecStart entirely for LoadState=not-found.
        # Only that explicit clean bootstrap state may omit the property.
        tx_require(set(properties) - {"ExecStart"} <= set(value), "incomplete unit state: " + unit)
        if self.bootstrap and value["LoadState"] == "not-found":
            tx_require(value["ActiveState"] == "inactive" and value["MainPID"] == "0"
                       and value["UnitFileState"] in ("", "not-found")
                       and not value["FragmentPath"] and not value.get("ExecStart", "")
                       and not os.path.lexists("/etc/systemd/system/" + unit),
                       "not a clean absent managed unit: " + unit)
            self._loaded_exec.pop(unit, None)
            return {"active": False, "enabled": False}, "not-found"
        tx_require(set(properties) <= set(value) and value["LoadState"] == "loaded",
                   "unit not loaded or incomplete: " + unit)
        tx_require(value["FragmentPath"] == "/etc/systemd/system/" + unit,
                   "unit outside managed systemd directory: " + unit)
        paths = re.findall(r"(?:\{|;)\s*path=([^;]+?)\s*;", value["ExecStart"])
        allowed = [str(self.executables[unit])]
        if unit == CLIENT_UNIT and self.legacy_client is not None:
            allowed.append(str(self.legacy_client[0]))
        tx_require(len(paths) == 1 and paths[0] in allowed, "unexpected ExecStart: " + unit)
        self._loaded_exec[unit] = Path(paths[0])
        tx_require(value["UnitFileState"] in ("enabled", "disabled"), "ambiguous unit enable state: " + unit)
        active = value["ActiveState"]
        pid = int(value["MainPID"])
        tx_require(active in (("active", "inactive", "failed", "activating", "deactivating")
                              if recovery else ("active", "inactive")), "ambiguous unit activity: " + unit)
        tx_require(pid >= 0 and ((active == "active" and pid > 0)
                   or (active in ("inactive", "failed") and pid == 0)
                   or (recovery and active in ("activating", "deactivating"))), "inconsistent unit PID: " + unit)
        return {"active": active == "active", "enabled": value["UnitFileState"] == "enabled"}, active

    def capture(self, units):
        states = {unit: self.state(unit)[0] for unit in units}
        # The kernel checks this exact lifecycle against the saved generation
        # before invoking health. Do not silently accept a formerly active
        # client which exited successfully during the health window.
        self._health_states = states
        return states

    def legacy_client_loaded(self):
        if self.legacy_client is None or CLIENT_UNIT not in self.executables:
            return False
        self.state(CLIENT_UNIT)
        return self._loaded_exec.get(CLIENT_UNIT) == self.legacy_client[0]

    def _sync_legacy_client_unit(self, changed):
        # The kernel has already atomically committed/restored the unit file.
        # Reload PID1 only for the actual versioned path transition, never
        # merely because another service was updated or recovery was requested.
        if self.legacy_client is None or CLIENT_UNIT not in changed:
            return
        if not os.path.lexists(CLIENT_UNIT_PATH) and self.bootstrap:
            tx_require(self.state(CLIENT_UNIT, recovery=True)[1] == "not-found",
                       "missing existing managed client unit")
            return
        with os.fdopen(os.open(CLIENT_UNIT_PATH, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            st = os.fstat(stream.fileno())
            tx_require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1
                       and not st.st_mode & 0o7022 and st.st_size <= 65536,
                       "unsafe managed client unit")
            raw = stream.read(65537)
            tx_require(DurableComponentTransaction._stable(st)
                       == DurableComponentTransaction._stable(os.fstat(stream.fileno()))
                       == DurableComponentTransaction._stable(CLIENT_UNIT_PATH.lstat()),
                       "managed unit changed during read")
        paths = re.findall(rb"(?m)^ExecStart=([^\s]+)(?:[ \t]|$)", raw)
        tx_require(len(paths) == 1, "ambiguous managed client unit command")
        desired = Path(os.fsdecode(paths[0]))
        tx_require(desired in (self.legacy_client[0], self.executables[CLIENT_UNIT]),
                   "unexpected managed client unit destination")
        self.state(CLIENT_UNIT, recovery=True)
        if self._loaded_exec.get(CLIENT_UNIT) != desired:
            component_systemctl("daemon-reload")
            self.state(CLIENT_UNIT, recovery=True)
            tx_require(self._loaded_exec.get(CLIENT_UNIT) == desired,
                       "managed client unit reload did not apply")

    def activate(self, changed, saved):
        self._sync_legacy_client_unit(changed)
        for unit in changed:
            if saved[unit]["active"]:
                self.restart(unit)

    def restore(self, changed, saved):
        # Validate all units before changing any lifecycle state. A failed
        # component restart may leave a failed unit; this is recoverable.
        self._sync_legacy_client_unit(changed)
        current = {unit: self.state(unit, recovery=True) for unit in saved}
        for unit in reversed(tuple(saved)):
            state, activity = current[unit]
            if not saved[unit]["active"] and activity not in ("inactive", "not-found"):
                component_systemctl("stop", unit)
                if self.state(unit, recovery=True)[1] == "failed":
                    component_systemctl("reset-failed", unit)
        for unit in saved:
            state, _ = current[unit]
            if state["enabled"] != saved[unit]["enabled"]:
                component_systemctl("enable" if saved[unit]["enabled"] else "disable", unit)
        for unit in saved:
            if not saved[unit]["active"]:
                continue
            active, activity = current[unit][0]["active"], current[unit][1]
            if active and unit not in changed:
                continue
            # A crash before activation leaves the original executable running.
            # Restoring its original bytes on disk does not require restarting
            # that process (especially an otherwise healthy paired transport).
            if active and self.running_matches_disk(unit):
                continue
            if activity in ("failed", "activating", "deactivating"):
                component_systemctl("stop", unit)
                component_systemctl("reset-failed", unit)
            self.restart(unit)

    def running_matches_disk(self, unit, disk=None, deadline=None):
        path = self._loaded_exec.get(unit, self.executables[unit])
        disk = disk if disk is not None else disk_identity(path, deadline=deadline)
        if disk["state"] != "present":
            return False
        if unit == CLIENT_UNIT and self.legacy_client is not None and path == self.legacy_client[0]:
            if disk["sha256"] != self.legacy_client[1]:
                return False
        running = running_identity(unit, deadline=deadline)
        return (running["state"] == "running" and running.get("service_state") == "active"
                and running["sha256"] == disk["sha256"])

    def verify_running(self, deadline=None):
        try:
            for unit, path in self.executables.items():
                # During the already-bounded health check, systemd's existing
                # Restart=always policy may put TT into auto-restart. That is
                # a negative observation, not an accepted stopped service or
                # an unsafe identity exception. Strict capture remains intact.
                state, activity = self.state(unit, recovery=True, deadline=deadline)
                if activity not in ("active", "inactive", "not-found"):
                    return False
                if self._health_states is not None and state != self._health_states.get(unit):
                    return False
                path = self._loaded_exec.get(unit, path)
                disk = disk_identity(path, deadline=deadline)
                if self.bootstrap and activity == "not-found" and disk["state"] == "missing":
                    continue
                if disk["state"] != "present":
                    return False
                if unit == CLIENT_UNIT and self.legacy_client is not None and path == self.legacy_client[0]:
                    if disk["sha256"] != self.legacy_client[1]:
                        return False
                if state["active"] and not self.running_matches_disk(unit, disk, deadline):
                    return False
            component_remaining(deadline)
            return True
        except (TimeoutError, subprocess.TimeoutExpired):
            return False


def component_new_attrs(path):
    # Existing labels are preserved exactly by the kernel. A missing sidecar
    # requires the target pathname's policy, not the staging directory label.
    if not Path("/sys/fs/selinux/enforce").exists():
        return None
    context = subprocess.check_output(["matchpathcon", "-n", str(path)], text=True, timeout=10).strip()
    tx_require(context.count(":") >= 2 and "\n" not in context, "no SELinux context for new file")
    # Retain historical initial bin_t label for TT executables in Enforcing.
    # Existing labels are always retained byte-for-byte by the kernel.
    if (Path("/sys/fs/selinux/enforce").read_text().strip() == "1"
            and path.parent in (Path("/opt/trusttunnel"), Path("/opt/trusttunnel_client"))
            and (path.name in ("trusttunnel_endpoint", "trusttunnel_client")
                 or path.name.startswith("trusttunnel_client-hytr-")) and not path.name.endswith(".sig")):
        fields = context.split(":", 3)
        fields[2] = "bin_t"
        context = ":".join(fields)
    return {"security.selinux": base64.b64encode(context.encode() + b"\0").decode()}


def component_require_lock():
    tx_require(os.geteuid() == 0, "root required")
    fd = os.fstat(9)
    path = COMPONENT_LOCK.lstat()
    tx_require(stat.S_ISREG(path.st_mode) and path.st_uid == 0 and path.st_nlink == 1
               and not path.st_mode & 0o022 and (fd.st_dev, fd.st_ino) == (path.st_dev, path.st_ino),
               "expected existing global HYTR lock on fd 9")
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)


def component_installed_scope(role, mode):
    tx_require(disk_identity(COMPONENT_INSTALLER)["state"] == "present", "unsafe installed HYTR manager")
    fd = os.open(COMPONENT_CONF, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        tx_require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1
                   and not st.st_mode & 0o022 and st.st_size <= 1024 * 1024, "unsafe HYTR config")
        text = stream.read(1024 * 1024 + 1).decode("utf-8")
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("EDITION", "ROLE", "LINK_MODE", "HYTR_KEEP_SB"):
            tx_require(key not in values, "duplicate HYTR role config")
            values[key] = value.strip('"')
    tx_require(values.get("EDITION") == "hytr" and values.get("ROLE") == role
               and values.get("LINK_MODE", "direct-tt") == mode, "installed role/mode mismatch")
    if role == "gateway" and values.get("HYTR_KEEP_SB") == "1":
        lock = approved_lock(base64.b64decode(EMBEDDED_LOCK, validate=True), EMBEDDED_LOCK_SHA256)
        c, asset = resolve(lock, "sing-box", platform.machine())
        path = component_path("sing-box", c)
        st = path.lstat()
        tx_require(stat.S_ISREG(st.st_mode)
                   and (st.st_uid, st.st_gid, st.st_nlink, stat.S_IMODE(st.st_mode)) == (0, 0, 1, 0o755)
                   and digest(path) == executable_digest(c, asset),
                   "external sing-box requires administrator update")


def component_role_health(role, mode, services):
    # Use the existing role/link checks, never substitute a version smoke for
    # network health. An intentionally disabled primary with an active link
    # gets the link check only, not a forced startup or a gateway exit probe.
    code = r'''
set -uo pipefail
source <(sed '$d' /usr/local/sbin/hytr)
conf_load
[[ $(role) == "$1" && $(cf LINK_MODE direct-tt) == "$2" ]] || exit 1
if hytr_is_link && systemctl is-active --quiet hytr-transport; then
  hytr_link_check || exit 1
fi
if [[ $1 == server ]]; then
  if systemctl is-active --quiet trusttunnel; then srv_health || exit 1; fi
else
  HY_TUNNEL_OPTIONAL=0
  if systemctl is-active --quiet sing-box; then gw_health || exit 1; fi
fi
exit 0
'''
    def probe(remaining):
        deadline = time.monotonic() + remaining
        # The shell and its descendants (curl, systemctl, sleeps) share the
        # same deadline with subsequent executable identity verification.
        # Kill only this private check process group on timeout, not services.
        with subprocess.Popen(["bash", "-c", code, "hytr-component-health", role, mode],
                              start_new_session=True, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as child:
            try:
                status = child.wait(timeout=component_remaining(deadline, 125))
            except (TimeoutError, subprocess.TimeoutExpired):
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
                return False
        return status == 0 and services.verify_running(deadline=deadline)

    if services.take_transport_restart():
        # A listener restart may leave its remote UDP client reconnecting for
        # tens of seconds. Do not start a premature rollback while the original
        # role/link health checks can still converge. No retries of mutations.
        return component_wait_health(probe, COMPONENT_LINK_CONVERGENCE)
    return probe(125)


def component_legacy_hysteria(arch, work, checksum):
    asset = work / "legacy-hysteria-hashes.txt"
    acquire(LEGACY_HY_MANIFEST_URL, LEGACY_HY_MANIFEST_SHA, asset)
    filename = "hysteria-linux-" + ("amd64" if platform_of(arch) == "linux-x86_64" else "arm64")
    hashes = []
    for line in asset.read_text(encoding="utf-8").splitlines():
        pieces = line.split()
        if len(pieces) == 2 and pieces[1].lstrip("*").rsplit("/", 1)[-1] == filename:
            hashes.append(pieces[0].lower())
    return len(hashes) == 1 and tx_sha(hashes[0]) and checksum == hashes[0]


def component_legacy_singbox(arch, work, checksum):
    """Pinned historical archive, not a selectable install or rollback target."""
    platform_name = platform_of(arch)
    suffix = "amd64" if platform_name == "linux-x86_64" else "arm64"
    filename = "sing-box-1.14.6-linux-" + suffix + ".tar.gz"
    archive = work / filename
    acquire("https://github.com/SagerNet/sing-box/releases/download/v1.14.6/" + filename,
            LEGACY_SB_SHA[platform_name], archive)
    extracted = work / "legacy-sing-box"
    extracted.mkdir(mode=0o700)
    extract_selected(archive, extracted, ["sing-box"])
    return digest(extracted / "sing-box") == checksum


def component_legacy_client(manager, arch):
    """Authorize only the immutable r1 prior path, without executing it."""
    try:
        manager._dir(LEGACY_CLIENT_PATH.parent)
        old = manager._metadata(LEGACY_CLIENT_PATH, missing=True)
    except (OSError, ComponentTransactionError):
        return None
    expected = LEGACY_CLIENT_SHA[platform_of(arch)]
    if (old is not None and old["sha256"] == expected
            and (old["mode"], old["uid"], old["gid"]) == (0o755, 0, 0)):
        return LEGACY_CLIENT_PATH, expected
    return None


def component_stage_client_unit(manager, binary, work):
    """Stage only the approved r1 -> r2 ExecStart token, preserving all else."""
    path = manager.manifest["hytr-client-unit"][0]
    manager._dir(path.parent)
    old = manager._metadata(path)
    tx_require(old["size"] <= 65536, "oversized managed client unit")
    with os.fdopen(manager._open(path), "rb") as stream:
        raw = stream.read(65537)
    tx_require(hashlib.sha256(raw).hexdigest() == old["sha256"]
               and manager._matches(manager._metadata(path), old),
               "managed client unit changed during preparation")
    legacy = ("ExecStart=" + str(LEGACY_CLIENT_PATH) + " --config " + CLIENT_CONFIG_PATH).encode()
    desired = ("ExecStart=" + str(binary) + " --config " + CLIENT_CONFIG_PATH).encode()
    lines = raw.splitlines(keepends=True)
    tx_require(sum(line.startswith(b"ExecStart=") for line in lines) == 1
               and lines.count(legacy + b"\n") == 1,
               "unrecognized historical client unit command")
    staged = work / CLIENT_UNIT
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(b"".join(desired + b"\n" if line == legacy + b"\n" else line for line in lines))
    return staged, digest(staged)


def component_sources(lock, names, arch, manager, consent):
    """Fixed, read-only import locations. Only approved native bytes qualify."""
    local = {}
    for item in names:
        component, asset = resolve(lock, item, arch)
        target = manager.manifest[item][0]
        paths = [target]
        if component["kind"] == "official" or item == "trusttunnel-server":
            executable = "hysteria" if item == "hysteria2" else component["binary"]
            paths.extend(Path(d) / executable for d in ("/usr/bin", "/usr/local/bin"))
        for path in dict.fromkeys(paths):
            if not os.path.lexists(path):
                continue
            manager._dir(path.parent)
            actual = manager._metadata(path)
            if actual["sha256"] != executable_digest(component, asset) or not actual["mode"] & 0o111:
                if path != target:
                    print("HYTR: несовместимый внешний файл, пропускаю:", path, file=sys.stderr)
                continue
            if component["verification"] == "sha256+gpg":
                sig = path.with_name(path.name + ".sig")
                if not os.path.lexists(sig):
                    continue
                manager._metadata(sig)
            local[item] = path
            if path != target:
                print("HYTR: локальный источник", item, component["version"], path)
            break
    missing = [n for n in names if n not in local]
    if consent and missing and os.environ.get("HYTR_ACCEPT_DOWNLOADS") != "1":
        label = ", ".join(n + " " + lock["components"][n]["version"] for n in missing)
        tx_require(os.isatty(3), "требуется HYTR_ACCEPT_DOWNLOADS=1 для загрузки: " + label)
        with open("/dev/tty", "w") as tty, os.fdopen(3, "r", closefd=False) as prompt:
            print("Загрузить и установить компоненты " + label + "? [y/N] ", end="", file=tty, flush=True)
            tx_require(prompt.readline().strip().lower() in ("y", "yes", "д", "да"),
                       "загрузка компонентов отменена")
    return local


def component_prepare_update(lock, role, mode, arch, name, work, manager, bootstrap=False, consent=False):
    """Authenticate all dependencies, but mutate only the explicit selection.

    No arbitrary installed executable is run. Unsupported legacy identities
    are refused; D3 extends authorized migration using exact historical evidence.
    """
    names = selected_components(lock, role, mode, arch)
    requested = set(selected_components(lock, role, mode, arch, name))
    replacements = {}
    # The operation entry has already recovered pending state under the lock.
    # Preparation itself never mutates live paths.
    key = work / ADGUARD_KEY
    key.parent.mkdir(parents=True)
    key.write_bytes(base64.b64decode(EMBEDDED_GPG_KEY, validate=True))
    key.chmod(0o600)
    local = component_sources(lock, names, arch, manager, consent)
    for item in names:
        component, asset = resolve(lock, item, arch)
        binary = prepare(lock, item, arch, work / item, native=True, root=work, local=local.get(item))
        expected = digest(binary)
        path = manager.manifest[item][0]
        manager._dir(path.parent)
        old = manager._metadata(path, missing=True)
        legacy_transition = (item == "hytr-client"
                             and isinstance(manager.services, SystemdComponentServices)
                             and manager.services.legacy_client_loaded())
        if legacy_transition:
            tx_require(item in requested, "historical client dependency; update complete compatible set")
            tx_require(old is None or old["sha256"] == expected,
                       "unapproved executable at new client path")
        elif old is None:
            tx_require(bootstrap and item in requested
                       and manager.services.state(service_for(item))[1] == "not-found",
                       "missing installed component; use installation/migration: " + item)
        elif old["sha256"] != expected:
            tx_require(item in requested, "unapproved dependency; update complete compatible set: " + item)
            original_server = item == "trusttunnel-server" and old["sha256"] == original_server_digest(arch)
            if original_server:
                manager._metadata(path.with_name(path.name + ".sig"))
                verify_signature(path, key, ADGUARD_FPR)
            authorized = (original_server or old["sha256"] == PRIOR_ELF[platform_of(arch)].get(item)
                          or (item == "hysteria2" and component_legacy_hysteria(arch, work, old["sha256"]))
                          or (item == "sing-box" and component_legacy_singbox(arch, work, old["sha256"])))
            tx_require(authorized, "unknown installed identity; authorized migration required: " + item)
        if item == "sing-box":
            config = "/etc/sing-box/config.json"
            if not (bootstrap and not os.path.lexists(config)
                    and manager.services.state(service_for(item))[1] == "not-found"):
                subprocess.run([str(binary), "-D", "/var/lib/sing-box", "check", "-c", config],
                               check=True, capture_output=True, timeout=60)
        staged = {item: (binary, expected)}
        if legacy_transition:
            staged["hytr-client-unit"] = component_stage_client_unit(manager, path, work)
        if component["verification"] == "sha256+gpg":
            signature = binary.with_name(binary.name + ".sig")
            # The verified extractor owns this private staged sidecar. Do not
            # depend on inherited umask/default ACL for its effective mode.
            # Never normalize an unsafe existing live file in this operation.
            sigfd = os.open(signature, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                sigstat = os.fstat(sigfd)
                tx_require(stat.S_ISREG(sigstat.st_mode) and sigstat.st_uid == os.geteuid()
                           and sigstat.st_nlink == 1, "unsafe prepared signature")
                os.fchmod(sigfd, 0o600)
            finally:
                os.close(sigfd)
            staged[item + "-sig"] = (signature, digest(signature))
        elif item == "trusttunnel-server":
            staged[item + "-sig"] = (None, None)
        if component["verification"] == "sha256+gpg" or item == "trusttunnel-server":
            version = binary.parent / "VERSION"
            vfd = os.open(version, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(vfd, "w", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(component["tag"] + "\n")
            staged[item + "-version"] = (version, digest(version))
        if item not in requested:
            for field, (_, checksum) in staged.items():
                target, filemode, uid, gid, _ = manager.manifest[field]
                current = manager._metadata(target, missing=True)
                if checksum is None:
                    tx_require(current is None, "unexpected unselected signature sidecar: " + field)
                    continue
                tx_require(current is not None and current["sha256"] == checksum
                           and (current["mode"], current["uid"], current["gid"]) == (filemode, uid, gid),
                           "unapproved unselected dependency metadata: " + field)
            continue
        replacements.update(staged)
    return replacements


def component_manager(lock, role, mode, arch, *, services=None, health=None, fault=None, bootstrap=False):
    files, executables = component_role_manifest(lock, role, mode, arch)
    services = services or SystemdComponentServices(executables, bootstrap=bootstrap)
    manager = DurableComponentTransaction(
        COMPONENT_JOURNAL, files, tuple(executables), services,
        health or (lambda: component_role_health(role, mode, services)),
        role + ":" + mode + ":" + platform_of(arch), EMBEDDED_LOCK_SHA256,
        state_validator=component_lifecycle, new_attrs=component_new_attrs, fault=fault)
    manager.prior_lock = PRIOR_LOCK
    manager.other_prior_locks = (PRIOR_LOCK_047,)
    if role == "server" and lock["components"]["trusttunnel-server"]["kind"] == "patched":
        manager.removable_sidecars = frozenset({"trusttunnel-server-sig"})
    if "hytr-client-unit" in files and isinstance(services, SystemdComponentServices):
        services.legacy_client = component_legacy_client(manager, arch)
    return manager


@contextlib.contextmanager
def component_work(manager):
    """Private, bounded staging namespace; caller owns global mutation lock.

    No staged download is authoritative for rollback. A process killed during
    preparation or commit leaves only this known private workspace, removable
    after pending recovery has succeeded.
    """
    base = manager.journal.parent / "component-staging"
    manager._dir(base.parent)
    try:
        base.mkdir(mode=0o700)
        tx_sync_dir(base.parent)
    except FileExistsError:
        pass
    manager._dir(base, private=True)
    tx_require(shutil.rmtree.avoids_symlink_attacks, "unsafe staging cleanup implementation")
    children = list(base.iterdir())
    for child in children:
        tx_require(re.fullmatch(r"stage-[a-f0-9]{32}", child.name) is not None,
                   "unrecognized retained staging path")
        manager._dir(child, private=True)
    for child in children:
        shutil.rmtree(child)
    tx_sync_dir(base)
    work = base / ("stage-" + secrets.token_hex(16))
    work.mkdir(mode=0o700)
    try:
        yield work
    finally:
        try:
            manager._dir(work, private=True)
            shutil.rmtree(work)
            tx_sync_dir(base)
        except (OSError, ComponentTransactionError):
            print("HYTR: private staging cleanup incomplete", file=sys.stderr)


def component_version_migration(manager, replacements):
    """Regenerate only recognized unsafe historical VERSION sidecars.

    The caller has authenticated every selected artifact/dependency and
    recovered pending state. Never trust/read old VERSION contents, chmod an
    old inode or relax the generic transaction file guard. This establishes
    a safe monotonic baseline before durable executable snapshot/commit.
    """
    plans = []
    for key, (source, expected) in replacements.items():
        path, mode, uid, gid, unit = manager.manifest[key]
        manager._dir(path.parent)
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        if key not in ("trusttunnel-server-version", "trusttunnel-client-version") or not st.st_mode & 0o022:
            manager._metadata(path)
            continue
        tx_require(path.name == "VERSION" and mode == 0o644 and unit is None
                   and uid == manager.owner and gid == manager.owner,
                   "invalid historical VERSION destination")
        # No symlink, hardlink, FIFO, foreign ownership or executable/special
        # mode. Old contents may be arbitrary because the file was writable.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            actual = os.fstat(fd)
            bits = stat.S_IMODE(actual.st_mode)
            tx_require(stat.S_ISREG(actual.st_mode) and actual.st_nlink == 1
                       and (actual.st_uid, actual.st_gid) == (uid, gid)
                       and bits & 0o600 == 0o600 and not bits & ~0o666
                       and bits & 0o022 and actual.st_size <= 256,
                       "unsafe historical VERSION metadata")
            attrs = manager._attrs(fd)
            tx_require(manager._stable(st) == manager._stable(actual)
                       == manager._stable(os.fstat(fd))
                       == manager._stable(path.lstat()), "historical VERSION changed during validation")
        finally:
            os.close(fd)
        component = key.removesuffix("-version")
        tx_require(component in replacements and component + "-sig" in replacements,
                   "VERSION migration requires authenticated executable and signature")
        live_binary = manager.manifest[component][0]
        live = manager._metadata(live_binary)
        tx_require(live["sha256"] == replacements[component][1],
                   "historical VERSION cannot authorize unknown executable")
        prepared = manager._metadata(source)
        tx_require(prepared["sha256"] == expected and prepared["size"] <= 32,
                   "invalid authenticated VERSION preparation")
        old = {"mode": bits, "xattrs": attrs}
        new = {**prepared, "mode": mode, "uid": uid, "gid": gid,
               "xattrs": tx_mode_attrs(old, mode)}
        plans.append((key, path, source, new, manager._stable(st)))
    if not plans:
        return
    index = manager._index()
    tx_require(index["pending"] is None, "recover pending transaction before VERSION migration")
    if index["accepted"] is not None:
        _, record = manager._record(index["accepted"], accepted=True)
        tx_require(not {key for key, *_ in plans} & {e["key"] for e in record["entries"]},
                   "unsafe VERSION conflicts with retained accepted generation")
    states = manager.services.capture(manager.units)
    manager._validate_units(states)
    manager._check_health(states)
    for key, path, source, new, identity in plans:
        manager._dir(path.parent)
        tx_require(manager._stable(path.lstat()) == identity,
                   "historical VERSION changed before regeneration")
        # Reuse the same fsync/atomic replacement/metadata verification.
        # A fixed private temp identity permits cleanup on an explicit retry
        # after interruption. Never snapshot or restore the unsafe old bytes.
        manager._replace("version-migration", key, source, new)
        print("HYTR: regenerated authenticated historical VERSION: " + key)


def component_reuse_link_bootstrap(lock, role, mode, arch, manager):
    """Reuse only a complete authenticated generation under the existing lock.

    An accepted transaction records executable digests derived from the
    authenticated assets (not archive hashes), exact metadata and lock/scope.
    Missing/partial evidence or changed files take the normal preparation
    path. Never use a marker, version string or service liveness as proof.
    """
    if mode not in ("direct-hy2", "reverse-hy2"):
        return False
    index = manager._index()
    if index["accepted"] is None:
        return False
    tx_require(index["pending"] is None, "pending component transaction")
    _, record = manager._record(index["accepted"], accepted=True)
    if record["lock_sha256"] != EMBEDDED_LOCK_SHA256:
        return False
    entries = {entry["key"]: entry["new"] for entry in record["entries"]}
    required = set(manager.manifest) - {"hytr-client-unit"} - manager.removable_sidecars
    for key in manager.removable_sidecars:
        if manager._metadata(manager.manifest[key][0], missing=True) is not None:
            return False
    if not required <= entries.keys():
        return False
    for key in sorted(required):
        path = manager.manifest[key][0]
        manager._dir(path.parent)
        actual = manager._metadata(path, missing=True)
        if not manager._matches(actual, entries[key], timestamp=False):
            return False
    # Compare archive payloads to their pinned executable digests too.
    for name in selected_components(lock, role, mode, arch):
        component, asset = resolve(lock, name, arch)
        if entries[name]["sha256"] != executable_digest(component, asset):
            return False
    states = manager.services.capture(manager.units)
    manager._validate_units(states)
    if isinstance(manager.services, SystemdComponentServices):
        if manager.services.legacy_client_loaded() or not manager.services.verify_running():
            return False
    manager._check_health(states)
    return True


def component_update(lock, role, mode, arch, name=None, *, services=None, health=None, fault=None, migrate=False,
                     bootstrap=False, consent=False):
    # Reject invalid explicit selection before any pending recovery or network I/O.
    selected_components(lock, role, mode, arch, name)
    tx_require(not bootstrap or name is None, "installation requires the complete compatible set")
    manager = component_manager(lock, role, mode, arch, services=services, health=health, fault=fault,
                                bootstrap=bootstrap)
    manager.recover()
    component_accepted(manager, lock, role, mode, arch)
    if bootstrap and component_reuse_link_bootstrap(lock, role, mode, arch, manager):
        print("HYTR: accepted Link components verified locally; no download")
        return False
    if bootstrap:
        # Fixed destinations only; never chmod or adopt an unsafe ancestor.
        # Missing directories are permitted only for not-yet-created managed units.
        manager.services.capture(manager.units)
        for key, (path, _, _, _, unit) in manager.manifest.items():
            parent = path.parent
            try:
                manager._dir(parent)
            except FileNotFoundError:
                item = key.removesuffix("-sig").removesuffix("-version")
                tx_require(manager.services.state(service_for(item))[1] == "not-found",
                           "missing directory for existing unit")
                manager._dir(parent.parent)
                parent.mkdir(mode=0o755)
                tx_sync_dir(parent.parent)
                manager._dir(parent)
    with component_work(manager) as work:
        replacements = component_prepare_update(lock, role, mode, arch, name, work, manager, bootstrap=bootstrap, consent=consent)
        if migrate:
            component_version_migration(manager, replacements)
        changed = manager.execute(replacements)
    return changed


def component_explicit_rollback(lock, role, mode, arch, *, services=None, health=None):
    """Authorize previous bytes against the current immutable approved set.

    Only the explicitly approved previous 0.4.6 executable set may also
    be restored. A retained snapshot is never sufficient authorization.
    """
    manager = component_manager(lock, role, mode, arch, services=services, health=health)
    manager.recover()
    tx_require(manager._index()["accepted"] is not None, "no retained accepted generation")
    with component_work(manager) as work:
        approved = component_prepare_update(lock, role, mode, arch, None, work, manager, consent=True)
        original = {}
        if role == "server" and lock["components"]["trusttunnel-server"]["kind"] == "patched":
            old_lock = {"components": {"trusttunnel-server": ORIGINAL_TT_SERVER}}
            # Use the pinned official archive + independent upstream signature.
            key = work / ADGUARD_KEY
            binary = prepare(old_lock, "trusttunnel-server", arch, work / "original-server",
                             native=False, root=work)
            original = {"trusttunnel-server": digest(binary),
                        "trusttunnel-server-sig": digest(binary.with_name(binary.name + ".sig")),
                        "trusttunnel-server-version": hashlib.sha256(b"v1.3.1\n").hexdigest()}
        def authorize(record, replacements):
            prior = PRIOR_ELF[platform_of(arch)]
            for entry in record["entries"]:
                key, old = entry["key"], entry["old"]
                _, mode_bits, uid, gid, _ = manager.manifest[key]
                if key not in approved:
                    return False
                if old is None:
                    if key not in manager.removable_sidecars or approved[key] != (None, None):
                        return False
                    continue
                if (old["sha256"] not in (approved[key][1], prior.get(key), original.get(key))
                        or (old["mode"], old["uid"], old["gid"]) != (mode_bits, uid, gid)):
                    return False
            # A historical signed server rollback cannot restore mixed metadata.
            if original and any(e["key"] == "trusttunnel-server" and e["old"]["sha256"] == original["trusttunnel-server"]
                                for e in record["entries"]):
                return all(key in replacements and replacements[key][1] == checksum for key, checksum in original.items())
            return True
        return manager.rollback(authorize)


def component_transaction_main(argv, action="update"):
    import argparse
    parser = argparse.ArgumentParser(description="HYTR approved component transaction")
    parser.add_argument("role", choices=("server", "gateway"))
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args(argv)
    try:
        component_require_lock()
        component_installed_scope(args.role, args.mode)
        lock = approved_lock(base64.b64decode(EMBEDDED_LOCK, validate=True), EMBEDDED_LOCK_SHA256)
        if action == "recover":
            tx_require(args.name in (None, "apply"), "invalid recovery request")
            manager = component_manager(lock, args.role, args.mode, platform.machine(), bootstrap=True)
            if manager.recover():
                print("HYTR: interrupted component transaction recovered")
            component_accepted(manager, lock, args.role, args.mode, platform.machine(), preapply=args.name == "apply")
            return 0
        if action == "pending":
            tx_require(args.name is None, "invalid pending-state request")
            manager = component_manager(lock, args.role, args.mode, platform.machine())
            return 2 if manager._index()["pending"] is not None else 0
        if action == "rollback":
            tx_require(args.name is None, "rollback applies to a retained complete generation")
            changed = component_explicit_rollback(lock, args.role, args.mode, platform.machine())
        else:
            tx_require(action in ("update", "bootstrap"), "unknown component transaction")
            changed = component_update(lock, args.role, args.mode, platform.machine(), args.name, migrate=True,
                                       bootstrap=action == "bootstrap", consent=True)
        print("HYTR: component transaction accepted" if changed else "HYTR: approved components unchanged")
        return 0
    except ComponentTransactionError as exc:
        print("HYTR: " + str(exc), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, tarfile.TarError):
        print("HYTR: component preparation or transaction unavailable; inspect protected journal", file=sys.stderr)
    return 1
