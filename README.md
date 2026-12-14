# HYTR 0.4.0 — owner acceptance only

Corrected installer after independent F, not a stable release. Source cd517446cee0126028d2b56e6b30a5fff68d0144, CI 49223838870 (8/8 PASS), original ZIP 16723616813 SHA256 6064640247f15b47a75e2250de62847ca93ba82db64b42dca29c9e0a2ca4c9dc. These standalone scripts are byte-identical to the verified original ZIP. No build on VPS, no release/latest changes. Use root on owner-authorized test VPS only; do not use self-update from latest stable during acceptance.

Download and verify:
```bash
curl -fLO https://raw.githubusercontent.com/fLex0id/HyTr/owner-0.4.0/hytr.sh
curl -fLO https://raw.githubusercontent.com/fLex0id/HyTr/owner-0.4.0/hytr-uninstall.sh
curl -fLO https://raw.githubusercontent.com/fLex0id/HyTr/owner-0.4.0/SHA256SUMS
sha256sum -c SHA256SUMS
bash hytr.sh install
# When intended: interactive uninstall
bash hytr-uninstall.sh
```
Install SHA256 5f3a167289bd4917d055bb398901ad1f10cbb564cc7264cd57419d240d55248e; uninstall SHA256 13860f1a902281c883b65d712fa2cfb1026bd7c175897c8c316488da83a391c5. For immutable delivery pin the commit of this branch. See source branch E-GATE and F-REPORT. Owner live acceptance pending. G not started.
