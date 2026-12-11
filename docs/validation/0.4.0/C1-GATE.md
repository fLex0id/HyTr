# C1 — canonical Python ingress module

Input B1 checkpoint: cd2f523946c44a98a788ff12836fd8350aab0bea.
Scope: canonical HYTR Python ingress, user database, URI/profile rendering,
IPv4/IPv6 family selection, Hysteria2 configuration generation, deeplink
parsing. All exact runtime functions are retained; no design or dependency
change. Eight substitutions removed from hytr/build.py and two from
traefik_overlay.py. A single exact full-module replacement remains at the
transitional HYT assembler boundary; subsequent C stages eliminate this
boundary, not introduce duplicate runtime paths.

The new source blob f122a7d351d7919cfd3544058920901a1ce8b8a6 was compared against
the module extracted locally from the approved 0.3.6 installer (verified
SHA256 6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff).
Exact module SHA256: 574982e6544ead48311b599f9c44fbb1598028cb41b4c4f06b03f91a8b19a102.
HYT and TT source files untouched; approved component registry and lock
unchanged. No release.

Gate: full candidate CI (including cmp of published installer against
dist/hytr.sh, CLI, configuration contracts, Direct and Link), menu PTY
characterization, original HYT regressions. C1 is not PASS until actual CI
results are recorded. No subsequent C migration before C1 gate.

## Executed C1 checks

Exact tested revision `e01972bfc3ebcabec8855ffcc828141c87620154`. [Candidate CI 48861409643](https://github.com/fLex0id/HyTr/actions/runs/48861409643), [preflight 150253190231](https://github.com/fLex0id/HyTr/actions/runs/48861409643/job/150253190231): **PASS**, emitted installer SHA256 **6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff**, exact match to the frozen 0.3.6. Registry/lock verification, 11 Link unit tests, inherited HYT regression, Direct pin/rollback/Dual Stack, UI, DNS, export, performance and real TP/Traefik compatibility passed. [PTY CI 48861409674](https://github.com/fLex0id/HyTr/actions/runs/48861409674) PASS. The three approved component-reuse jobs and ARM smoke PASS.

| Job | State at checkpoint |
|---|---|
| Reuse immutable verified TTClient r2 (aarch64) | success |
| Reuse immutable published q2048 binaries | success |
| preflight | success |
| Reuse immutable verified TTClient r2 (x86_64) | success |
| hysteria-arm-smoke | success |
| integration (direct) | in_progress |
| integration (link) | in_progress |

C1 gate OPEN. Do not mark completed or start C2 until both integration jobs and candidate packaging pass. Existing exact byte equivalence and static/menu tests are already demonstrated. No changed component hashes or user-facing behavior.
