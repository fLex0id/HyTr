# A — additional PTY characterization and actual artifact evidence

Date: 2026-12-11. Input: `bf82af540ffc6ffcf6b5a49124536e61b2656037`. Product/runtime unchanged. This supplements [A-INVENTORY.md](A-INVENTORY.md) and [independent QA](QA-BASELINE-0.3.6.md); does not change frozen fixtures.

## Artifact and provenance

Downloaded existing candidate artifact 16551013063 of [run 48833336887](https://github.com/fLex0id/HyTr/actions/runs/48833336887). ZIP SHA256 `8d90c4ed3ec134554c4510a1f0845d3b98f8cd0027a54c49b43341a5713d40bb`. Extracted hytr.sh, hytr-uninstall.sh and verified exact published release SHA256. Both passed bash -n. Streamed all four custom binary assets from the ZIP through SHA256; their actual bytes match published r2/q2048 digests recorded in A-INVENTORY. No new binary builds or real VPS actions.

- Hysteria2 upstream commit `c2b181e0b0e72b077e4b0b7297735af14d1f9929`; native amd64 binary reports Go 1.26.0, linux/amd64, vcs.modified=true.
- apernet/quic-go `v0.65.1-0.20261109005002-2895f039137a`, origin commit `2895f039137a405a34cffbcb27510ad31717d89a`, Sum `h1:uCIlOCbXUtBkFk47HxIkQieCkV+zKv5VCDawLtj3Pkc=`, GoModSum `h1:J7UZVOMF2M1LiE3iiUZWPuy8YCPAcLJOwVURrfJCvc0=`. See exact published quic-module.json and upstream-commit.txt.
- r2 build [recipe at release target](https://github.com/fLex0id/HyTr/blob/8af9ae28b02bb772a9a4118d381dcf142405af72/.github/workflows/hytr-alpha.yml#L62-L110): TrustTunnelClient `232f151ea9864849a422666f1ce73ddc1bb4de3a`, NativeLibsCommon `9d05accbe1f22764350fd5dcd6726244be0b2b96` exported as 8.2.1 to Conan; Python 3.13, Clang/LLVM 21, CMake preset clang-relwithdebinfo. Existing requirements and conan~=2.12 and apt dependencies are not fully locked to exact versions: B must establish full provenance and toolchain constraints without replacing already approved bytes.
- Exact generated installer contains 315 line-start shell function declarations, 87 line-start Python function declarations, 44 distinct configuration names read through literal cf invocations (lexical count only, not a call graph).

## Additional menu coverage

Local Debian 13, Bash 5.2.37, C.UTF-8, unprivileged user nobody. Reference is verified CI artifact byte-identical to public release. The test driver Git blob `236db261734ec971696de070b0a3503e8134a0d2` and SHA256 `124e23b66a1b0c1ed07f1b935529df57643cc4b1c2c7c23ef42ad828e9f2d39a` match exact locally executed file.

Result: PASS 66 complete fixture menu transition transcripts, both roles, three modes, TERM=dumb/48 and xterm-256color/120. Management menu dispatch to all numbered visible actions, incomplete install menu, network, transport, certificate menu and gateway routing; invalid choices and reprompt, default and leading-zero input, cancellation/confirmation, failed update return, child menu return and exit. The actual menu routines are sourced; only the service manager, installed predicate, read-only client listing and admin-command execution are modeled. No claim that modeled commands prove system state or network operation. Existing real install/transport suites remain mandatory.

The first driver version sent input before the entire prompt and produced one mismatch even comparing reference to itself. It was corrected to send only at complete prompt after a short idle period. No output bytes removed from comparisons: the regex is used solely for input readiness. Base64 preserves raw bytes including control sequences and invalid UTF-8. Only role banner version normalized. Four narrow terminal scenarios contain invalid UTF-8 in the reference; this is pre-existing observed output, not proof of actual VNC rendering. Do not silently normalize or change product behavior during refactor.

Both output JSON files (full reference and comparison transcripts) SHA256 `690f84fbc3b6318a55abb4a2926eb0d07d984e997549df95948c0fcb1a611f31`. Individual raw-transcript hashes stored in [menu-transition-debian13-sha256.json](menu-transition-debian13-sha256.json), SHA256 `fe6eb95b84e48eaf3b29186baadafb529017c805b54750a8ca58849849e85bb9`. Local negative control on a disposable copy changed gateway item 15 from components to status and confirmed byte difference including dispatch markers. Frozen QA data not altered. Full CI transcripts will be retained as artifacts with a 90-day retention setting; Git manifest here records exact local transcripts. Do not compare Bash/Readline-specific output across OS without verifying environment parity.

Reproduce on matching Debian 13 as a non-root user:
```bash
python3 .github/scripts/hytr-menu-transitions.py /path/to/verified/reference.sh /path/to/verified/reference.sh --manifest docs/validation/0.4.0/menu-transition-debian13-sha256.json --output /tmp/hytr-pty
```
For a candidate, specify its exact path and --version. The separate read-only workflow hytr-menu-characterization.yml compares same-environment reference/candidate without requiring Debian-specific digests in Ubuntu. Driver kept in .github/scripts at this point to avoid canceling in-flight full candidate CI (tests/** is an existing trigger); can be relocated to tests during CI reorganization E with test-contract preservation. No new VPS runtime.

## Gate status

- Existing [working CI 48844387525](https://github.com/fLex0id/HyTr/actions/runs/48844387525): at observation, preflight, both r2 native jobs, verified Hysteria2, arm smoke and Direct integration PASS, expanded comparator step PASS. Link and package completion not confirmed.
- Local PTY transition suite and negative control PASS; corresponding Ubuntu workflow NOT RUN at commit creation.
- A still NOT PASSED: remote CI pending; full install/pairing interaction beyond existing baseline, settings/egress subflows and successful update exec transition remain uncovered by the new fixture suite. No claim of complete 10.2. Keep B blocked until mandatory coverage/CI confirmed. Physical VNC/SSH and actual VPS scenarios belong to F; do not treat them as completed.
