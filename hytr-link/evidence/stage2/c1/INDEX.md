# C1 evidence index (2026-12-31)

All native workflow records are from disposable GitHub Actions runners.
No owner machine was accessed. These files are selected raw result lines and
derived per-session rows from the exact logs, not the complete Actions
archives. Full archives are linked here; retention 30 days. Git-versioned
evidence remains available after expiry.

| Revision | Run | Artifact ID | GitHub reported archive SHA-256 |
|---|---|---|---|
| a35e17b809f220ae08a16d05738ae2e9187f7ceb | [52932771351](https://github.com/fLex0id/HyTr/actions/runs/52932771351) | 18316890709 | cc3b1e6bb4d6583e4bb4e2a7de6f58491de29f12f2741d4ff2fa4753d148b538 |
| 56fa3126b2093b1c42acd5a5159c07818ac7afc9 | [52933070617](https://github.com/fLex0id/HyTr/actions/runs/52933070617) | 18316915620 | cdc17d39ee71d6af9237ffbd454f9eeeed7bf7885222b4dd42f3a6a027d386c9 |
| 2ee452ddbcfce8c1a80a7e5b5fe8e74114a30a67 | [52933470917](https://github.com/fLex0id/HyTr/actions/runs/52933470917) | 18316831052 | 80be0a79ef495f3e24c7adb3840e4a479c53e7f23b98cc9511a5e6aae83887dc |
| 128dd459169f375abb7ecbb84500d377f809da7a | [52933712686](https://github.com/fLex0id/HyTr/actions/runs/52933712686) | 18315709509 | 406eccde6f9c3393c3a5e8d1fc51927c2076f442c0ba9bb6ffea20c22f4a9d60 |
| matched resource observer 962926db123a88145328b329b8dcd402d6e89986 | [52934072145](https://github.com/fLex0id/HyTr/actions/runs/52934072145) | 18315459389 | 7b712b51e9b6af80ce2ecb94663578394dcfd068666a00bb1411bd2a77019be3 |

- `link-baseline.log`, `link-first-fix.log`, `link-candidate.log`:
  exact timestamped result section from C1 job logs, including test status.
- `upstream-baseline.jsonl`, `upstream-repeat.jsonl`: JSON from 15
  C1RESULT lines per run, copied without GitHub timestamp/prefix;
  all sizes, hashes, terminal states, errors and elapsed seconds retained.
- `session-stress-before.jsonl`, `session-stress-after.jsonl`: one record
  per canceled generation, extracted from source job log; 80 records per
  GOMAXPROCS=1 and 4 (two QUIC transport address families), client and origin
  terminal strings and duration. Before = product source 56fa… with
  instrument-only commit 2ee452…; after = 128dd459….
- `matched-resources.tsv`: ten exact paired /usr/bin/time observations,
  excluding the C1PERF log prefix. Max RSS includes whole fixture process.
- `*-builds.sha256`: candidate ELF hashes and official tested executable
  hashes reported by CI, grouped by source revision.
- `SHA256SUMS`: hashes of the above Git-versioned files.

Reproduction: pinned Go 1.27.5, official sing-box and Hysteria2 unchanged;
see `docs/HYTR-LINK-STAGE2-C1.md`, `internal/link/c1_tcp_test.go`,
`lab/c1/repro.py`, and the two C1 workflows. C1 upstream diagnostic is
opt-in by workflow_dispatch after the two completed upstream runs.
