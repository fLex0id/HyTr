# Stage 2 isolated qualification handoff

**Status: unified Block 2A driver below; complete VM qualification remains INCONCLUSIVE.**
The original fixture described in the first sections is historical/partial.
Product source B remains b42fd3ed722981eb70078126addae596818552e9;
tested fixture revision b1c7c365fff68ec31c6300adac85fba5a72b3f13.
See [stage1](../../../docs/HYTR-LINK-STAGE1.md) §11.3, the
[report](../../../docs/HYTR-LINK-STAGE2.md), and
[continuity assessment](../../../docs/HYTR-LINK-STAGE2-CONTINUITY.md).
No deployment on an owner's VPS; no package installation or tuning there.

## Executed on GitHub Actions

[Run 52809159967](https://github.com/fLex0id/HyTr/actions/runs/52809159967)
at the exact fixture revision passed unit/race/vet, pinned builds, raw dual
stack guard and actual guarded IPv6 QUIC/PHM reconnect at MTUs 1280/1500.
One short raw, outer-shaped and direct QUIC workload at each MTU, 1060 B,
1 flow, 1000 PPS, 2 s measured, not a U0/U1 qualification pass.
[Raw archive](../../evidence/stage2/continuation/ci-run-52809159967-evidence.zip)
SHA256 5434f40ae951593a9222ca555e2c7b27045e93029fe73aac6d100532ac3b8070.
No user data through the core. The 4 CPU runner and absent delegated cgroup
do not qualify for the required shape. Do not retry the full matrix there.

## Setup on a dedicated Codex VM (only disposable equipment)

- Linux AMD64 or ARM64, root for isolation/guard; no root Link. At least
  six independently usable CPU slots (two each data-plane node, two reserved
  for origin/client/generator/capture); 2 vCPU/1.67 GiB nominal per node,
  512 MiB data-plane cgroup cap per node, FD4096, GOMEMLIMIT128MiB. Six is
  a fixture capacity requirement, not a new product threshold.
- Delegated empty cgroup v2 subtree with cpu, memory, cpuset enabled in
  cgroup.subtree_control. Do not use the system root cgroup, or write host
  sysctls. The stand attaches only processes it creates. Verify actual
  CPU quota/cpuset, IRQ/steal/capacity (affinity alone does not prove capacity).
- At least 40 GiB free for early evidence; allow extra for four captures and
  event logs; monitor free disk, archive each block without discarding failed
  positions, no private keys in output.
- iproute2 (ip, tc, ss), nftables, ethtool, tcpdump, util-linux (unshare,
  setpriv, nsenter, taskset), Python3, bash, curl, tar, sha256sum, git,
  Go 1.27.5 official matching archive. On the dedicated VM only install
  missing distribution packages before qualification; do not mutate a
  running stable installation.
- Checkout exact fixture revision. Pin both architecture and toolchain
  checksums, preserve repository lock. No PR #6561, no master/fork.
  For AMD64 Go archive SHA256
  174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91;
  for ARM64 verify matching official archive against the official published
  digest before building (not executed yet).

```bash
git clone --branch development/hytr-link-stage2 https://github.com/fLex0id/HyTr.git
cd HyTr
git checkout --detach b1c7c365fff68ec31c6300adac85fba5a72b3f13
git rev-parse HEAD
git diff --exit-code
git diff --name-only b42fd3ed722981eb70078126addae596818552e9 HEAD
go version
bash hytr-link/lab/qualification/prepare.sh /tmp/hytr-qual-bin
(cd /tmp/hytr-qual-bin && sha256sum -c SHA256SUMS)
python3 hytr-link/lab/qualification/profiles.py > /tmp/hytr-common-profiles.json
sudo env HYTR_LINK_DISPOSABLE=YES python3 hytr-link/lab/qualification/stand.py \
  --bins /tmp/hytr-qual-bin --out /tmp/hytr-setup-probe --probe \
  --cgroup-root /sys/fs/cgroup/PREAPPROVED_EMPTY_DELEGATED_SUBTREE
```

Replace the placeholder subtree with the actual independently verified
delegated cgroup of this VM. If probe issues nonempty, stop. The preparation
script checks exact official sing-box 1.14.12 archive/executable hashes for
both supported architectures. Record generated build hashes; binaries on a
different native machine need not be byte-identical to the CI build stamp.

### Reproduce the smoke checks (not the qualification)

```bash
(cd hytr-link && GOTOOLCHAIN=local go test -race -count=1 -v ./... && go vet ./...)
sudo env HYTR_LINK_DISPOSABLE=YES python3 hytr-link/lab/qualification/ipv6_guard.py
for mtu in 1280 1500; do
  sudo env HYTR_LINK_DISPOSABLE=YES python3 hytr-link/lab/qualification/stand.py \
    --bins /tmp/hytr-qual-bin --out "/tmp/hytr-fixture-$mtu" --mtu "$mtu" --smoke
done
```

Expected: no forbidden raw reception; 40 allowed +108 blocked across both
MTUs, normal guard receipt required (missing fails 78), actual IPv6 pair
ESTABLISHED/READY, PHM ACK, DOWN on link interruption and new generation
after restore, no user traffic, each short flow 2000 unique of 2000 accepted.
The result.json remains INCONCLUSIVE. Check that the cleanup removed only
its named namespaces, processes, root-owned private mount trees and test
credentials. SIGINT / SIGTERM and timeout cleanup need operator observation;
if forcibly killed, inspect exact named handles for this PID (never flush
host firewall or remove unrelated namespaces). A fresh disposable VM can
be destroyed after preserving evidence.

### Historical qualification entry point (do not use for Block 2A)

```bash
# only AFTER completing missing setup validation described below
sudo env HYTR_LINK_DISPOSABLE=YES timeout --signal=INT --kill-after=20s 360m \
  python3 hytr-link/lab/qualification/stand.py \
  --bins /tmp/hytr-qual-bin --out /tmp/hytr-qualification \
  --mtu 1280 --cgroup-root /sys/fs/cgroup/PREAPPROVED_EMPTY_DELEGATED_SUBTREE
```

**Important:** this executable provides ceiling check, U0 outer-shaped
common matrix and U1 QUIC common matrix with endpoint event logs, before/after
OS snapshots and captures. It deliberately stops after U1 with
INCONCLUSIVE. It must not be used as if it completes P1/U2/U3.
The following work is required before launching the one bounded qualification:
strict path/capacity calibration including origin/relay and raw large payload,
validation of sender pacing, capture/actual L3/GSO, per-node CPU/RSS/FD
sampling, targeted loss/reorder and bounded qlog pair, independent P1 suite,
U2/U3 orchestration and P2/P3 fixtures. Resolve the U0→U1 approval boundary
explicitly, rather than automatically continuing if capture/ceiling/OS
evidence is incomplete. Common matrix code is runnable, but not yet
validated at its target rates. The development of these instruments is not
a request for a new product feature or independent six-hour budgets.

## Checklist to complete (normative §11.3, same total 360 minutes)

| Block/budget | Available execution / needed finishing work and acceptance |
|---|---|
| Setup 20 min | Probe/namespace auto setup and pins supplied. Check real quota/IRQ/steal, offloads, socket effective sizes; isolate independent ceiling ≥1.25× actual peak with overhead. Calibrate sender (not catch-up burst), capture drop counters, origin/relay path. No unapproved buffer increases. |
| U0 45 min | Same 15 profiles ×2 directions ×2 repeats, 5+15+10 s. Raw and outer lengths, large user packet and origin/relay controls. No unaccounted drop, actual send shortfall >1% invalid, capture error invalid. If raw fails isolate generator/socket/path; don't blame core. |
| U1 55 min | Direct official QUIC adapter fixture. Add separate limited qlog and deterministic delay/reorder-only + random loss control at RTT30; compare from qlog actual packets, queue-full versus other drop, stalls. No core, no U2 on proven inadequate transport, no tuning. |
| P1 40 min | Raw guard and real no-user-plane control supplied. Complete 10 repetitions each wrong/expired/revoked/cross role/key, duplicate pair, source/port/route/NAT (v4/v6, TCP/UDP), unauthorized local UID/marked route/public SOCKS/admin, selected address removal, deny incl DNS resolution, capture forbidden packets, cleanup. Test selected ordinary/dedicated addresses, IPv6 underlay with IPv6 user egress disabled. Probe using controlled sockets / no admitted user traffic before full P1. Any forbidden packet, wrong source, unauthorized success = hard FAIL, stop. |
| U2 65 min | Only after U0/U1 valid and full P1 accepted. Complete launch of actual pair and test-only hytr-load client/origin (implementation primitives exist but not wired). Exact scoped configuration, client role and verified source. Both directions, same profiles. Controlled A/AAAA/NXDOMAIN, 100/500 ms and >10 s resolver, 8/32 initial plus >64/>512KiB overflow, unrelated READY/multiple associations, real late/reorder/drop, fragmentation. Slow TCP reader/mixed with delayed PONG under deadline; actual blocked control write separate. Compare boundary sets, no unexplained residual, no introduced local loss with adequate capacity. |
| U3 65 min | Only after U2 acceptable. Official sing-box hash verified by prepare, not yet connected. Generate same legacy HYTR ingress/route/DNS config from exact A; only approved local backend/credential/mark adaptation, test-in 18080 (not an invented stock proxy), preserve existing client inputs/marks, UoT off. Test stock TCP/UDP markers and policy with unchanged old client side. MTU1280/1500/decrease and F08 sizes incl zero/domain; 1000 each size/direction where possible; actual A-size parity from short exact A control. Do not alter A/B policy for dedicated IPv6; distinguish legacy IPv6-destination reject and positive core IPv6 tests. |
| P2/P3 45 min | TCP SHA-256 and FIN/reset, slow socket/parallel, UDP zero/large/order/fragments/stale assoc, at least 512 associations and overflow, target cap, fresh TCP/UDP/DNS and no fallback, control/PHM under load, join ≤5s, FD≤4096/memory≤512MiB and idle return. No orphan. |
| Evidence 25 min | Include raw profiles/seeds, all attempted positions, boundary sets, qlog, kernel counters and sockets, captures, CPU/RSS, actual L3, residual. One targeted repeat permitted for proven measurement fault within budget. No best-only selection, no additional independent 360-minute runs. |

Do not treat the supplied smoke as time spent in a qualifying matrix; keep
an actual cumulative wall-time ledger from Setup and include all qualifying
attempts, repeats, transitions and analysis. If a valid qualification cannot
fit in the single budget, report INCONCLUSIVE rather than trimming checks.
(The timeout above is an outer safety stop, not proof of all per-block
budget checks.) Do not launch any user plane through the core by bypassing
the missing P1 gate. The full handoff remains conditional on completion and
review of these concrete missing instruments; this file is not authorization
for further owner equipment work or Stage 3.

## Raw evidence format

The workload emits 32-byte little-endian event records: ns, sequence64,
flow32, fragment16, phase8, result8, length32, reserved32. TX entry/result
and unique RX separated. For each directory:

```bash
python3 hytr-link/lab/qualification/analyze.py POSITION
# for outer/quic:
python3 hytr-link/lab/qualification/analyze.py POSITION --fragmented --addr-bytes 7
```

Use addr-bytes 19 for frames with IPv6 encoded address if that fixture
is implemented; current common generator uses IPv4 logical origin on IPv6
outer. Loss denominator, accepted and unique separately; late in drain not
missing, reorder/duplicate not network loss. Inspect full logs/pcap/OS
deltas; no conclusion of cause from enqueue or aggregate counters alone.

## Block 2A: unified qualification driver (new)

**Only use the new entry point `run-vm.sh` / `qualify.py` for the
360-minute programme.** The previous `stand.py --smoke` and direct
`stand.py` entry points above are historical/diagnostic; they remain
deliberately partial. Do not execute prior accepted CI checks again merely
to increase the test count. The new instrument is a candidate for the
independent VM, not evidence that the full qualification has passed.

The driver runs Setup, U0, U1, P1, U2, U3, P2P3 and Evidence in that order.
Each block has its original cap; a global monotonic clock reserves 45 s
for termination. Every stage result and incomplete position is preserved.
P1 runs actual negative TLS handshakes, independent guard probes (both
families, TCP/UDP, NAT, distinct source policies) and live no-user-data
checks. P1 must succeed before the driver opens any admitted user
operations. U2 exercises actual SOCKS and controlled origins, and U3
uses the exact 0.4.7 sing-box renderer plus only RFC1929 backend
credentials. The test-only fault peer uses the same core and locked
transport, with explicit targeted PONG delay and fragment faults. It is
not the tested production binary and is never deployed. A separate
native stream-credit fixture verifies a genuinely blocked QUIC Write.
The unchanged A-size control uses the existing 0.4.7 installer and
original isolated CI initialization inside two disposable systemd
containers, not a reconstruction of its transport. A control is not a
full comparative Stage 3 measurement.

### Prepare before entering the timed qualification

Use a fresh disposable native Linux VM with at least 6 independent CPU
slots, 4 GiB RAM (8 GiB recommended), 80 GiB free disk recommended for
full captures, systemd, cgroup v2 controllers, Docker (no other
containers/workloads), root, and the tools listed above plus openssl and
git. Use a disposable VM snapshot before package downloads. No owner
equipment, no externally reachable interfaces in the test namespaces.
Obtain official Go 1.27.5 exactly as described above; do not install an
unverified alternative. Check AMD64/ARM64 toolchain digest against
the official archive. No kernel or socket buffer tuning.

```bash
git clone --branch development/hytr-link-stage2 https://github.com/fLex0id/HyTr.git HyTr-stage2
cd HyTr-stage2
# Checkout the exact kit revision recorded by the architect; not a moving HEAD.
git checkout --detach KIT_REVISION
sha256sum -c hytr-link/lab/qualification/KIT-SHA256SUMS
git worktree add --detach /opt/hytr-qual-A 4b2a34fb35838f2325fddd6d52a5bb987a5bea5e
sudo env PATH="$PATH" bash hytr-link/lab/qualification/prepare.sh /opt/hytr-qual-bin
sudo env HYTR_LINK_DISPOSABLE=YES PATH="$PATH" python3 hytr-link/lab/qualification/legacy.py \
    --base /opt/hytr-qual-A --out /opt/hytr-qual-A-inputs
(cd /opt/hytr-qual-bin && sha256sum -c SHA256SUMS)
```

Preparation is only acquisition/build/verification of immutable inputs;
no throughput/functional qualification is conducted here. The exact A
installer must match SHA256
`83c4c23fddf6c3443067e1158b0b4499e3035abb4110a7576a6a059074d98cda`.
The original component registry verifies official archives, signatures
and binaries. `legacy.py` preserves an input manifest incl. container
image ID and actual component ELF hashes; failures are not bypassed.

### Run once, supervised, with one budget

The service creates its own empty cgroup delegation, manager child and
two data-plane children; only its own namespaces/containers are removed.
Choose one new evidence path and unique unit name. The following
assumes the checkout and all inputs are on the disposable VM.

```bash
sudo systemd-run --unit=hytr-link-qual-2a \
  --property=Delegate=yes --property=RuntimeMaxSec=360min \
  --property=TimeoutStopSec=45s --wait --collect --pipe \
  --setenv=HYTR_LINK_DISPOSABLE=YES \
  /bin/bash "$PWD/hytr-link/lab/qualification/run-vm.sh" \
  --bins /opt/hytr-qual-bin --base /opt/hytr-qual-A \
  --legacy-inputs /opt/hytr-qual-A-inputs --out /var/tmp/hytr-link-stage2a
```

Exit 0 = early gate only; 2 = hard FAIL, 3 = INCONCLUSIVE. Inspect
`result.json`, `ledger.json`, endpoint binaries, pcaps, kernel/cgroup
snapshots, resources.jsonl, boundary/qlog results and origin events.
The driver never treats an unavailable capture, generator underdelivery,
missing P1 evidence or unresolved attribution as PASS. In particular,
an isolated VM may expose genuine base transport/fixture limits. Stop
and preserve evidence, do not increase buffers or run a second full
360-minute programme. A targeted repeat is permitted only for an
identified measurement error inside the original budget and after
recording the reason. No upstream experimental version or 4.11 feature.

The new kit has not yet been executed as a complete privileged VM
qualification. A successful build/measurement-tool regression is not
a proof of the complete P1, U0–U3 or P2/P3 requirements. The architect
must review actual raw evidence, including impairment accuracy, precise
loss attribution, A-size parity, and resource/cancellation tests.
Retain all ten entries of the 4.11 register until separately resolved
in block 2B. The driver has no Stage 3 or production deployment action.

Cleanup: supervise termination; on abnormal VM loss preserve available
evidence and destroy the disposable VM. Never globally flush nftables,
delete unrelated systemd units, container names or namespaces, or change
a host route. Record exact remaining fixture handles if cleanup failed.
