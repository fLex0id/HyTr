#!/usr/bin/env bash
# Run from a pristine checkout of TrustTunnel at the pinned revision.
set -euo pipefail
lab=$(realpath "$(dirname "$0")")
root=$(pwd)
out=$(realpath -m "$1")
mode=$2
mkdir -p "$out"
export TRUSTTUNNEL_VERSION=1.3.1 RUSTUP_TOOLCHAIN=1.95.0 CARGO_TERM_COLOR=never
export CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_PROFILE_RELEASE_STRIP=symbols CARGO_PROFILE_DEV_DEBUG=0
export CARGO_INCREMENTAL=0
export CARGO_TARGET_DIR="$RUNNER_TEMP/tt-target"
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD)
export CARGO_NET_OFFLINE=true
test "$(git rev-parse HEAD)" = 113cdc89559b9d2698e1477b3d0af89e95c0b7cf
git diff --exit-code HEAD
echo "1722c4a6806777498881002c3ed5cc34f5daa54811ba8b3ea19192ea71a66402  Cargo.lock" | sha256sum -c -
cp Cargo.lock "$out/"
cp LICENSE "$out/"
cp "$lab/"{udp-reuse-receive-buffer.patch,udp_receive_regression.rs,udp_receive_ownership.rs,build-and-test.sh} "$out/"
src=lib/src/udp_forwarder.rs
base="$RUNNER_TEMP/tt-original.rs"
cp "$src" "$base"
function apply_b() {
    cp "$base" "$src"
    git apply --check "$lab/udp-reuse-receive-buffer.patch"
    git apply "$lab/udp-reuse-receive-buffer.patch"
    git diff --check
    test "$(git diff --name-only)" = "$src"
    git diff --abbrev=7 -- "$src" | cmp - "$lab/udp-reuse-receive-buffer.patch"
    cmp Cargo.lock "$out/Cargo.lock"
}
function tests_attach() {
    cat "$lab/udp_receive_regression.rs" >> "$src"
    if [[ $1 == B ]]; then cat "$lab/udp_receive_ownership.rs" >> "$src"; fi
}
function prov() {
    git rev-parse HEAD
    rustc -Vv; cargo -V; uname -a; lscpu
    sha256sum Cargo.lock "$lab/udp-reuse-receive-buffer.patch"
    cargo tree --frozen -p trusttunnel --depth 1 | grep -E 'h2 v|tokio v|bytes v'
    echo "SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH"
}
prov | tee "$out/environment.txt"
if [[ $mode == workspace ]]; then
    # Public upstream suite on unmodified ordinary GNU host; the shipping binary is musl only.
    apply_b
    tests_attach B
    cargo test --frozen --workspace -- --test-threads=1 2>&1 | tee "$out/workspace.log"
    cmp Cargo.lock "$out/Cargo.lock"
    exit
fi
test "$mode" = static
case "$(uname -m)" in
    x86_64) arch=x86_64; machine='Advanced Micro Devices X86-64' ;;
    aarch64) arch=aarch64; machine='AArch64' ;;
    *) exit 2 ;;
esac
target="$arch-unknown-linux-musl"
c_target="$arch-linux-musl"
tool="$RUNNER_TEMP/zig-tool"
mkdir -p "$tool/bin"
python3 -m pip download --no-deps --only-binary=:all: --dest "$tool" ziglang==0.15.2
sha256sum "$tool/"*.whl | tee "$out/zig-wheel.sha256"
python3 -m pip install --no-deps --target "$tool/python" "$tool/"*.whl
zig="$tool/python/ziglang/zig"
test "$("$zig" version)" = 0.15.2
for exe in cc c++; do
    cat > "$tool/bin/$exe" <<WRAPPER
#!/usr/bin/env bash
set -e
args=()
while (( \$# )); do
    case "\$1" in
        -target|--target) shift 2 ;;
        --target=*|*/self-contained/crt1.o|*/self-contained/Scrt1.o|*/self-contained/crtbegin.o|*/self-contained/crtend.o|*/self-contained/rcrt1.o|*/self-contained/crti.o|*/self-contained/crtbeginS.o|*/self-contained/crtendS.o|*/self-contained/crtn.o) shift ;;
        *) args+=("\$1"); shift ;;
    esac
done
exec "$zig" $exe -target $c_target "\${args[@]}"
WRAPPER
    chmod 755 "$tool/bin/$exe"
done
for exe in ar ranlib; do
    printf '#!/usr/bin/env bash\nexec "%s" %s "$@"\n' "$zig" "$exe" > "$tool/bin/$exe"
    chmod 755 "$tool/bin/$exe"
done
export ZIG_GLOBAL_CACHE_DIR="$RUNNER_TEMP/tt-zig-global" ZIG_LOCAL_CACHE_DIR="$RUNNER_TEMP/tt-zig-local"
key=${target//-/_}
upper=${key^^}
export "CC_${key}=$tool/bin/cc" "CXX_${key}=$tool/bin/c++" "AR_${key}=$tool/bin/ar" "RANLIB_${key}=$tool/bin/ranlib"
export "CARGO_TARGET_${upper}_LINKER=$tool/bin/cc"
export AR="$tool/bin/ar" RANLIB="$tool/bin/ranlib"
export CMAKE_GENERATOR=Ninja BORING_BSSL_RUST_CPPLIB=c++
export LIBCLANG_PATH=$(dirname "$(find /usr/lib/llvm-* -name 'libclang.so' -print -quit)")
ziginc="$tool/python/ziglang/lib/libc/include"
export BINDGEN_EXTRA_CLANG_ARGS="--target=$target -isystem $ziginc/$arch-linux-musl -isystem $ziginc/generic-musl -isystem $ziginc/$arch-linux-any -isystem $ziginc/any-linux-any"
export RUSTFLAGS="-C target-feature=+crt-static --remap-path-prefix=$root=/trusttunnel"
{
    "$zig" version; cmake --version; ninja --version; rustup target list --installed
    echo "$target $c_target $LIBCLANG_PATH"
    echo "RUSTFLAGS=$RUSTFLAGS"
    echo "BINDGEN_EXTRA_CLANG_ARGS=$BINDGEN_EXTRA_CLANG_ARGS"
    df -h "$RUNNER_TEMP"; cat /proc/meminfo | head -5
} | tee -a "$out/environment.txt"
jobs=4
function build_b() {
    cargo build --frozen --release --jobs "$jobs" --target "$target" --bin trusttunnel_endpoint
    cmp Cargo.lock "$out/Cargo.lock"
}
function verify_elf() {
    local exe=$1
    file "$exe"
    readelf -h "$exe" | grep -F "$machine"
    readelf -l "$exe" > "$exe.program-headers.txt"
    readelf -d "$exe" > "$exe.dynamic.txt"
    ! grep -Eq 'INTERP|Requesting program interpreter' "$exe.program-headers.txt"
    ! grep -q '(NEEDED)' "$exe.dynamic.txt"
    "$exe" --version | tee "$exe.version.txt"
    grep -Fq '1.3.1' "$exe.version.txt"
}
# Same environment and source; build B twice from clean Rust target directories.
# The same directory is recreated at the same path to avoid build-path noise.
apply_b
build_b 2>&1 | tee "$out/build-1.log"
exe="$out/trusttunnel_endpoint-$arch-musl"
install -m 755 "$CARGO_TARGET_DIR/$target/release/trusttunnel_endpoint" "$exe"
verify_elf "$exe" | tee "$out/elf.txt"
sha256sum "$exe" | tee "$out/first-build.sha256"
rm -rf "$CARGO_TARGET_DIR"
build_b 2>&1 | tee "$out/build-2.log"
cmp "$exe" "$CARGO_TARGET_DIR/$target/release/trusttunnel_endpoint"
echo "TT_REPRODUCIBLE arch=$arch sha256=$(sha256sum "$exe" | cut -d' ' -f1)" | tee "$out/reproducibility.txt"
# Test B and source-identical A using the same actual musl target and common fixture.
# Test-only code appended after production ELF is built; not part of ELF.
for label in B A; do
    if [[ $label == B ]]; then apply_b; else cp "$base" "$src"; git diff --exit-code HEAD; fi
    tests_attach "$label"
    cargo test --frozen --release --jobs "$jobs" --target "$target" -p trusttunnel --lib udp_receive_regression -- --nocapture --test-threads=1 2>&1 | tee "$out/$label-udp.log"
    cargo test --frozen --release --jobs "$jobs" --target "$target" -p trusttunnel --lib udp_receive_regression::idle_multiplexer_memory -- --ignored --nocapture --test-threads=1 2>&1 | tee "$out/$label-memory.log"
    grep -q 'TT_MEMORY stage=all_dropped' "$out/$label-memory.log"
    if [[ $label == B ]]; then
        cargo test --frozen --release --jobs "$jobs" --target "$target" -p trusttunnel --lib udp_receive_ownership -- --nocapture --test-threads=1 2>&1 | tee "$out/B-ownership.log"
    fi
done
cp "$base" "$src"
git diff --exit-code HEAD
cd "$out"
find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum | tee SHA256SUMS
sha256sum --strict -c SHA256SUMS
