# TrustTunnel 1.3.1 receive-buffer qualification — evidence

Date: 2027-01-02 (Moscow). Upstream
113cdc89559b9d2698e1477b3d0af89e95c0b7cf.
Candidate patch SHA-256:
30c528766bc150392e74cc33b3255aabd51f570b48e45021c6a8e623d65925fb.
Only this patch is applied to the production endpoint. Test fixtures
are appended after building the release ELF.

| Run / job | Purpose | Result |
|---|---|---|
| [53204442072](https://github.com/fLex0id/HyTr/actions/runs/53204442072) / 164758774378 | original upstream workspace and B regression | PASS (364 tests, 0 failures) |
| same / 164758774549 | native AMD64 two static builds + A/B tests and memory | PASS |
| same / 164758774647 | initial ARM64 build | FAIL (linker CRT duplicate; not product defect) |
| [53204472984](https://github.com/fLex0id/HyTr/actions/runs/53204472984) / 164758873765 | independent workspace repeat | PASS |
| same / 164758874038 | independent native AMD64 repeat | PASS (same SHA-256) |
| same / 164758874132 | repeat original ARM64 recipe | FAIL (same linker issue) |
| [53205092413](https://github.com/fLex0id/HyTr/actions/runs/53205092413) / 164760820392 | corrected native ARM64 recipe, two static builds + A/B tests and memory | PASS |

The two first workflow revisions are db13e740218c3fc05a30c22af1a7d62177eb568e
and 3986acaacf736b1bcc3f17e026f0c7c1d85b52f0 (the second changed only a
comment to ensure workflow trigger, both automatically started).
ARM-only correction of the build wrapper
14fb7a52ca32e639609fe1063ad3b30ca2a17e5f; no patch change.
Original ARM failures preserved, corrected ARM test did not require a
new GNU or AMD64 full run.

## Binary artifacts

| Artifact | GitHub reported ZIP SHA-256 |
|---|---|
| [AMD64, 18427902152](https://github.com/fLex0id/HyTr/actions/runs/53204442072/artifacts/18427902152) | 3e7f19c147053b2678effd30c013ac42e2fd157a46ab6320c9898fa0af9a4eac |
| [AMD64 independent repeat, 18427407421](https://github.com/fLex0id/HyTr/actions/runs/53204472984/artifacts/18427407421) | e009230633e68343ca7a395c156a4d761738f8191e6428fe475085125b85fb2e |
| [ARM64, 18428625013](https://github.com/fLex0id/HyTr/actions/runs/53205092413/artifacts/18428625013) | 94f6fae0ddcba072553a5a3ac7120ad6509f0022c8ed9904f460d3209c9bc1d5 |
| [Workspace logs, 18427317648](https://github.com/fLex0id/HyTr/actions/runs/53204442072/artifacts/18427317648) | 908a5a37483a759a12375680f3c9ed080f560e6616e927ed32246ea231b52f17 |
| [First ARM failed build, 18426734399](https://github.com/fLex0id/HyTr/actions/runs/53204442072/artifacts/18426734399) | 5bc13e42f1d3ceb7e00a9ede643ccecbb6060ad1ae09abb60d1947e0b992fcd3 |

ZIP hashes are reported by GitHub Actions; ELF hashes are produced and
verified by the jobs and independently repeated as described above.
These are experimental build artifacts, not published releases; 90-day
retention, may require GitHub sign-in. Download archives and check
their internal SHA256SUMS. ELF hashes are in builds.sha256; source
and logs in this directory are covered by SHA256SUMS.

- `upstream-workspace-results.log`: selected actual test summaries (full logs in Actions)
- `amd64-musl-results.log`, `amd64-independent-repeat.log`,
  `arm64-musl-results.log`: selected original job lines, exact test
  result, memory snapshots, ELF and reproducibility hashes.
- `initial-arm64-linker-failure.log`: selected original error lines.
- `memory.csv`: parsed all 42 memory snapshots (2 AMD64 runs, 1 ARM64,
  2 variants, 7 stages each). B runs before A. RSS/PSS from smaps_rollup,
  VmSize from /proc/self/status, FD count from /proc/self/fd.
- `builds.sha256`: ELF identity across the two clean builds on each
  architecture (and independent second AMD64 runner).

The original A1/A5 accepted performance evidence remains in the pinned
[root-cause report](https://github.com/fLex0id/HyTr/blob/13d379804e3aaadeec85d011895c08b595af44f7/docs/validation/HYTR-047-UDP-ROOT-CAUSE-2027-01-01.md).
No new full HYTR deployment, A1/A5 on the owner's infrastructure or
research of additional performance constraints was conducted.
