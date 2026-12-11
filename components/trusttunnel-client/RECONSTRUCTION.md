# r2 independent reconstruction (B)

Historical approved r2 bytes are immutable. The original build used a mutable
NativeLibsCommon provider URL, unpinned wheel hashes and a hosted runner image.
The preserved logs do not establish the full historical environment. A new
candidate is therefore **not** an approved replacement even if it runs.

The reconstruction locks three upstream source commits, four existing
patch inputs (including the separate review-only network-monitor source patch),
the reconstructed provider archive SHA256, exact observed toolchain/package
versions and 25 Conan recipe/package IDs per architecture. Conan 2.35.0 lock
schema 0.5 is used; downloaded package revisions are pinned and checked,
locally built revisions are recorded after compilation. The pre-build graph
must match the historical observations; any mismatch fails. The CMake provider
is installed from the pinned archive before invoking CMake (no latest).
The signed LLVM APT key is restricted to that repository and checked against
the published fingerprint at https://apt.llvm.org/. No fetched shell script.

Python wheels are initially acquired at exact versions, then installed offline
with hashes. Wheel hashes, full dpkg list, selected toolchain binary hashes,
resolved Conan graph/lock and build identity are captured as new evidence.
A future replay must use these exact inputs, including an independently
retained immutable build environment and source/package cache; until that
replay succeeds, do not claim new-process reproducibility. The current workflow
is a strict reconstruction audit, not a release or certification.
Compare historical SHA separately; never rewrite approved r2 digests.

## Captured environment lock (first reconstruction)

[Run 48854843401](https://github.com/fLex0id/HyTr/actions/runs/48854843401) completed acquisition on both architectures. Artifacts 16559882566 and 16558819202 were downloaded and their ZIP and provider SHA256 verified locally. The actual CMake is 3.31.6, Ninja 1.13.2 (the runner's /usr/local/bin/ninja shadows the installed APT 1.11.1). Captured exact 19-wheel locks, complete dpkg inventory hashes, tool binary hashes, image identifiers and tool version output hashes are now enforced, not regenerated. These are new captured inputs, not evidence that the historical wheel bytes were identical. The initial compilation stopped before graph resolution: the provider passes --format=json, which the first strict wrapper incorrectly rejected. The corrected wrapper preserves validated graph JSON on stdout and audit diagnostics on stderr. Future environment drift fails closed; the hosted runner labels are not durable immutable images, so a separate offline/portable replay remains required.

## Recovered historical binary package references

The complete original build logs (run 48800762799, jobs 150037990184 and
150037990104) also contain the final `Full package reference:` records.
All 20 locally built package revisions, plus the 5 downloaded revisions,
are now preserved per architecture in
[historical full refs](../../docs/validation/0.4.0/r2-historical-full-package-refs.json).
These supplement the earlier graph-resolution observations; the actual historic
package bytes and complete runner environment were not retained. Do not equate
these references with a recovered binary cache or modify the approved asset SHA.

## Isolated Conan cache path contract

Run 48857096560 passed the locked root graph validation on both architectures
and compiled dependencies up to NativeLibsCommon. Its pinned CMakeLists.txt
(9d05accbe1f22764350fd5dcd6726244be0b2b96) enables a nested dependency provider
when CMAKE_INSTALL_PREFIX does not match "conan2". The private cache named
conan-home inadvertently activated this provider; the root-only wrapper
correctly rejected reentry. Both build and replay now use an isolated
conan2 directory to preserve the original upstream CMake contract. No lock,
patch or production code change; compilation and offline replay still require
verification.
