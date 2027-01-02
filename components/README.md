# Independent component source material

The registry approves existing release bytes. This directory also preserves
reviewable source patches; it does not select newly built binaries automatically.

For both TrustTunnel components, see the [patch maintenance and reconsideration
methodology](../docs/TRUSTTUNNEL-PATCH-MAINTENANCE.md): independent functional
patch IDs, exact source and evidence references, upstream-first review,
reproducible builds, and release acceptance criteria.

## TrustTunnelClient HYTR r2

- Upstream TrustTunnelClient `232f151ea9864849a422666f1ce73ddc1bb4de3a`.
- NativeLibsCommon `9d05accbe1f22764350fd5dcd6726244be0b2b96`, Conan 8.2.1.
- `trusttunnel-client/patches/socks-bound-if.patch` is generated from the exact effect of the historical `hytr/ttclient_patch.py`, including config tests.
- `trusttunnel-client/patches/native-libs-conan.patch` is generated from the exact effect of `hytr/network_monitor_patch.py` on the Conan recipe. It patches the actual source() checkout, not a discarded working copy.
- `trusttunnel-client/patches/native-libs-network-monitor.patch` is the separately reviewable source change; **do not apply it in addition to the Conan injection** in the real build.
- `trusttunnel-client/observed-r2-toolchain.json` records 25 observed Conan package refs per architecture, recipe revisions, downloaded binary revisions and Python/LLVM/Ninja from original successful jobs [150037990104](https://github.com/fLex0id/HyTr/actions/runs/48800762799/job/150037990104) and [150037990184](https://github.com/fLex0id/HyTr/actions/runs/48800762799/job/150037990184). This is evidence, not an enforced complete lockfile. The controlled two-clean-offline-build B2 gate is closed; see [B2-FINAL](../docs/validation/0.4.0/B2-FINAL.md). Historical published r2 bytes differ from the new reproducible ELF and remain approved.

## Hysteria2

The active registry pins the official 2.14.1 Linux executables. The [historical build and patch audit](https://github.com/fLex0id/HyTr/tree/5456962e3afb738f19b915f972656f110d24bb0c/components/hysteria2) belongs to the previous generation. Its release bytes remain available for authenticated migration and rollback.
