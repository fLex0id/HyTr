# C2 evidence (31 December 2026)

A = accepted C1 128dd459169f375abb7ecbb84500d377f809da7a.
B = experimental UDP-only change 0ecba41264cd946435b8de23758d23c4469d951e.
**B not recommended for acceptance; C1 remains last accepted.**

- C1 full pre-C2 regression: [52936714053](https://github.com/fLex0id/HyTr/actions/runs/52936714053),
  job 163892572339; all steps successful. Artifact
  [18318202745](https://github.com/fLex0id/HyTr/actions/runs/52936714053/artifacts/18318202745);
  GitHub-reported archive SHA-256 `c3337b94b98606163ab29a0e650a608886fc0a80a5261b5994a72508c8c8431d`.
- C1 baseline diagnosis + standalone external TCP repro:
  [52937545770](https://github.com/fLex0id/HyTr/actions/runs/52937545770),
  job 163895342240; artifact
  [18317663637](https://github.com/fLex0id/HyTr/actions/runs/52937545770/artifacts/18317663637),
  reported archive SHA-256 `39de92f678c1efd1bf466f92f6702e14a808f5de7cd73517da79d05883ef1374`.
- Matched A/B [52938431458](https://github.com/fLex0id/HyTr/actions/runs/52938431458),
  job 163898302829; artifact
  [18319725052](https://github.com/fLex0id/HyTr/actions/runs/52938431458/artifacts/18319725052)
  reported archive SHA-256 `c6264f565156397977a59b43eb3ba25aac155af3e929b6548ed27a34021d7bf4`.
  Contains raw per-position logs and CPU/mutex/block pprof. Stock setup
  test harness panic retained, not credited.
- B regression job 163898303383 in the same run; artifact
  [18318573317](https://github.com/fLex0id/HyTr/actions/runs/52938431458/artifacts/18318573317);
  reported archive SHA-256 `01496d7cab0a0e961a5c18e3c8147dedbdef432d61cc010f2beacf7d940f5ea9`.
- Stock-only corrected fixture [52939141838](https://github.com/fLex0id/HyTr/actions/runs/52939141838),
  job 163900660868; artifact
  [18317809017](https://github.com/fLex0id/HyTr/actions/runs/52939141838/artifacts/18317809017),
  reported archive SHA-256 `3b0c3efb936c8c8ffecc07bfbf66a03e71dfddf2b6b234eea0841f9fab71bc76`.
  Same exact product A/B, ten valid pairs.

GitHub archive digests are tool-reported, not independently downloaded.
Raw JSON rows below are extracted from actual job logs, checked into Git
for persistence; raw pprof and original logs available as runner artifacts
(subject to retention). `C1-full-regression.log`, `C2-regression.log`
are selected original result/build lines, not complete job logs.
`builds.sha256` records production binaries. `SHA256SUMS` covers the
checked-in evidence, not release binaries. No production release.

- `baseline-results.jsonl`: all 8 initial diagnostic result rows (including profile).
- `upstream-repro.jsonl`: all three standalone TCP outcomes.
- `matched-results-[1-6].jsonl`: 44 initial rows, 42 successful including
  2 profiles and 2 invalid missing-result stock A; 20 valid diagnostic
  pairs excluding profiles. `matched-summary.json` generated from them.
- `stock-initial-invalid.log`: original fixture panic excerpts.
- `stock-results-[1-4].jsonl`: 20 completed stock rows / 10 valid pairs;
  `stock-summary.json` separate; do not merge duplicate initial
  failed rep IDs into this file.
- `baseline-profile.txt`, `paired-profiles.txt`: verbatim selected pprof
  top lines from CI job logs.

Recompute from this directory (Python 3 standard library only):

```bash
sha256sum -c SHA256SUMS
cat matched-results-*.jsonl > /tmp/c2-matched.jsonl
python3 analyze_pairs.py /tmp/c2-matched.jsonl > /tmp/c2-matched-summary.json
diff -u matched-summary.json /tmp/c2-matched-summary.json
cat stock-results-*.jsonl > /tmp/c2-stock.jsonl
python3 analyze_pairs.py /tmp/c2-stock.jsonl > /tmp/c2-stock-summary.json
diff -u stock-summary.json /tmp/c2-stock-summary.json
```

[Main C2 report](../../../../docs/HYTR-LINK-STAGE2-C2.md) describes the
profiles, limitations and decision. The full qualification is not repeated.
