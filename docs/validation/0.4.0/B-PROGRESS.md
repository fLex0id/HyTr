# B — working checkpoint (not final acceptance)

Date: 2026-12-11. **B OPEN**. A-gate: [A-GATE.md](A-GATE.md), report commit `eb0b38193e352ce56dd4f46080e0b417e316e38d`.

## Implemented code and exact tested revisions

| Commit | Scope |
|---|---|
| `14c63e423e902595811008662881a01f9baa7143` | registry with frozen versions / architecture-specific asset digests |
| `b1710392c9ff024899dc6b48ec5d10b503dbb744` | deterministic lock generation, strict validation, safe acquisition, GPG, native component workflow |
| `761040208efb72052b2da9957384b7d7ab6290d4` | inherited assembler and integration use lock; independent CI chooses changed component identities; candidate sidecar lock digest |
| `d9ca22c74505daaac0b31fb15f2c3f9aba75da36` | ordinary pinned patches and historical C++ provenance |
| `f57763eda7fcad406cb659d78b338221fa52e62e` | isolated q2048 rebuild audit |
| `d9b0c64e3b64f881e63bc7bb495f2e4f14ec840d` | correction of historical build inputs after failed q2048 audit |

Lock SHA256: `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53`, as recorded by [registry job](https://github.com/fLex0id/HyTr/actions/runs/48850607212/job/150214703883). Current installer remains v0.3.6 at this gate to compare exact bytes, not a released 0.4.0. No approved versions or asset digests changed. Build-time Python >=3.11 only; no new VPS dependency.

## Test evidence

- [Independent component CI 48850111815](https://github.com/fLex0id/HyTr/actions/runs/48850111815): 11/11 PASS, first resolver.
- [Independent component CI 48850607212](https://github.com/fLex0id/HyTr/actions/runs/48850607212): 11/11 PASS, integrated resolver; 9 unit tests PASS; all five exact components natively run on each architecture, official TT GPG verification, repeat cache verification. Lock regeneration produced no tracked diff. Isolation test for changed sing-box x86_64 affects only that architecture; patched source input change affects only that component; tampered lock/cache/hash and unsafe archive are rejected.
- [Menu CI 48850607201](https://github.com/fLex0id/HyTr/actions/runs/48850607201): PASS, 66 transcripts. [Direct comparison](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150215176565) PASS: exact reference installer, frozen CLI and expanded contracts. No baseline changes.
- [Source equivalence CI 48851579468](https://github.com/fLex0id/HyTr/actions/runs/48851579468) and [48851850550](https://github.com/fLex0id/HyTr/actions/runs/48851850550): 2/2 PASS each. Ordinary TT/NLC patches match legacy source transformations exactly, QUIC fork source checksum verified and normalized patch matches legacy experiment.

Main candidate [48850607412](https://github.com/fLex0id/HyTr/actions/runs/48850607412), code `7610402`, last observed:
| Job | Status | Evidence |
|---|---|---|
| preflight | PASS | [job 150214881828](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150214881828) |
| Reuse immutable published q2048 binaries | PASS | [job 150214882588](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150214882588) |
| Reuse immutable verified TTClient r2 (x86_64) | PASS | [job 150214882776](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150214882776) |
| Reuse immutable verified TTClient r2 (aarch64) | PASS | [job 150214882976](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150214882976) |
| hysteria-arm-smoke | PASS | [job 150215067521](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150215067521) |
| integration (direct) | PASS | [job 150215176565](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150215176565) |
| integration (link) | IN_PROGRESS | [job 150215176610](https://github.com/fLex0id/HyTr/actions/runs/48850607412/job/150215176610) |

Additional source run [48852517183](https://github.com/fLex0id/HyTr/actions/runs/48852517183): hysteria PASS, trusttunnel PASS.
Rebuild retry [48852517513](https://github.com/fLex0id/HyTr/actions/runs/48852517513): rebuild PASS.
Additional PTY [48852517296](https://github.com/fLex0id/HyTr/actions/runs/48852517296): menu-contracts IN_PROGRESS.

## q2048 failed audit: real evidence and corrective action

[48851850597](https://github.com/fLex0id/HyTr/actions/runs/48851850597) failed because the upstream workspace sum file was updated. Artifact 16558013791 downloaded; verified ZIP SHA256 `7b2854be19e23d31ba713b99cde6f6a2c29e904bc9ec4edb1432a7f9ba81d6a5`. Local actual rebuilt SHA256:
- amd64 `632d395cdb32d5ab5981364506106c63e8c3097cc82c6c6a27a6044db0766605`
- arm64 `2f6f17b0d04842b8d67ea61c7e5395e5bb72dc20449037944359ab8c5c5bbeaf`

These bytes are **not approved**. Compare amd64 Go buildinfo with exact released binary: dependency versions and checksums match; differing replacement path and absent VCS stamp. The fixed recipe recreates the historical local replacement path, uses a complete Git clone and explicit VCS stamping, checks exact workspace-sums patch (8 added/2 removed go.mod checksums) and rejects any other dependency-file changes. No change to approved hashes. Retry required; if still mismatched inspect artifact and fail closed, do not approve a different binary.

## Remaining mandatory B work

- Inspect exact candidate packaging/link and q2048 rebuild results, diagnose further differences if any.
- Reconstruct/enforce complete independent r2 build inputs. Actual historical build log records Python 3.13.18, Conan 2.35.0, Clang 21.1.8, Ninja 1.11.1-2, 25 package refs per architecture, DnsLibs commit `58b8c047a651679906cf58c384450e0c5787a628` (checkout log confirms short SHA), NativeLibsCommon `9d05accbe1f22764350fd5dcd6726244be0b2b96`. See [observed-r2-toolchain.json](../../../components/trusttunnel-client/observed-r2-toolchain.json). Found an additional historical mutable dependency: upstream `cmake/conan_bootstrap.cmake` downloads NativeLibsCommon `conanfiles.tar.gz` from latest. Release v8.2.3 was published before original build; current tag-specific asset SHA256 `b0c9d803c92432316416d5281c098014947869c5fd43db0909bb9be2a7c52c27`. This is a reconstruction candidate, not proven historical archive bytes because original build did not record its hash. Pin and test actual provider archive, recipe refs, package source checksums and toolchain before approving any rebuild.
- Bind new local recipe files/patch hashes and full dependency locks to build identities; current reuse identity is for exact approved release bytes plus recorded provenance, not full historical reproducible build ID. Independent source-rebuild approval and native rebuild tests remain incomplete. Demonstrate actual changed-component-only workflow (selection logic and unit test already pass; no upstream version changes to the frozen product).
- Installer lock embedded and runtime transaction/update policy are later C/D tasks; current B transitional assembler generates sidecar and verifies identical baseline installer. Official latest behavior of legacy runtime deliberately not changed at B; D must replace it with approved-only transaction manager, keeping CLI contracts.

## Safety and scope

Latest stable release checked through API: `v0.3.6`. main `e19754db6668e836804e85883c326455c02c0b97`; QA `77924975f02eea5e88a47463d306371e52462062`. No changes to these branches or stable releases; no VPS access. Source-rebuild CI has contents:read and no publication job. Direct local clone remains unavailable (DNS), GitHub connector and CI used for work; local exact historical/diagnostic archives available and checked. B gate not closed; C not started. No automatic background development.

## Confirmed q2048 rebuild checkpoint

[Retry CI 48852517513](https://github.com/fLex0id/HyTr/actions/runs/48852517513) **PASS**; exact tested recipe SHA `d9b0c64e3b64f881e63bc7bb495f2e4f14ec840d`. [Job 150221481375](https://github.com/fLex0id/HyTr/actions/runs/48852517513/job/150221481375) shows both required VCS metadata records and two successful approved SHA256 checks: amd64 PASS, arm64 PASS. Rebuilt SHA256 matches the published approved assets for both architectures (amd64 `8e525e23ef6edbb94a282577f9f00025e0b52c1daadbdbf9d207bfaa8acb128e`, arm64 `c484b682f3b1cc88241b30247ade4026a5431cf6f5d4644d7cc3200d6d36a045`). Artifact 16558274291, ZIP SHA256 `815856415e83f798bf9dbf4db2990c7eab19bf8c502d2d99379c2f2b337eca38`, expires 2027-03-11T18:54:58Z. Thus original q2048 binaries were reproduced from pinned source and the corrected historical recipe, not replaced. Native smoke of these exact bytes is already PASS in component CI. No publication or promotion.

Latest main CI observations: preflight PASS; Reuse immutable published q2048 binaries PASS; Reuse immutable verified TTClient r2 (x86_64) PASS; Reuse immutable verified TTClient r2 (aarch64) PASS; hysteria-arm-smoke PASS; integration (direct) PASS; integration (link) IN_PROGRESS. Latest PTY: menu-contracts PASS. B remains open for R2 reconstruction, recipe input identities and final gate checks.
