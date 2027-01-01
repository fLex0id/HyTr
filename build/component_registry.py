#!/usr/bin/env python3
"""Build-time TOML registry and lock generation (Python >= 3.11)."""
import argparse
import tomllib
from component_common import *  # retain public registry API used by build and QA


def read_registry(path):
    with path.open("rb") as stream:
        return validate(tomllib.load(stream))


def load(root=ROOT):
    data = derive(read_registry(root / "components.toml"))
    lock = read_lock(root / "components.lock.json")
    require(canonical(data) == canonical(lock), "registry/lock mismatch: regenerate and review lock")
    return lock


def legacy_bindings(lock):
    """Validate the compatibility boundary of the inherited installer template.

    Nonmatching naming schemes and repository moves
    require the canonical installer/manager (C/D), not silent fallback.
    """
    c = lock["components"]
    for name, repo, binary in (
        ("sing-box", "SagerNet/sing-box", "sing-box"),
        ("trusttunnel-server", "TrustTunnel/TrustTunnel", "trusttunnel_endpoint"),
        ("trusttunnel-client", "TrustTunnel/TrustTunnelClient", "trusttunnel_client"),
    ):
        item = c[name]
        if name == "trusttunnel-server" and item["kind"] == "patched":
            require(item["binary"] == binary and item["format"] == "binary"
                    and item["tag"] == "hytr-server-v" + item["version"], "patched server layout")
            continue
        require(all(sha(a.get("executable_sha256")) for a in item["assets"].values())
                and item["release_repo"] == repo and item["binary"] == binary
                and item["tag"] == "v" + item["version"] and item["format"] == "tar.gz",
                f"{name}: incompatible inherited installer contract")
    for arch, ttarch, sbarch in ((PLATFORMS[0], "x86_64", "amd64"), (PLATFORMS[1], "aarch64", "arm64")):
        sb = c["sing-box"]
        require(sb["assets"][arch]["name"] == f"sing-box-{sb['version']}-linux-{sbarch}.tar.gz",
                "sing-box archive name does not match inherited installer")
        for name, prefix in (("trusttunnel-server", "trusttunnel"), ("trusttunnel-client", "trusttunnel_client")):
            item = c[name]
            if name == "trusttunnel-server" and item["kind"] == "patched":
                require(item["assets"][arch]["name"] == f"trusttunnel_endpoint-hytr-{item['version']}-{ttarch}", "patched server asset layout")
                continue
            require(item["assets"][arch]["name"] == f"{prefix}-{item['tag']}-linux-{ttarch}.tar.gz",
                    f"{name}: incompatible archive name")
        client = c["hytr-client"]
        require(client["binary"] == "trusttunnel_client-hytr-" + client["version"]
                and client["tag"] == "hytr-client-v" + client["version"]
                and client["assets"][arch]["name"] == client["binary"] + "-" + ttarch,
                "HYTR client: incompatible binary layout")
        hy = c["hysteria2"]
        require(hy["kind"] == "official" and hy["binary"] == "hytr-hysteria"
                and hy["release_repo"] == "HyNetworks/hysteria" and hy["format"] == "binary"
                and hy["tag"] == "app/v" + hy["version"]
                and hy["assets"][arch]["name"] == "hysteria-linux-" + sbarch,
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
