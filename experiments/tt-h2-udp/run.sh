#!/usr/bin/env bash
set -euo pipefail

lab=$(realpath "$(dirname "$0")")
out="$GITHUB_WORKSPACE/out"
export CARGO_NET_OFFLINE=true
test "$(uname -m)" = x86_64
test "$(git rev-parse HEAD)" = "$UPSTREAM"
git diff --exit-code HEAD
mkdir -p "$out"
cp Cargo.lock LICENSE "$lab/udp.patch" "$lab/run.sh" "$out/"
{
  echo "TrustTunnel/TrustTunnel@$UPSTREAM"
  echo "$GITHUB_REPOSITORY@$GITHUB_SHA  run=$GITHUB_RUN_ID  attempt=$GITHUB_RUN_ATTEMPT"
  echo "TRUSTTUNNEL_VERSION=$TRUSTTUNNEL_VERSION"
  echo "CARGO_PROFILE_RELEASE_DEBUG=$CARGO_PROFILE_RELEASE_DEBUG"
  echo "CARGO_PROFILE_RELEASE_STRIP=$CARGO_PROFILE_RELEASE_STRIP"
  rustc -Vv
  cargo -V
  cc --version
  getconf GNU_LIBC_VERSION
  sha256sum Cargo.lock
  cargo tree --frozen -p trusttunnel --depth 1 | grep 'h2 v0.3.27'
} | tee "$out/environment.txt"

apply_patch_b() {
  git apply --check "$lab/udp.patch"
  git apply "$lab/udp.patch"
  git diff --check
  git diff | cmp - "$lab/udp.patch"
  cmp Cargo.lock "$out/Cargo.lock"
}

build_endpoint() {
  local name=$1
  local exe="$out/$name/trusttunnel_endpoint"
  local cmd=(cargo build --frozen --release --bin trusttunnel_endpoint)
  echo "$name: ${cmd[*]}" | tee -a "$out/environment.txt"
  "${cmd[@]}"
  cmp Cargo.lock "$out/Cargo.lock"
  install -Dm755 target/release/trusttunnel_endpoint "$exe"
  {
    file "$exe"
    ldd "$exe"
    "$exe" --version
    readelf -V "$exe" | grep -oE 'GLIBC_[0-9.]+' | sort -Vu | tail -1
  } | tee "$out/$name/elf.txt"
  grep -q 'x86-64' "$out/$name/elf.txt"
  grep -q '1\.3\.1' "$out/$name/elf.txt"
}

component_tests() {
  local name=$1 count=$2
  local src=lib/src/http2_codec.rs
  cp "$src" "$RUNNER_TEMP/codec.rs"
  {
    echo
    echo '#[cfg(test)]'
    echo 'mod udp_capacity_tests {'
    cat "$lab/common.rs"
    if [[ $name == B ]]; then cat "$lab/patched.rs"; fi
    echo '}'
  } >> "$src"
  rustfmt --edition 2021 "$src"
  cargo test --frozen -p trusttunnel --lib --features tokio/test-util udp_capacity_tests -- --nocapture 2>&1 | tee "$out/$name-tests.log"
  grep -Fq "test result: ok. $count passed; 0 failed" "$out/$name-tests.log"
  cp "$RUNNER_TEMP/codec.rs" "$src"
}

case "$1" in
  pair)
    build_endpoint A
    git diff --exit-code HEAD
    apply_patch_b
    build_endpoint B
    git diff | cmp - "$lab/udp.patch"
    if cmp -s "$out/A/trusttunnel_endpoint" "$out/B/trusttunnel_endpoint"; then
      echo 'Unexpected identical executables' >&2
      exit 1
    fi
    ;;
  tests)
    cp "$lab/common.rs" "$lab/patched.rs" "$out/"
    component_tests A 1
    git diff --exit-code HEAD
    apply_patch_b
    component_tests B 9
    git diff | cmp - "$lab/udp.patch"
    make lint-rust 2>&1 | tee "$out/lint-rust.log"
    make test 2>&1 | tee "$out/workspace.log"
    npm install --prefix "$RUNNER_TEMP/md" --no-audit --no-fund --ignore-scripts markdownlint-cli@0.45.0
    PATH="$RUNNER_TEMP/md/node_modules/.bin:$PATH" make lint-md 2>&1 | tee "$out/lint-md.log"
    cmp Cargo.lock "$out/Cargo.lock"
    ;;
  *) exit 2 ;;
esac
cd "$out"
find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum | tee SHA256SUMS
sha256sum --strict -c SHA256SUMS
