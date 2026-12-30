# HYTR-Link — этап 1. Техническая спецификация

**Дата:** 30.12.2026 (Москва). **Статус:** проект спецификации версии 1 представлен на архитектурную приёмку.  
**База:** принятый аудит, a5ad172d77841f210bea09b5188bd6f34e3623dc; стабильный HYTR 0.4.7, 4b2a34fb35838f2325fddd6d52a5bb987a5bea5e.  
**Решение исполнителя:** GO к ограниченному этапу 2 только после отдельного решения архитектора; эксплуатационная замена штатного Reverse Link не разрешена. Код, бинарники и испытания не созданы.

## 0. Нормативы и принятые проектные решения

[Архитектура][ARCH] и [принятый аудит][S0] обязательны, в частности F01–F31, N01–N10 и ВСЕ количественные критерии §6 без изменения числа прогонов, порогов и правил остановки. Дополнительные требования владельца 4.8 (модернизируемость), 4.9 (транспортная независимость) и 4.10 (самостоятельность технических решений) включены в §9, §9.1 и §10. При расхождении действует принятый аудит; требуется решение архитектора, не ослабление нормы.

| ID | Решение версии 1 |
|---|---|
| D01 | Один Go-бинарник на узел, одна роль на процесс. Exit инициирует одну защищённую сессию; Gateway открывает операции TCP/UDP. Никакой общей VPN, TUN, IP forwarding или публичного SOCKS. |
| D02 | Ядро работает с аутентифицированной сессией, надёжными двусторонними каналами и ограниченными best-effort сообщениями. ID принадлежат протоколу HYTR-Link, не QUIC. QUIC-адаптер — единственная реализация v1, H2 — исследованный альтернативный кандидат, не реализуется. |
| D03 | TCP — независимый надёжный поток с FIN/half-close/reset. UDP — надёжный канал жизненного цикла ассоциации и ненадёжные сообщения с адресом и ограниченной сборкой. Нет ретрансляции пользовательских UDP средствами Link. |
| D04 | Консервативный QUIC UDP payload 1200 B (не IP MTU), фиксированный fragment payload Link 1088 B; поддержка логического payload 0…65507 B с физическими пределами SOCKS/UDP. Это осознанное решение проблемы изменения PMTU, не тюнинг ради бенчмарка. |
| D05 | TLS 1.3, индивидуальные сертификаты обоих узлов, точное локальное доверие к leaf, роль и pair ID, ALPN, без TOFU/общего пароля/0-RTT. |
| D06 | Gateway не имеет пользовательских WAN-сокетов; разделение socket purpose и guard на обоих узлах посредством выделенного UID, эксклюзивно зарезервированных tuple/ranges и атомарного nft; процесс без сетевых capabilities, кроме возможного bind привилегированного порта. Exit проверяет адрес до dial, ОС независимо контролирует назначение и источник. |
| D07 | sing-box и HYTR владеют клиентским входом, маршрутизацией, DNS, списками, Telegram. PHM через типизированную приватную операцию и Unix sockets; подтверждение только после записи hub. |
| D08 | Лимиты и таймауты заданы явно; одна ограниченная UDP очередь каждого направления, без увеличения очередей библиотеки и каскадных watchdog; один управляющий heartbeat для обнаружения асимметричного отказа. |
| D09 | Конфигурация и релизные артефакты транзакционны, совместимость N/N−1 после появления второй версии, явный rollback и штатный 0.4.7 backend без изменения пользовательского входа. |
| D10 | Go 1.27.5, официальный quic-go v0.67.0 (commit a5535ff8c5dc8ebbd030f62134720f7cbab85353), официальный sing-box 1.14.12, MIT. Linux AMD64/ARM64, целевая сборка CGO_ENABLED=0. |

Файл этапа 0 повторно проверен в GitHub: blob e05724cd508f1af9e6e5ebb2b11cb02fa8b7ef4c. Go 1.27.5 опубликован 08.12.2026 [GO]; выбранная версия quic-go проверена по pinned исходникам, включая [QCONN], [QCFG], [QDGQ], [QMTU], [QTRANS], [QPACKER]. Анализ advisories [QADV] не заменяет проверку фактического module graph. Ни один сторонний код не создавался и не копировался.

## 1. Архитектура, границы и lifecycle

    Клиент -- штатный Hysteria2 --> sing-box (VPS-1)
                                    policy direct / reject / proxy неизменна
                                    proxy -> SOCKS5 127.0.0.1:1080 (штатный порт)
                                              Gateway [ядро]
                                                 || control, reliable ops, UDP messages
                                                 || QUIC adapter v1, Exit -> Gateway initiates
                                               Exit [ядро] -- TCP/UDP -> allowed origin
    Gateway PHM -> Unix -> control -> Unix -> существующий VPS-2 PHM hub -> Telegram

Отдельно: SSH/Teleport/Traefik/TP 2.3.5, Direct Link, Direct TT, публичный TT (если включён), пользовательские профили. Не захватывать их. Exit не открывает произвольные операции к Gateway, Gateway не слушает удалённые порты/не обращается к административным сервисам Exit. Нет IP overlay и виртуального интерфейса.

### 1.1. Минимальное внутреннее разделение

| Компонент | Ответственность и граница |
|---|---|
| transport | Одна защищённая сессия; открыть/принять её, получить отдельный control channel, открыть/принять логический reliable bidi channel операции, send/receive bounded message, отмена и диагностика. Знает только transport API/identity, НЕ SOCKS/DNS/PHM/OPEN. |
| identity | Проверенная peer identity, role, pair ID, fingerprint, срок; standard TLS primitives и trusted provisioning. |
| session | Роли, HELLO/SELECT/READY, state, generation, registry, heartbeat, reconnect и shutdown. Использует transport contract, не QUIC IDs. |
| protocol | Форматы §3–5, integer lengths/versions, адрес/ID, ошибки; pure decoding/encoding; не владеет sockets. |
| TCP/UDP proxy | SOCKS listener/relay Gateway, Exit dial/socket policy, pipe lifecycle, association, queue/reassembly; не управляет TLS/reconnect. |
| policy | Normalization, deny/source/family, purpose sockets, OS resolver; не владеет routing lists. |
| integration | Status, IPC PHM, config/metrics. HYTR владеет guard, updater, systemd и routing; не удалённые команды. |

Граница транспорта — один небольшой внутренний контракт (не код/API плагинов): аутентифицированная session identity и context lifetime; control channel начинается Exit; Gateway открывает, Exit принимает reliable logical channel; упорядоченные байты, separate EOF/half-close/reset, deadlines; best-effort message preserving boundary, максимум 1112 B, без гарантии доставки/порядка; close/abort отменяет все pending операции, logical error; capability и transport diagnostics. Native stream ID/CID и CRYPTO/ACK/HTTP headers не попадают в wire/registry. UDP capability обязательна; при её отсутствии версия 1 не стартует, нельзя молча стать TCP-only. Adapter не гарантирует доставку сообщением enqueue. Нет динамического loader/mux над QUIC/обнаружения транспорта.

### 1.2. Состояния и готовность

| Измерение | Норма |
|---|---|
| process | stopped/starting/running/failed/stopping. Running только локальные ресурсы и валидный config, не доказательство связи. |
| session | DOWN/HANDSHAKING/NEGOTIATING/ESTABLISHED/CLOSING/BLOCKED. ESTABLISHED только пройденная TLS auth и принятие версии/caps. |
| admission | NOT_READY/READY/UNKNOWN. READY — локально валидные policy/source/resolver Exit, local guard+SOCKS Gateway и авторизация; ещё не доказана доступность произвольного сайта. |
| observed exit | unknown/ok/failed + timestamp **из штатного сквозного test-in HYTR**, не из PID/QUIC. После teardown неизвестен до новой проверки; никакого встроенного регулярного внешнего probe. |

Локальный start: config/ownership/guard/bind проверены → DOWN; ошибка → BLOCKED. Gateway listener, Exit dial → HANDSHAKING, нет app traffic; успешная взаимная TLS auth → NEGOTIATING (только bootstrap control); HELLO/SELECT/READY → ESTABLISHED. Только ESTABLISHED+admission READY допускают новые операции. Control/PHM только после session readiness даже при egress NOT_READY, иначе невозможно диагностировать отказ удалённого выхода. При изменении source/policy/admission Exit отправляет EXIT_STATE (§3), оба закрывают затронутые active user operations при NOT_READY. Проверка source/local config при каждом socket creation, при heartbeat local address/state check (не внешний probe). Потеря IP fail-closed, возвращение требует повторной проверенной готовности; никакого silent direct/legacy fallback.

Break/heartbeat expiry/certificate/ошибка control → CLOSING: сначала admission=false, отменить generation, закрыть sockets, buffers, queued operations/control, close transport, join workers (≤5 s), registry destroyed. Старые TCP вообще не восстанавливать; новые операции не повторяют старые. Только одна живущая сессия/generation. При duplicate authorized pair Gateway оставляет первую живую и отказывает новой BUSY, stale убирается heartbeat. Gateway не reconnect; Exit один loop: сразу dial, transient delays 1,2,4,8,10 s max, равномерный jitter до 20% внутри интервала, reset после 60 s непрерывной сессии. Нет overlapping dial. Неверный pin/role/identity, несовместимая версия/capability, статический config, явный insufficient DATAGRAM size → BLOCKED, restart после исправления администратором; network failure/таймаут без доказанной причины — transient. Изменение family/адресов cfg требует apply; IPv6 lifetime refresh без смены адреса не должен рвать соединение. Stop: GOING_AWAY best effort, admission false, teardown≤5s.

Heartbeat один на сессию: каждая сторона отправляет PING каждые 10 s после ESTABLISHED, outstanding max1; PONG matching nonce до 10 s от постановки; monotonic deadline. Чужой/повторный PONG не refresh, отсутствие ответа закрывает generation даже при одностороннем blackhole. QUIC MaxIdleTimeout=35 s, KeepAlivePeriod=0 (не дубль). No watchdog restarting healthy sing-box/TT; recovery targets §11 не обещаем по расчёту таймеров.

## 2. Безопасность и сопряжение

Threat model: недоверенная сеть, неверная пара/роль, stale/replay, DNS rebinding, некорректный запрос, чужой local UID, resource exhaustion, утечка при смене route/source или partial update. Администратор root, целостность ОС, подписанный binary и sing-box policy — доверенная граница; не обещать изоляцию при полном захвате root/исполняемого файла или глобальном DDoS. Authorised peer всё равно ограничен F17/F18. Не обещать неразличимость или доступность во всех сетях.

**Идентичность.** Gateway и Exit создают независимо ECDSA P-256 keypair стандартными crypto/rand + crypto/x509. Self-signed end-entity cert, KeyUsage digitalSignature, SignatureAlgorithm ECDSAWithSHA256, EKU serverAuth для Gateway/clientAuth для Exit, IsCA=false, BasicConstraints valid, положительный 128-bit random serial, 365 суток, NotBefore UTC now−5min. Gateway создаёт 16 B random pair_id, lowerhex32. SAN DNS gateway.<pairhex>.hytr.invalid / exit.<pairhex>.hytr.invalid, точный без wildcard; Subject CN может повторять SAN только для обозначения (не критерий trust). TLS1.3 min/max, Go default cipher suites/groups, ALPN hytr-link; ServerName заранее известный Gateway SAN независимо от dial numeric IP. No resumption/tickets/0-RTT (ClientSessionCache=nil, SessionTicketsDisabled=true, Allow0RTT=false), Listen/Dial not Early, проверить завершённый успешный handshake, negotiated ALPN and Used0RTT=false.

**Trust.** Cert pool только из предварительно проверенных конкретных peer leaf DER, один (максимум два при явной ротации). ClientAuth RequireAndVerifyClientCert у Gateway, RootCAs у Exit, InsecureSkipVerify=false, штатная x509 verification chain/validity/EKU. В Go 1.27.5 Verify поддерживает directly trusted leaf через opts.Roots.contains(c) [X509SRC]. Дополнительная VerifyConnection: exactly one peer certificate, full DER SHA256 matches enrolled pin, exact SAN роль+pair, нужный EKU, срок, self-signature, не отозван. Self-signature проверять стандартным x509 CheckSignature по RawTBSCertificate (не считать leaf CA); никакого system CA или TOFU. TLS proof-of-possession, pin публичный, не password. [TLS], [X509], [RFC9001]. Установщик сверяет identity и обе контрольные суммы вне недоверенного канала — доступ по IP не означает авторизацию.

**Provisioning.** Администратор через уже доверенные каналы управления обменивается Gateway cert/pair_id/numeric endpoint и локально созданным Exit cert; сверяет SHA256 fingerprint peer из независимого доверенного источника. Private keys никогда не копируются между узлами. Install atomically, исключить неизвестный peer/re-pair без команды root; существующий config сохраняется до подтверждения. Numeric endpoint only; никакого DNS Gateway для underlay. Ротация: stage новый cert/key той же роли/пары, независимые verify fingerprint, peer временно trusts old+new max2, restart обновлённого узла, handshake+сквозной test, revoke old pin и закрыть старые сессии; затем повтор для другой роли. Отзыв = atomically remove trust + close/restart, не ждать следующего handshake. Rollback к отозванному при compromise ключу запрещён; отдельный re-pair. Сессия завершается при expiry более раннего из двух cert (проверка wall time на heartbeat и expiry timer). Time sync prerequisite. No CRL service/HMAC собственной схемы/общего PSK. Files §8, не argv/log.

**Pre-auth:** Gateway только один bound UDP tuple; optional configured peer source CIDRs (не идентичность), QUIC Retry для unverified addr через Transport.VerifySourceAddress; max8 concurrent handshakes, глобальный token bucket 8/с burst16 через Transport.ConnContext, context release on close or handshake fail [QTRANS]. Handshake idle 5 s total 10 s; никакого app state/tasks до auth. Unknown cert ошибки bounded diagnostics, не детальный ответ WAN. Ресурсы §8.

## 3. Прикладной протокол (transport-independent)

Все integer unsigned big-endian, bytes UTF-8 только явно где задано. Reliable message header 8 B: type:u8 | flags:u8=0 | reserved:u16=0 | length:u32, ровно length bytes body; max16384, типы ниже narrower. Check before allocation/side effects; unknown type/flags/reserved, premature EOF, invalid length/role/state → protocol violation: control/negotiation закрыть session; operation reset only erroneous channel. В TCP raw phase header больше не читается. UDP message §5 отдельный. No compression/encrypted inner layer. ALPN bootstrap stable, version app negotiated. Generation локальная, все ID scoped к ней.

### 3.1. Control

Один bidi channel открыт Exit первым после auth, Gateway принимает его, никакого иного channel от Exit. Общий negotiation deadline 5s after TLS, per-frame read/write≤5s. 

| Type | Направление / имя | Body, точная длина |
|---:|---|---|
| 0x01 | E→G HELLO first | pairid[16], min:u16,max:u16,offered_caps:u32 (24 B) |
| 0x02 | G→E SELECT | pairid[16],gateway_min:u16,gateway_max:u16,selected:u16,gateway_offered:u32,selected_caps:u32 (30 B) |
| 0x03 | E→G READY after SELECT | state:u8,reason:u8,reserved:u16=0 (4 B) |
| 0x04 | E→G EXIT_STATE in established | как READY, upon change |
| 0x05 | any PING | nonce:u64 (8 B), increment from1 per direction |
| 0x06 | any PONG | echo exact nonce:u64 (8 B) |
| 0x07 | any GOING_AWAY | reason:u8 (0 normal,1 update,2 revoke,3 failure), close admission |
| 0x08 | G→E PHM_REPORT if bit1 | JSON §7 (1…16352 B) |
| 0x09 | E→G PHM_ACK if bit1 | JSON §7 (1…256 B) |

caps bit0 UDP messages mandatory both directions; bit1 PHM only when configured enabled both (otherwise absent both, if mismatched configured on → BLOCKED); others offered=0 v1. min=max=1 for v1. min≤max ≥1 contiguous supported range; highest intersection selected, Exit independently verifies pair/min/max/selection and selected caps exact known intersection for selected version; unknown offered bits ignored only when not selected; absent mandatory cap/no common version close VERSION, no downgrade retries. TLS protects negotiation. Reliable channels mandatory by contract. Before READY Exit first establishes local negotiated generation/admission; then sends READY, Gateway opens only after receiving (causality, independent-channel reorder allowed). state0 NOT_READY reason 1 config/guard,2 source missing,3 resolver config unavailable,4 resources; state1 READY reason0. Egress NOT_READY control still works; user reject. EXIT_STATE0 revokes Gateway admission+teardown; racing new OPEN rechecked by Exit. No PHM ACK without accepted request. Control EOF/reset closes pair. One reader, one writer, max8 small queued control frames and1 PHM; PONG/state priority over PHM, max1 pending request+heartbeat per direction. Overflow close generation; not block reader on hub/UDP. No universal RPC, arbitrary commands/config/files.

### 3.2. IDs, ADDR, error codes

Gateway monotonic op_id:u64 from1, unique for TCP or UDP OPEN in generation, no native transport IDs, no wrap (close session). Registry active up to768; receiver sliding bitmap last65536 accepted IDs (8KiB), tolerate out-of-order opening with gaps, active IDs always protected, closed/replayed/outside-window rejected without killing existing flow. No reattempt OPEN when uncertain. Open/header deadline bounded, new requests with stale internal ID explicitly counted.

ADDR SOCKS5 form ATYP:u8 | address | port:u16: type1 v4 (4B, total7), type4 v6 (16B,total19), type3 domain length:u8 1…253 ASCII IDNA A-label/domain (total4+n). Port1…65535 origin; zero/unspecified only local SOCKS failure/UDP hint. ASCII labels 1…63 letters/digits/hyphen, not lead/end hyphen, optional final dot within253 (preserve absolute lookup meaning), canonical lowercase; reject invalid numbers, zones/NUL/slash/Unicode not A-label, not convert invalid numeric to hostname. IPv4-mapped v6 normalize before deny and resolver policy. Responses UDP numeric actual source. Lengths validated before allocation, no DNS on Gateway. 
RESULT status mapping to SOCKS5 REP:

| Code | Meaning | REP |
|---:|---|---|
| 0 | OK | 00 |
| 1 | GENERAL | 01 |
| 2 | POLICY_DENIED / family | 02 |
| 3 | NETWORK_UNREACHABLE | 03 |
| 4 | HOST_UNREACHABLE / DNS | 04 |
| 5 | CONNECTION_REFUSED | 05 |
| 6 | TIMEOUT | 04 |
| 7 | LIMIT/BUSY | 01 |
| 8 | NOT_READY | 01 |
| 9 | BAD_ADDRESS | 08 |
| 10 | UNSUPPORTED | 07 |

Failure BND 0.0.0.0:0, send REP then close TCP. Unknown RESULT reset+general (before success). Logical close code: 0 normal,1 protocol,2 auth,3 version/cap,4 busy/limit,5 timeout,6 IO/network,7 canceled,8 policy/unready,9 shutdown. QUIC session app close=0x100+logical, stream reset=0x200+logical, FIN for normal half-close. Unknown transport error generic network/protocol, no fallback. No address/key in error string.

## 4. Локальный SOCKS5, TCP и association lifecycle

### 4.1. Stock sing-box integration

Unmodified sing-box1.14.12, proxy tag, SOCKS version5 on 127.0.0.1:1080 (or prior port), UoT off, same routing_mark; local username hytr-link/password independent random32B base64url(no padding)=43 ASCII. RFC1929 method0x02 only; no unauth. Source Unix UID guard (§6), root authorised diagnostic via existing test-in (credentials не argv). [SB], [SING], [RFC1928], [RFC1929]. No bind 0.0.0.0/::, no gateway LAN. Auth/greeting/request 5s total; cmd1 CONNECT, cmd3 UDP ASSOCIATE, others REP7, unknown ATYP REP8; malformed close. Admission unavailable/limit immediate REP1, not wait reconnect; no direct. SOCKS CONNECT destination sent unmodified domain/numeric, no gateway DNS. Per-open deadline Gateway12s Exit10s (includes resolver/candidates); cancel closes late-created socket. Send success only after Exit reply.

| Type | Name | Exact body |
|---:|---|---|
| 0x10 | G→E TCP_OPEN | op_id:u64 + ADDR origin (13…265 B) |
| 0x11 | G→E UDP_OPEN | op_id:u64 (8B; no fixed destination) |
| 0x12 | E→G RESULT | op_id:u64,status:u8, ADDR **only successful TCP** numeric bound address/port (16 or28 B); all others9 B |

One reliable bidi channel per op; read OPEN bounded, validate/reserve, dial or prepare association. No user payload until success; early local bytes remain bounded kernel TCP buffer. Failed RESULT + FIN, wait peer close≤1s then abort. Gateway checks op_id; no success before matching result, TCP BND actual selected source; UDP BND local relay. 

### 4.2. TCP semantics

After success RESULT reliable bytes raw (not framed); Exit writes RESULT before origin response bytes; Gateway sends full SOCKS response then begins pipe. Bidirectional bounded copy, backpressure via transport and kernel; honor partial writes and bytes+EOF. EOF local read → write pending bytes then close send direction reliable channel, opposite continues. Reliable read EOF → write all bytes then TCP CloseWrite, opposite continues. Reset/non-EOF errors → cancel both directions for that op, close local TCP with error, not pretend clean completion for missing bytes; other streams continue. When both complete free registry/buffers/socket/stream credit. Idle TCP 604800s (legacy timeout), NOT heartbeat read deadline; pending write with no progress >60s reset op, slow reader with progress allowed; pressure rule §5.3. Own op context derived from session; quic-go Stream.Context cancels on **send-side** close [QSTREAM] and is not lifetime of both halves. Session failure/NOT_READY/stop cancels all in generation, not replay. 

### 4.3. UDP association

One SOCKS TCP control connection + UDP relay 127.0.0.1 unique port from pool + one UDP_OPEN reliable channel. Exit prepares registry before RESULT, creates destination sockets lazily. Gateway marks ACTIVE before sending local SOCKS success BND=127.0.0.1:relayPort, no UDP before success. Standard RFC1928 UDP request: RSV00 00, FRAG0, ADDR, payload even empty. FRAG!=0 drop (optional SOCKS fragmentation, distinct from Link fragmentation). Receive full packet with MSG_TRUNC detection; malformed/truncated/oversize drop whole + counter. Response same header, ADDR actual numeric origin. RFC UDP ASSOCIATE request field may constrain expected local source, but stock sing-box actually forwards destination in ClientHandshake5 [SING]; don't treat that as binding/source or fixed destination. Use local TCP identity, kernel UID guard and first valid UDP packet binds exact local 127.0.0.1:port for association; only that source accepted, no reassignment. Other UIDs/from WAN blocked. Root trusted.

Exit supports several targets per association, address on every logical packet. Per normalized ADDR create isolated **connected UDP socket** to one allowed resolved numeric endpoint, source bound by §6; stable source port for existing target, no sharing across associations. Kernel connected UDP filters unrelated origin; response includes actual peer numeric address/port. Domain resolution happens on target creation, numeric IP pinned until expiry/close; re-resolve for new flow and recheck all addresses, never gateway resolve. Socket/error or ICMP failed target → close it and count drop, no replay; next fresh application datagram may open new flow. If protocol needs unsolicited different origin and baseline actually supports it, A/B is explicit compatibility blocker, don't relax ACL. Target cap/idle §8. Every unauthorized/closed/unknown ID packet drops; no hidden direct or reliable UDP fallback. After success association control channel carries no bytes; EOF/reset any half or local controlling TCP close → close entire association; idle 300s since last valid user packet (not junk/heartbeat) → teardown; target idle300s. Closing releases all sockets, buffers, pending resolve and registry; stale fragments never create new association. New session = new SOCKS request.

## 5. UDP message, PMTU, bounded overload

### 5.1. Format and fragmentation

Logical L=ADDR (origin G→E, numeric actual source E→G) || user payload. ADDR 5…257, user 0…65507 B, L=5…65764. SOCKS IPv4 loopback limit 65507 includes 3B RSV/FRAG plus ADDR: max payload v4 65497, v6 65485, domain 65504−(4+n). Origin and stock client have their own physical bounds. These **do not** remove тесты размеров §6.4 принятого аудита; test up to accepted A/stock 65507, if impossible at input record demonstrable cap, no TX=0 PASS. Internal contract not impose lower cap.

Header 24 B, all fields unsigned big-endian:

| Offset | Field | Value |
|---:|---|---|
| 0 | type:u8 | 0x20 UDP_FRAGMENT (also singleton) |
| 1 | flags:u8 | 0 |
| 2 | association_id:u64 | op_id from UDP_OPEN independent of transport |
| 10 | seq:u64 | from1 per direction and assoc, per complete logical packet |
| 18 | total:u32 | total L |
| 22 | index:u16 | zero-based fragment |
| 24 | chunk | length exactly min(1088,L−index×1088) |

Fixed step1088, exact number ceil(L/1088)≤61; single chunk fast path, max message1112 B. Seq before enqueue, gap/loss allowed, wrap closes assoc, 0 invalid, no ack/retransmitted UDP. 1060 user bytes + numeric IPv4/IPv6 ADDR ⇒ L1067/1079, message1091/1103; large domain may fragment. 4096+v4 header=4103, chunks1088×3+839. Reassembly keyed by generation/ID/direction/seq, validate header role/active op/length/index before allocation; wait all, validate ADDR before any write, preserve bytes exactly. Out-of-order accepted, duplicate same bytes ignored; conflicting length/bytes invalidates seq; no partial forwarding. Deadline 2s monotonic since first valid fragment, never extended. ≤4 pending fragmented packets per assoc, global ≤128 and ≤4MiB reserved bytes, reject newest on cap, expiry frees all. Per-assoc sliding bitmap last16384 seq (2KiB) marks completed/rejected/expired; high-water evicts outside window (late counted), no map gaps, no duplicate delivery; pending separate. Mark completion before socket write, failure/drop no retry. User repeated identical packets with distinct seq are valid. One successful write not equate receiver app delivery.

Test vectors (hex, not code/network actions): association1 seq1 IPv4 8.8.8.8:53 payload ab cd, L9 index0:

    20 00 00 00 00 00 00 00 00 01 00 00 00 00 00 00 00 01
    00 00 00 09 00 00 01 08 08 08 08 00 35 ab cd

TCP_OPEN op1 IPv4 8.8.8.8:443 body15:

    10 00 00 00 00 00 00 0f 00 00 00 00 00 00 00 01
    01 08 08 08 08 01 bb

### 5.2. QUIC adapter: conservative PMTU

Исходники [QCONN], [QMTU], [QCFG]: v0.67.0 InitialPacketSize lower bound; default1280 fallback1200 only explicit first EMSGSIZE, not guaranteed blackhole recovery. mtuFinder increases min on probes and no proved in-session fast downward PMTU adjustment. RFC9221 frame cannot be fragmented by QUIC, SendDatagram estimate/API no external reliable current maximum [QDOC]. **V1 set InitialPacketSize=1200, DisablePathMTUDiscovery=true, QUIC RFC9000 v1**; maxPacketSize stays initial bound because discovery probes not started. UDP payload1200+IPv420+UDP8=1228, IPv640+UDP8=1248 sans extra headers; MTU1280/1500 and decrease1500→1280 remain above floor. Not manual WG tuning, no IP fragmentation (do not disable DF), no promise below min1200. 1200−1−20(max CID)−4(PN)−16(AEAD)−3(type/len) =1156 B conservative remaining, 1112 fits with44B spare; estimate=1163, upstream frame limit16383 [QDGFRAME]. EnableDatagrams=true, require SupportsDatagrams.Local/Remote after auth. Accept only valid frames ≤1112. If DatagramTooLargeError for valid message, record reported max, close generation/BLOCKED as incompatible contract, not silently drop. Explicit underlay insufficient PMTU fails; timeout alone not proof PMTU. Alternate PMTU policy only with separately justified accepted experiment. Fixed floor may increase PPS/CPU/overhead; quantitative gates unchanged.

Fragmentation resolves representability, not delivery guarantee. At p independent fragment loss, whole packet loss grows as 1−(1−p)^n (illustration, not measurements); largest61. Compare all accepted A sizes both ways, absolute min1060, no truncation/duplication; if B > A+0.5 p.p. for accepted size at условиях §6.4 принятого аудита or stock parity fails, **blocking FAIL**, not lower cap or reliable fallback. No retry/FEC/IP fragmentation/QUIC fork. Transport independent fragment bytes remain same if future adapter has larger outer envelope; version new chunk only with explicit negotiation.

### 5.3. Congestion/backpressure and credit

[QDGQ] actual library send queue32 receive128; SendDatagram copies, blocks when full until dequeue/Conn.CloseWithError (no per-call ctx/deadline). Success enqueue only; receive may drop, diagnostic qlog. Packet packer puts DATAGRAM before STREAM [QPACKER]; control priority alone not sufficient. One session sender goroutine, one ReceiveDatagram(ctx) loop/decode/reassembly/dispatch, never per-datagram goroutine, never blocking SOCKS/control on SendDatagram. Each direction tx/rx runnable queue max64 logical packets/512KiB, per assoc8; RR across active associations 1 fragment per turn, within seq ascending index; drop newest before allocating on full. TTL250ms from enqueue runnable. RX dispatch worker doesn't block receiver/PHM; single write per target, deadline250ms. First packet waiting NEW domain resolution may hold one of same RX slots/bytes max10s resolver budget, others for resolving target drop newest; expire/cancel, no extra queue; when ready apply runnable TTL. UDP packets loss/ordering not guaranteed, no false delivery. Counts distinguish truncation, local queue/expiry, partial fragment sent, library error, receive assembly timeout/duplicate, policy/limit/socket and written-to-socket (not end-to-end).

Already blocked call cannot be canceled individually: track duration, never spawn substitute sender; queue expiry doesn't withdraw library bytes, closed association IDs discard late frames. Conn close releases blocked Add; join worker≤5s, on unbroken block>30s close generation via normal reconnect, stability FAIL in valid run, not normal recovery. Control: writer priority small PONG/STATE over PHM, adapter control SetPriority(0,false), op streams (3,true). Don't enqueue further DATAGRAM while short control frame waits write; resume after write; if PONG not received after250ms (not normal RTT), pause new DATAGRAM until PONG or 10s deadline; existing library max32+one in flight. Drop/TTL still accounted. Connection shared credit may be temporarily exhausted by stalled TCP; if heartbeat waiting≥5s + actual control no-progress/credit pressure and local destination blocked ≥5s, reset only stalled op(s) to reclaim credit. Normal TCP no-progress deadline60s, no healthy stream reset. Session close if no timely PONG, no claim hard QoS against malicious peer or no path. Repeated stall/reset/control timeout in normal overload/slow-reader test → failure, not tune thresholds or queue sizes. QUIC standard NewReno and windows §8. 

## 6. Маршрутизация, DNS и независимая защита исходящих сокетов

### 6.1. Сохранение HYTR policy

[F01–F31][S0], [GW], [GUARD], [TTGUARD], [EROUTE], [SVR] — фактические границы. Только будущий backend selection (по умолчанию legacy), local SOCKS endpoint/credentials и scoped guard меняются в integration; остальной sing-box 1.14.12 config сохраняется: test-in force proxy; DNS hijack/sniff, reject private/local/IPv6 согласно generator, encrypted DNS force proxy; при RU_DIRECT=1 ru-direct → ru-proxy → GOV/geosite → blocked guard → RU suffix → GeoIP; UDP block оставшегося proxy UDP; default proxy. Direct unmarked и DNS rules по штатной политике, не менять приоритеты, source marks, SRS/weekly timer/validation/old generation on failure. UDP_MODE block/tunnel/auto остаётся в HYTR; не удаляет обязательную UDP capability Link. No failover direct при отказе. Existing DoH detour/recovery 3+7s unchanged (C02/C04 [S0]). No client profiles/ingress cert changes, port hopping, public TT/decoy/ACME, Direct TT/Link, TP/SSH untouched. Preflight реальных WG consumers и public TT; при несовместимых сторонних consumers отказаться от switch, не удалять. Не дублировать routing, DNS, Telegram, firewall manager в Go.

### 6.2. Exit deny/source

Перед каждым новым dial/UDP target: validate ADDR, normalize IPv4-mapped v6, resolve domain **на Exit**, check every numeric answer/family and policy; dial только выбранный literal IP:port, не hostname (non-rebinding). Mixed allowed/denied results → only allowed; none → deny (no data DNS→host unreachable). Перед success verify local/remote socket endpoints. New resolution/retry — проверка снова; existing UDP target pinned until expiry, policy immutable generation; update stops old ops. No user listener on Exit, no L3 forward.

Deny union: verified existing deny.list CIDRs; IPv4 0/8,10/8,100.64/10,127/8,169.254/16,172.16/12,192.168/16,224/4,240/4 (broadcast); IPv6 ::/128,::1/128,fc00::/7,fe80::/10,ff00::/8,fec0::/10; normalize mapped, no zone, non-unicast endpoints denied. All local interface addresses, fib daddr local/broadcast/multicast, actual private LAN, metadata, owned infrastructure (Gateway endpoint and managed SSH/TP etc addresses identified by HYTR; no global blanket prohibition of public port443/22); apply both app and kernel after effective resolution/destination. No established or source-port exemption for user sockets. DNS alias to private, changing answers, malformed numbers, NAT changing to prohibited dest do not bypass. TTL/lifecycle not security assumption. Explicit guard conflicts with foreign NAT are preflight abort, don't flush.

Family policy [SVR],[EROUTE]: ordinary mode IPv4 only if IPV6_EGRESS=0, both permitted if1; dedicated EGRESS_IP exactly that local address and family regardless flag; separate transport and management. Every TCP/UDP and origin-resolver socket binds its purpose, dedicated source verified before and after dial, nft final source after NAT with fib saddr local. Missing IP → new ops refuse, old operations closed, no fallback on primary, management/underlay unaffected. Ordinary mode OS route/primary source; external NAT not under Link control, require measured origin source. Underlay IPv6 independent of gateway reject of IPv6 user destinations. Dedicated eligibility/infrastructure exclusions from HYTR preserved.

### 6.3. DNS owner and origin lookup

Client DNS routing, DoH/DoT, cache/NXDOMAIN, user DNS, app profiles handled by stock sing-box/HYTR. Link forwards as selected (no recursor, new DNS proxy or cache). Origin hostname from SOCKS resolved only by standard net.Resolver on Exit: CGO_ENABLED=0, PreferGo=true, Dial hook to numeric approved nameserver; respect /etc/hosts, OS files/dns resolver semantics, search/options (preserve trailing dot for absolute), ip4/ip6/ip per policy; up to8 allowed results in resolver order, sequential numeric attempts within10s total. Ordinary mode exact effective system resolv.conf (including configured local stub only in resolver-class), no fallback to arbitrary public nameservers, list captured in generation; change config requires apply. If exotic NSS unsupported by pure Go, preflight prove equivalence or refuse integration, not silently change. Dedicated reuses existing HYTR per-service read-only resolv.conf/nsswitch hosts:files dns with numeric resolver pair IPv4 1.1.1.1/1.0.0.1 or IPv6 2606:4700:4700::1111 / ::1001 [EROUTE]; no local stub/shared resolver that loses source binding. Bind all origin DNS sockets dedicated IP, allow only exact resolver addresses TCP/UDP53, deny list not bypassed by selecting a public resolver; ordinary configured local stub narrow exception only for DNS purpose. No separate daemon. APP_DNS is for native TT deeplink [APPDNS], not the origin resolver; do not implement new DoH/DoT client inside Link. No DNS of numeric underlay. Actual fresh client DNS ≤8s following readiness as approved. DNS timeout does not imply direct fallback or healthy Exit.

### 6.4. Socket-purpose policy and independent nft guard

HYTR root applies own nft table atomically **before** service and backend switch, per-role unique service UID (not sing-box/SSH/TP), no CAP_NET_ADMIN/RAW or root Link. CAP_NET_BIND_SERVICE only if selected Gateway port requires it; prefer >=1024. No SO_REUSEPORT/REUSEADDR for underlay/relay/resolver; exclusive bound numeric IP/family, IPv6-only.

| Purpose | Gateway | Exit |
|---|---|---|
| UNDERLAY | Exactly one UDP local public IP:port, held throughout DOWN/reconnect, replies to QUIC peers with configured source CIDR restriction if any, mTLS required. | Exactly one UDP local infrastructure IP:reserved port (e.g.24443), remote fixed numeric Gateway IP:port, no active migration request. OS rule exact UID/family/protocol/source+port/destination+port. |
| LOCAL_PROXY | SOCKS TCP loopback 1080/selected and UDP relay pool 20000–21023 default, input only authorised sing-box UID/root. | None |
| USER_EGRESS | None (WAN direct impossible except underlay socket). | TCP or UDP sockets outside reserved port/ranges, allowed destination, family/source §6.2. |
| ORIGIN_RESOLVER | None | DNS TCP/UDP with dedicated source-port pool 22000–22255 default, exact resolver endpoints, source policy, local stub only ordinary. |
| LOCAL_IPC | AF_UNIX root-authorised status/PHM | Same, hub Unix socket, no TCP API. |

Port values local config, not wire, no overlap with underlay/legacy/other services; min512 relay,128 DNS pool; preflight ip_local_port_range [LINUXPORTS] and foreign rules, prefer separate from ephemeral, no blind global sysctl changes. User sockets select kernel ephemeral using bind(address,0), getsockname **before any connect/send**, reject if reserved range or UNDERLAY port, retry new socket up to4 then refuse. In Go1.27.5 net.Dialer.Control runs before LocalAddr bind/connect, so bind/getsockname in Control with LocalAddr unset is possible [GOSOCK]. Use standard OS socket API, no raw packet socket. Resolver explicit reserved free port, up to8 attempts then LIMIT. Keep UDP underlay exclusive until final cleanup; no sharing of reserved purpose ports even across families; no client-supplied source port. This rejects accidental class collision even if ephemeral sysctl changes. Source tuple rules not only UDP sport as in old TT exception. Dedicated source IP must differ from transport if configured and not used by other services.

Normative rule order, scoped to owner and ports (not executable nft script):
- Gateway input drop non-lo to SOCKS/relay, allow exact public underlay UDP for listener as configured; only root/authorised sing-box UID can send to reserved local ports using local OUTPUT identity checks **before broad conntrack acceptance** (root only trusted diagnostics); other UID reject. Gateway UID output only bound UNDERLAY source tuple and actual configured peer address policy where supplied, or loopback reply from SOCKS/relay, otherwise reject. No user dial methods on Gateway. Packet egress/NAT final checks preserve class/source. Dynamic outside address not identity, only accepted by TLS + allowlist; inbound flood constrained by §2.
- Existing sing-box proxy-mark guard: only 127.0.0.1 TCP SOCKS and UDP relay range; marked non-loopback **reject before established shortcut**, independent of Link down or route change. Keep direct/unmarked existing restrictions and other services. No fallback to WAN or legacy. 
- Exit output exact purpose classification by UID, socket source/known port ranges. UNDERLAY only exact remote tuple UDP; wrong ports/family/address denied. DNS pool only exact numeric configured resolver:53 TCP/UDP with correct source/family, local stub only this class; external deny applies. USER_EGRESS only proper protocol/family allowed numeric dest and source outside reserved, private/local/metadata/infra/deny checked before established; no ct reply shortcut. Postrouting after SNAT checks final class and dest/source including dedicated IP fib local. No rewrites into another class or default primary. Input on Exit only related/reply to corresponding sockets, including exact underlay peer (not public UDP listener); selected dedicated IP restricted as existing egress guard [EROUTE] (IPv6 ND/related ICMP as needed), other management addresses/services unaffected.
- Guard independent of state/application checks, but root and trusted binary boundary §2; not claim security against arbitrary root code. Preflight foreign NAT/firewall/ownership/SELinux, immutable config+guard generation under existing HYTR manager. On update stop admission/owned sockets then atomic apply, validate live tables before start. If actual backend cannot preserve policy on system, refuse switch. No firewall flush or broad accept. R3 empirical negative gate P1 §11; preserve exact scope, not grant CAP_NET_ADMIN to workaround.

## 7. PHM and local interfaces

Existing HYTR PHM sender/hub/alerts/menu remains [PHM], [PHMAG], [PHMSH]. Replace private WG + HMAC derived PSK with authenticated Link operation, no Telegram code/token/API Gateway, public TCP or arbitrary RPC. At PHM enabled on both, only typed private report/ACK. Disabled no forwarding/hub listener; status remains local, no extra periodic service.

PHM_REPORT strict UTF-8 JSON object, max16352 bytes, no duplicate keys/unknown fields/trailing data; all numbers integers, bounded strings, schema2:
- schema=2; nonce=32 lowerhex (random16B fresh attempt); sent Unix seconds abs(now−sent)≤120; snapshot={at Unix seconds,period in{120,300},measurements:{ingress,link,egress}}. at=0 unknown (all uncertain) or ≤now+120, age≤2×period+120. Measurements optional named keys only, values ok/failed/stopped/degraded/uncertain; absent uncertain. Link=paired state, egress from actual HYTR test-in not READY flag, stale uncertain. Legacy schema1 still used by legacy mode; old inactive WG/TT/HY2 flags not shown failed. Alert null or object id lowerhex64 SHA256(UTF8 text), text length1…3000 Unicode chars, valid UTF8, for existing alert only, never executed. No token/user/destination/log/config.
- PHM_ACK strict JSON max256: nonce same, ack same alert id or empty, status integer 0 stored/accepted,1 bad schema/time/order,2 hub unavailable/full/time budget,3 disabled. Nonzero status ack empty; unknown nonce/id never confirms. One outstanding request 8s budget, timeout no fast retry, sender retries next configured period fresh nonce/sent same alert, existing bounded queue. Hub validates order and freshness, same sample never refresh freshness, duplicate alert id from seen acknowledged only if persisted, pending≤64, seen≤256 (legacy bounds). Save before ACK, atomic durable persistence including fsync; recover after hub restart and ACK loss. received freshness≤2×period and sample≤2×period+120, stale visibly unknown. Existing /vps1 /vps2 /link /status, token/chat check/read-only on Exit. 
- Control reader does not block on hub; one pending IPC job, if busy and valid nonce status2, malformed framing closes control; no unbounded deferred requests. Gateway validates ACK, no remote commands. PHM disabled mismatch negotiation fails if configured on. Readiness session vs egress distinct; PHM can report NOT_READY via admitted private channel.

AF_UNIX SOCK_STREAM one request/response+close, same 8B header, max4 local requests, PHM max1, deadline8s. Root-controlled /run/hytr-link-v1 (0750 root:role group); link/ directory owned by role 0750, link/link.sock mode0600, accepts only SO_PEERCRED uid0; root checks service UID. Exit PHM existing root hub listener hub.sock in parent, 0660 root:Exit group, requires exact Exit service UID (root may diagnose); Link verifies peer uid0. Root checks ownership/no symlink/conflicts before start; no unlink foreign paths. 
- STATUS_REQ 0x40 empty → STATUS_REPLY 0x41 JSON≤4096 bytes: schema1,role,process,session,admission,observed_exit:"unknown", protocol_version (0 if none), peer_fingerprint lowerhex SHA256 or empty,generation local integer,since Unix seconds,last_error logical code,counters object max64 fixed names unsigned64 or null gauge. HYTR annotates observed_exit and freshness from actual test-in, not fake.
- Gateway local root PHM_REPORT0x08→PHM_ACK0x09 on link.sock, Exit Link→hub.sock same typed frames; Exit link.sock only status. Other type/role close, no admin operations. Disabled local report status3 without remote call. Unauthorised UID/path, malformed ACK, lost save, stale values negative checks. No shell/http admin.

## 8. Ресурсы, конфигурация и эксплуатация

### 8.1. Fixed initial profile

Specific project caps are not performance promises and do not alter accepted gates. No manual queue knobs or q2048, no sysctl tuning for B.

| Resource | Limit/action |
|---|---|
| sessions/handshake | 1 active pair; 8 simultaneous unauth with bounded retry/rate §2 |
| operations | 768 admitted/pending TCP+UDP total; ≤512 UDP; TCP up to768 within total; extra ≤64 unauth local SOCKS greetings backlog128, fail promptly when cap |
| Exit targets | ≤16 connected UDP targets per association, ≤1024 globally; idle300s; refuse new on cap, no eviction healthy flows; max128 pending origin connect/resolve jobs, ≤64 simultaneous DNS jobs+64 pending, deadlines §4/5/6 |
| TCP copy | 16KiB×2 per op, max24MiB if all768; no unbounded per-stream queue; 60s stalled write, 604800s idle, pressure §5 |
| UDP | queues each64 packets/512KiB, ≤8/assoc, TTL250ms runnable; reassembly128 total/4MiB/4 per assoc,2s; max1 blocked library sender, receiver nonblocking and bounded workers; ≤61 fragments |
| Socket buffers | relay/target request SO_RCVBUF/SO_SNDBUF64KiB (Linux doubling effective check), enough single max datagram; default quic-go socket buffer/OS, no sysctl escalation; count actual kernel pressure |
| QUIC | version1, InitialPacketSize1200, DisablePathMTUDiscovery=true, EnableDatagrams=true; allow0RTT=false, MaxIncomingStreams Gateway=1 Exit=768, MaxIncomingUniStreams=-1 (0), RequireStreamCreditRelease=true (release once when cleaned/stream closed both directions [QSTREAM]); OpenStreamSync bounded after reserve; initial stream receive window256KiB, max4MiB; initial connection window2MiB max32MiB, std autotune+NewReno (not Prague); idle35s handshake5s KeepAlivePeriod0; no experimental partial resets. 200Mbps×80ms≈2MB BDP,4MiB window may suffice, validate. |
| FD/memory | LimitNOFILE4096; Exit≤768 user TCP+≤1024 UDP targets + DNS/IPC/underlay; Gateway≤768 SOCKS TCP+512 relay+64 unauth+service FDs. GOMEMLIMIT128MiB soft; actual test data-plane cgroup cap512MiB per node (incl sing-box/Link/kernel as possible) on2vCPU/1.67GiB [S0]. Theoretical max target socket buffer capacity 1024×128KiB×2≈256MiB, actual usage verify; no OOM acceptance. |
| concurrency | per-op/target bounded workers; one per session sender/receiver/control reader+writer/deadline scheduler; no goroutine per datagram; deadline heap/timers only for active states; max1 PHM job,4 IPC,8 control tiny+1 PHM. Stop all on session cancel. |
| service lifecycle | SIGTERM admission false, shutdown≤5s, TimeoutStopSec10s; Restart=on-failure only crash (3s delay, StartLimitBurst3/60s), config permanent exit78 RestartPreventExitStatus78; transient network failure internal reconnect doesn't restart service/other daemons. |

Resource bounds prove finite state, not measured RSS/throughput. No independent high-frequency probes. Control fairness, total socket memory/CPU measured; FAIL if thresholds, no knob adjustment to obtain PASS.

### 8.2 Config / CLI

Strict UTF-8 JSON ≤64KiB, one object, fixed fields, duplicate/unknown rejected, types checked; roles fields disjoint; no symlinks/foreign paths, immutable root-managed generation. Required except noted.

| Field | Constraints |
|---|---|
| config_version | integer1; separate from wire; unsupported exit78 |
| role, pair_id, transport | gateway/exit; 32 lowerhex; quic only (other reject, no auto) |
| local_underlay | object ip literal unicast assigned locally, port1..65535 (Exit unprivileged), family from ip, separate from ingress |
| peer_endpoint | Exit only ip+port exact numeric; gateway never dials peer |
| peer_source_cidrs | Gateway optional list exact CIDRs (empty any unicast handshake source); not trust |
| cert_file,key_file,peer_cert_files | root-owned path to single leaf PEM, PKCS8 key, 1 or 2 pinned peer certs rotation; match key/SAN/pair/fingerprint, safe files |
| phm_enabled | boolean, default by previous configured state (both agree) |
| socks_port,relay_first,relay_last,socks_secret_file | Gateway only default1080,20000..21023; ≥512 ports, no conflicts, secret43 ASCII password |
| egress_ip,ipv6_egress | Exit only empty ordinary or literal dedicated IP and boolean; precedence §6.2 |
| deny_cidrs,infra_ips,resolver_ips | Exit only normalized lists from HYTR inventory, includes mandatory built-in deny; resolver1..3 actual nameservers (read-only generation); never truncate >64KiB config |
| dns_first,dns_last | Exit only default22000..22255, ≥128 free reserved; strict nonoverlap |
| policy_generation | root-generated SHA256 immutable manifest of exact rendered config excluding digest + scoped guard/resolver files/ownership IDs; both root prestart verify live guard and after apply, not root commands in Link. |

Locations /etc/hytr-link-v1/{config.json,secrets/,peer/}, /run/hytr-link-v1, /usr/local/libexec/hytr-link separate legacy files. Config/private dirs root:role0750, necessary read-only secret root:role0640, binary root0755 verified hash. No secret in CLI logs. CLI exactly version (product/wire/Go/module build info), check-config --config path (offline), keygen --role ... --pair-id ... --out staging (local root, no overwrites, print public fingerprint), run --config path, status root-only IPC. No speedtest/admin proxy/auto-update/extra service. systemd service user, NoNewPrivileges, ProtectSystem=strict/ProtectHome/PrivateTmp/ProtectKernelTunables/Modules/ControlGroups, RestrictAddressFamilies AF_INET AF_INET6 AF_UNIX AF_NETLINK (only local enumeration, no privileged network operations), caps empty unless need bind_service; owned writable runtime paths, read-only config; no PrivateNetwork. SELinux enforcing label/preflight, no permissive workaround. Root manager verifies manifest/UID/owned firewall+ports, abort missing guard; runtime trusts protected generation.

### 8.3 Metrics, logs, update and rollback

Counters monotonic per process, gauge/state generation/time and deltas, no per-destination cardinality. Fixed names: session_established,session_closed,reconnect_attempts,auth_rejects,handshake_rejects,proto_errors,control_timeout,tcp_open_ok,tcp_open_fail,tcp_reset,tcp_user_tx_bytes,tcp_user_rx_bytes,udp_assoc_open,udp_assoc_closed,udp_target_open,udp_target_fail,udp_user_tx_packets,udp_user_tx_bytes,udp_user_rx_packets,udp_user_rx_bytes,udp_local_truncated,udp_bad_packet,udp_unknown_assoc,udp_policy_drop,udp_limit_drop,udp_queue_full,udp_queue_expired,udp_fragment_tx,udp_fragment_rx,udp_fragment_partial,udp_reassembly_expired,udp_reassembly_limit,udp_duplicate,udp_late,udp_socket_error,udp_transport_error,udp_send_stall,phm_sent,phm_ack,phm_fail,fd_active,tcp_active,udp_assoc_active,udp_target_active,queue_bytes,reassembly_bytes,resolver_fail,policy_denied,egress_unready,rtt_control_ms. User TX=accepted complete packets/bytes before queue toward Link, RX=successful socket write from Link; fragment counters distinct; not delivered payload proof. Journal transitions and rate-limited error summary (one/type/30s + count), no per-packet data/addresses/tokens/alert text. Qlog only bounded diagnostic separately approved; CPU/RSS and actual kernel/physical loss external §11.

Updater owned by HYTR, no Link watcher. One signed SHA256 manifest using existing GPG detached-signature verification capability (distinct project release key, trusted fingerprint installed independent of download; no new crypto) and provenance/SBOM/runtime graph license/security, reproducible native AMD64/ARM64 builds. Staged write+fsync/atomic rename, protected scoped lock/journal, root-owned old binary/hash/config/pins/rules/units backup, verification before execution; on crash recover last known accepted generation, not blindly repeat. N supports N−1 wire when second release exists, min/max selection §3; on v1 both speak fully v1, no new fields under old version; config migration explicit reversible, old config restored for rollback. First release compatibility vectors synthetic, actual mixed release gate later. Never return revoked cert after compromise.

Rolling update Link→Link: stage both, Exit first, test new compatible session and fresh TCP/UDP/DNS/source via old Gateway and PHM; only then Gateway, repeat. Fail restores affected old verified generation reverse order, no unsupported version downgrade. Legacy 0.4.7→B not wire compatible: preflight actual dependencies/public TT/ports/management, verified backups both, coordinated explicit cutover only experimental opt-in; stage and guard before activation, stop old data path only within controlled switch, official sing-box check, B admission ready and существующий сквозной test-in, затем commit. Failure disable B and close owned resources, restore legacy units/config/keys/rules/PHM and exact bytes+client TCP/UDP/DNS/source; old clients/TP/SSH/Direct unchanged. No normal runtime auto-fallback. Remove ONLY owned generation ledger resources; foreign conflict abort. Do not compare two active backends sharing same datapipe. 

## 9. Модернизируемость, самостоятельность решений (4.8, 4.10)

Link — самостоятельный продукт, не зависит от цикла выпуска WireGuard/TrustTunnel/Hysteria2. Они — источники опыта, не runtime dependencies. Границы §1.1 сохраняют компактный binary и позволяют изменить транспорт/CC API, lifecycle, UDP handling, identity, proxy или integration локально. Не создавать общий event bus, plugin registry, динамическую загрузку модулей, множество transport abstraction layers. Один небольшой контракт, конкретные внутренние компоненты. 

| Upstream и immutable baseline | Наследуемая цель / F | Область будущего изменения |
|---|---|---|
| WireGuard [WG], штатный пакет ОС (точная версия на принятом A), [WGREF],[LEGACY] | F01,F03–05,F16–18,F20,F24 | identity/session/policy: идеи peer lifecycle, resource safety, recovery, isolation; не копировать криптографию, L3/WG код или GPL. |
| TrustTunnel Server1.3.1 commit113cdc89559b9d2698e1477b3d0af89e95c0b7cf, Client1.3.0 commit232f151ea9864849a422666f1ce73ddc1bb4de3a, r2 [LOCK],[TTUDP],[TTH2],[TTR2],[TTREL] | F06–10,F16,F18–19 | tcp/udp proxy and policy: improvements in socket lifecycle, DNS, error handling, UDP overload; TT experimental patch [TTAB] evidence of defect only, not Link dependency. |
| Hysteria2 2.14.1 commit9e099131c474a699d2c310bab676d0d717c497f0 [LOCK],[HY2REL] | F01,02,05,07–09,25,26 | transport/UDP/session: QUIC handling, loss/PMTU, recovery, resource behavior; не переносить fork/обфускацию/CC автоматически, клиентский Hysteria2 independent. |
| quic-go v0.67.0 [QREL],[QADV],[QDGQ],[QMTU],[QCONN] | F01–09,23,25 | adapter: API/cancel, queue/DATAGRAM batching, standard PMTU, CC, security/interoperability, pin official module, no new wire when API changes. |
| HYTR0.4.7 / sing-box1.14.12 [BASE],[SB],[LOCK],[PHM] | F10–25 | integration: unchanged route/DNS/list/policy/PHM/updater, local SOCKS compatibility, no duplicated functionality. |

Перед planned release или конкретным defect (не фоновый watcher) сверить official upstream tags/changelog/security advisories. Record date/tag/commit/issue/affected F/N, actual relevance, evidence. Если изменение H3 не затрагивает наш QUIC, no action. Новая версия WG/HY2/TT сама не причина изменения Link. Для quic-go/Go pin official source/module/toolchain checksum, review adapter contract, change adapter not core; if contract fundamentally unavailable present architectural limitation. Для upstream lessons — propose design, selected tests, scope, security/license impact; no copy third-party code by default. MIT binary only license-compatible dependencies, verify actual production graph Go version -m, module sums, SPDX/SBOM, notices, govulncheck before distributing; no incompatible GPL copying, preserve authorship/patent terms when legally approved borrow. 
Verification: golden exact wire vectors (core test double no production alternative), independent adapter contract, positive/negative policy, N/N−1 both orders, native AMD64/ARM64, bounded comparisons on affected F/N against accepted Link (initial: A0.4.7); prior thresholds unchanged, approve budget before test, security stop immediately. Record upstream→F/N→decision→commit→test→PASS/FAIL/INCONCLUSIVE. Only accepted release/commit after approval. No automatic upstream release/version bump. If genuine new feature requires changed wire, version/capability negotiation §3 and reversible update, not silent incompatibility.

### 9.1. Самостоятельные технические решения версии 1 (4.10)

Требование 4.10 применено как разрешение проектировать ровно нужный результат, а не воспроизводить механизмы источников. Link использует стандарты как основание, **прикладные решения собственные** (не утверждение о мировом научном приоритете):
- Reverse session architecture: отдельный owner-driven admission/egress state и логические ID, independent of QUIC or later H2 stream numbers; узкий контракт §1/3/10, вместо WG overlay и TT login. Стандарт QUIC/TLS предоставляет криптографию/transport, не прикладную модель Link.
- Надёжный lifecycle ассоциации + ненадёжные пакеты: deterministic uniform 1088 B fragment and separate address/seq, bounded receive assembly and dedup, complete packet only, conservative PMTU floor. Это не копирование TT UDP over H2 или Hysteria interserver tunnelling, решение предложено под F07/F08 и реально принятый limit1060/large UDP. [RFC9221],[RFC9000],[RFC8899].
- Ограниченный round-robin с учётом фрагментов: лимит одновременно по количеству и bytes, per-association fairness, one fragment/turn и one sender несмотря на блокирующий upstream call; pressure pause only on actual control delay, not every RTT. Оригинальный прикладной scheduler §5.3 не переписывает transport congestion control, не FEC и не retransmission; предотвращает head-of-line в своей очереди, но не обещает отсутствие общего congestion. Выбор конкретных caps и timer заточен под пользовательский диапазон/uncertainty, а не искусственное увеличение goodput. Compare e2e loss, throughput, RTT/DNS, CPU/RSS and resource return (F09,N04).
- Разделение назначения сокетов без L3, дополнительных netns или сетевых capabilities: exact reserved tuple/ranges and pre-send bind+independent guard for user, underlay, resolver. Не буквальный перенос TT sports exception или WG bind-interface. F16–19,N02/N03 проверяются capture и неправильными маршрутом/адресом/портом; any bypass hard FAIL.
- Минимальная приватная телеметрия: typed durable ACK, role state != tested origin state, existing PHM owner; no extra admin or periodic probes. F20/21,N05/N07.

Источники [S0] исходные наблюдения R18 (WAIVER) и TT A/B, [RFC9000], [RFC9001], [RFC9002], [RFC9221], [RFC8899], [RFC1928], pinned upstream API; конкретные алгоритмы сформулированы на основе этих фактов. При появлении нового measured defect допустимо искать научные публикации/стандарты и предложить альтернативную организацию потока, scheduling, reassembly; evaluate applicability/security/license and finite tests. Не требовать копирования WireGuard/TT/HY2, но и не объявлять новизну измеренным benefit. Известная проверенная криптография/QUIC transport остаётся стандартной, никаких самодельных шифров. Технологическая индивидуальность не самостоятельный gate. Никакого кода в этапе1. 

## 10. Независимость транспорта (4.9)

### 10.1 Contract mapping

Core invariants: pair identity/roles, app bootstrap+caps, op_id independent, same reliable message/UDP_FRAGMENT encodings, TCP semantics and bounded best-effort UDP, policy/PHM/admission, all logical error codes and cancellation. Adapter maps session, control, operation logical channel, best-effort messages, deadlines/close, auth identity; native socket policy verified separately. QUIC adapter v1 uses QUIC client Exit, server Gateway, control first client bidi stream, Gateway-initiated bidi streams for ops; DATAGRAM for UDP; native Stream.Close=send FIN, CancelRead+CancelWrite reset, Conn.Context session, no QUIC IDs on wire. Config static quic on both, no live switch/fallback; future adapter per explicit agreement, core bytes/golden tests remain unchanged. Core protocol can be analysed/tested without transport; cannot assume any arbitrary adapter meets contract. Future changes to native framing in adapter only if separate architectural acceptance, no universal mux now.

### 10.2. HTTP/2 поверх TLS/TCP — условная альтернатива

[RFC9113] provides modern H2 DATA multiplex, connection/stream flow control and bidirectional CONNECT §8.5. HTTP client initiates request streams; server push does NOT offer arbitrary bidirectional CONNECT initiated by server. In reverse mapping Exit is HTTP client, Gateway server. A possible future bounded adapter: Exit initiates one direct mutual TLS1.3 H2 connection (ALPN h2, endpoint auth no intermediary, no public proxy), opens dedicated control CONNECT carrying same bytes. To Gateway-open ops, Exit pre-opens bounded idle client-initiated CONNECT channels; Gateway allocates one and writes same OPEN bytes in response DATA, Exit uses request DATA for RESULT/raw, then independent END_STREAM and RST_STREAM. Adapter owns slot replenishment and max concurrent streams/timeout; no core changes or assumption native Gateway OpenStream. Pool fairness/resource and library full duplex need explicit proof. Additional mux inside one CONNECT would require own multiplex/credit complexity; don't design without necessity. This is feasibility mapping, NOT second transport specification/implementation. Extended CONNECT [RFC8441] if standard protocol extension.

UDP over H2: RFC9297 HTTP Datagrams/Capsules and RFC9298 CONNECT-UDP preserve logical boundaries, **unreliable delivery unavailable in HTTP/2** ([RFC9297] §2). TCP retransmits and orders bytes, TCP loss HOL across all logical streams, H2 DATA flow credit; cannot withdraw bytes already forwarded to kernel/TCP. May bound queue/drop before enqueuing and use same UDP message framing, but that does not make already enqueued data best-effort as required. H2 does not currently satisfy mandatory UDP contract without separate evidence and potential explicit architectural decision. No automatic TCP-only fallback, no UDP over TCP added to v1.

| Criterion | QUIC/TLS1.3 UDP primary | H2/TLS1.3 TCP alternative |
|---|---|---|
| Security/privacy | standard end-to-end TLS/AEAD, mutual pin; visible network metadata; no unobservability claim | same mutual TLS possible direct pair, metadata observable, no reliance on public HTTP service or TLS termination; no guarantee unobservability |
| Reverse channels | native peer-opened bidi streams | client-only request initiation; bounded waiting channel pool or additional mux; adds state and proof obligations |
| TCP/reliability | separate stream recovery, same session CC/credit | proper streams but all share TCP loss/HOL, H2 credit |
| UDP | RFC9221 unordered best effort; bounded fragments/PMTU/PPS risk | capsule boundaries but TCP retransmit/order/late packet and window pressure; can recreate R18 issue [TTH2],[TTAB] |
| Control/recovery | dedicated channel, explicit pressure and heartbeat, QUIC datagram queue risk | Link control actually DATA under TCP HOL/window; bounded pool and heartbeat required |
| Availability | requires reachable UDP and1200 payload; if A works B not → FAIL | TCP reachable in some circumstances UDP isn't; hypothesis, not proof in target networks; evaluate availability/security/privacy, not just Mbps |
| Resources/performance | userspace QUIC PPS/CPU overhead, measure | TCP kernel recovery may consume fewer resources, extra H2 framing/windows/pool; measure goodput, latency, memory/CPU, actual network access, no speed-only choice |
| Dependencies | pinned official quic-go | H2 standard, potential Go net/http or golang.org/x/net/http2; check exact full-duplex CONNECT API/version/license only when approved; no library now |

Other standards: H3 CONNECT-UDP (RFC9297/9298) remains QUIC, does not address alternative TCP network requirement, adds HTTP layer/client-initiated semantics/dependency; plain TLS/TCP needs additional mux and same HOL. No more justified mature standard alternative identified meeting native reverse bidi+unreliable semantics+approved Go stack; no third line without demonstrated need. Availability and security/privacy in real target network fundamental gates N09; benchmark speed **not** sole criterion. If primary QUIC cannot work where A works, halt that direction and present bounded alternative, not mark passed. H2 may merit separate study then, conditional not equal.

Future adapter evaluation if separately authorised: verify official library supports reverse control/pool/cancel, TLS1.3 and licenses; demonstrate exact fixture bytes/core unchanged, same socket auth/deny and complete TCP/UDP/PHM/lifecycle; no silent cap/UDP loss substitution. A specific H2 reliable-DATAGRAM incompatibility remains **blocker for H2**; resolve or decline, don't modify v1 contract to make H2 pass. Only after separate functional PASS compare 100/200 mixed both directions RTT30/80 under same paired §6 thresholds, small ≤4h comparison, ≤2h preliminary functional suite; stop hard fail, INCONCLUSIVE on budget exhaustion. Real network accessibility only separately approved. These proposed experimental bounds not changing full §6 acceptance matrix. No H2 code/prototype now. 

## 11. Проверяемость и программа приёмки

Ни одного теста не запускалось. Реестр полностью сохраняется [S0]. Критический failure немедленно прекращает соответствующее направление, никакой необходимости дойти до конца matrix. Security/integrity/crash/hang/recovery hard fail not rerun for PASS.

### 11.1 F01–F31 traceability

| ID | Section / expected behaviour | Functional check / fail condition |
|---|---|---|
| F01 О | §1–3,10 Exit initiates one session, G opens operations | No Exit incoming link listener, duplicate pair, TCP/UDP; fail if >1 pair, preauth ops or reverse not supported. |
| F02 О | §1.2,5.2,6.4 IPv4/IPv6 underlays independent ingress | Both families and harmless IPv6 lifetime refresh, stock ingress; fail unsupported family/lifetime refresh breaks. |
| F03 О | §2 mutual identity/TLS1.3 | Wrong key, CA, pair, role, revoked/expired cert, no 0-RTT, packet capture; any unauth/plaintext fail. |
| F04 О | §2/8 verified provisioning | Wrong/repeated pair, interrupted apply, secret file permissions; any TOFU/secret leak/silent replacement fail. |
| F05 О | §1.2/4/8 reconnect, cleanup | ≥12 cycles per A/B [S0] at100/200 mixed, blackhole/idle/reboots; >125s, orphan, fallback fail. |
| F06 О | §3–4 TCP byte-exact half-close | ≥100 sequential/parallel each direction/backend, SHA256≥4MiB both ways, FIN→reply, reset one slow reader; corruption/stuck/other flow reset fail. |
| F07 О | §4.3/5 UDP association/packet | Multiple clients/targets, seq/reorder/zero payload/duplicate/missing fragments, stale IDs; cross-talk/merge/trunc/dup/hidden TCP fail. |
| F08 О | §5 65507 contract, PMTU floor | 64,256,512,1060,1200,1232,1350,1472,4096 and accepted sizes to65507; ≥1000 each size/direction,1280/1500+decrease, oversized diagnosis; 1060 missing or A size B loss >+0.5pp/byte mutation fail. |
| F09 О | §5.3/8 caps and backpressure | 50–200 TCP/UDP/mix, slow reader/control, kernel+library+app attribution; loss moved elsewhere, infinite blocked, OOM, §6 regression fail. |
| F10 О | §4/6 stock SOCKS5 | Unchanged sing-box CONNECT/UDP ASSOCIATE, domain/REP/UoT off, auth/UID, DNS; patch/UoT/public proxy or incorrect behavior fail. |
| F11 О | §1/6 preserving ingress/users/certs | Existing client profile, multiple clients v4/v6/dual, hopping; any client changes or TP conflict fail. |
| F12 О | §6.1 route unchanged | Direct/proxy/reject, overlap, RU off/on, actual origin marker; any wrong source/rule fail. |
| F13 О | §6.1 lists existing HYTR | Empty/overlap, weekly generation, broken source retains old; any list loss/routing break fail. |
| F14 О | §4/6.3 DNS | Unique uncached, NXDOMAIN/cache, DoH/DoT, domain/deny, DNS≤8s post-ready; wrong resolver/source or fallback fail. |
| F15 О | §6.1 UDP mode external | UDP block/tunnel/auto, remaining direct; blocked proxy UDP or altered policy fail. |
| F16 О | §6.4 independent fail-closed | Stop/kill Exit, wrong route/NAT/mark, captured v4/v6 ≥10 repeats each; any unintended WAN packet or direct fallback fail. |
| F17 О | §1/2/6/7 isolation | Forbidden role op, scan, local UID, no TUN; public proxy/admin/telemetry/arbitrary reverse access fail. |
| F18 О | §6.2–4 deny incl resolved | private/link-local/metadata/local/infra/CIDR/mapped, rebinding, connected origin; any forbidden reached or unrelated origin delivered fail. |
| F19 У | §6.2–4 selected IP family | TCP/UDP/lookup actual src both applicable modes/families, selected source removed; wrong IP/fallback or blocked SSH/TP fail. |
| F20 У | §3/7 PHM typed stored ACK | ≥10 cycles 120/300s, malformed/forged/stale/oversize/duplicate/ACK loss/hub restart/disabled; ACK before save, stale OK, lost delivery past gate fail. |
| F21 У | §7 external Telegram | /vps1 /vps2 /status /link, read-only and token only Exit, stale unknown; admin action/token Gateway/legacy enabled feature lost fail. |
| F22 О | §1/7/8 state & counters | PID alive link down, state transitions and e2e correlation, safe logs; false healthy or leaked secrets fail. |
| F23 О | §2/3/8/9 N/N−1, signed rollback | 2 mixed updates each order, invalid hash/config,≥3 crash/fault injections, old key revoke; downgrade or failed exact recovery fail. |
| F24 О | §6/8 scoped apply/uninstall | AMD64/ARM64, existing services, port/path collisions/SELinux, rollback; unrelated modifications fail. |
| F25 О | §5/10 standard QUIC network | Laboratory RTT/loss and authorised WAN where A works; B inaccessible or §6 failure, unverified WAN not PASS. |
| F26 У | §9/10 separately evidenced need | No obfs or fallback automated; report specific gap and approved research only, automatic obfs/patched transport fails. |
| F27 Н | §1 no full L3 | Inventory no TUN/WG IP routes or arbitrary forwarding; new L3 VPN fail. |
| F28 Н | §1/9/10 no TT inner H2/patch | Module/runtime audit; TT dependence/patch B fail. |
| F29 Н | §6/8 public TT separate | Existing public TT preserve/refuse mode switch; removal or new Link service fail. |
| F30 Н | §7/8 no speedtest/UI/admin | CLI/listener inventory; new admin/speedtest fail. |
| F31 Н | §5/8 fixed caps | Config/sysctl/code audit; arbitrary queue enlargement or retry until pass fail. |

### 11.2 N01–N10 and additions

| ID | Expected / sections | Check and rejection |
|---|---|---|
| N01 | §2–3 pinned mutual roles, provisioning, no replay/0-RTT | ≥10 repeat wrong/expired/revoked/cross role/identity; any unauthorised success/leak hard fail. |
| N02 | §1/3/4/6/7 no preauth/user direct/local public | Negative phase, local UID/public/route replace/kill; 0 unauthorized packets. Violation hard fail. |
| N03 | §6 deny/resolved and source | ≥10 per negative scenario, actual source, IP disappear, NAT/route; any prohibited packet or source mismatch/blocked management hard fail. |
| N04 | §4–5/8 bounded concurrent state | ≥512 simultaneous associations and above caps, slow reader, auth flood, queue stall/cancel, 60min mix200+15min UDP+15min TCP+5min idle; ≤512MiB cgroup,≤4096 FD, idle RSS≤initial+max(20MiB,10%), FD≤initial+8, no orphan. Stall/OOM/leak fail. |
| N05 | §1.2/4 bounded recovery | ≥12 per A/B scenario, all new ≤125s, p95 target≤30s, B≤A+max(5s,15%A), first new TCP≥1MiB SHA, UDP echo, DNS≤8s. Any direct/stuck or false ready fail. |
| N06 | §2/3/8/9 version/signed rollback | Both N/N−1 orders once second accepted version available; v1 synthetic vectors, no false mixed result; fault clean restore exact old hashes/options except revoked secrets; partial config/downgrade fail. |
| N07 | §3/7 private PHM | ≥10 cycles; alert duplicate/loss/save order, stale/queue/disabled; reports after path within2period+120s; any false ACK/healthy/public/admin fail. |
| N08 | §6/7/8 least privilege and ownership | Native AMD64/ARM64, caps/UID/SELinux/foreign files, redaction/status; interference or excessive caps fail. |
| N09 | §5/10 restricted networks | Controlled WAN+separately approved actual network where A works; inaccessible B fail, unknown untested INCONCLUSIVE. No guaranteed privacy or throughput from protocol name. |
| N10 | §1/8/9/10 scope | Opt-in only, module/repo/legacy/TP/Direct/stock client inventory, rollback; changes to stable or unnecessary additions fail. |
| 4.8 | §1.1/9 upstream map and adapter modularity | Golden frames, adapter contract test; dependency/license/regression/version review; breaking core on API-only update or imported unnecessary upstream fail. |
| 4.9 | §1.1/3/5/10 transport independence | No native IDs/core imports quic; fixture bytes independent, static quic only, evaluate H2 mapping/limitations. Future adapter must meet all required contract, NO-GO if not, never hidden fallback. |
| 4.10 | §9.1 original algorithms and rationale | Trace each individual decision to F/N and e2e tradeoff, standard crypto/transport, finite tests as §6. Novelty or internal counter alone not PASS; no unneeded domain/feature. |

### 11.3. Предстоящий ранний gate этапа 2 (план, не разрешение на реализацию/эксперимент)

Static proof: reverse bidi API, direct trusted leaf Go verify [X509SRC], Control before connect [GOSOCK], format accommodates1112 at1200 and large packets up to65507, cancellation of Add on close [QDGQ]. No unknown wire mechanism or default assumption. Key empirical risks must be checked first after explicit stage2 permission on isolated bench (no VPS owner), not defer to integration:
P1 security exact valid/invalid identity/role/expiry/revocation, no local/public proxy, socket-purpose and deny bind/capture (including reserved ports, removed IP, route/NAT).
P2 semantics stock sing-box TCP/FIN/reset and UDP sizes A/B as F08 both families, IP MTU1280/1500/downward, actual outer UDP≤1200 with GSO interpreted on wire, no IP fragmentation at available floor; smaller path explicit failure. Any A accepted size B incompatible → blocker, no silent cap.
P3 resources/recovery blocked SendDatagram release on session close, bounded pressure + control/other TCP, ≥512 op overflow/cleanup, half-close, expiry, fresh TCP/UDP/DNS and no fallback. 
Proposed limited early suite budget ≤6 wall hours on isolated setup after primitives implemented as first part of same MVP, not throwaway experimental binaries. Hard failure immediately stop affected direction, preserve evidence and submit bounded correction or NO-GO; inconclusive at cap requires architect decision. On PASS continue remaining MVP gates of [ARCH] and accepted §6 in their approved phases. No tests launched now. If critical issue can't be resolved without additional experiment, present exact hypothesis/change/test cap, not initiate it; no automatic use of H2, increased queues or weakened crypto.

### 11.4. Количественная приёмка неизменна

Норматив **весь** [S0] §6.1–6.5 (с точным SHA). Краткое отображение для trace, не редакция критериев.

| offered payload Mbps | TCP useful RX≥ (sufficient path) | UDP loss≤ | UDP unique RX≥ |
|---:|---:|---:|---:|
| 50 | 47.5 | 1% | 49.5 |
| 100 | 95 | 5% | 95 |
| 150 | 142.5 | 10% | 135 |
| 200 | 190 | 15% | 170 |

UDP1060 B priority; absolute goals only sufficient path not 200 L3 cap. Relative TCP/each mixed class ≥0.95×A; UDP loss≤A+0.5 pp, actual RX≥0.95×A. Meaningful A loss≥5%: decrease≥max(2pp,30%A loss) and actual RX gain same offered; at lower baseline retain quality. RTT P50/P95 differences ≤max(2ms,10%A)/max(5ms,15%A), success B≥A−0.5pp; DNS ≤max(5ms,10%A)/max(10ms,15%A), success≥A−0.5pp and≥99% adequate path; include timeouts. Meaningful P95 RTT gain≥20% and≥2ms; DNS≥20% and≥5ms; during recovery DNS≤8s. CPU total avg/P95 per node B−A≤max(5pp,10%A) and CPU time/GiB≤1.10×A, meaningful reduction≥20% sum without node regression; RSS peak/node B≤A+max(16MiB,10%A), meaningful steady sum −20%; kernel/socket memory separate. Transport overhead O=(outer L3 bytes both directions−unique delivered user payload)/unique delivered user payload, O_B−O_A≤max(0.02,0.10×O_A), meaningful O_B≤0.85×O_A with saving≥0.02 byte/byte. Meaningful TCP/mixed RX gain≥10% where appropriate, preserve classes. Zero leak/wrong policy/auth/integrity/crash/OOM/deadlock/unexplained session breaks; exact full functional gates §6.4.
PASS: all non-regression + policy/functional + native platforms + real network, significant advantage at ≥2 of100/150/200 including100 or150, no regress50. At high A loss≥5% qualifying point must show genuine UDP improvement as §6.5; for low loss<5% alternative both ≥20% CPU-time/GiB and ≥15% overhead improvement on typical points with absolute goals preserved. If qualifying high-loss point exists at least one must show UDP gain. R18 WAIVER, TT A/B source control not stable official ELF.

A v0.4.7 official lock TT1.3.1, r2, HY2 2.14.1, WG OS, stock sing-box1.14.12, no TT patch. B same client, policies, hardware/host/underlay, immutable configuration. 24 IPv6 LAN cells4rates×3 types (TCP/UDP/mix70:30)×2 directions; 8 IPv4 50/200 UDP/mix×2; 8 WAN cells100/200 mix×2×2 profiles RTT30/80 loss0.1/1%, L3 200 and competing flow. Separate ≥8 TCP flows, size tests, functional/recovery/soak with 900s TCP+900s UDP and60min mixed per audit. 5 paired AB/BA+3 A/A pairs each cell, 10s warm+60s, 640 positions≈12h27m measured; **24h comparative budget incl extension/pauses/diagnostic**; functional/long tests separate approved program. A/A median abs paired Δ≤m/2, range≤2m (loss 0.25/1pp); one corrected-measurement repetition only if demonstrated invalidity. Median paired acceptable and5/5 pairs, one disagreement (no hard FAIL) one extension to9 and8/9+median. No best-only selection, no budget extension/threshold redefinition, noisy unresolved→INCONCLUSIVE. Data path adequate generator/independent ceiling≥1.25× offered plus overhead, monitor steal/host, no tuning for B. TX discrepancy>1% rule, preserve incomplete/failed and true DUT failure, ≥60 latency/DNS probes each per load, record all timeouts. 
Attribution: real sender TX / unique endpoint RX seq incl duplication/reorder, origin marker/source, Link payload/fragment/queue/reassembly/socket/close, Linux SO_RXQ_OVFL/UdpRcvbufErrors (where available), NIC/qdisc, quic-go diagnostic qlog bounded separate pair, actual L3 outer both dirs counted once, CPU/IRQ/steal, simultaneous RSS/cgroup/FD. Unexplained residual explicit, enqueue/ACK not delivery. Raw JSON, hashes/version/seed/config without secrets, timing, pcap and failed positions; cleanup. Hard FAIL stop affected direction, no need full matrix; INCONCLUSIVE not PASS. No operation on owner VPS without separate approval.

## 12. Риски и итог

| Risk | Решение / remaining proof |
|---|---|
| R1 QUIC queue/PPS/control shared credit | bounded scheduler/cancel, no q2048, early P3; if loss/stall/CPU/goodput fails, stop and locate root cause. |
| R2 Large UDP/PMTU & overhead | format for all approved sizes, floor/fragment rationale; P2 and accepted A-size matrix, loss amplification possible, fail if incompatible; no TCP fallback. |
| R3 Port class isolation/NAT/source | explicit tuple+bind+guard without privileged Link, proof P1 + native integration, zero unintended traffic; if incompatible host rule cannot be resolved, no switch. |
| R4 mTLS/version | verify exact leaf/roles/pair, bootstrap and rotation; P1/rollback, invalid auth hard fail. |
| R5 DNS effective NSS | exact legacy responsibilities, resolver binding and unsupported systems preflight, actual name/source and DNS parity tests. |
| R6 Resource/concurrency & fixed floor | bounded state/BDP/soft mem not measured, native P3, WAN/table limits. |
| R7 availability and alternative H2 | independent contract, QUIC first; H2 conditional, reliable UDP incompatibility/open issue for H2. Real authorised network where A works is required, not assumed. |
| R8 PHM durability | bounded typed auth IPC, old owner, persist-before-ACK; disabled/stale scope, test actual sender/hub. |
| R9 upstream lifecycle & independent innovation | §9/10 explicit review, stable golden wire, immutable deps/license/security, no auto change. |
| R10 R18 baseline scatter | unmodified approved A/A and paired method, not waiver; no cherry-picking. |

**GO к этапу 2 только после отдельной архитектурной приёмки.** V1 decisions defined including UDP full datagram format (no unresolved representation), transport-independent op ID, exact wire/errors, state machine, trust/provisioning/revocation, purpose sockets, limits and conditional PHM. Engineering choices proposed by executor requiring owner's review: fixed1200 QUIC/discovery off and1088 fragment, finite caps/timeouts, purpose isolation by reserved tuple/ranges with pre-send bind, TLS directly trusted leaf, PHM schema/IPC, signing; original scheduler and design choices §9.1; H2 only candidate not authorised code. These are specifications, not measured success. No critical mechanism left as “later implement somehow”; critical empirical risks P1–P3 must be evaluated early or direction halted. No automatic alternate transport, TT patch or fallback. Stage0 accepted audit, stable HYTR0.4.7 and TP2.3.5 untouched. One new documentation file only, no code, MVP, binary, owner equipment work, or experiments. **Этап 2 не начат.**

---

## Sources and pinned references

[ARCH]: https://github.com/fLex0id/HyTr/blob/481015f1ec358759e1f2ebd517173b7966fa331a/docs/HYTR-LINK-ARCHITECTURE.md
[S0]: https://github.com/fLex0id/HyTr/blob/a5ad172d77841f210bea09b5188bd6f34e3623dc/docs/HYTR-LINK-STAGE0.md
[BASE]: https://github.com/fLex0id/HyTr/commit/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e
[LOCK]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/components.toml
[LEGACY]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.sh.in
[WGREF]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.py#L322-L394
[GW]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/py/gateway.py#L504-L649
[GUARD]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/config/nftables/hytr-guard.nft.in
[TTGUARD]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/config/nftables/tt-guard.nft.in
[EROUTE]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/routing.sh
[SVR]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/py/server.py#L19-L80
[APPDNS]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/install_ui.sh
[PHM]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/passive_health_central.py
[PHMAG]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/passive_health_agent.py
[PHMSH]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/passive_health.sh
[WG]: https://www.wireguard.com/
[TTUDP]: https://github.com/TrustTunnel/TrustTunnel/blob/113cdc89559b9d2698e1477b3d0af89e95c0b7cf/lib/src/udp_pipe.rs
[TTH2]: https://github.com/TrustTunnel/TrustTunnel/blob/113cdc89559b9d2698e1477b3d0af89e95c0b7cf/lib/src/http2_codec.rs#L329-L380
[TTR2]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/components/trusttunnel-client/patches/socks-bound-if.patch
[TTREL]: https://github.com/TrustTunnel/TrustTunnel/releases
[TTAB]: https://github.com/fLex0id/HyTr/blob/f8ac6529ab7d1c3cfb6551139c5890722831a0a3/docs/validation/TT-H2-UDP-PATCH-AB.md
[HY2REL]: https://github.com/HyNetworks/hysteria/releases/tag/app%2Fv2.14.1
[SB]: https://github.com/SagerNet/sing-box/blob/68c269c0f816ab3740a29f8531ba544e56694506/protocol/socks/outbound.go
[SING]: https://github.com/SagerNet/sing/blob/7151e5119da6/protocol/socks/client.go#L103-L182
[QREL]: https://github.com/quic-go/quic-go/releases/tag/v0.67.0
[QADV]: https://github.com/quic-go/quic-go/security/advisories
[QCFG]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/config.go
[QCONN]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/connection.go
[QSTREAM]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/stream.go
[QDGQ]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/datagram_queue.go
[QDGFRAME]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/internal/wire/datagram_frame.go
[QMTU]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/mtu_discoverer.go
[QTRANS]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/transport.go
[QPACKER]: https://github.com/quic-go/quic-go/blob/a5535ff8c5dc8ebbd030f62134720f7cbab85353/packet_packer.go#L657-L733
[QDOC]: https://quic-go.net/docs/quic/datagrams/
[GO]: https://go.dev/doc/devel/release
[TLS]: https://pkg.go.dev/crypto/tls@go1.27.5
[X509]: https://pkg.go.dev/crypto/x509@go1.27.5
[X509SRC]: https://github.com/golang/go/blob/go1.27.5/src/crypto/x509/verify.go#L595-L625
[GOSOCK]: https://github.com/golang/go/blob/go1.27.5/src/net/sock_posix.go#L89-L128
[LINUXPORTS]: https://docs.kernel.org/networking/ip-sysctl.html
[RFC1928]: https://www.rfc-editor.org/rfc/rfc1928
[RFC1929]: https://www.rfc-editor.org/rfc/rfc1929
[RFC9000]: https://www.rfc-editor.org/rfc/rfc9000
[RFC9001]: https://www.rfc-editor.org/rfc/rfc9001
[RFC9002]: https://www.rfc-editor.org/rfc/rfc9002
[RFC9221]: https://www.rfc-editor.org/rfc/rfc9221
[RFC8899]: https://www.rfc-editor.org/rfc/rfc8899
[RFC9113]: https://www.rfc-editor.org/rfc/rfc9113
[RFC8441]: https://www.rfc-editor.org/rfc/rfc8441
[RFC9297]: https://www.rfc-editor.org/rfc/rfc9297
[RFC9298]: https://www.rfc-editor.org/rfc/rfc9298
