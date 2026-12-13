#!/usr/bin/env bash
# Reconstruct with a pinned Conan graph, no automatic approval/publish.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
arch=$1
case "$arch" in x86_64|aarch64) ;; *) exit 1;; esac
test "$(uname -m)" = "$arch"
client=$(realpath -- "$2")
native=$(realpath -- "$3")
dns=$(realpath -- "$4")
out=$(realpath -- "$5")
[[ -d $out/venv && -f $out/python-wheels.lock ]] || { echo "Run prepare-toolchain first" >&2; exit 1; }
export PATH="$out/venv/bin:/usr/lib/llvm-21/bin:$PATH"
# NativeLibsCommon 8.2.1 disables its nested CMake dependency provider only
# when CMAKE_INSTALL_PREFIX contains "conan2". Preserve that upstream
# contract while keeping the cache isolated from the user cache.
export CONAN_HOME="$out/conan2"
[[ ! -e $CONAN_HOME ]] || { echo "Refusing pre-existing Conan cache" >&2; exit 1; }
# The three input repositories are immutable clean checkouts.
for item in "$client:232f151ea9864849a422666f1ce73ddc1bb4de3a" "$native:9d05accbe1f22764350fd5dcd6726244be0b2b96" "$dns:58b8c047a651679906cf58c384450e0c5787a628"; do
  dir=${item%:*}; sha=${item##*:}
  [[ $(git -C "$dir" rev-parse HEAD) == "$sha" && -z $(git -C "$dir" status --porcelain) ]] || exit 1
done
# Preserve exact tracked source snapshots and immutable commit identity
# before applying any patch. Keep the archived dependency cache distinct.
for pair in "client:$client" "native:$native" "dns:$dns"; do
  label=${pair%%:*}; dir=${pair#*:}
  git -C "$dir" archive --format=tar.gz HEAD > "$out/source-$label.tar.gz"
done
(cd "$out"; sha256sum source-client.tar.gz source-native.tar.gz source-dns.tar.gz > source-inputs.sha256)
# Upstream's bootstrap would download latest/conanfiles.tar.gz. Supply the
# pinned reconstructed provider archive first so that code is never executed.
provider="$out/conanfiles.tar.gz"
curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 --max-time 120 \
 https://github.com/AdguardTeam/NativeLibsCommon/releases/download/v8.2.3/conanfiles.tar.gz -o "$provider"
echo "b0c9d803c92432316416d5281c098014947869c5fd43db0909bb9be2a7c52c27  $provider" | sha256sum -c
python "$here/install-provider.py" "$provider" "$client"
# Export exact recipes from pinned source checkouts in the original order.
conan profile detect --force
conan export "$dns" --user adguard --channel oss --version 2.11.0-alpha.2
(cd "$native"; ./scripts/export_conan.sh 8.2.1)
git -C "$native" apply --check "$here/patches/native-libs-conan.patch"
git -C "$native" apply "$here/patches/native-libs-conan.patch"
conan export "$native" --user adguard --channel oss --version 8.2.1
git -C "$client" apply --check "$here/patches/socks-bound-if.patch"
git -C "$client" apply "$here/patches/socks-bound-if.patch"
cp "$here/locks/conan-$arch.lock" "$client/conan.lock"
# Conan 2.35.0 _process_locked_node only handles PREV already in cache;
# it does not implement downloading a missing locked PREV. Acquire the
# exact five references explicitly before graph resolution. No latest.
python - "$here" "$arch" <<'PY' > "$out/locked-downloads.txt"
import sys
sys.path.insert(0, sys.argv[1])
from audit_graph import expected
for (context, recipe), (pid, prev) in sorted(expected(sys.argv[2]).items()):
    if prev:
        print(f"{recipe}:{pid}#{prev}")
PY
test "$(wc -l < "$out/locked-downloads.txt")" -eq 5
while IFS= read -r pkg; do
  conan download "$pkg" -r conancenter
done < "$out/locked-downloads.txt"
# CMake provider invokes Conan. Inject strict lock + binary revisions in a
# wrapper. Do not allow --update, --lockfile-partial or alternative lockfiles.
mkdir "$out/wrapper"
export HYTR_R2_REAL_CONAN="$out/venv/bin/conan" HYTR_R2_LOCK="$client/conan.lock"
export HYTR_R2_OUT="$out" HYTR_R2_ARCH="$arch" HYTR_R2_HERE="$here"
cat > "$out/wrapper/conan" <<'WRAPPER'
#!/usr/bin/env bash
set -euo pipefail
if [[ ${1:-} == install ]]; then
  test ! -e "$HYTR_R2_OUT/graph.json"
  # The pinned CMake provider already requests JSON and consumes stdout.
  # Preserve that contract, stripping its duplicate format flag.
  shift
  install_args=()
  graph_args=()
  for a in "$@"; do
    case "$a" in
      --format=json) continue;;
      --update|-u|--lockfile*|-l|--format*|-f) echo "Unexpected graph override: $a" >&2; exit 1;;
    esac
    install_args+=("$a")
    case "$a" in -of=*|--output-folder=*) ;; *) graph_args+=("$a");; esac
  done
  "$HYTR_R2_REAL_CONAN" graph info "${graph_args[@]}" --lockfile="$HYTR_R2_LOCK" --format=json > "$HYTR_R2_OUT/prebuild-graph.json"
  "$HYTR_R2_OUT/venv/bin/python" "$HYTR_R2_HERE/audit_graph.py" "$HYTR_R2_ARCH" verify "$HYTR_R2_OUT/prebuild-graph.json" "$HYTR_R2_OUT/prebuild-refs.json" --prebuild >&2
  "$HYTR_R2_REAL_CONAN" install "${install_args[@]}" --lockfile="$HYTR_R2_LOCK" --lockfile-out="$HYTR_R2_OUT/resolved-conan.lock" --lockfile-packages --format=json > "$HYTR_R2_OUT/graph.json"
  "$HYTR_R2_OUT/venv/bin/python" "$HYTR_R2_HERE/audit_graph.py" "$HYTR_R2_ARCH" verify "$HYTR_R2_OUT/graph.json" "$HYTR_R2_OUT/resolved-refs.json" >&2
  cat "$HYTR_R2_OUT/graph.json"
else
  exec "$HYTR_R2_REAL_CONAN" "$@"
fi
WRAPPER
chmod 700 "$out/wrapper/conan"
export PATH="$out/wrapper:$PATH"
cd "$client"
libcxx=$(realpath "$(clang++ -print-file-name=libc++.a)")
libcxxabi=$(realpath "$(clang++ -print-file-name=libc++abi.a)")
[[ -f $libcxx && -f $libcxxabi ]]
cmake --preset clang-relwithdebinfo -DCMAKE_EXE_LINKER_FLAGS=-nostdlib++ \
 "-DCMAKE_CXX_STANDARD_LIBRARIES=-Wl,--start-group $libcxx $libcxxabi -Wl,--end-group -lm"
test -s "$out/resolved-refs.json" && test -s "$out/resolved-conan.lock"
cmake --build cmake-build-clang-relwithdebinfo --target trusttunnel_client -j2
cmake --build cmake-build-clang-relwithdebinfo --target test_trusttunnel_config -j2
regex='^TrustTunnel(ConfigTest|ExportTest|ConfigParseTest)[.]'
ctest --test-dir cmake-build-clang-relwithdebinfo -R "$regex" -N | tee "$out/config-tests.txt"
grep -F TrustTunnelConfigParseTest.SocksBoundInterfaceDefaultsToAuto "$out/config-tests.txt"
grep -F TrustTunnelConfigParseTest.SocksBoundInterfaceIsPreserved "$out/config-tests.txt"
ctest --test-dir cmake-build-clang-relwithdebinfo -R "$regex" --output-on-failure --no-tests=error | tee "$out/ctest.txt"
name=trusttunnel_client-hytr-1.3.0-r2-$arch
install -m 755 cmake-build-clang-relwithdebinfo/trusttunnel/trusttunnel_client "$out/$name"
"$out/$name" --version | tee "$out/client-version.txt"
readelf -d "$out/$name" > "$out/needed.txt"
if grep -E 'NEEDED.*\[(libc\+\+|libc\+\+abi|libunwind|libstdc\+\+)\.so' "$out/needed.txt"; then exit 1; fi
ldd "$out/$name" > "$out/ldd.txt"
if grep -E 'not found|libc\+\+|libstdc\+\+|libunwind' "$out/ldd.txt"; then exit 1; fi
cp LICENSE "$out/LICENSE"
(cd "$out"; sha256sum "$name" > SHA256SUMS)
# Freeze exact installed dependency artifacts (including source caches where
# present) for a separate offline, fresh-cache repeat. The archive is evidence,
# not a trusted global cache. It is included in the resolved build identity.
"$out/venv/bin/conan" list --graph "$out/graph.json" --format=json > "$out/package-list.json"
"$out/venv/bin/conan" cache save --list="$out/package-list.json" --file="$out/conan-cache.tgz"
(cd "$out"; sha256sum conan-cache.tgz > conan-cache.sha256)
"$out/venv/bin/python" "$here/audit_graph.py" "$arch" identity "$out/build-identity.json" \
 "$out/python-wheels.lock" "$out/dpkg-versions.tsv" "$out/tool-binaries.sha256" "$out/runner-image.txt" \
 "$out/selected-environment.json" "$out/resolved-refs.json" "$out/resolved-conan.lock" "$provider" \
 "$out/package-list.json" "$out/conan-cache.tgz" "$out/source-inputs.sha256"
# Historical byte equality is a separate observation, not the success
# criterion for a new build, and never authorizes replacing published assets.
if python3 "$root/build/component_registry.py" verify-file hytr-client "$arch" "$out/$name"; then
  echo 'HISTORICAL_BYTES_MATCH' > "$out/historical-comparison.txt"
else
  echo 'HISTORICAL_BYTES_DIFFER_UNAPPROVED' > "$out/historical-comparison.txt"
fi
cat "$out/historical-comparison.txt"
