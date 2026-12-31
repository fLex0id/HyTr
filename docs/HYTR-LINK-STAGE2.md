# HYTR-Link — этап 2. Отчёт о кандидате MVP и состоянии проверок

**Дата:** 2026-12-30. **Рекомендация: INCONCLUSIVE. Этап 2 не принят.**
Исходная ревизия `eb8d0b76ad0e0d86c755590bec063737c78cd629`,
ветка `development/hytr-link-stage2`. Протокол и пороги принятой
[спецификации](HYTR-LINK-STAGE1.md) не изменены. Точная ревизия исходного
кода кандидата: `b42fd3ed722981eb70078126addae596818552e9`. Продолжение: испытательная оснастка и тесты в ревизии
[b1c7c365fff68ec31c6300adac85fba5a72b3f13](https://github.com/fLex0id/HyTr/commit/b1c7c365fff68ec31c6300adac85fba5a72b3f13),
без изменения эксплуатационного кода, go.mod/go.sum или утверждённой спецификации.
Новые результаты ниже в §6–7; предыдущие §1–5 сохранены как исторический отчёт.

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


## 6. Продолжение этапа 2 — фактически выполненные проверки (30.12.2026)

**Итог INCONCLUSIVE.** Рабочие компоненты подтверждены на дополнительном
объёме IPv6, но безопасность P1 в полном объёме, пользовательский сквозной
тракт и утверждённый профиль нагрузки ещё не квалифицированы.
Испытательная оснастка: [lab/qualification](../hytr-link/lab/qualification).
Точная испытанная ревизия b1c7c365fff68ec31c6300adac85fba5a72b3f13,
эксплуатационный код соответствует исходному кандидату b42fd3ed.
Зафиксированы официальные Go 1.27.5, quic-go v0.67.0 и неизменённый
sing-box 1.14.12 (проверены архив и binary, не подключён к user plane).
Буферы, wire, очереди, протокол и критерии не изменялись. Стабильная ветка
HYTR и TP не модифицировалась; ни одного действия на VPS владельца.

### 6.1. CI, первичный дефект испытательной оснастки и доказательства

- [CI 52774144823](https://github.com/fLex0id/HyTr/actions/runs/52774144823)
  на a105efe6940b230fdaabc6aec7b96a6dc45be592: race/vet и exact build PASS,
  guard-проба остановилась при запуске Python под непривилегированным
  UID из runner checkout (возврат 2; stdout/stderr не был выведен,
  поэтому исходное сообщение ОС неизвестно). Это не доказанная ошибка
  guard или Link. Исправлен запуск sender без доступа к checkout из role
  UID; в disposable каталоге создана проверенная копия бинарников,
  добавлены вывод ошибок и сохранение guard log/hash. Также стартовый
  таймер теперь назначается после подготовки snapshots/capture, не до неё.
  Это изменение **только тестовой** оснастки.
- [CI 52809159967](https://github.com/fLex0id/HyTr/actions/runs/52809159967)
  и [component 52809160020](https://github.com/fLex0id/HyTr/actions/runs/52809160020)
  на b1c7c365fff68ec31c6300adac85fba5a72b3f13: оба SUCCESS.
  Повтор guard/transport/PHM выполнен реально, а не только по source.
- [Исходный архив событий, counters, state snapshots, сырой guard log и
  SHA256SUMS](../hytr-link/evidence/stage2/continuation/ci-run-52809159967-evidence.zip).
  425135 bytes, 71 files; SHA256
  5434f40ae951593a9222ca555e2c7b27045e93029fe73aac6d100532ac3b8070.
  Скачанный CI artifact сверён с digest GitHub, сохранён в репозитории
  (исходный [артефакт 18265311692](https://github.com/fLex0id/HyTr/actions/runs/52809159967/artifacts/18265311692)).
  [Лог CI](../hytr-link/evidence/stage2/continuation/ci-run-52809159967-excerpt.log),
  [хеши бинарников CI](../hytr-link/evidence/stage2/continuation/ci-binary-SHA256SUMS),
  [хеши оснастки](../hytr-link/evidence/stage2/continuation/fixture-SHA256SUMS).
  VIP/cert fingerprints лабораторные, ключи не включены.
- Подтверждено, что Github-hosted runner имеет 4 доступных CPU (0–3),
  а делегированное cgroup2 поддерево не предоставлено. Требуемые
  2+2 CPU для узлов и независимый резерв генератора/снятия метрик не
  помещаются; постфактум приписывать shared CPU квалификационным узлам
  недопустимо. Поэтому полная программа не запускалась в этой среде.
  Оба run выполняют smoke/компонентные tests, не проходят Setup
  квалификационной программы.

### 6.2. UDP: исходные данные и атрибуция

Каждая позиция: 1060 B logical user-equivalent bytes, 1 поток, 1000 PPS,
1 s прогрев, 2 s measured, 1 s drain, 2000 marked datagrams. Направление
up. Это **не** утверждённые 50/100/150/200 Mbps и не U2/U3.
Outer-shaped = raw transport-fragment-shaped datagram, not actual encrypted
L3 overhead. Все шесть summary JSON были заново рассчитаны из send.bin /
receive.bin независимо после скачивания, побайтно эквивалентны сохранённым
JSON по значениям.

| MTU | Тракт | Accepted / unique RX | Loss | RTT/DNS/CPU/RSS |
|---:|---|---:|---:|---|
| 1280 | raw | 2000/2000 | 0% | Не квалифицировались |
| 1280 | outer-shaped raw | 2000/2000 | 0% | Не квалифицировались |
| 1280 | direct official QUIC | 2000/2000 | 0% | Не квалифицировались |
| 1500 | raw | 2000/2000 | 0% | Не квалифицировались |
| 1500 | outer-shaped raw | 2000/2000 | 0% | Не квалифицировались |
| 1500 | direct official QUIC | 2000/2000 | 0% | Не квалифицировались |

Во всех шести: 8.48 Mbps logical useful RX, 0 late within drain, 0 reorder,
0 duplicate, 0 send API stalls ≥1ms, 0 unfinished API, 0 invalid receive,
0 shortfall. С обеих сторон дельта Udp6InErrors, Udp6RcvbufErrors,
Udp6SndbufErrors, Udp6NoPorts — 0 (из /proc/net/snmp6). Нет выявленных
потерь **в пределах этих коротких проб**, поэтому нет доказанной причины
потерь под утверждённой нагрузкой. Этот вывод не переносится на R18.
Библиотека продолжает сообщать, что запрошенный receive buffer 7168 KiB
ограничивается 2048 KiB (исходный 1024 KiB). Это наблюдение, не доказанная
причина высоконагрузочных потерь. До U0/U1 с валидной capacity, qlog,
socket/capture diagnostics никакой коррекции размера не требуется.

Блокировка SendDatagram при blackhole воспроизведена компонентно на IPv6:
66 принятых транспортом frames, после явного Close заблокированный вызов
завершился за 294.101 µs в успешном CI (первый CI: 233.889 µs).
Не равно полной проверке shutdown всех core queues/FD, ≤5s join и
независимости управляющего обмена при смешанной нагрузке.

### 6.3. Отдельная ведомость IPv6

| Требование владельца | Фактическое подтверждение | Остаток |
|---|---|---|
| 1 Reverse QUIC через IPv6 | Реальный Gateway/Exit с guard, ESTABLISHED READY | PASS узкого сценария |
| 2 TCP, UDP, служебный обмен | Двунаправленные QUIC streams, DATAGRAM в transport-only тесте; реальный PHM ACK до/после разрыва | Пользовательские TCP/UDP через ядро и stock sing-box НЕ RUN |
| 3 IPv6 transport при запрещённом пользовательском IPv6 egress | ordinary4 реальные nodes READY/PHM; raw guard с ipv6_egress=false не пропустил user6 | Пользовательская data-plane отрицательная проверка pending |
| 4 Обычный/выделенный исходящий IPv4/IPv6 | raw gateway/ordinary4/dual/dedicated4/dedicated6 с exact actual source, обе MTU | Реальный origin TCP/UDP/DNS через core не испытан |
| 5 Независимый guard | 148 raw UDP/NAT probes: 40 разрешённых достигли exact receiver, 108 запрещённых не достигли; IPv6 DNAT/SNAT отрицательные | Не полный P1. TCP, local marked routes, full auth/revoke, lifecycle deny and repetitions остаются |
| 6 Межсемейная утечка | Raw cross-family, user wrong-family and primary-source negatives PASS в обеих MTU | End-to-end and route/DNS failure under real traffic pending |
| 7 DNS A/AAAA + deny | Exact resolver purpose UDP port53 raw tests обе семьи; standalone deny/policy components | Контролируемый A/AAAA, NXDOMAIN, DNS задержки/deny after resolution NOT RUN |
| 8 MTU1280 и 1500 | Edge sockets, guard, 1060B logical smoke и actual pair/PHM на каждом MTU | Large/fragmented, A-size parity, downward/insufficient floor and actual L3 capture not established |
| 9 Recovery after IPv6 disruption | Link DOWN, поколение 1→2 на обоих узлах, ACK после re-establishment: 4.500 s (1280), 3.481 s (1500) **после восстановления интерфейса**, в двух одиночных пробах | Не доказаны fresh TCP/UDP/DNS, освобождение всех user resources, 12 recovery cycles |

Guard дозволяет Gateway ответ peer с иным destination port по §6.4
(нормативно не фиксируется remote port Gateway); Exit exact remote port.
Этот intentional positive в таблице не является внезапной утечкой.
Все тестовые потоки до P1 были raw/transport/negative/control only,
без пользовательского выхода ядра. Настоящий P1 не объявлен PASS.

### 6.4. Статус квалификационной программы и передача Codex

| Блок | Мин | Статус |
|---|---:|---|
| Setup | 20 | INCONCLUSIVE — GitHub capacity mismatch; exact binaries verified |
| U0 | 45 | Smoke 4 позиции PASS; full profiles/ceiling/capture not qualified |
| U1 | 55 | Smoke 2 позиции PASS; full profiles, qlog/impairments unknown |
| P1 | 40 | Partial IPv4/IPv6 negative, real pair/PHM; полная P1 не выполнена |
| U2 | 65 | NOT RUN — safety gate |
| U3 | 65 | NOT RUN — no U2/P1, sing-box binary verified only |
| P2/P3 | 45 | Partial component/close, remaining functional/limit/resource checks |
| Evidence | 25 | Raw smoke evidence retained; high-rate attribution absent |
| Итого | 360 | Approved budget unchanged, no repeated full programme |

[Инструкция передачи Codex](../hytr-link/lab/qualification/README.md)
содержит конкретную ревизию, требования к выделенной VM, исполняемые
prepare/probe/smoke/common U0/U1 и матрицу остаточных действий/stop.
**Это частично готовый испытательный комплект, не полностью
автоматизированная программа §11.3.** Необходимо закончить проверяемый
full P1, qlog/impairment/ceiling/capture instrumentation, запуск U2/U3,
контролируемый DNS, TCP/UDP functional and stock config/A-size parity и
P2/P3. Нельзя обходить этот пробел простым флагом или запускать user plane
раньше P1. Собранные hytr-load client/origin primitives ещё не испытаны
через ядро; test-in 18080 и фактические legacy rules должны быть взяты
из точной A конфигурации, не подменены упрощённой маршрутизацией.
Разработка/доводка инструментов выполняется до начала полного
квалификационного бюджета. Не переносить недостоверный smoke в полномасштабную
приёмку, не увеличивать буферы.

## 7. Дополнение 4.11 — контроль фактического функционала

Подготовлен отдельный [реестр соответствия всех действующих меню и IP
вариантов](HYTR-LINK-STAGE2-CONTINUITY.md) с привязкой к коду стабильного
HYTR и 10 группами пробелов. Критический выявленный пробел: обязательная
возможность межсерверной Gecko (по умолчанию) и Salamander отсутствует у
стандартного QUIC MVP; клиентская HY_MODE Salamander/Gecko/none независима
и должна оставаться штатной. В режиме Reverse Link доступны также native
public TT, внутренний H2/H3, настройка приватного WG MTU, per-user H2/H3
лимиты, варианты раздельных IP и управляющие операции backend.
Не удалять их самовольно; технологические механизмы могут быть заменены
при доказанной эквивалентности результатов. A sing-box отдельно запрещает
IPv6 пользовательские назначения (не IPv6 клиентский вход и не outer
transport); это существенный риск интерпретации выделенного IPv6 выхода
и U3, требующий решения архитектора без изменения A.

**Рекомендация: INCONCLUSIVE, этап 3 не начинать.** 4.11 не отменяет
выполнение уже утверждённой испытательной программы; это дополнительная
архитектурная блокировка объявления полной преемственности. Объём
исполняемого MVP не расширен. Перед GO необходимо закончить раннюю
программу на подходящем стенде и получить отдельное архитектурное решение
по перечню доработок 4.11. Принятые спецификация, зависимости,
лимиты и количественные критерии сохранены.

## 8. Block 2A — qualification handoff candidate

Status remains **INCONCLUSIVE**. The previously accepted component
and IPv6 checks (§6) and ten 4.11 continuity gaps (§7 and
[register](HYTR-LINK-STAGE2-CONTINUITY.md)) remain unchanged. No
operational code, dependency lock, protocol, queue, quantitative threshold,
stable HYTR/TP installation or 4.11 implementation was modified.

The new [qualification kit](../hytr-link/lab/qualification/README.md)
contains a single bounded runner (Setup → U0 → U1 → P1 → U2 → U3 →
P2/P3 → Evidence), independent TLS/guard probes and gate, exact
stock sing-box renderer, pinned stable A container control,
TCP/UDP/DNS/fragment/fault/capacity fixtures, pcap and kernel/cgroup
diagnostics and explicit teardown. Each position preserves the marked
offered/accepted/unique set, late/reorder/duplicate separately and
kernel/core/qlog observations. Counts from different layers are not
summed to invent an explanation. No user-data operation is allowed
before the P1 gate. Historical partial stand is not the new entry point.
The native blocked-control Write discriminator is deliberately a
transport test; the delayed PONG and fragment cases exercise the same
core through an explicitly test-only peer.

Actual validation in the current executor: five new instrument
regressions passed (budget/60 positions, endpoint loss/reorder sets,
pcap parsing, kernel delta, SOCKS address lengths); Python compilation
and shell syntax passed. The executor has no network namespace
capability or official Go toolchain; it cannot execute the qualifying
VM programme. A separate branch-only workflow builds the new
instrument binaries and exercises their new native blocked-Write
discriminator, without repeating the accepted product/IPv6 smoke
workflows. Results of that workflow are evidence of instruments only.

The full privileged programme has **not** been executed, and the new
fixture has not yet proven the complete §11.3 requirements on the
target VM: precise loss attribution/impairment, all guard/policy
negatives, end-to-end A-size parity, mixed cancellation, resource limits
and actual timing remain empirical. An incomplete requirement or unknown
cause/budget exhaustion remains INCONCLUSIVE, security or integrity
violation is FAIL. No automatic tuning, retry-until-pass or promotion.
Use the README commands and exact immutable kit revision for the
independent Codex VM; do not qualify on the smaller CI runner.
Block 2B and Stage 3 remain prohibited absent architectural approval.

### 8.1. New instrument workflow evidence

[Run 52817201855](https://github.com/fLex0id/HyTr/actions/runs/52817201855)
stopped before the build because the invariance check erroneously treated the
previously accepted IPv6 `*_test.go` additions as changes to operational
code. This was an instrument-gate error, not a product test failure.
The corrected [run 52817734801](https://github.com/fLex0id/HyTr/actions/runs/52817734801)
on `1bc92afdf390d1a3ccf5dc46891a712ea699d57f` completed **PASS**:
Go 1.27.5, quic-go v0.67.0, unchanged production source and official
sing-box 1.14.12 verified; all five binaries compiled and checksum
verification passed. Five new analyzer regressions passed. Actual
native flow-credit-blocked Write released in **84.127 µs** after closure,
while the independent DATAGRAM delivered successfully. This confirms a
new transport-only instrument, not complete control-path or UDP
qualification of the MVP. The old accepted component and IPv6 workflows
were not rerun. No privileged full qualification or owner VPS access.

The final handoff additionally records P1 ingress packet captures (so an
unauthorized TCP SYN is not hidden by a missing application payload),
route/NAT diagnostic tuples, actual cleartext logical sequence sets at
the SOCKS UDP and origin link boundaries (no SOCKS TCP credentials in
capture), both MTUs for A-size and native IPv6 checks, and explicit
cgroup/namespace teardown and idle resource evidence. These additions
must be exercised on the dedicated VM; their presence is not a measured
PASS. Resource and path adequacy are evaluated against the accepted
specification, not tuned to force success.

[Run 52818504352](https://github.com/fLex0id/HyTr/actions/runs/52818504352)
on `84a08037213123ca1d11ad1e89d4cbe5777f4422` also passed the
source manifest, build, binary hashes and five instrument regressions.
The native blocked Write released in **59.711 µs** and the independent
DATAGRAM was received. The final gate retains position-specific
unresolved transport losses, rejects new local terminal UDP pressure
even if aggregate losses look unchanged, and refuses to credit the
mixed cancellation fault without observed send stall and transport
cancellation counters. No verified cause is inferred from those
counters alone. Full VM execution remains due.

## 9. Sequential correction C1 (31 December 2026)

The accepted [block 2A diagnostic](../hytr-link/evidence/stage2/block-2a/HYTR-LINK-2A-DIAGNOSTIC.md)
remains FAIL; the whole Stage 2 has not passed. The standalone
[HYTR-LINK-STAGE2-C1.md](HYTR-LINK-STAGE2-C1.md) report and
[evidence](../hytr-link/evidence/stage2/c1/INDEX.md) distinguish an inherited
Hysteria2 half-close defect (reproduced without Link in all four official
sing-box 1.14.12 / Hysteria2 2.14.1 client/server cross-pairs) from the Link
TCP error-to-EOF defect. The final product candidate
`128dd459169f375abb7ecbb84500d377f809da7a` passes 14/14 targeted IPv4/IPv6
transport TCP cases and 160/160 session-cancellation scheduler repetitions
(320/320 RST terminal outcomes). Earlier candidates and their failures are
retained. A matched component-only resource observation is recorded, not
a qualified production performance result. No stable dependency was
modified. Full stock-client end-to-end TCP remains FAIL; exact full stock
A parity, complete qualification, and the ten 4.11 gaps remain open.
C1 is submitted for architectural review; UDP C2+, block 2B and Stage 3
are not initiated. No owner VPS was used and no release was published.

## 10. C1 accepted; C2 Gateway RX experiment (31 December 2026)

Architecturally accepted product C1: `128dd459169f375abb7ecbb84500d377f809da7a`;
this supersedes the earlier pending-review wording in §9. The full existing
component/race/guard/IPv6 regression on exact C1 passed before C2 development.
The external official Hysteria2/sing-box TCP half-close defect is separately
recorded as [EXT-TCP-01](HYTR-LINK-EXTERNAL-BLOCKERS.md), not addressed by Link;
a minimal independent upstream reproducer and issue draft were verified.

[HYTR-LINK-STAGE2-C2.md](HYTR-LINK-STAGE2-C2.md) and
[raw evidence](../hytr-link/evidence/stage2/c2/INDEX.md) report the first
single-change Gateway RX candidate B `0ecba41264cd946435b8de23758d23c4469d951e`.
B suppresses redundant READY-RX sweep notifications, without changing queue
limits or TTL. Component/race checks passed; however matched measurements
showed no reproducible reduction in Gateway RX drops or end-to-end losses.
The direct Gateway RX median drops were 196 (A) / 208 (B); four out of five
pairs worsened. CPU/lock work was slightly reduced, which does not establish
an RX fix. A test-fixture error in the stock SOCKS path was corrected;
only the missing ten stock pairs were run again on exact A/B. They also
failed to substantiate an end-to-end benefit. **C2 experiment NO-GO; C1 remains
last accepted. Overall MVP FAIL, EXT-TCP-01 OPEN.** No stable release change,
queue/buffer change, owner VPS work, full qualification rerun, 2B or Stage 3.
All ten 4.11 gaps and unchanged acceptance criteria remain in force.
