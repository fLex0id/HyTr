#!/usr/bin/env bash
# Run in a new network namespace as an unprivileged build user. Rebuild the
# final CLI from fresh source + fresh cache restored from exact archived deps.
# This is a repeatability test of the NEW process, not historical r2 approval.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
arch=$1
client=$(realpath -- "$2")
out=$(realpath -- "$3")
test "$(id -u)" -ne 0
test "$(uname -m)" = "$arch"
# Only loopback may be present. Reject an ordinary network namespace.
ip -j link show | python3 -c 'import json,sys; assert [x["ifname"] for x in json.load(sys.stdin)] == ["lo"]'
export PATH="$out/venv/bin:/usr/lib/llvm-21/bin:$PATH"
# NativeLibsCommon 8.2.1 disables its nested CMake dependency provider only
# when CMAKE_INSTALL_PREFIX contains "conan2". Preserve that upstream
# contract while keeping the cache isolated from the user cache.
export CONAN_HOME="$out/conan2"
name=trusttunnel_client-hytr-1.3.0-r2-$arch
(cd "$out"; sha256sum -c SHA256SUMS; sha256sum -c conan-cache.sha256)
# Verify exact original reconstruction environment and all bound inputs.
dpkg-query -W -f='${binary:Package}\t${Version}\n' | LC_ALL=C sort | cmp - "$out/dpkg-versions.tsv"
sha256sum -c "$out/tool-binaries.sha256"
python "$here/audit_graph.py" "$arch" identity "$out/replay-identity.json" \
 "$out/python-wheels.lock" "$out/dpkg-versions.tsv" "$out/tool-binaries.sha256" "$out/runner-image.txt" \
 "$out/selected-environment.json" "$out/resolved-refs.json" "$out/resolved-conan.lock" "$out/conanfiles.tar.gz" \
 "$out/package-list.json" "$out/conan-cache.tgz"
cmp "$out/build-identity.json" "$out/replay-identity.json"
# Keep the original result, fresh source and cache at the original absolute
# paths so debug information is not compared across differing directories.
test ! -e "$client.first"
test ! -e "$CONAN_HOME.first"
mv "$client" "$client.first"
mv "$CONAN_HOME" "$CONAN_HOME.first"
git clone --no-hardlinks --no-checkout "$client.first" "$client"
git -C "$client" checkout --detach 232f151ea9864849a422666f1ce73ddc1bb4de3a
test "$(git -C "$client" rev-parse HEAD)" = 232f151ea9864849a422666f1ce73ddc1bb4de3a
python "$here/install-provider.py" "$out/conanfiles.tar.gz" "$client"
git -C "$client" apply --check "$here/patches/socks-bound-if.patch"
git -C "$client" apply "$here/patches/socks-bound-if.patch"
cp "$out/resolved-conan.lock" "$client/conan.lock"
conan profile detect --force
conan cache restore "$out/conan-cache.tgz"
conan cache check-integrity --list="$out/package-list.json"
mkdir "$out/replay-wrapper"
export HYTR_R2_REAL_CONAN="$out/venv/bin/conan" HYTR_R2_LOCK="$client/conan.lock"
export HYTR_R2_OUT="$out" HYTR_R2_ARCH="$arch" HYTR_R2_HERE="$here"
cat > "$out/replay-wrapper/conan" <<'WRAPPER'
#!/usr/bin/env bash
set -euo pipefail
if [[ ${1:-} == install ]]; then
  shift
  args=()
  for a in "$@"; do
    case "$a" in
      --format=json|--build=missing) continue;;
      --update|-u|--lockfile*|-l|--format*|-f|--build*|-b|--remote*|-r) echo "Unexpected replay override: $a" >&2; exit 1;;
    esac
    args+=("$a")
  done
  test ! -e "$HYTR_R2_OUT/replay-graph.json"
  "$HYTR_R2_REAL_CONAN" install "${args[@]}" --lockfile="$HYTR_R2_LOCK" --no-remote --build=never --format=json > "$HYTR_R2_OUT/replay-graph.json"
  "$HYTR_R2_OUT/venv/bin/python" "$HYTR_R2_HERE/audit_graph.py" "$HYTR_R2_ARCH" verify "$HYTR_R2_OUT/replay-graph.json" "$HYTR_R2_OUT/replay-refs.json" >&2
  cmp "$HYTR_R2_OUT/resolved-refs.json" "$HYTR_R2_OUT/replay-refs.json"
  cat "$HYTR_R2_OUT/replay-graph.json"
else
  exec "$HYTR_R2_REAL_CONAN" "$@"
fi
WRAPPER
chmod 700 "$out/replay-wrapper/conan"
export PATH="$out/replay-wrapper:$PATH"
cd "$client"
libcxx=$(realpath "$(clang++ -print-file-name=libc++.a)")
libcxxabi=$(realpath "$(clang++ -print-file-name=libc++abi.a)")
cmake --preset clang-relwithdebinfo -DCMAKE_EXE_LINKER_FLAGS=-nostdlib++ \
 "-DCMAKE_CXX_STANDARD_LIBRARIES=-Wl,--start-group $libcxx $libcxxabi -Wl,--end-group -lm"
test -s "$out/replay-refs.json"
cmake --build cmake-build-clang-relwithdebinfo --target trusttunnel_client -j2
cmake --build cmake-build-clang-relwithdebinfo --target test_trusttunnel_config -j2
ctest --test-dir cmake-build-clang-relwithdebinfo -R '^TrustTunnel(ConfigTest|ExportTest|ConfigParseTest)[.]' --output-on-failure --no-tests=error | tee "$out/replay-ctest.txt"
install -m 755 cmake-build-clang-relwithdebinfo/trusttunnel/trusttunnel_client "$out/$name.replay"
"$out/$name.replay" --version
sha256sum "$out/$name.replay" > "$out/replay-sha256.txt"
if cmp "$out/$name" "$out/$name.replay"; then
  echo 'NEW_FROZEN_PROCESS_BYTE_IDENTICAL' | tee "$out/replay-result.txt"
else
  echo 'NEW_FROZEN_PROCESS_BYTES_DIFFER' | tee "$out/replay-result.txt"
  exit 1
fi
