# C6 — direct canonical assembly and orchestration (OPEN)

Input C5 source-stage PASS `d01f237b6293cc14d3b5b6cc06102d8cf2fad074`. Transfer the exact remaining shell
orchestration, certificate and menu blocks into canonical sources:
main baseline blob b9a51fbedadf1d98507c291839fdbc5523983a6d (739 lines),
certificates 03a877010322e0223a26e9db7e6ae98464c7e16f (157 lines),
menu 97ed551d30a4d6b4a7a32302eebc1fb2b1b0b24a (163 lines).
The only source tokens added are explicit r2/q2048 versions at the exact
prior literal sites (gateway 2, main 1, link 3+3); component lock and hashes
remain unchanged. This replaces global version string substitutions with
counted template fields. Existing legacy layout guard remains.

Independent composition of three regions from the exact canonical source
blobs before committing was checked against the verified 0.3.6 installer:
prefix Git blob e6d24b85e583ad27c8358cd9f12ba9e90f74a295,
Python+GPG a268c43847a4a927d9dad3f8ab049f66b6cda7da,
link suffix 35ff5187ac3568bc48c7bcaf245d89158d8e4886.
They cover all 347,677 bytes; all three match the original exactly.

New assembler directly concatenates the canonical modules; no execution
of hyt/build.py, no reads of original src/lib or src/py/tt.py, no generic
overlays or inherited source transformations. Old install_overlay.py
and traefik_overlay.py removed from the working tree; history retained.
The old HYT edition remains untouched. Source-only gate additionally
builds from a clean isolated directory containing only canonical HYTR
sources, approved registry, build resolver and GPG key. No legacy HYT/TT
source directory is copied. Verify exact resulting installer/lock and
existing CLI/renderer/PTy comparisons, original HYT regressions and
preflight. Main full integration remains enabled, final C full gate mandatory.

C6 OPEN until actual checks. Separate extraction of configuration/service
templates (C7) and full C acceptance still required; no release.

## Executed C6 source-stage gate — PASS

Exact revision `157458596eba2c643038f2604346993ad4cdbb3b`. [Focused comparison CI 48869393177](https://github.com/fLex0id/HyTr/actions/runs/48869393177) PASS: full installer SHA256 `6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff`, exact released cmp, lock SHA256 `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53`, 11 CLI comparisons, 51 frozen contracts, negative comparator, 66 complete PTY transcripts. Clean canonical-only checkout assembled the identical installer and lock without hyt/, src/lib/, src/py/ and without creating dist/hyt.sh. PTY archive 16566936973 SHA256 `e4fcd515ccc38cadf7146d8c302999fb369aa1cc098a5660da7dc0a18b8c6142`. [Main CI 48869393097](https://github.com/fLex0id/HyTr/actions/runs/48869393097) preflight 150281665135 PASS including original HYT regressions and TP compatibility, approved r2 and q2048 reuse, ARM smoke PASS; Direct and Link additional rerun ongoing, not claimed PASS. C1 full matrix passed identical runtime bytes and lock. C6 source-stage gate PASS; C7 configuration/service template extraction authorized. Final C full matrix mandatory. No baseline changes or release.
