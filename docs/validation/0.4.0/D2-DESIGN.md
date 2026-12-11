# D2 — durable component transaction design (preparation only)

This is the bounded design for the next implementation substage, prepared while the D1 acceptance jobs run. It is not D2 code or acceptance. Start implementation only after D1 mandatory gate PASS.

## Invariants

- Same global HYTR lock and exact role/mode/architecture resolution as D1. No alternate latest, unapproved download, automatic official/patched fallback, or unsafe archive extraction.
- Resolve and authenticate all selected artifacts and compatible dependencies before live mutation. Preflight staging on the target architecture and available disk capacity. A requested component is not an excuse to leave unverified incompatible dependencies.
- For existing installations, do not regenerate or migrate credentials, user DB, TLS material, pairing codes, WG private keys, endpoint pins or network/firewall settings just to update a binary. Validate the existing config with the staged binary where a supported validation command exists. Retain the proven role-specific post-activation checks; no fake health from version smoke alone.
- Component paths are fixed from the trusted role/mode and lock. Reuse the existing manifest model (staged file, destination, mode, owner, action) and existing role health callbacks; there must be one transaction path for approved updates, not four separate per-component update algorithms. Do not mix in unrelated config changes.
- Preserve exact pre-operation state even if the existing installation predates provenance tracking. A failure rollback is restoration of the previous operational state, not approval of unverified legacy binaries. An explicit historical rollback must be authorized and provenance/compatibility checked; never silently downgrade.

## Durable lifecycle

| Phase | Durable evidence / action |
|---|---|
| Prepare | Validate lock, selection, prior state and all desired approved artifacts in restricted staging. Obtain native version evidence, executable digest and signer evidence. Nothing changes in live paths. |
| Snapshot | Root-only separate component journal directory (not the rolling config backup directory). Record fixed paths, old presence, bytes/hash, mode/ownership/SELinux metadata where available, approved lock and generation, and prior systemd active/enabled state. Capture only the files needed for the planned transaction; no secrets in logs. |
| Prepared | Flush snapshot and complete manifest, then atomically persist journal with fsync before first replacement. No partial snapshots may be considered recoverable. |
| Commit | Replace staged files using exclusive same-filesystem temporary regular files, verified modes/ownership and atomic rename, fsync parent dirs. Verify installed bytes; journal remains pending until activation succeeds. |
| Activate | Restart only affected previously active services in dependency order; preserve prior enabled/disabled state. Reuse role/link health and guard checks. No starting a deliberately stopped role implicitly. If initial service state is ambiguous or partial, fail closed rather than invent a healthy state. |
| Accepted | Persist new verified generation/evidence and previous recoverable snapshot atomically. Clear pending journal only after integrity and health succeed. |
| Failure / interruption | On error restore exact prior files (including absent files), state and service lifecycle; verify restoration. On next explicit operation, detect pending journal and recover deterministically before another mutation. Never erase a failed rollback or report PASS without confirmation. SIGKILL/power loss must be recoverable from durable journal; no new watchdog or background process. |

The operation must not touch the previous/current generation or shared state until complete preparation. Store journal under a fixed protected directory, not arbitrary supplied paths. Validate journal schema and restrict destinations to the known role manifest before recovery. Reject unsafe links, missing snapshots, digest mismatch, or conflicting ownership. Retain enough evidence to restore prior state without contacting the network. On unrecoverable damage block further mutations and return clear recovery diagnostics.

## Minimum tests for D2

Use existing Linux CI and temporary filesystem paths for fault injection. Verify prepare failure and bad signatures never write live paths; unchanged approved bytes are a no-op; multi-component failure before commit and midway through rename restores every file; process killed after durable prepare and midway through commit recovers from journal on next explicit operation; health failure rolls back; rollback failure keeps snapshot and blocks further mutations; existing inactive/disabled unit state and file modes are preserved; keys/users/certs/pairing files remain byte-identical. Real service and network acceptance must use actual binaries and existing Direct/Link fixtures, not a mock claimed as a functioning transport. Include interrupted operation and both inter-VPS upgrade orders in final D acceptance. Keep D1 read-only commands distinct from mutation. Integration of all old CLI/menu/install/apply update entry points and explicit old-version migration belongs to D3, with narrowly justified adapter changes and no frozen-fixture rewrite.
