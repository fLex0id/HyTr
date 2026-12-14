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

## B2 — two independently restored offline builds

D3 closed on exact CI 49124349663; owner accepted the new comparison method
on 2026-12-13. Prior archives 16561518718 and 16561144749 show actual
Conan build-vs-restored layout differences (UUID vs reference-hash path),
including DT_RUNPATH and DWARF; see [B2-ELF-ANALYSIS.md](https://github.com/fLex0id/HyTr/blob/d907ebe7cd160e8c513544f34f05ecea2c9f8a05/docs/validation/0.4.0/B2-ELF-ANALYSIS.md).

Acquisition is not one of the two comparison builds. It verifies the
original graph, exact source and toolchain, builds dependencies and captures
the complete resolved cache archive and package references. Two subsequent
separate unprivileged network namespaces each clone the immutable original
source into the same empty path, restore a fresh Conan cache at the same
absolute path, and use only the exact archived graph with --no-remote and
--build=never. Neither reuses the other's source/build/cache. They bind the
same source snapshot archives, wheels, package inventory, compiler binaries,
resolved cache and graph identity; fix locale, timezone, umask and source
epoch; record absolute paths and full compile/link commands. Each must pass
33 tests, native version and linkage checks. Compare complete unstripped
ELF bytes, not normalized ELF or just debug sections. Historical approved
r2 digest comparison is independent and never authorizes promotion.

Reproduction conditions: exact architecture and hosted image inventory in
locks/environment.json, exact tool paths/hashes, source commit objects,
archived source snapshots, exact wheels/provider/cache/graph, identical
absolute source/cache paths, unprivileged build UID and offline network
namespace. The inventory and artifact allow controlled replay; the hosted
image is not a permanent exported VM image, so do not claim portable
reproduction on an arbitrary future runner. Archive and retain the evidence
before expiry. Neither approved asset nor its lock is changed.


## B2 FINAL PASS — 2026-12-13

Exact tested recipe a4c80a6d2284dd84291b2995c73e7c031ba85022, [run 49130806303](https://github.com/fLex0id/HyTr/actions/runs/49130806303), 3/3 SUCCESS. Native jobs 151133222594 (x86_64), 151133222599 (aarch64). Two separately clean offline source trees and restored caches in separate network namespaces, same paths, exact graph of 25 packages, identical compile/link command files and environment, 33/33 tests per build. Whole unstripped ELF cmp PASS on each architecture. Initial acquisition build is not a comparator.

| Arch | Artifact id | ZIP SHA256 | Both offline ELF SHA256 | Bytes |
|---|---|---|---|---|
| x86_64 | 16682734848 | e1d357482d939e4bca06c0ee9cde3dea401545137e5541912ef512b1130162d2 | 535a3f3f7aa67d2b29f718417f3cc59f37032498fe3c5284ea5018bf96b48029 | 120106016 |
| aarch64 | 16683494549 | c86fce15daba1425f73185642d97db429473556d4e7f44faa16d6b93a826e588 | 486747186640c458ebf6aa225cd5baaebd467145bf58cf7f7b5f19d7754ce80b | 119153680 |

Independently downloaded both ZIP archives; verified actual ZIP SHA256, every resolved-input digest, source archive manifests, acquisition and both offline binary manifests, cache SHA, exact identity/refs/compile/link/environment equality, and streamed whole binary byte comparison. All PASS. Both offline historical comparisons: HISTORICAL_BYTES_DIFFER_UNAPPROVED. No approval or promotion of these rebuilt assets. Approved r2 and components.lock.json remain unchanged.

Build identity x86_64 9dcb38330ea1c39fb773cef26fd089fdc682dd7cc93a785821933f88c7b89c76; aarch64 c37164697b91c1a1a37920508f8d1546b1d95bb60d20823eb0127918134e1768. Exact restored cache SHA256 x86_64 25f15abdd004d56df9de72107948ee35f125eea58f96dc106074c306603c3f74; aarch64 fe7ab58204ac3600763d659cbf62e239805b8a64fc282956192fcc533f6f2359. Source snapshots (both): client f031e095ee3027906271360e74b7be70fda7bc3495f95b3d5089c373a9503796; native b6dfb7c4e96081b096caab1e2ead4154aeb1ad51464f11cd91a48cc496315008; DNS 6469b5f264e40a428ea31d2e18ea07e250e4c23ec73c994e16e8669372fcb3d4. Hosted images ubuntu24/20261129.29.1 and ubuntu24-arm64/20261207.207.1. Source /home/runner/work/HyTr/HyTr/upstream; cache /home/runner/work/_temp/r2/conan2; LC_ALL=C, TZ=UTC, SOURCE_DATE_EPOCH=1795103134, umask 0022. Exact tool inventory, wheel locks, provider, source archives, resolved cache/graph, commands and full binaries retained in CI artifacts (90 days); preserve offline copies before expiry. No permanent VM image was captured; reproducibility demonstrated for the controlled identical environment and dependency archive, not arbitrary future hosted images or historical full dependency rebuild. This is the owner-approved B2 gate. B2 CLOSED, proceed E. Historical byte identity remains unproven, not a blocking criterion under the approved comparison method.
