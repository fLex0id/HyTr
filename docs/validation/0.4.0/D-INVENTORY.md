# D — pre-implementation inventory (not started)

Read-only analysis of canonical C runtime e9960e10215880f34e407f1f3854a787ad6bd60d while final C integration runs. No D runtime or test-fixture change has been made. D must not begin until the global C gate is PASS.

## Existing paths and known gaps (preserved during C)

| Existing path | Retained behavior | Required D change |
|---|---|---|
| core.sh.in: gh_latest, bin_install, gpg_verify | Official TT archive downloaded by version; selected executable GPG-verified; version file written | Use exact approved archive SHA and pinned fingerprint before extraction/install. Reuse bounded selective archive extraction from B1; no arbitrary latest. |
| server.sh: srv_update | Snapshot TT binary, signature, VERSION; restart, health, restore on failure | Route through single approved-component transaction. Retain proven health and rollback. |
| gateway.sh.in: gw_update_client | Official client update or link-specific r2 preparation | Select by role/mode from lock; never substitute official for patched client. |
| gateway.sh.in: sb_install, gw_update_singbox | Approved hashes for known versions, otherwise GitHub asset digest; legacy extraction and per-component rollback | Reject non-approved versions, safe extraction, validate staged sing-box configuration, common transaction. |
| link.sh.in: hytr_link_binary, hytr_client_prepare, hytr_link_upgrade_apply | Exact r2/q2048 binary checksums, verified reuse, existing link-health/rollback logic | Preserve compatibility and explicit apply/update; use the same common preparation and commit/rollback policy. |
| main.sh.in: components dispatch | Server update or sequential client/sing-box updates, no persistent component rollback command | Extend existing CLI/menu backwards compatibly; single dependency-aware operation. |
| core.sh.in: apply_manifest, settings_transaction | Existing file/config backup, changed-file actions, health callback, rollback | Reuse the transaction contract; component snapshots must also cover binary, signature, VERSION, config/unit and state metadata as applicable. |

The approved B1 lock contains archive SHA256 for official tar.gz components (not the executable hash) and exact executable SHA256 for patched raw binaries. Distinguish archive provenance and installed executable integrity. A VERSION file or reported version alone is not proof of installed identity. For old unrecorded installations, compare with a securely acquired, verified approved executable; report unknown/unapproved if unavailable or mismatched; do not silently adopt a legacy binary as approved.

## Practical D sequence after C PASS

1. **D1 — read-only registry and integrity.** Embed the exact canonical lock bytes and digest in the standalone installer; validate before use. Reuse B1 acquisition, bounded extraction, GPG verification and version smoke logic in a common Python module usable by both build tools and VPS (no tomllib requirement on VPS, preserve Python 3.9 compatibility). Keep registry TOML compilation build-only. Resolve exact component set for role, link mode and architecture; reject unknown records and unsupported modes. Implement status/check/verify without modifying live config or binaries. Distinguish installed-file verification, provenance and running process identity; do not execute an unverified installed file simply to identify its version. Test malformed locks, archive attacks, incorrect digests, wrong signer, role/mode mismatch, stale/absent provenance and no live writes.
2. **D2 — explicit transaction.** Use existing global lock and ownership checks. Prepare and verify all affected compatible artifacts before mutating runtime state. Capture durable restricted snapshots and state, check capacity and file ownership, commit on the target filesystem, apply only necessary service/config changes using existing role-specific validation, health and rollback. Retain previous verified generation for explicit rollback. Handle failure/interruption deterministically on the next explicit operation, without new background jobs. Reject silent downgrade and unapproved fallback. Preserve keys, user records, certs and pairing.
3. **D3 — integrate and migrate.** Route old entry points and new status/check/update/rollback/verify commands through the single manager, preserve the old interactive entry point and useful existing behavior. Verify both role modes and the supported sequential inter-VPS upgrade order; do not change lock versions or B2 artifacts as part of D. Use narrowly scoped real Linux and fault-injection tests; final full Direct/Link matrix, exact candidate provenance and upgrade/rollback acceptance.

This is inventory and sequencing only. Details of the transaction schema and implementation will be validated against exact runtime paths and tests after C. No new dependency, service, network algorithm, or code change has been introduced.
