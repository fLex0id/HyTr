# D1 — approved runtime component inspection (OPEN)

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
