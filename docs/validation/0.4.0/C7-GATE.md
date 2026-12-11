# C7 — configuration templates (OPEN)

Input C6 source-stage PASS `d65d3255ba2766f5495bcb8b5ec83b5322cee614`. Extracted 22 exact static configuration fragments under config/ (TrustTunnel VPN defaults, nginx, systemd services/timers/drop-in, nftables guard/egress/ping). Explicit source-to-template map with exactly-one marker, final newline and printf escaping checks. The original source regions were independently re-expanded and compared byte-for-byte before commit. No runtime configuration file lookup, generated secrets, new dependencies or algorithm changes. Dynamic Python data structure rendering, conditional shell fragments and validation remain in their canonical modules. Clean canonical-only CI includes config/; changes to config/ trigger both focused and full integration CI. Mandatory: focused exact installer/lock and all previous comparisons, preflight/native checks, and completed final full Direct/Link and candidate packaging at the same runtime revision. C and C7 remain OPEN until actual results are recorded; no release or D.

## Executed source-only checks — PASS; global C OPEN

Exact runtime revision `e9960e10215880f34e407f1f3854a787ad6bd60d`. [Focused CI 48872232489](https://github.com/fLex0id/HyTr/actions/runs/48872232489) completed PASS: published installer cmp and SHA256 `6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff`; unchanged lock SHA256 `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53`; 11 exact CLI comparisons, 51 contracts, negative comparator, 66 PTY transitions, isolated canonical-only build all PASS. PTY artifact 16568450751 SHA256 `6a65522099836501202350f7d69d37b5f25fcaafcc22380a645a430e94ed9bd1`, expiration 2027-03-11T20:46:00Z. [Final C full CI 48872232464](https://github.com/fLex0id/HyTr/actions/runs/48872232464): preflight 150291665595, r2 aarch64 150291664923, r2 x86_64 150291665753, q2048 150291665555, native ARM smoke 150291765895 PASS. Direct 150291852736 and Link 150291852648 have passed dependency preparation, exact component hash binding and signed acquisition, real integration still executing; candidate packaging not yet run. C6 additional CI 48869393097 Direct PASS, Link/package cancelled by existing concurrency, not marked PASS. Do not start D before full C gate PASS on the exact runtime revision. Prior C1 full matrix remains green, but does not replace final C. B2 archive preservation remains intact; no B2 work performed. main, QA and engineering B2 branch SHA unchanged, latest v0.3.6. Next action: check exact full CI 48872232464, record actual conclusions, candidate artifact digest and package binding if PASS, or diagnose any failure. No release.

## Latest checkpoint — final C integration

Tested runtime SHA remains e9960e10215880f34e407f1f3854a787ad6bd60d; [comparison to documentation-only checkpoint](https://github.com/fLex0id/HyTr/compare/e9960e10215880f34e407f1f3854a787ad6bd60d...42f723a4c04943d6bd16c281673f0903a5744750) confirms no runtime, lock, workflow, component, or baseline changes. Direct job 150291852736 completed PASS: exact installer/lock, 11 CLI comparisons, 51 contracts, negative comparator, native SRS, native update 0.3.0 -> 0.3.6 preserving credentials/TLS, ownership-aware uninstall and retention. Its artifact 16568236934 has ZIP SHA256 `3012600896a0ba17d0be9b923ebba6b33936271bd1d644f70269fb0df79246e5`.

| Job | Actual status | ID |
|---|---|---|
| Reuse immutable verified TTClient r2 (aarch64) | success | 150291664923 |
| Reuse immutable published q2048 binaries | success | 150291665555 |
| preflight | success | 150291665595 |
| Reuse immutable verified TTClient r2 (x86_64) | success | 150291665753 |
| hysteria-arm-smoke | success | 150291765895 |
| integration (link) | in_progress | 150291852648 |
| integration (direct) | success | 150291852736 |

Do not infer Link or packaging PASS from earlier runs. Architectural boundary and D pre-inventory preserved in C-ARCHITECTURE.md and D-INVENTORY.md. No D runtime change. Main, QA and B2 branch refs unchanged. The final gate will be evaluated against the actual exact-revision CI result.
