# Independent component source material

The registry approves existing release bytes. This directory also preserves
reviewable source patches; it does not select newly built binaries automatically.

## TrustTunnelClient HYTR r2

- Upstream TrustTunnelClient `232f151ea9864849a422666f1ce73ddc1bb4de3a`.
- NativeLibsCommon `9d05accbe1f22764350fd5dcd6726244be0b2b96`, Conan 8.2.1.
- `trusttunnel-client/patches/socks-bound-if.patch` is generated from the exact effect of the historical `hytr/ttclient_patch.py`, including config tests.
- `trusttunnel-client/patches/native-libs-conan.patch` is generated from the exact effect of `hytr/network_monitor_patch.py` on the Conan recipe. It patches the actual source() checkout, not a discarded working copy.
- `trusttunnel-client/patches/native-libs-network-monitor.patch` is the separately reviewable source change; **do not apply it in addition to the Conan injection** in the real build.
- `trusttunnel-client/observed-r2-toolchain.json` records 25 observed Conan package refs per architecture, recipe revisions, downloaded binary revisions and Python/LLVM/Ninja from original successful jobs [150037990104](https://github.com/fLex0id/HyTr/actions/runs/48800762799/job/150037990104) and [150037990184](https://github.com/fLex0id/HyTr/actions/runs/48800762799/job/150037990184). This is evidence, not an enforced complete lockfile. The controlled two-clean-offline-build B2 gate is closed; see [B2-FINAL](../docs/validation/0.4.0/B2-FINAL.md). Historical published r2 bytes differ from the new reproducible ELF and remain approved.

## Hysteria2 q2048

`hysteria2/patches/quic-queues.patch` is the normalized, standard Git diff from the previously published patch. It changes only the two approved queue limits in apernet/quic-go `2895f039137a405a34cffbcb27510ad31717d89a`. The published historical patch (with absolute runner paths) remains pinned by SHA256 in the registry. Do not silently substitute upstream quic-go or an ordinary Hysteria2 binary.

The independent source verification workflow applies each patch without fuzzy matching and compares its result against the prior scripts at the same pinned upstream source revisions. No VPS actions and no release publication. The approved historical binary hashes are unchanged. This source-equivalence test is not a full native rebuild.

### Independent historical q2048 build audit

Run `bash components/hysteria2/rebuild.sh /path/to/clean/pinned/hysteria /path/to/new/output` on a build host with Go 1.26.0 and Python >=3.11. The script creates an isolated Git worktree, checks module checksums and the ordinary patch, builds both architectures, records build metadata and compares exact approved SHA256. A mismatch fails the audit and does not change the registry or release. The separate read-only workflow uploads diagnostic artifacts even on failure. No compiler is added to VPS dependencies. B2 reconstruction is closed for the controlled environment. Preserve the final evidence archives; do not promote new ELF.
