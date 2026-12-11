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

## Final C1 gate — PASS

Exact runtime revision `e01972bfc3ebcabec8855ffcc828141c87620154`, report parent `2c3a98ffecdbca2664ccc8c894ffe28bc13783e7`. [Full CI 48861409643](https://github.com/fLex0id/HyTr/actions/runs/48861409643) **8/8 PASS**, [PTY 48861409674](https://github.com/fLex0id/HyTr/actions/runs/48861409674) **PASS (66/66 complete transcripts)**. This supersedes the earlier OPEN observation.

| Job | Conclusion | ID |
|---|---|---|
| Reuse immutable verified TTClient r2 (aarch64) | PASS | 150253189533 |
| Reuse immutable published q2048 binaries | PASS | 150253190224 |
| preflight | PASS | 150253190231 |
| Reuse immutable verified TTClient r2 (x86_64) | PASS | 150253190473 |
| hysteria-arm-smoke | PASS | 150253304538 |
| integration (direct) | PASS | 150253414738 |
| integration (link) | PASS | 150253414863 |
| candidate | PASS | 150264938421 |

Direct: 11 exact CLI/PTy comparisons, 51 frozen configuration/CLI/menu/pinning contracts, native SRS, updater and certificate/uninstall scenarios. Link: real direct/reverse transport, IPv4/IPv6/Dual Stack, concurrent TCP transfers verified by SHA256, UDP echo, restart without direct fallback, mixed official/q2048 upgrade. Direct and Link tested digest artifacts 16562836869 and 16565186819 have identical ZIP SHA256 `982301c2a85f59a3e22e8daa01290909671fdc53b73533da9909e9df0bbee2d9`. Packaging checked both tested SHA manifests; candidate artifact 16563008475 (hytr-0.3.6-candidate-not-for-production), sha256:34d10ae35abb73f0ce79d6077ea12627d74aa778d75368f8331958f73080b62b; no release publication. Installer SHA256 `6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff`, unchanged component lock `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53`. PTY artifact 16563285866, ZIP SHA256 `c5a1c1d2d0b5dfe2a64263e75274b1ba8cf078e3a82554315ad60c4359ae4be7`.

Selected package evidence:
```text
2026-12-11T20:03:51.4370956Z [36;1msha256sum -c tested/link/tested-hytr.sha256[0m
2026-12-11T20:03:51.4371355Z [36;1msha256sum -c tested/direct/tested-hytr.sha256[0m
2026-12-11T20:03:51.4371723Z [36;1msha256sum -c tested/link/tested-lock.sha256[0m
2026-12-11T20:03:51.4372076Z [36;1msha256sum -c tested/direct/tested-lock.sha256[0m
2026-12-11T20:03:51.5280511Z trusttunnel_client-hytr-1.3.0-r2-x86_64: OK
2026-12-11T20:03:51.6094565Z trusttunnel_client-hytr-1.3.0-r2-aarch64: OK
2026-12-11T20:03:51.7596756Z hysteria-q2048-amd64: OK
2026-12-11T20:03:51.7750473Z hysteria-q2048-arm64: OK
2026-12-11T20:03:51.9534519Z HYTR built: /home/runner/work/HyTr/HyTr/dist/hytr.sh 6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff
2026-12-11T20:03:51.9644383Z dist/hytr.sh: OK
2026-12-11T20:03:51.9668599Z dist/hytr.sh: OK
2026-12-11T20:03:51.9688549Z components.lock.json: OK
2026-12-11T20:03:51.9706610Z components.lock.json: OK
2026-12-11T20:03:51.9839649Z components.lock.json: OK
2026-12-11T20:03:58.9120381Z SHA256 digest of uploaded artifact zip is 34d10ae35abb73f0ce79d6077ea12627d74aa778d75368f8331958f73080b62b
2026-12-11T20:03:59.2623345Z Artifact hytr-0.3.6-candidate-not-for-production.zip successfully finalized. Artifact ID 16563008475
2026-12-11T20:03:59.2624500Z Artifact hytr-0.3.6-candidate-not-for-production has been successfully uploaded! Final size is 91951532 bytes. Artifact ID is 16563008475
```

B2 preservation: original two complete diagnostic ZIPs independently rehashed (exact CI digests), copied to the owner's persistent private file library; GitHub artifacts and engineering branch a5785d6 retained. No B2 reconstruction changes. C2 may begin. Full C gate remains mandatory.
