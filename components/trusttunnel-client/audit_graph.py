#!/usr/bin/env python3
"""Check reconstructed Conan graph against immutable historical observations.

The original package IDs and remote package revisions are mandatory. Locally
built package revisions were not recorded at graph resolution time, so record
them separately as new candidate inputs, never infer or approve them.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
HEX32 = re.compile(r"[0-9a-f]{32}")
HEX40 = re.compile(r"[0-9a-f]{40}")


def expected(arch):
    history = json.loads((HERE / "observed-r2-toolchain.json").read_text())
    refs = {}
    for entry in history["architectures"][arch]["dependency_refs"]:
        recipe, binary = entry["ref"].split(":", 1)
        pid, sep, prev = binary.partition("#")
        context = "build" if entry["group"] == "Build requirements" else "host"
        if not HEX40.fullmatch(pid) or not HEX32.fullmatch(recipe.rsplit("#", 1)[1]):
            raise ValueError(f"invalid historical ref {entry['ref']}")
        key = (context, recipe)
        if key in refs:
            raise ValueError("ambiguous dependency observation")
        refs[key] = (pid, prev if sep else None)
    return refs


def graph_shape(graph):
    g = graph["graph"]
    if g.get("error"):
        raise ValueError("Conan graph error")
    nodes = {}
    for key, node in g["nodes"].items():
        nodes[key] = {field: node[field] for field in
                      ("ref", "context", "test", "package_id", "settings", "options")}
        nodes[key]["dependencies"] = {
            dest: {k: v for k, v in edge.items() if k != "skip"}
            for dest, edge in node["dependencies"].items()
        }
    return {"nodes": nodes, "root": g["root"], "overrides": g["overrides"],
            "resolved_ranges": g["resolved_ranges"], "replaced_requires": g["replaced_requires"]}


def verify_graph(graph, arch, require_built=True, check_shape=True):
    locked = expected(arch)
    shape_lock = json.loads((HERE / "locks/graph-shape.json").read_text())
    if check_shape:
        actual_shape = hashlib.sha256(canonical(graph_shape(graph)).encode()).hexdigest()
        if actual_shape != shape_lock["architectures"][arch]["shape_sha256"]:
            raise ValueError(f"graph topology/settings/options drift: {actual_shape}")
    nodes = graph["graph"]["nodes"]
    seen, counts = {}, {}
    for node in nodes.values():
        if str(node["id"]) == "0":
            continue
        key = (node["context"], node["ref"])
        if key not in locked:
            raise ValueError(f"unexpected graph node: {key}")
        counts[key] = counts.get(key, 0) + 1
        if key in seen and (key != ("host", shape_lock["allowed_repeated_test_recipe"]) or not node.get("test")):
            raise ValueError(f"unexpected repeated graph node: {key}")
        pid, previous = locked[key]
        if node["package_id"] != pid:
            raise ValueError(f"package ID drift: {key}: {node['package_id']} != {pid}")
        actual = node.get("prev")
        if previous is not None and actual != previous:
            raise ValueError(f"downloaded package revision drift: {key}: {actual} != {previous}")
        if require_built and (not isinstance(actual, str) or not HEX32.fullmatch(actual)):
            raise ValueError(f"missing resolved binary revision: {key}")
        value = {"context": key[0], "recipe": key[1], "package_id": pid, "prev": actual}
        if key in seen and seen[key] != value:
            raise ValueError(f"repeated graph node revision mismatch: {key}")
        seen[key] = value
    expected_counts = {k: 1 for k in locked}
    expected_counts[("host", shape_lock["allowed_repeated_test_recipe"])] = shape_lock["repeated_test_occurrences"]
    if counts != expected_counts:
        raise ValueError("dependency graph multiplicity drift")
    if set(seen) != set(locked):
        raise ValueError(f"missing graph nodes: {sorted(set(locked) - set(seen))}")
    return [seen[k] for k in sorted(seen)]


def canonical(obj):
    return json.dumps(obj, sort_keys=True, indent=2) + "\n"


def file_sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def build_identity(arch, extra_paths):
    paths = [HERE / "locks/r2-inputs.json", HERE / "locks/python-requirements.txt",
             HERE / f"locks/conan-{arch}.lock", HERE / f"locks/python-wheels-{arch}.lock",
             HERE / "locks/environment.json", HERE / "locks/graph-shape.json",
             HERE / "observed-r2-toolchain.json",
             HERE / "audit_graph.py", HERE / "rebuild.sh", HERE / "prepare-toolchain.sh",
             HERE / "install-provider.py", HERE / "replay.sh"]
    paths += sorted((HERE / "patches").glob("*.patch"))
    files = {str(p.relative_to(HERE)): file_sha(p) for p in paths}
    extra = {p.name: file_sha(p) for p in extra_paths}
    if len(extra) != len(extra_paths):
        raise ValueError("duplicate identity input filenames")
    payload = {"schema": 1, "arch": arch, "recipe_inputs": files, "resolved_inputs": extra}
    return {"build_identity": hashlib.sha256(canonical(payload).encode()).hexdigest(), **payload}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=("x86_64", "aarch64"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("graph", type=Path)
    verify.add_argument("output", type=Path)
    verify.add_argument("--prebuild", action="store_true")
    identity = sub.add_parser("identity")
    identity.add_argument("output", type=Path)
    identity.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        if args.cmd == "verify":
            result = verify_graph(json.loads(args.graph.read_text()), args.arch, not args.prebuild)
            args.output.write_text(canonical(result))
            print(f"PASS {len(result)} exact unique packages and locked graph topology")
        else:
            result = build_identity(args.arch, args.inputs)
            args.output.write_text(canonical(result))
            print(result["build_identity"])
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"r2 audit: {exc}\n")


if __name__ == "__main__":
    main()
