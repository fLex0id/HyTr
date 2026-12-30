# HYTR-Link — этап 2. Отчёт о кандидате MVP и состоянии проверок

**Дата:** 2026-12-30. **Рекомендация: INCONCLUSIVE. Этап 2 не принят.**
Исходная ревизия `eb8d0b76ad0e0d86c755590bec063737c78cd629`,
ветка `development/hytr-link-stage2`. Протокол и пороги принятой
[спецификации](HYTR-LINK-STAGE1.md) не изменены. Точная ревизия исходного
кода кандидата: `b42fd3ed722981eb70078126addae596818552e9`. Последующая
ревизия отчёта меняет только документацию, без изменения исходников или
утверждённой спецификации.

## 1. Что разработано

Кандидат в отдельном [Go module](../hytr-link), без изменений старого
продукта. Один CLI/binary, роли gateway/exit, reverse QUIC association.
Никаких вариантов H2, форков, PR #6561/master, самописной криптографии или
релизной публикации. Реализация направлена на выполнение §1–10 принятой
спецификации; наличие кода не означает подтверждённое соответствие каждому
обязательному свойству.

| Слой | Исходники | Реализованное поведение |
|---|---|---|
| Core/wire | `internal/wire` | Фреймы v1, ADDR, BIG-endian, operation IDs, result codes, fragmentation 24+1088, bitmap |
| Transport | `internal/transport` | Малый интерфейс stream/message/context/identity, quic-go v0.67.0, single numeric UDP, QUIC1, 1200 byte packet size, no 0-RTT |
| Identity/session | `internal/identity`, `internal/link/session.go`, `node.go` | Стандартный TLS1.3, role/pair SAN, direct pin, HELLO/SELECT/READY, single session/generation, control, heartbeat, bounded reconnect |
| SOCKS/TCP | `internal/link/socks.go`, `tcp.go` | Loopback RFC1929, CONNECT/UDP ASSOCIATE, local fail-closed, stream lifecycle, bounded copy, FIN/reset/cancel |
| UDP | `internal/link/udp.go` | Global TX/RX budgets, per-association seq, bounded fragment assembly, RR by association, READY/PARKED, independent socket readers/writers, no PONG pause |
| Egress policy | `internal/policy`, `internal/config`, `lab/guard.py` | Exit-only literal dial, deny/source/family checks, reserved socket purposes, DNS via configured OS resolver; root guard candidate for disposable namespace; receipt required |
| Service/PHM | `internal/phm`, `internal/link/ipc.go`, `internal/metrics`, `cmd/hytr-link` | Local private typed report/ACK/status, 64 fixed counters, config/CLI/termination. Existing HYTR remains owner of routing, Telegram, monitor persistence, update/rollback. |

The Go code does not invoke nft, write HYTR settings or call a public API.
No authenticated pair implies no admission; sockets for user origins are
not created on Gateway. No operational HYTR manager integration was installed.
The isolated guard renderer is a lab candidate and requires full P1
verification, not a production replacement. The root-owned guard receipt is
a protected attestation from the independent manager, not proof by itself.

## 2. Build and dependencies

Go 1.27.5 official Linux AMD64 archive SHA-256
`174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91`.
quic-go v0.67.0 source origin `a5535ff8c5dc8ebbd030f62134720f7cbab85353`,
module checksum `h1:Hkbp3hI0oyGE3yAo/+HlqLNnxhoxwdW397waplyrXCQ=`.
Direct dependency is quic-go. Runtime indirect modules x/crypto v0.60.0,
x/net v0.64.0, x/sys v0.50.0; exact graph in [go.mod](../hytr-link/go.mod),
[go.sum](../hytr-link/go.sum) and
[build log](../hytr-link/evidence/stage2/build-binaries.log). MIT own code,
quic-go MIT, Go and golang.org/x BSD-style notices plus PATENTS included
in [licenses](../hytr-link/licenses). No upstream source copied other than
notices; final distribution/license/SBOM review remains due.

Instructions: [README](../hytr-link/README.md).
CGO_ENABLED=0 AMD64 and ARM64 build; executed AMD64 `version` only. ARM64
native functionality not verified. Scratch build was performed without VCS
stamp, source revision separately recorded; no binaries published. Initial
build command had failed due to missing VCS metadata; corrected command
used -buildvcs=false for scratch copy, not a change to product code.

## 3. Evidence and limits

[Environment](../hytr-link/evidence/stage2/environment.txt):
the available executor is restricted. Namespace creation attempt
`unshare -Urn ip link show` failed at netlink access; independent scoped nft
guard, controlled loss/RTT/MTU and the accepted cgroup shape could not be
validated here. No actual owner VPS was used. The approved workload generator, matched two-sided captures and cgroup/MTU configuration for the full LAN programme have not been completed on CI; available CI smoke is not the approved 360-minute matrix. Stand/lab negative fixture and
branch-only GitHub Actions workflow are supplied for independent disposable
runner. A workflow code path is not a test result. Subsequently the branch-only
[GitHub Actions run 52768626921](https://github.com/fLex0id/HyTr/actions/runs/52768626921)
on source commit `5933d68263b7f6d2896b915a17d3a50bc58da9e9` **completed successfully**:
native Linux build/race and isolated IPv4 raw guard smoke succeeded. Thus a disposable
runner is available for further tests, not yet a configured qualifying §11.3 stand.
[CI log excerpt](../hytr-link/evidence/stage2/ci-run-52768626921-excerpt.log).
Gateway received exactly allowed underlay probes (2), blocked 6 others;
Exit received exactly underlay, dedicated source and configured DNS probes (3),
blocked 5 others. No owner VPS used. The QUIC run reported receive buffer
requested 7168 KiB, achieved 2048 KiB; this is a real constraint to record
and isolate during U0/U1, not a basis for increasing sysctls/queues or claiming
loss causation. The next [GitHub Actions run 52769373990](https://github.com/fLex0id/HyTr/actions/runs/52769373990)
on commit `aabe517591e2a7e97db4691c73ce3c7d898f7673` **also completed successfully**.
[Log excerpt](../hytr-link/evidence/stage2/ci-run-52769373990-excerpt.log).
In controlled NAT mutation, only the unaltered positive control was received
(the forbidden DNAT and wrong-source SNAT probes did not reach the origin).
Real binary fixture with a fresh root-managed guard: missing receipt exit78,
offline key/config validation, DOWN/NOT_READY, unauthorized local UID denied,
authorized no-auth SOCKS greeting rejected, SIGTERM and Unix socket cleanup:
PASS for this narrow negative fixture. No user operations were transmitted.
This is meaningful partial P1 evidence but not the complete P1 matrix.
Follow-on code adds ordinary loopback resolver support (127.0.0.53, guarded
local route, not a bypass for dedicated mode), strict secret encoding, a
non-installed systemd unit sample and application negotiation tests.
The [third CI run 52770032311](https://github.com/fLex0id/HyTr/actions/runs/52770032311)
on the final source revision `b42fd3ed722981eb70078126addae596818552e9`
completed **successfully** (unit/race/build; ready and not-ready HELLO/SELECT;
ordinary resolver test; isolated guard and NAT/receipt/UID admission smoke).
The receive-buffer warning remained: wanted 7168 KiB, achieved 2048 KiB;
NAT receiver saw only the positive control. All these results remain
component/partial-P1 evidence, not the §11.3 performance/functional gate.

### 3.1 Component and negative tests actually completed

[Race detector output](../hytr-link/evidence/stage2/component-race.log),
[raw UDP smoke dataset](../hytr-link/evidence/stage2/raw-loopback.json).
These are unit/component checks, not P1 completion or U2.

| Check | Result | Scope |
|---|---|---|
| Normative v1 TCP_OPEN and UDP_FRAGMENT hex vectors | PASS | Exact bytes |
| Fragment sizes 5,1087,1088,1089,4103,65764 and reverse-order reconstruction | PASS | In-memory wire test |
| Malformed frames, sequence bitmap duplicates/late/large jump | PASS | Wire test |
| TLS policy wrong role/pair/duplicate/expired leaf | PASS | Offline certificate validation |
| Actual official QUIC reversed bidi stream open, both directions, 1112 B DATAGRAM, wrong leaf rejected | PASS | Local transport-only loopback, not sustained throughput |
| Actual v1 HELLO/SELECT/READY over official QUIC, ready/not-ready, controlled shutdown | PASS | Component fixture cannot dial any user destination |
| Ordinary configured 127.0.0.53 stub vs unconfigured or dedicated mode | PASS | Policy unit, not live DNS performance |
| SOCKS no-auth, wrong password, valid credentials without session | PASS | Local rejection, does not transmit origin data |
| UDP reassembly/reorder/duplicates/expiry | PASS | In-memory component, no sockets |
| 32 parked DNS packets accepted; shared 64 limit; eviction only when full, newest parked; cancellation releases | PASS | In-memory fixture, not resolver performance |
| TX shared 64 packets, seq increments for rejected packet | PASS | Component |
| go mod verify, go vet, go test -race -count=1 | PASS | Native AMD64 tooling/component tests |
| Raw UDP 1060 B ×100 marked loopback datagrams | 100 sent, 100 unique received, 0 missing, 0 reorder | 1 ms requested spacing, not U0 target path/rates |

No claim of full application protocol compatibility, TCP FIN semantics,
live UDP success/fragment parity through stock sing-box or secure dedicated
egress solely from these checks. No traffic through user data plane core was
run before the complete P1 gate. No synthetic short smoke check is credited
as an approved comparison.

### 3.2 Approved early matrix §11.3

The exact 360-minute programme, rate profiles 50/100/150/200 Mbps and all
criteria §11.4 remain unchanged. No separate unapproved runs on equipment
of the owner. Missing isolation/capability halted progression; do not
substitute loopback for the isolated LAN, no queue or kernel tuning.

| Block | Approved budget | Actual stage status / blocker |
|---|---:|---|
| Setup | 20 min | **INCONCLUSIVE** — exact Go/library verified, controlled privileged test network and cgroup unavailable |
| U0 | 45 min | **NOT COMPLETED** — short raw loopback diagnostic only, no qualifying common profiles |
| U1 | 55 min | **NOT COMPLETED** — transport smoke only, no matched workload, qlog or loss attribution |
| P1 | 40 min | **NOT COMPLETED** — TLS/unit negatives partly passed, isolated basic IPv4 guard, controlled NAT mutation, actual missing-receipt/UID startup smoke passed, full gate not established |
| U2 | 65 min | **NOT RUN** — no P1, no validated U0/U1; no egress via core |
| U3 | 65 min | **NOT RUN** — no U2, no verified native sing-box 1.14.12 full fixture |
| P2/P3 | 45 min | **PARTIAL COMPONENT CHECKS** only; full functional/resource matrix outstanding |
| Evidence / repeat reserve | 25 min | Raw smoke evidence retained; no qualifying repeat |

The successful first CI guard smoke is only a subset of P1: exact UDP underlay,
forbidden addresses, wrong source/port, dedicated IP and DNS-purpose sockets.
It is not a substitute for full NAT/IPv6/local ingress/mark/revocation,
production manager and stock client checks. Stop U2/U3 until P1 confirmed.

### 3.3 Loss attribution

No sustained end-to-end loss, goodput, RTT/DNS, CPU/RSS, transport overhead
or kernel/cgroup comparable data was obtained. Thus no evidence of pass,
regression or gain at 50–200 Mbps. Loopback raw dataset contains actual
sequence IDs rather than inferred losses. In-memory tests distinguish
duplicate/reordered/full/deferred/evicted/expired logical packets; do not
treat their counters as end-to-end delivery. The actual quic-go v0.67.0
library's packet/frame queues, OS UDP pressure, capture error and missing
fragment attribution remain unmeasured. Keep #6561 as an upstream official
release gate, not automatically merge or change queue. Complete §5.6
boundary accounting and common profiles only in approved isolated stand.

### 3.4. Traceability status (stage-1 §11.1/11.2)

No full F/N requirement is marked PASS based only on a partial test.
The source-level coverage and actually performed proof are separated below;
the normative numbers/acceptance conditions remain as specified.

| F/N | Current proof and outstanding gate |
|---|---|
| F01, F03–F04, N01 | Reverse real QUIC, pinned TLS, wrong/expired/role/pair fixtures, v1 auth/admission, local generation and protected-config smoke. Full duplicate live pair, revoked leaf, rotation, interrupted apply and ≥10 negative cases not done. |
| F02, F05, N05 | Numeric families/reconnect/generation cleanup implemented, component shutdown confirmed; native IPv6 refresh, blackhole/12-cycle recovery under load, new TCP/UDP/DNS not done. |
| F06, F07, F08, F10 | Stream/association code, frames and reassembly pass, SOCKS rejection verified; byte-exact TCP, actual UDP delivery/size/PMTU, stock sing-box and A parity outstanding. |
| F09, N04 | Bounded shared queue and parked/eviction/truncation logic; unit evidence only. Full U0–U3, slow-reader/heartbeat, ≥512 associations, resource limits and long run not done. |
| F11–F13, F15, N10 | No changes to legacy and client/routing/list ownership; actual switch, stock route overlap/UDP modes and legacy preservation not executed. |
| F14 | Resolver hooks/deny and parked jobs implemented; configured local stub policy unit; live controlled DNS and queue releases/DoH/no fallback not tested. |
| F16–F19, N02–N03, N08 | Actual isolated IPv4 raw guard/controlled NAT/missing receipt/local UID/dedicated-source probes passed; full P1, ordinary/IPv6, 10 repeats, effective DNS answers, route kill/source removal, existing service/SELinux checks due. |
| F20–F21, N07 | Typed PHM and local hub adapter only; persisted ACK/legacy Telegram/hub restart/freshness cycles not executed. |
| F22 | Real status DOWN/NOT_READY, negotiated readiness in component test, fixed counters; full lifecycle, actual test-in correlation and journal/redaction checks outstanding. |
| F23–F24, N06 | Safe config, lab root preflight, MIT, AMD64/ARM64 cross-build; no signed release, mixed-version or actual update/rollback/foreign service tests. |
| F25–F26, N09 | Approved standard QUIC only; no WAN/TSPU access or performance proof. No fallback/obfs. |
| F27–F31 | Scope review: no TUN, inner TT patch/H2, public service, admin UI, speedtest in product or increased application queues. Real coexistence/integration not exercised. |
| §§4.8–4.10 | Native QUIC confined to adapter/orchestrator; independent wire/golden tests, original shared-budget/DNS scheduler, dependency notices. Functional regression, bounded upstream comparison and later version compatibility still required. |

## 4. Limits and risks for architect

| Priority | Risk / remaining verification |
|---|---|
| BLOCKING | Confirm independent guard P1: live atomic rules, role UID and sing-box mark + port access, ordinary/dedicated and IPv6 source, route/NAT change, protected manifest and revoke/rotation. No production config installation before this. |
| BLOCKING | Complete common U0/U1 → U2 → U3 with exact binary sing-box1.14.12 and approved path/MTU/cgroup, capture and actual workload. Unknown losses cannot be converted into PASS. |
| BLOCKING | Prove complete RFC1928 TCP and UDP operation through core/stock sing-box (FIN/reset, zero, 1060, large fragmented, v4/v6, domain), size parity to A, response/checks of queues and source policy. |
| HIGH | Lab guard script is scope-limited and not a production manager. Readiness receipt depends on independent preflight; actual old HYTR integration including SELinux, foreign rules and coordinated transactional rollback needs verification before switch. |
| HIGH | Full session shutdown≤5s, heartbeat/control independence, PHM hub schemas, 768 total/512 assoc/1024 targets/128 jobs, resource cap/CPU and release after load not tested at limits. |
| HIGH | Scheduler uses mutex-serialized bounded structures with linear scans over active state; performance/timer wake cost and actual kernel socket memory unverified. No automatic increase of queues. |
| HIGH | Official library internal UDP send/receive queues may be limiting; #6561 not present in approved v0.67.0. No claim original core eliminates upstream effects. |
| MEDIUM | Exact IP/NSS/resolver support depends on environment; no actual controlled delayed resolver and mixed answers through full core yet. |
| MEDIUM | Native ARM64 only cross-built. No signed release or deployment automation, no final license SBOM yet. |

## 5. Recommendation and next permitted action

**INCONCLUSIVE, not GO.** Source candidate and component checks are retained,
but mandatory early gates and empirical architecture proof are incomplete.
The exact reasons and outstanding scope are disclosed here rather than
assuming compatibility. Do not start stage 3 or publish a release.
Next action within stage 2: provision disposable isolated test environment
meeting §11.3 Setup (no owner VPS); verify guard P1 and complete U0/U1, then
U2/U3 iff permitted by earlier gates. Remain within total approved 360 min
of qualifying experiments. Stop on critical leak, data corruption or
unexplained loss at the direction concerned. Any protocol/approved
parameter change, alternative transport or upstream revision needs separate
architectural decision. Legacy HYTR 0.4.7 / TP2.3.5 and accepted stage1
specification not edited.
