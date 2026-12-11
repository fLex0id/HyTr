#!/usr/bin/env python3
"""Install only the SHA256-pinned provider archive into a fresh pinned checkout."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile

HERE = Path(__file__).resolve().parent

def main():
    archive_path, client = map(Path, sys.argv[1:])
    expected = json.loads((HERE / "locks/r2-inputs.json").read_text())["provider"]["sha256"]
    if hashlib.sha256(archive_path.read_bytes()).hexdigest() != expected:
        raise ValueError("provider archive SHA256 mismatch")
    root = client.resolve() / "conan"
    root.mkdir(exist_ok=True)
    seen = set()
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive:
            p = PurePosixPath(member.name)
            path = root.joinpath(*p.parts)
            if p.is_absolute() or ".." in p.parts or path in seen or not path.resolve().is_relative_to(root):
                raise ValueError("unsafe provider archive path")
            seen.add(path)
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as src, path.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
            else:
                raise ValueError("unsupported provider archive member")
    source = root / "conan_provider.cmake"
    destination = client / "cmake/conan_provider.cmake"
    if not source.is_file() or destination.exists():
        raise ValueError("unexpected provider layout")
    source.rename(destination)

if __name__ == "__main__":
    main()
