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
# Freeze the exact captured wheel bytes, not merely package versions.
arch=$(uname -m)
case "$arch" in x86_64|aarch64) ;; *) exit 1;; esac
cp "$here/locks/python-wheels-$arch.lock" "$out/python-wheels.lock"
python -m pip download --only-binary=:all: --no-deps --require-hashes \
 -r "$out/python-wheels.lock" -d "$out/wheels"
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
# Enforce the captured environment. A changed hosted image or package
# inventory is a failure, not automatic acceptance of a new toolchain.
python - "$here/locks/environment.json" "$out" "$arch" <<'PY'
import hashlib, json, sys
from pathlib import Path
lock = json.loads(Path(sys.argv[1]).read_text())
out = Path(sys.argv[2])
arch = lock["architectures"][sys.argv[3]]
variants = [arch] + arch.get("additional_environments", [])
actual = {name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in arch["files"]}
matches = [variant for variant in variants if actual == variant["files"]]
if len(matches) != 1:
    raise SystemExit(f"unrecognized exact environment: {actual}")
print("PASS exact reconstructed environment inventory and tool binary digests")
(out / "selected-environment.json").write_text(json.dumps(matches[0]["files"], sort_keys=True, indent=2) + "\n")
PY
