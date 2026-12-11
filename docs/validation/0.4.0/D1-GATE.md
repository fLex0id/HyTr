# D1 — approved runtime component inspection (PASS)

Input global C PASS 11111f9cf80721ef47dc0a06fc5a47544812e901. Owner authorized changed installer SHA; C remains the immutable byte-identical reference. D1 introduces a shared authentication/preparation module (build/component_common.py) extracted from the tested B1 registry without duplicated download, extraction, signature or smoke algorithms. TOML parsing remains build-only; runtime uses Python 3.9-compatible standard library. The standalone installer embeds exact canonical lock bytes, SHA256 and the existing signing key, validated on every inspection. Component identity selection uses the same role/mode and architecture matrix. No approved versions, hashes, baseline fixtures, existing installation algorithms, configs, services, certificates, keys, user records or pairing state changed.

## D1 interface

- hytr components status [NAME]: offline informational JSON. Shows approved artifact version/hash, actual on-disk executable SHA256 and running service PID/executable SHA256 separately. A patched raw artifact can be compared directly. Official archive SHA is not treated as an executable SHA: official executable approval/version is unknown in offline status until authenticated reference bytes are available. No version probe executes the installed binary. Running process is sampled twice and read through /proc/PID/exe, not through its current path on disk.
- hytr components check [NAME]: obtain and authenticate exact approved artifacts in a private temporary directory; native version smoke only after verification; no installation.
- hytr components verify [NAME]: compare installed and running bytes with approved raw digest or executable derived from a freshly authenticated official archive; unknown/mismatch fails closed. Stopped service is reported separately from integrity. No persisted approval is inferred from VERSION files.
- All explicit inspection operations use existing global lock and ownership checks, before py_install or any live configuration/service writes. A wrong role/mode or unknown action is rejected rather than triggering update. The historical no-argument components update remains temporarily unchanged until D2/D3; **D1 is not an approved-only update manager yet**. No release.
- Interim build version remains 0.3.6 strictly as a non-production development checkpoint, so existing UI/version contracts are still exact; version promotion and help/menu additions belong to D3/E. The candidate packaging workflow only publishes on main; no merge.
- Official verification may require network access; if unavailable it is NOT verified. D2 adds durable transactional evidence and rollback, not a bypass of authentic verification.

## Mandatory gates

1. Shared registry unit tests, exact approved lock regeneration, full native matrix after shared verification-source refactor; no changed approved artifacts.
2. Actual embedded Python unit tests, including exact lock/key, malformed/rehashed lock, all role/mode/architecture selections, unknown/incompatible names, offline status, official archive vs executable, raw digest, actual file type/permissions, real /proc process executable, PID race, CLI failure path.
3. Native read-only check on all five approved components through the actual embedded manager, not merely the development module.
4. Existing 11 CLI, 51 renderer/menu/pinning contracts, 66 PTY transitions, negative comparator, canonical-only clean build with exact reproducible candidate bytes and unchanged lock, original regressions and full Direct/Link matrix. Whole-installer baseline byte cmp replaced by functional comparison because D introduces new code (explicit owner authorization); no change to frozen results.
5. Exact-revision packaged candidate must bind both tested SHA manifests. No D2 until applicable D1 mandatory checks completed. New runtime-specific tests distinguish unit fixtures from actual native checks.

D2 still requires durable authenticated snapshots, all-artifact prepare-before-commit, targeted activation, explicit rollback, deterministic interruption recovery and actual Linux fault-injection tests; no new background services.

## First D1 CI — FAIL (new test expectation)

48876624479 preflight 150306943094: build and 11 Link unit tests PASS, new D1 tests 8/9. The new exact role-set assertion listed hytr-client before hysteria2, contrary to the documented deterministic lexical sort; Python lexical order is hysteria2, hytr-client, sing-box. Corrected the new test's order while retaining exact equality and all incompatible-selection assertions. No production code, approved lock, or frozen test changed. Registry job 150306941913 PASS. Re-run mandatory.

## D1 retry evidence — partial PASS, gate remains OPEN

Shared component source unchanged between c925a7b and df13837 (test-only correction). Native component [CI 48876624449](https://github.com/fLex0id/HyTr/actions/runs/48876624449) **11/11 PASS**, including registry 10 unit tests, exact lock regeneration, and real native verification/reuse for all five components on both architectures.

| Job | Result | ID |
|---|---|---|
| registry | PASS | 150306941913 |
| native (sing-box, x86_64, ubuntu-24.04) | PASS | 150307030333 |
| native (hytr-client, aarch64, ubuntu-24.04-arm) | PASS | 150307030365 |
| native (hysteria2, x86_64, ubuntu-24.04) | PASS | 150307030369 |
| native (trusttunnel-client, aarch64, ubuntu-24.04-arm) | PASS | 150307030379 |
| native (hysteria2, aarch64, ubuntu-24.04-arm) | PASS | 150307030387 |
| native (trusttunnel-client, x86_64, ubuntu-24.04) | PASS | 150307030422 |
| native (trusttunnel-server, aarch64, ubuntu-24.04-arm) | PASS | 150307030426 |
| native (sing-box, aarch64, ubuntu-24.04-arm) | PASS | 150307030473 |
| native (trusttunnel-server, x86_64, ubuntu-24.04) | PASS | 150307030588 |
| native (hytr-client, x86_64, ubuntu-24.04) | PASS | 150307030629 |

[Retry main CI 48876765994](https://github.com/fLex0id/HyTr/actions/runs/48876765994) preflight 150307590498 PASS: 9/9 embedded manager tests, 11 Link unit tests, old regressions/TP compatibility; native embedded `check` successfully fetched, verified and executed version smoke on all five approved artifacts (no system installation). Candidate SHA256 `e486482aaceaa652bdc8fcade86862f359e8ff45ee286e8669d746053079d05a`, lock unchanged `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53`. Both approved r2 and q2048 reuse plus ARM smoke PASS. Original focused run 48876624446 failed on the same new unit-test ordering error; no frozen comparison failure. Added missing test path filters to focused workflow at 10c994f8b85b46c0cb8a21932a7064875f2599c7; no runtime or test differences from df13837. [Focused retry 48876869066](https://github.com/fLex0id/HyTr/actions/runs/48876869066) and full Direct/Link/package still require actual final results. No D2 runtime changes before D1 gate.

## Focused retry — PASS, full D1 gate remains OPEN

CI 48876869066 / job 150307798509: 11 exact CLI comparisons, 51 frozen contracts, negative comparator, 9/9 D1 tests, 66 complete PTY transcripts, clean canonical-only assembly with matching installer e486482aaceaa652bdc8fcade86862f359e8ff45ee286e8669d746053079d05a and unchanged lock PASS. PTY archive 16568704062, SHA256 d1c81278b737b3700cbf3d287269754dbaa9b1a038286b03a188b044a3a89fcd. The diff between main retry df13837 and current 55e2570eb15aeda0ebb98484156fce5a5e8146ca is only focused workflow test path filters and documentation; no runtime, lock or original fixture edits. Actual main retry status:

| Job | Status | ID |
|---|---|---|
| Reuse immutable verified TTClient r2 (aarch64) | success | 150307589897 |
| Reuse immutable published q2048 binaries | success | 150307590358 |
| preflight | success | 150307590498 |
| Reuse immutable verified TTClient r2 (x86_64) | success | 150307590761 |
| hysteria-arm-smoke | success | 150307779491 |
| integration (direct) | in_progress | 150307874709 |
| integration (link) | in_progress | 150307874876 |

D2-DESIGN.md records preparation only. Final full D1 gate requires remaining integration and packaging conclusions; not inferred from prior C. main, QA and B2 branch refs unchanged. No release.


## Final D1 gate — PASS

Verified in resumed engineering session, 2026-12-12. Tested source df13837742b438f45fcfd0c7fc962955e3e8c4b0; product code c925a7b5566e489f07c5dcabbe15cfe28cfea08e. Comparison df13837...0ada1994 shows exactly five changed paths: focused workflow path filters and four documentation files; no runtime, lock, or test fixture change. Main, QA, B2 and latest refs match the handoff.

- [Main CI 48876765994](https://github.com/fLex0id/HyTr/actions/runs/48876765994): all eight jobs completed SUCCESS. Direct 150307874709, Link 150307874876, candidate 150319095013.
- Direct log: 11 CLI comparisons, 51 contracts, actual native matcher, stable updater preserving credentials and TLS, uninstall/backup/ownership checks PASS. Link log: real TCP/UDP, IPv4/IPv6/Dual Stack, simultaneous clients, restart and no direct fallback, both mixed-version Hysteria2 upgrade orders PASS.
- Candidate log independently checks both Direct and Link tested installer manifests and both tested lock manifests using sha256sum -c; all four OK. Approved patched client and Hysteria2 digests on both architectures match; packaged lock check OK.
- Installer SHA256 e486482aaceaa652bdc8fcade86862f359e8ff45ee286e8669d746053079d05a; lock SHA256 26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53.
- Direct manifest artifact 16570532775 SHA256 5c47b6ed5f93e4835f3ecd9bbadfc3dbd5dec9c02ad2edff7986f290d8239c02; Link manifest artifact 16570467859 SHA256 7fed1a2fac0c214afa2a35dc2c713e9f0f6d2ca3af3b7eed361436713da11e9a.
- [Candidate archive 16571841575](https://github.com/fLex0id/HyTr/actions/runs/48876765994/artifacts/16571841575), archive SHA256 b00f3f9448e1c374411f4fb219f1c8293907432793e9014a8d28e8c69711f8a6, 91967145 bytes, retention through 2027-03-11; CI verifies exact manifests and reports archive digest. Not a stable or production release.
- Component CI 48876624449 11/11 and focused CI 48876869066 PASS as recorded above. Earlier failed new-test expectation preserved in this report.

D1 mandatory gate PASS; D2 implementation authorized. No release, no VPS action, no change to approved component bytes or frozen fixtures. B2 remains open until E; final physical acceptance remains F/G.
