# TrustTunnel Server 1.3.1 — standalone receive-buffer correction for HYTR 0.4.7

This experimental directory is separate from HYTR main, release artifacts and the
previous HTTP/2 credit-wait patch. Source is exactly upstream
`113cdc89559b9d2698e1477b3d0af89e95c0b7cf`. HYTR-Link is out of scope.

- [Minimal production patch](udp-reuse-receive-buffer.patch)
- [Technical review and acceptance report](REVIEW.md)
- [English upstream submission draft](UPSTREAM.md)
- [Regression fixtures, raw evidence and hashes](evidence/)

## Reproduce the builds and tests

Use a fresh Ubuntu 24.04 Linux VM on native x86_64 or aarch64. The
workflow uses four parallel build jobs from a native runner with sufficient
memory/disk for Rust and BoringSSL. The test tools do not enter the endpoint
ELF. Do not run these commands against an installed/executing endpoint.
The required prerequisites include rustup, Python 3/pip, Git, clang/libclang,
CMake, Ninja, pkg-config, binutils and the ordinary native C/C++ toolchain.
Build inputs: Rust 1.95.0 and target std, Zig 0.15.2 (wheel hash recorded),
pinned upstream Cargo.lock, source patch, `TRUSTTUNNEL_VERSION=1.3.1`,
`SOURCE_DATE_EPOCH` from upstream commit. The builder fetches only the pinned
lock dependencies and then uses `--frozen` offline Cargo builds/tests.

```bash
git clone https://github.com/fLex0id/HyTr.git hytr-review
git -C hytr-review checkout experiment/tt-1.3.1-udp-reuse
lab="$(realpath hytr-review/experiments/tt-udp-reuse)"
git clone https://github.com/TrustTunnel/TrustTunnel.git tt-source
cd tt-source
git checkout --detach 113cdc89559b9d2698e1477b3d0af89e95c0b7cf
rustup toolchain install 1.95.0 --profile minimal
rustup target add "$(uname -m)-unknown-linux-musl" --toolchain 1.95.0
export RUSTUP_TOOLCHAIN=1.95.0
export RUNNER_TEMP="$(mktemp -d)"
cargo fetch --locked
bash "$lab/build-and-test.sh" "$RUNNER_TEMP/out" static
(cd "$RUNNER_TEMP/out"; sha256sum -c SHA256SUMS)
```

The script verifies upstream revision and lock SHA before applying exactly
the patch. It builds twice from separately cleaned Rust target directories
at the same path and compares ELF bytes. It checks executable machine,
absence of PT_INTERP and DT_NEEDED, and executes the binary's `--version`
natively. It runs the same UDP regression/memory fixture for A and B and
adds an ownership test only to B. The source is restored at successful
completion. The outgoing directory contains the patched ELF, checksums,
toolchain evidence, build logs, test outputs and original license. No
release or deployment occurs. Reproducible **in this recorded build
environment** does not imply hashes from arbitrary future Ubuntu or Zig
images; retain exact versions and compare the artifact checksums.

For the full existing upstream workspace suite from a fresh checkout:
`bash "$lab/build-and-test.sh" "$RUNNER_TEMP/out-workspace" workspace`.
GNU is used only as upstream test execution host, not as the candidate
deployment libc. Run on a disposable VM; the test checkout is modified
by adding test fixtures and should be discarded afterward.

The native ARM64 CRT wrapper was corrected after the first runner showed
duplicate Rust/Zig startup objects. The production patch did not change.
The AMD64 and ARM64 results are tied to the exact workflow revisions in
the evidence index. 

For upstream review only, [a rebased patch against master
fadeef965](udp-reuse-receive-buffer-upstream-master.patch) is provided.
It was checked for applicability, not built or tested; do not use
it to build the HYTR 0.4.7 candidate.
