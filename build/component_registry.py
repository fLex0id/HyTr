#!/usr/bin/env python3
"""Build-time registry and immutable component acquisition (Python >= 3.11).

This is not the VPS transaction manager. It never writes system paths or starts
services. Published assets are reused only after checking the approved bytes.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import tomllib
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ("linux-x86_64", "linux-aarch64")
ALIASES = {"x86_64": PLATFORMS[0], "amd64": PLATFORMS[0], PLATFORMS[0]: PLATFORMS[0],
           "aarch64": PLATFORMS[1], "arm64": PLATFORMS[1], PLATFORMS[1]: PLATFORMS[1]}
MODES = ["direct-tt", "direct-hy2", "reverse-hy2"]
LINK = MODES[1:]
ROLE_MODES = {"sing-box": {"gateway": MODES}, "trusttunnel-server": {"server": MODES},
              "trusttunnel-client": {"gateway": ["direct-tt"]},
              "hytr-client": {"gateway": LINK}, "hysteria2": {"gateway": LINK, "server": LINK}}
FIELDS = {"kind", "version", "source_repo", "source_commit", "release_repo", "tag",
          "format", "binary", "runtime_version", "version_arg", "verification",
          "role_modes", "evidence", "assets"}
PATCH_FIELDS = {"release_commit", "recipe", "source_inputs", "toolchain", "rebuild_status", "support_assets"}
GPG_FIELDS = {"gpg_fingerprint", "gpg_key"}
ADGUARD_FPR = "28645AC9776EC4C00BCE2AFC0FE641E7235E2EC6"
ADGUARD_KEY = "src/keys/adguard-trusttunnel.asc"
MAX_ASSET = 512 * 1024 * 1024
MAX_ARCHIVE_TOTAL = 1024 * 1024 * 1024


class RegistryError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise RegistryError(message)


def pattern(value, regex):
    return isinstance(value, str) and re.fullmatch(regex, value) is not None


def fields(obj, expected, label):
    require(isinstance(obj, dict) and set(obj) == expected, f"{label}: missing or unknown fields")


def token(value):
    return pattern(value, r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,199}") and value not in (".", "..")


def sha(value):
    return pattern(value, r"[0-9a-f]{64}")


def commit(value):
    return pattern(value, r"[0-9a-f]{40}")


def github_url(value):
    return pattern(value, r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_./%+-]+")


def asset_url(component, name):
    return ("https://github.com/" + component["release_repo"] + "/releases/download/"
            + quote(component["tag"], safe="") + "/" + quote(name, safe=""))


def validate(data):
    fields(data, {"schema", "baseline", "platforms", "components"}, "registry")
    require(type(data["schema"]) is int and data["schema"] == 1, "unsupported schema")
    require(pattern(data["baseline"], r"[0-9]+\.[0-9]+\.[0-9]+"), "invalid baseline")
    require(data["platforms"] == list(PLATFORMS), "unsupported platform set")
    fields(data["components"], set(ROLE_MODES), "components")
    for name, c in data["components"].items():
        require(isinstance(c, dict), f"{name}: not a table")
        kind = c.get("kind")
        require(kind in ("official", "patched"), f"{name}: unknown kind")
        if name == "hytr-client":
            require(kind == "patched", "HYTR client must not silently become official")
        elif name != "hysteria2":
            require(kind == "official", f"{name}: expected official")
        signed = name in ("trusttunnel-server", "trusttunnel-client")
        expected = FIELDS | (PATCH_FIELDS if kind == "patched" else set()) | (GPG_FIELDS if signed else set())
        fields(c, expected, name)
        require(c["verification"] == ("sha256+gpg" if signed else "sha256"), f"{name}: verification policy")
        if signed:
            require(c["gpg_fingerprint"] == ADGUARD_FPR and c["gpg_key"] == ADGUARD_KEY,
                    f"{name}: unexpected signing key")
        require(c["role_modes"] == ROLE_MODES[name], f"{name}: incompatible roles or modes")
        for key in ("source_repo", "release_repo"):
            require(pattern(c[key], r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"), f"{name}: invalid {key}")
        require(commit(c["source_commit"]), f"{name}: unpinned source")
        require(pattern(c["version"], r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?"), f"{name}: version")
        require(pattern(c["runtime_version"], r"[0-9]+\.[0-9]+\.[0-9]+"), f"{name}: runtime version")
        require(pattern(c["tag"], r"[A-Za-z0-9_.+-]+(?:/[A-Za-z0-9_.+-]+)?"), f"{name}: tag")
        require(all(p not in (".", "..") for p in c["tag"].split("/")), f"{name}: unsafe tag")
        require(token(c["binary"]) and c["version_arg"] in ("--version", "version"), f"{name}: binary/command")
        require(c["format"] in ("binary", "tar.gz"), f"{name}: format")
        require(not signed or c["format"] == "tar.gz", f"{name}: signature archive required")
        require(github_url(c["evidence"]), f"{name}: missing evidence")
        if kind == "official":
            require(c["source_repo"] == c["release_repo"], f"{name}: official release source mismatch")
        else:
            require(c["release_repo"] == "fLex0id/HyTr" and commit(c["release_commit"]), f"{name}: release provenance")
            require(github_url(c["recipe"]), f"{name}: missing recipe")
            for key in ("source_inputs", "toolchain"):
                require(isinstance(c[key], list) and c[key] and all(isinstance(v, str) and v for v in c[key]),
                        f"{name}: incomplete {key}")
            require(c["rebuild_status"] in ("blocked-unlocked-toolchain", "verified"), f"{name}: rebuild status")
            require(isinstance(c["support_assets"], dict) and "LICENSE" in c["support_assets"]
                    and all(token(k) and sha(v) for k, v in c["support_assets"].items()), f"{name}: support assets")
        fields(c["assets"], set(PLATFORMS), f"{name} assets")
        for platform, a in c["assets"].items():
            fields(a, {"name", "sha256"}, f"{name} {platform}")
            require(token(a["name"]) and sha(a["sha256"]), f"{name} {platform}: asset or digest")
            require(a["name"].endswith(".tar.gz") == (c["format"] == "tar.gz"), f"{name}: archive mismatch")
    return data


def derive(data):
    """Derive exact URL for each artifact; no API discovery, no latest."""
    data = copy.deepcopy(validate(data))
    for c in data["components"].values():
        for a in c["assets"].values():
            a["url"] = asset_url(c, a["name"])
    return data


def canonical(data):
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def read_registry(path):
    with path.open("rb") as stream:
        return validate(tomllib.load(stream))


def read_lock(path):
    raw = path.read_text(encoding="utf-8")
    obj = json.loads(raw)
    plain = copy.deepcopy(obj)
    require(isinstance(plain, dict) and isinstance(plain.get("components"), dict), "invalid lock object")
    for c in plain["components"].values():
        require(isinstance(c, dict) and isinstance(c.get("assets"), dict), "invalid lock component")
        for a in c["assets"].values():
            require(isinstance(a, dict), "invalid lock asset")
            a.pop("url", None)
    expected = derive(plain)
    require(raw == canonical(expected), "lock is not canonical or contains an unapproved URL")
    return expected


def load(root=ROOT):
    data = derive(read_registry(root / "components.toml"))
    lock = read_lock(root / "components.lock.json")
    require(canonical(data) == canonical(lock), "registry/lock mismatch: regenerate and review lock")
    return lock


def platform_of(arch):
    require(arch in ALIASES, f"unsupported architecture: {arch}")
    return ALIASES[arch]


def resolve(lock, name, arch):
    require(name in lock["components"], f"unknown component: {name}")
    c = lock["components"][name]
    return c, c["assets"][platform_of(arch)]


def identity(lock, name, arch):
    """Approved asset reuse identity, NOT a claim of a reproducible historical build."""
    c, a = resolve(lock, name, arch)
    common = {k: v for k, v in c.items() if k != "assets"}
    payload = {"schema": lock["schema"], "name": name, "platform": platform_of(arch),
               "component": common, "asset": a}
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def changed(old, new):
    return [{"component": name, "platform": arch}
            for name in sorted(ROLE_MODES) for arch in PLATFORMS
            if identity(old, name, arch) != identity(new, name, arch)]


def digest(path):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size <= MAX_ASSET, f"unsafe or oversized file: {path}")
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify(path, expected):
    require(sha(expected) and digest(path) == expected, f"SHA256 mismatch: {path}")


def download(url, output):
    subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                    "--retry", "3", "--retry-all-errors", "--connect-timeout", "15",
                    "--max-time", "180", "--max-filesize", str(MAX_ASSET), "-o", str(output), url],
                   check=True, timeout=220)


def acquire(url, expected, destination, cache=None, downloader=download):
    """Always verify cache and download before exposing an artifact; fail on bad cache."""
    require(not destination.exists() and not destination.is_symlink(), "destination exists")
    cached = None
    if cache is not None:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(not cache.is_symlink() and cache.is_dir(), "unsafe cache directory")
        cached = cache / expected
        if cached.exists() or cached.is_symlink():
            verify(cached, expected)
            with tempfile.TemporaryDirectory(prefix=".component-", dir=destination.parent) as work:
                candidate = Path(work) / "cached"
                shutil.copyfile(cached, candidate)
                verify(candidate, expected)
                os.replace(candidate, destination)
            return
    with tempfile.TemporaryDirectory(prefix=".component-", dir=destination.parent) as work:
        candidate = Path(work) / "download"
        downloader(url, candidate)
        verify(candidate, expected)
        if cached is not None:
            # Write a complete verified regular file, never follow an existing destination.
            with tempfile.NamedTemporaryFile(prefix=".cache-", dir=cache, delete=False) as tmp:
                temporary = Path(tmp.name)
            try:
                shutil.copyfile(candidate, temporary)
                verify(temporary, expected)
                try:
                    os.link(temporary, cached)
                except FileExistsError:
                    verify(cached, expected)
            finally:
                temporary.unlink(missing_ok=True)
        os.replace(candidate, destination)


def extract_selected(archive, directory, names):
    """Extract only the selected regular files; never use tar.extract/extractall."""
    require(len(names) == len(set(names)) and all(token(n) for n in names), "bad extraction selection")
    seen, extracted = set(), set()
    total = 0
    with tarfile.open(archive, "r:gz") as tar:
        for index, member in enumerate(tar):
            require(index < 4096, "too many archive members")
            p = PurePosixPath(member.name)
            require(not p.is_absolute() and ".." not in p.parts and "\\" not in member.name,
                    f"unsafe archive member: {member.name}")
            normalized = str(p)
            require(normalized not in seen, f"duplicate archive path: {normalized}")
            seen.add(normalized)
            require(member.isfile() or member.isdir(), f"unsupported archive member: {member.name}")
            if member.isdir():
                continue
            total += member.size
            require(0 <= member.size <= MAX_ASSET and total <= MAX_ARCHIVE_TOTAL, "archive size limit")
            if p.name not in names:
                continue
            require(p.name not in extracted, f"ambiguous selected member: {p.name}")
            src = tar.extractfile(member)
            require(src is not None, f"missing member bytes: {p.name}")
            with src, (directory / p.name).open("xb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            require((directory / p.name).stat().st_size == member.size, "truncated archive member")
            extracted.add(p.name)
    require(extracted == set(names), "missing required archive members")


def verify_signature(binary, key, fingerprint):
    with tempfile.TemporaryDirectory(prefix="hytr-gpg-") as work:
        gpg = ["gpg", "--homedir", work, "--batch", "--no-tty", "--no-auto-key-retrieve"]
        subprocess.run(gpg + ["--import", str(key)], check=True, capture_output=True, timeout=30)
        listing = subprocess.check_output(gpg + ["--with-colons", "--fingerprint", "--list-keys"], text=True, timeout=30)
        primary, waiting = [], False
        for line in listing.splitlines():
            parts = line.split(":")
            if parts[0] == "pub":
                waiting = True
            elif parts[0] == "fpr" and waiting:
                primary.append(parts[9])
                waiting = False
        require(primary == [fingerprint], "unexpected GPG primary key")
        result = subprocess.run(gpg + ["--status-fd", "1", "--verify", str(binary) + ".sig", str(binary)],
                                check=True, capture_output=True, text=True, timeout=30)
        valid = [line.split()[2:] for line in result.stdout.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
        require(len(valid) == 1 and fingerprint in (valid[0][0], valid[0][-1]), "unexpected GPG signer")


def smoke(binary, c):
    result = subprocess.run([str(binary.resolve()), c["version_arg"]], check=True,
                            capture_output=True, text=True, errors="replace", timeout=20)
    output = result.stdout + result.stderr
    require(re.search(r"(?<![0-9.])" + re.escape(c["runtime_version"]) + r"(?![0-9.])", output),
            f"unexpected runtime version for {c['binary']}")
    return output


def prepare(lock, name, arch, output, cache=None, native=False, support=False, root=ROOT, downloader=download):
    c, a = resolve(lock, name, arch)
    output = output.absolute()
    require(not output.exists() and not output.is_symlink(), f"output exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=output.parent) as work:
        work = Path(work)
        stage = work / "prepared"
        stage.mkdir(mode=0o700)
        asset = work / a["name"]
        # Reuse only within the identity of this approved recipe/platform/asset.
        component_cache = cache / identity(lock, name, arch) if cache is not None else None
        acquire(a["url"], a["sha256"], asset, component_cache, downloader)
        binary = stage / c["binary"]
        if c["format"] == "binary":
            shutil.copyfile(asset, binary)
        else:
            names = [c["binary"]]
            if c["verification"] == "sha256+gpg":
                names.append(c["binary"] + ".sig")
            extract_selected(asset, stage, names)
        if c["verification"] == "sha256+gpg":
            verify_signature(binary, root / c["gpg_key"], c["gpg_fingerprint"])
        binary.chmod(0o755)
        if support:
            for filename, checksum in c.get("support_assets", {}).items():
                acquire(asset_url(c, filename), checksum, stage / filename, component_cache, downloader)
        if native:
            print(smoke(binary, c).strip())
        # No partial directory is exposed on failure.
        os.rename(stage, output)
    return output / c["binary"]


def legacy_bindings(lock):
    """Validate the compatibility boundary of the inherited installer template.

    Nonmatching naming schemes, official Hysteria switch and repository moves
    require the canonical installer/manager (C/D), not silent fallback.
    """
    c = lock["components"]
    for name, repo, binary in (
        ("sing-box", "SagerNet/sing-box", "sing-box"),
        ("trusttunnel-server", "TrustTunnel/TrustTunnel", "trusttunnel_endpoint"),
        ("trusttunnel-client", "TrustTunnel/TrustTunnelClient", "trusttunnel_client"),
    ):
        item = c[name]
        require(item["release_repo"] == repo and item["binary"] == binary
                and item["tag"] == "v" + item["version"] and item["format"] == "tar.gz",
                f"{name}: incompatible inherited installer contract")
    for arch, ttarch, sbarch in ((PLATFORMS[0], "x86_64", "amd64"), (PLATFORMS[1], "aarch64", "arm64")):
        sb = c["sing-box"]
        require(sb["assets"][arch]["name"] == f"sing-box-{sb['version']}-linux-{sbarch}.tar.gz",
                "sing-box archive name does not match inherited installer")
        for name, prefix in (("trusttunnel-server", "trusttunnel"), ("trusttunnel-client", "trusttunnel_client")):
            item = c[name]
            require(item["assets"][arch]["name"] == f"{prefix}-{item['tag']}-linux-{ttarch}.tar.gz",
                    f"{name}: incompatible archive name")
        client = c["hytr-client"]
        require(client["binary"] == "trusttunnel_client-hytr-" + client["version"]
                and client["tag"] == "hytr-client-v" + client["version"]
                and client["assets"][arch]["name"] == client["binary"] + "-" + ttarch,
                "HYTR client: incompatible binary layout")
        hy = c["hysteria2"]
        require(hy["kind"] == "patched" and hy["binary"] == "hytr-hysteria"
                and hy["tag"] == "hytr-hysteria-v" + hy["version"]
                and hy["assets"][arch]["name"] == "hysteria-q2048-" + sbarch,
                "Hysteria2: incompatible inherited binary layout")
    return c


def legacy_manifest(lock, name):
    c = lock["components"][name]
    assets = sorted(c["assets"].values(), key=lambda a: a["name"])
    return "".join(f"{a['sha256']}  {a['name']}\n" for a in assets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("generate")
    for action in ("identity", "asset-name", "verify-file", "prepare"):
        p = sub.add_parser(action)
        p.add_argument("component")
        p.add_argument("arch")
        if action == "verify-file":
            p.add_argument("file", type=Path)
        elif action == "prepare":
            p.add_argument("output", type=Path)
            p.add_argument("--cache", type=Path)
            p.add_argument("--native", action="store_true")
            p.add_argument("--support", action="store_true")
    sub.add_parser("changed").add_argument("old", type=Path)
    sub.add_parser("manifest").add_argument("component")
    args = parser.parse_args()
    try:
        if args.command == "generate":
            # Explicit author operation; ordinary build/check never rewrites lock.
            dest = args.root / "components.lock.json"
            dest.write_text(canonical(derive(read_registry(args.root / "components.toml"))), encoding="utf-8")
            return
        lock = load(args.root)
        if args.command == "check":
            print("PASS registry and exact canonical lock; 5 components / 2 architectures")
        elif args.command == "identity":
            print(identity(lock, args.component, args.arch))
        elif args.command == "asset-name":
            print(resolve(lock, args.component, args.arch)[1]["name"])
        elif args.command == "changed":
            print(json.dumps(changed(read_lock(args.old), lock), separators=(",", ":")))
        elif args.command == "verify-file":
            verify(args.file, resolve(lock, args.component, args.arch)[1]["sha256"])
            print("PASS approved artifact SHA256")
        elif args.command == "manifest":
            print(legacy_manifest(lock, args.component), end="")
        elif args.command == "prepare":
            print(prepare(lock, args.component, args.arch, args.output, args.cache,
                          args.native, args.support, args.root))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, tarfile.TarError) as exc:
        parser.exit(1, f"component registry: {exc}\n")


if __name__ == "__main__":
    main()
