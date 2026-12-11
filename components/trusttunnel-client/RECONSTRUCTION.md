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
