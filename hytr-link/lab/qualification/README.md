# Stage 2 isolated qualification handoff

**Status: PARTIAL executable fixture, not complete §11.3 qualification kit.**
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

### Qualification mode currently supplied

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
