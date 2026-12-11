#!/usr/bin/env bash
# Native reconstruction on a disposable Ubuntu 24.04 build runner.
# No production hosts or released components are modified.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
out=$(realpath -m -- "$1")
mkdir -p "$out" "$out/wheels"
test "$(python -c 'import platform; print(platform.python_version())')" = 3.13.18
# Pin the official LLVM repository key and exact historical packages. No llvm.sh.
key="$out/llvm-signing-key.asc"
curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 https://apt.llvm.org/llvm-snapshot.gpg.key -o "$key"
fpr=$(gpg --batch --show-keys --with-colons "$key" | awk -F: '$1=="fpr"{print $10;exit}')
test "$fpr" = 6084F3CF814B57C1CF12EFD515CF4D18AF4F7421
gpg --batch --yes --dearmor --output "$out/llvm-signing-key.gpg" "$key"
sudo install -m 644 "$out/llvm-signing-key.gpg" /usr/share/keyrings/hytr-llvm-21.gpg
printf '%s\n' 'deb [signed-by=/usr/share/keyrings/hytr-llvm-21.gpg] https://apt.llvm.org/noble/ llvm-toolchain-noble-21 main' | sudo tee /etc/apt/sources.list.d/hytr-llvm-21.list >/dev/null
sudo apt-get update -qq
llvm='1:21.1.8~++20251221032922+2078da43e25a-1~exp1~20251221153059.70'
sudo apt-get install -y --no-install-recommends "clang-21=$llvm" "libc++-21-dev=$llvm" "libc++abi-21-dev=$llvm" "libclang-rt-21-dev=$llvm" ninja-build=1.11.1-2
export PATH="/usr/lib/llvm-21/bin:$PATH"
clang --version | tee "$out/clang-version.txt"
grep -F 'clang version 21.1.8' "$out/clang-version.txt"
test "$(gcc -dumpversion | cut -d. -f1)" = 13
cmake --version | tee "$out/cmake-version.txt"
ninja --version | tee "$out/ninja-version.txt"
# First capture exact Python wheels at exact versions, then install from the
# checked local set with --require-hashes. PyPI is only an acquisition source.
# The resulting wheel lock is a NEW input, not a reconstruction of historical wheel bytes.
python -m pip download --only-binary=:all: --no-deps -r "$here/locks/python-requirements.txt" -d "$out/wheels"
python - "$here/locks/python-requirements.txt" "$out" <<'PY'
import hashlib, re, sys, zipfile
from email.parser import BytesParser
from pathlib import Path
out = Path(sys.argv[2])
def norm(s): return re.sub(r"[-_.]+", "-", s).lower()
wanted = dict((norm(n), v) for n,v in (x.split("==") for x in Path(sys.argv[1]).read_text().splitlines() if x))
found = {}
for path in sorted((out/"wheels").glob("*.whl")):
    with zipfile.ZipFile(path) as wheel:
        names = [n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")]
        assert len(names) == 1
        meta = BytesParser().parsebytes(wheel.read(names[0]))
    name, version = norm(meta["Name"]), meta["Version"]
    assert wanted.get(name) == version and name not in found, (name, version)
    found[name] = f"{name}=={version} --hash=sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
assert set(found) == set(wanted)
(out/"python-wheels.lock").write_text("\n".join(found[n] for n in sorted(found))+"\n")
PY
python -m venv "$out/venv"
"$out/venv/bin/python" -m pip install --no-index --no-deps --require-hashes --find-links "$out/wheels" -r "$out/python-wheels.lock"
"$out/venv/bin/python" -m pip check
"$out/venv/bin/conan" --version | tee "$out/conan-version.txt"
grep -Fx 'Conan version 2.35.0' "$out/conan-version.txt"
# Capture system inputs, including exact package inventory and tool binary hashes.
# Hosted image versions are recorded; a future replay must compare these, not
# silently accept another image. This is not yet a full immutable image.
dpkg-query -W -f='${binary:Package}\t${Version}\n' | LC_ALL=C sort > "$out/dpkg-versions.tsv"
{
  for tool in python clang clang++ gcc g++ cmake ninja ld ar git; do
    path=$(realpath "$(command -v "$tool")")
    sha256sum "$path"
  done
  for lib in libc++.a libc++abi.a; do
    sha256sum "$(realpath "$(clang++ -print-file-name="$lib")")"
  done
} > "$out/tool-binaries.sha256"
printf '%s\n' "${ImageOS:-unknown}" "${ImageVersion:-unknown}" > "$out/runner-image.txt"
