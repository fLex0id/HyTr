#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tool=$root/assets/toolchain
target=${1:-x86_64-unknown-linux-gnu}
case "$target" in
    x86_64-unknown-linux-gnu) c_target=x86_64-linux-gnu.2.39 ;;
    x86_64-unknown-linux-musl) c_target=x86_64-linux-musl ;;
    *) exit 2 ;;
esac
mkdir -p "$tool/bin"
for exe in cmake ctest; do
    chmod 755 "$tool/cmake/cmake/data/bin/$exe"
    ln -sf "$tool/cmake/cmake/data/bin/$exe" "$tool/bin/$exe"
done
ninja_path=$(find "$tool/ninja" -type f -path '*/scripts/ninja' -print -quit)
chmod 755 "$ninja_path"
ln -sf "$ninja_path" "$tool/bin/ninja"
for platform in gnu musl; do
    case "$platform" in
        gnu) c_target=x86_64-linux-gnu.2.39 ;;
        musl) c_target=x86_64-linux-musl ;;
    esac
    for exe in cc c++; do
        cat >"$tool/bin/$exe-$platform" <<EOF
#!/usr/bin/env bash
args=()
while (( \$# )); do
    case "\$1" in
        -target|--target) shift 2 ;;
        # Zig supplies its own musl startup objects when invoked as the linker.
        --target=*|*/self-contained/rcrt1.o|*/self-contained/crti.o|*/self-contained/crtbeginS.o|*/self-contained/crtendS.o|*/self-contained/crtn.o) shift ;;
        *) args+=("\$1"); shift ;;
    esac
done
exec "$tool/zig-py/ziglang/zig" $exe -target $c_target "\${args[@]}"
EOF
        chmod 755 "$tool/bin/$exe-$platform"
    done
done
for exe in ar ranlib; do
    printf '#!/usr/bin/env bash\nexec "%s" %s "$@"\n' "$tool/zig-py/ziglang/zig" "$exe" >"$tool/bin/$exe"
    chmod 755 "$tool/bin/$exe"
done
export PATH="$tool/rust/bin:$tool/bin:$PATH"
export CARGO_HOME="$tool/cargo-home"
export XDG_CACHE_HOME="$tool/xdg-cache"
export ZIG_GLOBAL_CACHE_DIR="$tool/zig-global"
export ZIG_LOCAL_CACHE_DIR="$tool/zig-local"
export AR="$tool/bin/ar" RANLIB="$tool/bin/ranlib"
export CC_x86_64_unknown_linux_gnu="$tool/bin/cc-gnu" CXX_x86_64_unknown_linux_gnu="$tool/bin/c++-gnu"
export CC_x86_64_unknown_linux_musl="$tool/bin/cc-musl" CXX_x86_64_unknown_linux_musl="$tool/bin/c++-musl"
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER="$CC_x86_64_unknown_linux_gnu"
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER="$CC_x86_64_unknown_linux_musl"
export LIBCLANG_PATH=$(dirname "$(find "$tool/libclang" -type f -name libclang.so -print -quit)")
export CMAKE_GENERATOR=Ninja
export BORING_BSSL_RUST_CPPLIB=c++
export CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_PROFILE_RELEASE_STRIP=none
if [[ $target == x86_64-unknown-linux-musl ]]; then
    ziginc=$tool/zig-py/ziglang/lib/libc/include
    export BINDGEN_EXTRA_CLANG_ARGS="--target=x86_64-unknown-linux-musl -isystem $ziginc/x86_64-linux-musl -isystem $ziginc/generic-musl -isystem $ziginc/x86_64-linux-any -isystem $ziginc/any-linux-any"
fi
export CARGO_TARGET_DIR="$root/assets/server-build"
export TRUSTTUNNEL_VERSION=1.3.1
cd "$root/assets/server-src"
cargo build --locked --release --jobs 2 --target "$target" -p trusttunnel_endpoint
