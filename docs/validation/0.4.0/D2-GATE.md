# D2 — durable component transaction (OPEN)

Input D1 PASS 49c54dd59687b238731287df79bdc4911060755a, tested df13837742b438f45fcfd0c7fc962955e3e8c4b0. D2a adds the single durable filesystem kernel to the embedded manager, but does not yet expose a live mutation entry point. D2b will connect authenticated preparation, a fixed role manifest and existing health callbacks; D3 integrates all old entry points and migration. No existing command semantics, approved lock or frozen fixtures changed in D2a.

## D2a implementation

- Root-owned fixed path manifest keyed by bounded identifiers; journal never supplies filesystem destinations. Reject unsafe paths, links, ownership, file modes, duplicate records and malformed/corrupted snapshots.
- Prepare all supplied authenticated digests before live writes, capture service lifecycle, preflight filesystem capacity, snapshot old bytes/absence and mode/uid/gid/mtime/xattrs. Preserve existing SELinux attributes if present; label policy for newly created files belongs to the production adapter. No silent label failure.
- Root-only separate journal, fsync snapshot and manifest, atomic write-ahead index before first live change. Same-filesystem exclusive temporary file, metadata/digest validation and fsync before/after rename. Single durable index switch accepts new generation and retains prior snapshot. Recovery validates entire pending manifest and snapshots and only accepts a live file matching either old or new generation; restores all files and verifies role/service state before clearing pending. Failed rollback retains evidence and blocks subsequent mutation.
- Pending recovery is operational restoration, not approval of historical bytes. Accepted index does not authorize explicit rollback. Pruning policy and historical provenance authorization are still open; retained generation directories are intentionally not erased by this kernel.
- The kernel is not an independent CLI; production adapter must hold existing global lock and supply exact approved component selection, service order, real health, SELinux new-file policy, and approved artifact provenance. No new daemon.

## D2a tests (CI pending)

13 tests load the actual embedded manager; real Linux files, xattrs and SIGKILL via fork at durable prepare and midway through two-file rename; fixture-only service lifecycle. Cases cover checksum rejection before journal/live changes, exact rollback with absent files and metadata, no-op, stopped/partial roles, corrupted snapshots, tampered journal keys, unsafe symlinks, retained rollback failure and accepted generation not implicitly reverted. Both preflight and focused CI include these tests. Actual systemd/network integration, authenticated preparation failures and full D2 acceptance remain NOT RUN.

Direct clone from the development container failed DNS; GitHub API and Linux CI are the execution route. No local execution claim. Do not mark D2 PASS until D2b and actual systemd/network tests are verified. Next: review D2a CI and implement production adapter with exact paths and role callbacks.

## D2a verified evidence

Tested source 94d2d07e8c0fec7b96b5fbf5a48cd30d26828921. Installer SHA256 de377d032523b57f29891b7537d5ad7a6da56870b40247454a47464af12da90a; approved lock SHA256 26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53. Main CI 48881321411 preflight 150323360423 PASS (13/13 D2a tests); three approved reuse jobs and ARM smoke PASS; Direct 150323641582 PASS; Link/package not yet accepted. Focused CI 48881321449 job 150323357170 PASS: 11 CLI/PTY, 51 contracts, negative comparator, 13 new tests, exact canonical-only assembly, 66 complete PTY transcripts. Transcript archive 16571707805 SHA256 d97b15f6aae159d42929da3672ffe37fd8124c60f95d910c8a2d44a0843e32bd. These prove the embedded filesystem kernel and unchanged CLI, not an actual component replacement on systemd.

D2b integration note: gateway disable intentionally stops trusttunnel-client and sing-box, while the paired transport may remain active. Preserve this legitimate state; reject a partial primary role or active primary with missing required link. Use actual role health functions; no fake network health. Staged sing-box config check is supported; official TrustTunnel signatures and VERSION are part of the fixed transaction manifest. Keep old unrecognized version migration and explicit historical rollback separate for D3. The existing update entry points remain unchanged at this checkpoint. No production changes.
