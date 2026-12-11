# B — independent r2 reconstruction checkpoint (OPEN)

Date: 2026-12-11. This is a working checkpoint, not acceptance. Runtime remains 0.3.6. No approved binary, lock digest, source patch or baseline fixture has been replaced.

## Completed mandatory checks

| Check | Result | Exact revision / evidence |
|---|---|---|
| Component registry, lock, architecture-scoped selection, negative tests | PASS | 761040208efb72052b2da9957384b7d7ab6290d4; [48850607212](https://github.com/fLex0id/HyTr/actions/runs/48850607212), 11/11 |
| Full candidate integration and package | PASS | same revision; [48850607412](https://github.com/fLex0id/HyTr/actions/runs/48850607412), 8/8; Direct, Link, native component reuse and package all passed |
| Independent q2048 historic rebuild | PASS | d9b0c64e3b64f881e63bc7bb495f2e4f14ec840d; [48852517513](https://github.com/fLex0id/HyTr/actions/runs/48852517513), exact approved bytes both architectures |
| Source-patch equivalence | PASS | a26484e16b6833870fed28ea7207802c57814f27; [48858153275](https://github.com/fLex0id/HyTr/actions/runs/48858153275), 2/2 |
| Menu characterization | PASS | 59c3e58971d6199922808a05f0d3ebe0642286a5; [48857096599](https://github.com/fLex0id/HyTr/actions/runs/48857096599); latest revision run 48858153202 not yet confirmed at checkpoint |
| r2 graph and toolchain preflight | PASS | 59c3e58971d6199922808a05f0d3ebe0642286a5; [48857096560](https://github.com/fLex0id/HyTr/actions/runs/48857096560); both architectures passed exact root graph audit and dependency compilation reached NativeLibsCommon |
| r2 complete independent candidate build and config/ELF tests | FAIL in preceding run, retry required | 48857096560; path-contract fix a26484e16b6833870fed28ea7207802c57814f27; [48858153232](https://github.com/fLex0id/HyTr/actions/runs/48858153232) IN_PROGRESS when recorded |
| r2 frozen offline replay and exact new candidate byte comparison | NOT RUN to completion | same latest run; do not mark PASS until both jobs finish |

Candidate package artifact 16558464040, ZIP SHA256 `2e1722c34df1a85e4fcc7849b6fa40c0b50ab3c478dec7969a3a5b51453a6d83`. Packaging checks both tested-installer and tested-lock digests before archiving. Installer SHA256 remains `6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff` (exact A baseline); lock SHA256 `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53`. [Git diff from tested integration revision](https://github.com/fLex0id/HyTr/compare/761040208efb72052b2da9957384b7d7ab6290d4...a26484e16b6833870fed28ea7207802c57814f27) contains only new independent component recipes, related workflows and documentation; no runtime/assembler/registry/lock or main integration workflow changes. This establishes unchanged integrated inputs, not an assertion that new recipe CI passed.

## Historical and reconstructed provenance

- Exact TrustTunnelClient, NativeLibsCommon and DnsLibs commits; ordinary source patches already proven equivalent.
- Original run 48800762799 jobs 150037990184/150037990104 yield **all 25 full historical package refs** per arch, including 20 locally built PREVs recovered from final `Full package reference:` log records. [Evidence](r2-historical-full-package-refs.json). The original observed graph log had only the five downloaded PREVs. Actual historical package archives, original provider bytes, wheel hashes and a complete immutable runner image were not retained.
- Reconstructed provider v8.2.3 archive SHA256 `b0c9d803c92432316416d5281c098014947869c5fd43db0909bb9be2a7c52c27`; not claimed historically identical. Python 3.13.18, Conan 2.35.0, LLVM 21.1.8, runner CMake 3.31.6, actual Ninja 1.13.2; exact 19-wheel hashes and selected tool binary hashes per architecture. Conan's cmake tool requirement 3.31.12 is separately pinned.
- The x86 runner has two observed full dpkg inventories (AWS/Azure), each separately identified; drift in any expected hash rejects build. The new environment is checked, not captured as a durable VM image. Replay tests are limited to the captured build environment and the saved exact package archive; source reproducibility of every third-party dependency on arbitrary future environments is not proven.
- Root graph: 27 dependency nodes, 25 distinct refs per arch; three gtest nodes with identical package identity. Actual acquired graph hashes are recorded in graph-shape.json; every duplicate and graph edge checked. No relaxation of versions, recipe hashes, package IDs or downloaded PREVs.

## Diagnostic trail

| CI | Failure / evidence | Correction |
|---|---|---|
| 48854692720 | audit import path | c6666a0 |
| 48854843401 | acquisition passed; upstream JSON output contract rejected | 39a9444 |
| 48855505398 | Conan does not download locked PREV automatically; x86 runner inventory drift | 67d2fc4 |
| 48856331647 | graph acquired; duplicate test nodes found | 59c3e58 (exact topology and multiplicity) |
| 48857096560 | both graphs passed; NativeLibsCommon nested CMake provider activated in isolated cache named conan-home | a26484e (isolated conan2 path, no change to root audit) |

Last failed build diagnostic archives: x86 16561766451 SHA256 `802e7809995629a3edd293833c0de8a112d931b4db506756a9ed2b91d7e47a34`; ARM 16560617358 SHA256 `8e066d34e85f46e82e95540e7426c0eb9d28ed0aada378f93c18c0e9a88ea777`. Logs show upstream CMakeLists.txt condition `if(NOT CMAKE_INSTALL_PREFIX MATCHES "conan2")`; original installation under ~/.conan2 did not activate nested provider. Correction uses private conan2 directory in both build and replay, rather than bypassing the wrapper.

## Gate status and exact continuation

B remains OPEN; C not started. Inspect 48858153232 and 48858153202 on exact recipe SHA a26484e. Require both native jobs complete, successful config/ELF checks, full resolved dependency archive+identity, new byte-identical offline replay, and historical comparison recorded separately. A difference from original r2 bytes is not permission to promote. If replay fails, diagnose its actual output; no synthetic PASS. Preserve durable report and finalize B only after actual mandatory checks. Main and QA refs verified unchanged: e19754db6668e836804e85883c326455c02c0b97 and 77924975f02eea5e88a47463d306371e52462062. No production VPS access, stable release, or candidate promotion.
