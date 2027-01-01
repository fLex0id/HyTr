"""D2 durable filesystem transaction kernel, Python 3.9 / Linux.

The caller supplies a trusted, fixed role manifest and already authenticated
staged bytes. No CLI, downloads, service definitions, or network policy here.
The existing HYTR global lock must be held for the complete operation.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import tempfile

TX_MAX_FILE = 512 * 1024 * 1024
TX_MAX_JSON = 2 * 1024 * 1024
TX_META = {"sha256", "size", "mode", "uid", "gid", "mtime_ns", "xattrs"}


class ComponentTransactionError(RuntimeError):
    pass


def tx_require(condition, message):
    if not condition:
        raise ComponentTransactionError(message)


def tx_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def tx_generation(value):
    return isinstance(value, str) and re.fullmatch(r"g-[a-f0-9]{32}", value) is not None


def tx_key(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value) is not None


def tx_sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def tx_unique_json(pairs):
    result = {}
    for key, value in pairs:
        tx_require(key not in result, "duplicate journal key")
        result[key] = value
    return result


def tx_mode_attrs(old, mode):
    """Preserve xattrs; reconcile POSIX access ACL only for an intentional mode change.

    Linux derives st_mode's group bits from ACL_MASK (or GROUP_OBJ without a
    mask). Reapplying an old mask after fchmod would silently undo the approved
    mode. Retain all named identities; don't grant them newly effective bits
    just because the mask widens. The original bytes remain in the rollback
    record. Unchanged modes retain the exact original xattrs.
    """
    attrs = dict(old["xattrs"])
    name = "system.posix_acl_access"
    if old["mode"] == mode or name not in attrs:
        return attrs
    raw = base64.b64decode(attrs[name], validate=True)
    tx_require(len(raw) >= 28 and (len(raw) - 4) % 8 == 0
               and struct.unpack_from("<I", raw)[0] == 2, "invalid POSIX access ACL")
    entries = list(struct.iter_unpack("<HHI", raw[4:]))
    tags = [tag for tag, _, _ in entries]
    tx_require(all(tag in (1, 2, 4, 8, 16, 32) and 0 <= perm <= 7
                   for tag, perm, _ in entries)
               and all(tags.count(tag) == 1 for tag in (1, 4, 32))
               and tags.count(16) <= 1
               and (16 in tags or not any(tag in (2, 8) for tag in tags)),
               "invalid POSIX access ACL entries")
    old_mask = (old["mode"] >> 3) & 7
    new_mask = (mode >> 3) & 7
    out = bytearray(raw[:4])
    for tag, perm, ident in entries:
        if tag == 1:
            perm = (mode >> 6) & 7
        elif tag == 32:
            perm = mode & 7
        elif tag == 16 or (tag == 4 and 16 not in tags):
            tx_require(perm == old_mask, "existing ACL mask differs from recorded mode")
            perm = new_mask
        elif tag in (2, 4, 8):
            # Preserve the old effective group-class rights; remove only
            # latent permissions that the new mask would otherwise enable.
            perm &= ~(new_mask & ~old_mask)
        out.extend(struct.pack("<HHI", tag, perm, ident))
    attrs[name] = base64.b64encode(out).decode("ascii")
    return attrs


class DurableComponentTransaction:
    """Atomic index + immutable per-generation snapshot.

    manifest: key -> (absolute destination, mode, uid, gid, affected unit or None)
    replacements: key -> (private prepared file, authenticated executable/file SHA)
    services: capture(units), activate(changed, saved), restore(changed, saved).
    health: callable returning True for a healthy running role.
    root/owner and fault hooks are dependency injection for filesystem tests;
    the production adapter uses /, uid 0 and no fault hook.
    """

    def __init__(self, journal, manifest, units, services, health, scope, lock_sha,
                 root=Path("/"), owner=0, fault=None, state_validator=None, new_attrs=None):
        self.journal = Path(journal)
        self.root = Path(root)
        self.owner = owner
        self.manifest = dict(manifest)
        self.units = tuple(units)
        self.services = services
        self.health = health
        self.scope = scope
        self.lock_sha = lock_sha
        # Only the role adapter can authorize a previous *accepted* generation.
        self.prior_lock = None
        self.other_prior_locks = ()
        self.removable_sidecars = frozenset()
        self.fault = fault or (lambda phase, key=None: None)
        self.state_validator = state_validator
        self.new_attrs = new_attrs or (lambda path: None)
        tx_require(self.root.is_absolute() and self.journal.is_absolute(), "invalid journal root")
        tx_require(tx_sha(lock_sha) and isinstance(scope, str) and 0 < len(scope) < 128,
                   "invalid transaction identity")
        tx_require(0 < len(self.manifest) <= 32 and len(set(self.units)) == len(self.units),
                   "invalid role manifest")
        paths = []
        for key, (path, mode, uid, gid, unit) in self.manifest.items():
            path = Path(path)
            tx_require(tx_key(key) and path.is_absolute() and ".." not in path.parts,
                       "invalid manifest destination")
            tx_require(path != self.journal and self.journal not in path.parents
                       and path not in self.journal.parents, "journal overlaps live files")
            tx_require(uid == owner and type(gid) is int and gid >= 0
                       and type(mode) is int and 0 <= mode <= 0o777 and not mode & 0o022
                       and (unit is None or unit in self.units), "invalid manifest metadata")
            self.manifest[key] = (path, mode, uid, gid, unit)
            paths.append(path)
        tx_require(len(set(paths)) == len(paths), "duplicate manifest destination")

    def _dir(self, path, private=False):
        path = Path(path)
        try:
            parts = path.relative_to(self.root).parts
        except ValueError as exc:
            raise ComponentTransactionError("directory outside trusted root") from exc
        tx_require(".." not in parts, "invalid directory traversal")
        current = self.root
        for part in (None,) + parts:
            if part is not None:
                current = current / part
            st = current.lstat()
            tx_require(stat.S_ISDIR(st.st_mode) and st.st_uid == self.owner
                       and not st.st_mode & 0o022,
                       "unsafe directory in transaction path: %s (uid=%d mode=%04o)" %
                       (current, st.st_uid, stat.S_IMODE(st.st_mode)))
        if private:
            tx_require(stat.S_IMODE(st.st_mode) == 0o700, "journal directory must be private")

    def _open(self, path, private=False):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            st = os.fstat(fd)
            tx_require(stat.S_ISREG(st.st_mode) and st.st_uid == self.owner
                       and st.st_nlink == 1 and not st.st_mode & 0o7022
                       and st.st_size <= TX_MAX_FILE,
                       "unsafe transaction file: %r (uid=%d gid=%d mode=%04o type=%#o links=%d bytes=%d)" %
                       (str(path), st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode),
                        stat.S_IFMT(st.st_mode), st.st_nlink, st.st_size))
            if private:
                tx_require(stat.S_IMODE(st.st_mode) == 0o600,
                           "journal file must be private: %r (mode=%04o)" %
                           (str(path), stat.S_IMODE(st.st_mode)))
            return fd
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def _attrs(fd):
        names = os.listxattr(fd)
        tx_require(len(names) <= 64, "too many file attributes")
        result = {}
        for name in sorted(names):
            value = os.getxattr(fd, name)
            tx_require(len(value) <= 65536, "oversized file attribute")
            result[name] = base64.b64encode(value).decode("ascii")
        return result

    @staticmethod
    def _stable(st):
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns,
                st.st_mode, st.st_uid, st.st_gid, st.st_nlink)

    def _metadata(self, path, private=False, missing=False):
        try:
            fd = self._open(path, private)
        except FileNotFoundError:
            if missing:
                return None
            raise
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            attrs = self._attrs(fd)
            checksum = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
            tx_require(self._stable(st) == self._stable(os.fstat(fd))
                       == self._stable(Path(path).lstat()), "file changed during snapshot")
            return {"sha256": checksum.hexdigest(), "size": st.st_size,
                    "mode": stat.S_IMODE(st.st_mode), "uid": st.st_uid,
                    "gid": st.st_gid, "mtime_ns": st.st_mtime_ns, "xattrs": attrs}

    def _copy(self, source, output, expected, private=False):
        with os.fdopen(self._open(source, private), "rb") as stream:
            start = os.fstat(stream.fileno())
            checksum = hashlib.sha256()
            count = 0
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
                count += len(block)
                tx_require(count <= TX_MAX_FILE, "transaction file exceeds size limit")
                output.write(block)
            tx_require(self._stable(start) == self._stable(os.fstat(stream.fileno()))
                       == self._stable(Path(source).lstat()), "source changed during copy")
            tx_require(count == expected["size"] and checksum.hexdigest() == expected["sha256"],
                       "transaction source checksum mismatch")

    def _read_json(self, path):
        with os.fdopen(self._open(path, True), "rb") as stream:
            raw = stream.read(TX_MAX_JSON + 1)
        tx_require(len(raw) <= TX_MAX_JSON, "oversized transaction journal")
        try:
            return json.loads(raw.decode("utf-8"), object_pairs_hook=tx_unique_json)
        except (ValueError, UnicodeError) as exc:
            raise ComponentTransactionError("invalid transaction journal") from exc

    def _write_json(self, path, value):
        raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
        tx_require(len(raw) <= TX_MAX_JSON, "oversized transaction journal")
        fd, tmp = tempfile.mkstemp(prefix=".journal-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
            tx_sync_dir(path.parent)
        finally:
            if os.path.lexists(tmp):
                os.unlink(tmp)

    @staticmethod
    def _empty():
        return {"schema": 1, "pending": None, "accepted": None}

    def _index(self):
        try:
            self._dir(self.journal, private=True)
        except FileNotFoundError:
            # Missing parent is not an implicit authorization to create a
            # different live layout. A mutation requires an existing parent.
            self._dir(self.journal.parent)
            return self._empty()
        try:
            index = self._read_json(self.journal / "index.json")
        except FileNotFoundError:
            tx_require(not any(p.name.startswith("g-") for p in self.journal.iterdir()),
                       "journal index missing with retained generations")
            return self._empty()
        tx_require(isinstance(index, dict) and set(index) == set(self._empty())
                   and type(index["schema"]) is int and index["schema"] == 1,
                   "invalid transaction index")
        for key in ("pending", "accepted"):
            tx_require(index[key] is None or tx_generation(index[key]), "invalid generation")
        tx_require(index["pending"] is None or index["pending"] != index["accepted"],
                   "pending generation conflicts with accepted generation")
        return index

    def _ensure_index(self, index):
        self._dir(self.journal.parent)
        try:
            self.journal.mkdir(mode=0o700)
            tx_sync_dir(self.journal.parent)
        except FileExistsError:
            pass
        self._dir(self.journal, private=True)
        if not (self.journal / "index.json").exists():
            tx_require(index == self._empty(), "missing nonempty transaction index")
            self._write_json(self.journal / "index.json", index)

    def _validate_metadata(self, meta, new=False):
        tx_require(isinstance(meta, dict) and set(meta) == TX_META
                   and tx_sha(meta["sha256"]), "invalid file metadata")
        for field in ("size", "mode", "uid", "gid", "mtime_ns"):
            tx_require(type(meta[field]) is int and meta[field] >= 0, "invalid file metadata integer")
        tx_require(meta["size"] <= TX_MAX_FILE and meta["mode"] <= 0o777
                   and not meta["mode"] & 0o022 and meta["uid"] == self.owner,
                   "invalid file ownership or mode")
        attrs = meta["xattrs"]
        if new and attrs is None:
            return
        tx_require(isinstance(attrs, dict) and len(attrs) <= 64, "invalid file attributes")
        for name, value in attrs.items():
            tx_require(isinstance(name, str) and 0 < len(name) <= 255 and "\x00" not in name
                       and isinstance(value, str) and len(value) <= 87384, "invalid file attribute")
            try:
                base64.b64decode(value, validate=True)
            except ValueError as exc:
                raise ComponentTransactionError("invalid file attribute encoding") from exc

    def _validate_units(self, units):
        tx_require(isinstance(units, dict) and set(units) == set(self.units), "invalid saved units")
        for state in units.values():
            tx_require(isinstance(state, dict) and set(state) == {"active", "enabled"}
                       and all(type(v) is bool for v in state.values()), "ambiguous service state")
        if self.state_validator is not None:
            self.state_validator(units)
        else:
            tx_require(len({state["active"] for state in units.values()}) <= 1,
                       "partial role service state; refusing component mutation")

    @staticmethod
    def _matches(actual, expected, timestamp=True):
        if actual is None or expected is None:
            return actual is expected
        fields = ["sha256", "size", "mode", "uid", "gid"]
        if timestamp:
            fields.append("mtime_ns")
        if expected["xattrs"] is not None:
            fields.append("xattrs")
        return all(actual[field] == expected[field] for field in fields)

    def _require_matches(self, actual, expected, operation, key):
        if self._matches(actual, expected):
            return
        fields = [field for field in ("sha256", "size", "mode", "uid", "gid", "mtime_ns")
                  if actual[field] != expected[field]]
        if expected["xattrs"] is not None and actual["xattrs"] != expected["xattrs"]:
            left, right = actual["xattrs"], expected["xattrs"]
            fields.extend("xattr:" + name for name in sorted(set(left) | set(right))
                          if left.get(name) != right.get(name))
        raise ComponentTransactionError("%s metadata mismatch: %s (%s; mode=%04o expected=%04o)" %
                                        (operation, key, ", ".join(fields),
                                         actual["mode"], expected["mode"]))

    def _record(self, generation, *, accepted=False):
        tx_require(tx_generation(generation), "invalid generation")
        directory = self.journal / generation
        self._dir(directory, private=True)
        record = self._read_json(directory / "manifest.json")
        tx_require(isinstance(record, dict)
                   and set(record) == {"schema", "generation", "scope", "lock_sha256", "entries", "units"}
                   and type(record["schema"]) is int and record["schema"] == 1
                   and record["generation"] == generation and record["scope"] == self.scope
                   and (record["lock_sha256"] == self.lock_sha or
                        (accepted and record["lock_sha256"] in (self.prior_lock, *self.other_prior_locks))),
                   "incompatible transaction journal/lock")
        self._validate_units(record["units"])
        entries = record["entries"]
        tx_require(isinstance(entries, list) and 0 < len(entries) <= len(self.manifest),
                   "invalid journal entry count")
        seen = set()
        for entry in entries:
            tx_require(isinstance(entry, dict) and set(entry) == {"key", "old", "new"}
                       and tx_key(entry["key"]) and entry["key"] in self.manifest
                       and entry["key"] not in seen, "untrusted journal destination")
            key = entry["key"]
            seen.add(key)
            if entry["new"] is None:
                tx_require(key in self.removable_sidecars, "unauthorized absent replacement")
            else:
                self._validate_metadata(entry["new"], new=True)
                _, mode, uid, gid, _ = self.manifest[key]
                tx_require((entry["new"]["mode"], entry["new"]["uid"], entry["new"]["gid"])
                           == (mode, uid, gid), "journal conflicts with trusted manifest")
            old = entry["old"]
            if old is not None:
                self._validate_metadata(old)
                snapshot = self._metadata(directory / ("old-" + key), private=True)
                tx_require(snapshot["sha256"] == old["sha256"] and snapshot["size"] == old["size"],
                           "rollback snapshot checksum mismatch")
            else:
                tx_require(not os.path.lexists(directory / ("old-" + key)),
                           "unexpected snapshot for absent file")
        return directory, record

    def _capacity(self, entries):
        demands = {}
        def add(path, amount):
            device = path.stat().st_dev
            if device not in demands:
                demands[device] = [path, 1024 * 1024]
            demands[device][1] += amount
        for entry in entries:
            old_size = entry["old"]["size"] if entry["old"] else 0
            add(self.journal.parent, old_size)
            add(self.manifest[entry["key"]][0].parent, max(old_size, entry["new"]["size"] if entry["new"] else 0))
        for path, required in demands.values():
            tx_require(shutil.disk_usage(path).free >= required, "insufficient transaction disk space")

    def _temp(self, path, generation, key):
        return path.parent / (".hytr-component-" + generation + "-" + key)

    def _clear_temp(self, path):
        if os.path.lexists(path):
            fd = self._open(path)
            os.close(fd)
            path.unlink()
            tx_sync_dir(path.parent)

    def _replace(self, generation, key, source, meta, private=False):
        path = self.manifest[key][0]
        self._dir(path.parent)
        tmp = self._temp(path, generation, key)
        self._clear_temp(tmp)
        if meta is None:
            if os.path.lexists(path):
                fd = self._open(path)
                os.close(fd)
                path.unlink()
                tx_sync_dir(path.parent)
            return
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                self._copy(source, stream, meta, private)
                stream.flush()
                st = os.fstat(stream.fileno())
                if (st.st_uid, st.st_gid) != (meta["uid"], meta["gid"]):
                    os.fchown(stream.fileno(), meta["uid"], meta["gid"])
                os.fchmod(stream.fileno(), meta["mode"])
                if meta["xattrs"] is not None:
                    # Includes security.selinux where present. Never silently
                    # ignore failure to restore an existing label or ACL.
                    current = self._attrs(stream.fileno())
                    for attr in set(current) - set(meta["xattrs"]):
                        os.removexattr(stream.fileno(), attr)
                    for attr, value in meta["xattrs"].items():
                        if current.get(attr) != value:
                            os.setxattr(stream.fileno(), attr, base64.b64decode(value, validate=True))
                os.utime(stream.fileno(), ns=(meta["mtime_ns"], meta["mtime_ns"]))
                os.fsync(stream.fileno())
            actual = self._metadata(tmp)
            self._require_matches(actual, meta, "staged replacement", key)
            os.replace(tmp, path)
            tx_sync_dir(path.parent)
            self._require_matches(self._metadata(path), meta, "installed replacement", key)
        finally:
            if os.path.lexists(tmp):
                self._clear_temp(tmp)

    def _changed_units(self, record):
        changed = {self.manifest[entry["key"]][4] for entry in record["entries"]}
        return tuple(unit for unit in self.units if unit in changed)

    def _check_health(self, states):
        if any(state["active"] for state in states.values()):
            tx_require(self.health(), "role health verification failed")

    def recover(self):
        """Recover only a pending generation, never silently roll back accepted bytes."""
        index = self._index()
        generation = index["pending"]
        if generation is None:
            return False
        directory, record = self._record(generation)
        # Validate all snapshots and live paths before the first restoration.
        for entry in record["entries"]:
            key = entry["key"]
            path = self.manifest[key][0]
            self._dir(path.parent)
            current = self._metadata(path, missing=True)
            tx_require(self._matches(current, entry["old"]) or self._matches(current, entry["new"]),
                       "live file changed outside pending transaction")
            tmp = self._temp(path, generation, key)
            if os.path.lexists(tmp):
                fd = self._open(tmp)
                os.close(fd)
        for entry in reversed(record["entries"]):
            key = entry["key"]
            path = self.manifest[key][0]
            if self._matches(self._metadata(path, missing=True), entry["old"]):
                # Before the first replacement, or after a prior interrupted
                # restoration, the live inode/metadata may already be exact.
                self._clear_temp(self._temp(path, generation, key))
            else:
                self._replace(generation, key, directory / ("old-" + key), entry["old"], private=True)
            self.fault("after-restore", key)
        for entry in record["entries"]:
            path = self.manifest[entry["key"]][0]
            tx_require(self._matches(self._metadata(path, missing=True), entry["old"]),
                       "rollback file verification failed")
        self.services.restore(self._changed_units(record), record["units"])
        tx_require(self.services.capture(self.units) == record["units"], "rollback service state mismatch")
        self._check_health(record["units"])
        self._write_json(self.journal / "index.json", {**index, "pending": None})
        return True

    def rollback(self, authorize):
        """Explicit historical operation, never an emergency restoration.

        Authorize the complete retained previous generation against independently
        authenticated artifacts and compatibility policy before executing the
        same durable update path. The current lock does not authorize arbitrary
        legacy snapshots; missing old files cannot become a downgrade/removal.
        """
        self.recover()
        index = self._index()
        tx_require(index["accepted"] is not None, "no retained accepted generation")
        directory, record = self._record(index["accepted"])
        replacements = {}
        for entry in record["entries"]:
            key, old = entry["key"], entry["old"]
            tx_require(old is not None or key in self.removable_sidecars, "historical generation contains absent component file")
            path = self.manifest[key][0]
            self._dir(path.parent)
            tx_require(self._matches(self._metadata(path, missing=True), entry["new"]),
                       "live component no longer matches accepted generation")
            replacements[key] = (directory / ("old-" + key), old["sha256"]) if old else (None, None)
        tx_require(authorize(record, replacements), "historical generation is not authorized")
        return self.execute(replacements)

    def execute(self, replacements):
        """Commit prepared bytes or restore the exact old generation on failure."""
        self.recover()
        index = self._index()
        if index["accepted"] is not None:
            # Do not silently discard damaged retained evidence.
            self._record(index["accepted"], accepted=True)
        tx_require(isinstance(replacements, dict) and replacements
                   and set(replacements) <= set(self.manifest), "untrusted replacement selection")
        entries, sources = [], {}
        for key in sorted(replacements):
            source, expected = replacements[key]
            path, mode, uid, gid, _ = self.manifest[key]
            self._dir(path.parent)
            old = self._metadata(path, missing=True)
            if source is None:
                tx_require(key in self.removable_sidecars and expected is None, "unauthorized sidecar removal")
                new = None
            else:
                tx_require(tx_sha(expected), "missing authenticated replacement digest")
                source = Path(source)
                prepared = self._metadata(source)
                tx_require(prepared["sha256"] == expected, "prepared component checksum mismatch")
                new = {**prepared, "mode": mode, "uid": uid, "gid": gid,
                       "xattrs": tx_mode_attrs(old, mode) if old is not None else self.new_attrs(path)}
            if self._matches(old, new, timestamp=False):
                continue
            entries.append({"key": key, "old": old, "new": new})
            sources[key] = source
        states = self.services.capture(self.units)
        self._validate_units(states)
        self._check_health(states)
        if not entries:
            return False
        self._capacity(entries)
        self._ensure_index(index)
        # Never discard unclassified or failed recovery evidence to make space.
        tx_require(sum(p.name.startswith("g-") for p in self.journal.iterdir()) < 8,
                   "retained generation limit reached; inspect journal before mutation")
        generation = "g-" + secrets.token_hex(16)
        directory = self.journal / generation
        directory.mkdir(mode=0o700)
        tx_sync_dir(self.journal)
        for entry in entries:
            key, old = entry["key"], entry["old"]
            path = self.manifest[key][0]
            if old is not None:
                snapshot = directory / ("old-" + key)
                fd = os.open(snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    self._copy(path, stream, old)
                    stream.flush()
                    os.fsync(stream.fileno())
            tx_require(self._matches(self._metadata(path, missing=True), old),
                       "live file changed during preparation")
        record = {"schema": 1, "generation": generation, "scope": self.scope,
                  "lock_sha256": self.lock_sha, "entries": entries, "units": states}
        self._write_json(directory / "manifest.json", record)
        self._record(generation)
        tx_require(self.services.capture(self.units) == states, "service state changed during preparation")
        # This is the write-ahead point. No live file or service changes earlier.
        self._write_json(self.journal / "index.json", {**index, "pending": generation})
        try:
            self.fault("prepared")
            for entry in entries:
                key = entry["key"]
                path = self.manifest[key][0]
                tx_require(self._matches(self._metadata(path, missing=True), entry["old"]),
                           "live file changed before replacement")
                self._replace(generation, key, sources[key], entry["new"])
                self.fault("after-replace", key)
            self.services.activate(self._changed_units(record), states)
            tx_require(self.services.capture(self.units) == states, "activation changed service lifecycle")
            self._check_health(states)
        except Exception as exc:
            try:
                self.recover()
            except Exception as rollback_exc:
                raise ComponentTransactionError("rollback incomplete; pending journal retained") from rollback_exc
            raise ComponentTransactionError("component transaction failed; previous state restored") from exc
        # A single durable pointer switch accepts the new generation and keeps
        # its prior snapshot. If the final fsync itself fails, do not claim
        # success or guess which index will survive a subsequent power loss.
        self._write_json(self.journal / "index.json",
                         {"schema": 1, "pending": None, "accepted": generation})
        # The previous accepted transaction is no longer the rollback source.
        # Remove only this known superseded, already validated generation.
        # Interrupted/failed/unclassified generations are never pruned here.
        previous = index["accepted"]
        if previous is not None:
            try:
                directory, old_record = self._record(previous, accepted=True)
                allowed = {"manifest.json"} | {
                    "old-" + entry["key"] for entry in old_record["entries"] if entry["old"] is not None}
                tx_require({p.name for p in directory.iterdir()} == allowed,
                           "unexpected superseded generation contents")
                tx_require(shutil.rmtree.avoids_symlink_attacks, "unsafe generation pruning implementation")
                shutil.rmtree(directory)
                tx_sync_dir(self.journal)
            except (OSError, ComponentTransactionError):
                print("HYTR: superseded generation not pruned; evidence retained", file=__import__("sys").stderr)
        return True
