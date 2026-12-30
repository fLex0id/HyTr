# HYTR-Link — контроль функциональной преемственности (4.11)

30.12.2026. Сравнение фактически реализованных опций стабильного HYTR
0.4.7 [4b2a34fb35838f2325fddd6d52a5bb987a5bea5e][A] и MVP
[b42fd3ed722981eb70078126addae596818552e9][B]. Принятый этап 1 не редактируется.
Объём — Reverse Link, включая опциональный публичный TT на VPS-2, но не
разработка режимов Direct Link/Direct TT. Владелец утвердил 4.11;
технические решения по пробелам остаются за архитектором до этапа 3.

**Обозначения:** В — остаётся во внешнем HYTR/штатном компоненте (реальный
переход ещё требуется проверить); Я — предусмотрено в ядре MVP, не означает
сквозного PASS; З — требуется замена/интеграционное соответствие;
П — функциональный пробел, решение архитектора; Н — не применимо именно к
заменяемому каскаду, не удалять из стабильного HYTR. Номера относятся к меню
указанной роли/раздела. Наличие опции подтверждено кодом A, фактическое
использование конкретным владельцем без доступа к его конфигурации неизвестно.

## 1. Мастер установки и транспорт

| Опция стабильного HYTR (источник) | Соответствие MVP / решение | Фактический результат и будущая проверка |
|---|---|---|
| Мастер 1 Reverse Link, 4 сопряжение второго VPS, продолжение установки ([I], [L]) | Я+З: Exit инициирует QUIC, Gateway принимает; mTLS direct leaf, pair_id, keygen/check-config. Нужен безопасный мастер обмена/проверки публичных данных, завершение установки без старого TT ключа | Reverse IPv4/IPv6 подтверждён компонентно; автоматический двусторонний цикл и ошибочные/повторные действия не доказаны |
| Мастер 2 Direct Link, 3 Direct TT, 0 выход ([I]) | Н: сохраняются в HYTR, не заменять в данном проекте | Проверить отсутствие изменений при будущей интеграции |
| Межсерверная обфускация: **Gecko (по умолчанию), Salamander, none** ([LOB], [LR]) | **П-01: Gecko/Salamander отсутствуют в B**, только стандартный QUIC. Клиентская обфускация — иная настройка | Возможность сохранения/эквивалентности требует отдельного решения. Нельзя объявить QUIC эквивалентным по названию или LAN goodput. Для каждого разрешённого режима нужны доказательства безопасности, доступности в целевых сетях, потерь, PMTU, ресурсов и обратной совместимости в отдельной санкционированной программе |
| Семейство и адрес outer IPv4/IPv6 (IPv6 при наличии маршрута), выбираемый UDP порт, включая 443 при TCP/443 TP ([LOB], [L]) | Я+З: numeric local/peer, отдельный bind, одна семья, порт. Старый IPv4 listener wildcard с внешним рекламируемым IP; B bind literal assigned. Сохранить возможность поддерживаемых NAT/локальных/публичных вариантов без ослабления guard; для privileged port требуется предусмотренный spec preflight/минимальная capability | IPv6 реальный guard+control на 1280/1500 PASS (частичный). Публичный/локальный адрес в NAT, IPv4 wildcard parity и UDP/443 coexistence не доказаны |
| Внутренний порт TT TCP+UDP (8443 или выбранный), H2/H3 внутри WG, логин/пароль, ttgw:/tt://, TOML/ручная настройка ([LOB], [IMP], [EP]) | З: приватный TT порт и обязательный TT transport **как механизм** заменены защищённым Link и стандартным SOCKS. В меню нужны эквивалентные действия выбора/сопряжения/отзыва, а публичный TT сохраняет свой порт/протокол | **П-02:** поведение при выборе H2 против H3 реально доступно через ручной импорт; утверждённый B — только QUIC. Определить на архитектурной приёмке, какие свойства этих сценариев необходимы и как доказать эквивалентность обоих. Не добавлять HTTP/2 в MVP автоматически |
| Транспорт 1 состояние/диагностика, 6 журнал, 7 версии ([LT]) | Я+З: root status + counters, journal, version; отобразить admission, actual exit, версию, выбранный режим/адрес, guard; не выдавать старые WG поля за актуальные | State/PHM partial PASS; HYTR UI, журналы и выход не проверены |
| Транспорт 2 код слушателя ([LT]) | З: экспорт доверенного материала, не повторять старый формат H2/H6, не путать с клиентскими ключами | Keygen есть, мастер/безопасная передача и ротация не интегрированы |
| Транспорт 3 restart, 4 start/repair, 5 stop ([LT]) | З: прежние команды должны управлять Link/его независимым guard транзакционно, без fallback и без чужих служб | Закрытие заблокированного SendDatagram и reconnect отдельно подтверждены; manager/repair/stop rollback остаются |
| Транспорт 8 публичный TT (VPS-2) ([LT], [LR]) | В+З: независимый опциональный native TT, отключён по умолчанию; публичные TCP+UDP, credentials, сертификаты, порт должны сохраниться. B не становится публичным прокси | П-03: доказательство совместного использования/отключения и миграции не выполнено; нельзя уничтожать TT registry или публичный сервис при замене приватного каскада |
| Транспорт 9 MTU приватного канала 1000–1280, default 1120 ([LT]) | **П-04:** B не имеет WG/TUN и использует фиксированный QUIC 1200, фрагменты 1088, IPv6 outer floor1280. Регулируемый WG MTU не равен IP PMTU | Нужны эквивалентность результата при допустимых старых MTU, A-size parity, поведение на пониженном MTU; нельзя автоматически перенести числовой knob или менять утверждённый wire |
| Транспорт 0 назад | В | UI неизменён |

## 2. Главное меню VPS-1 (Gateway)

Точный перечень [MG] и реализации [CLI], [GI], [GW].

| Номера / действующая опция | Соответствие / пробел | Приёмочная проверка |
|---|---|---|
| 1 список, 2 добавить, 3 ссылка/QR, 4 удалить Hysteria2 | В: unchanged sing-box, HY registry/URI/TLS, защита последнего пользователя | Проверить старые профили, смену/удаление, несколько клиентов, без изменения ключей |
| 5 состояние шлюза | Я+З: состояние sing-box и фактического Link, egress через прежний test-in | Сбой одного компонента, NOT_READY, выход не подменять READY |
| 6 сменить сервер TrustTunnel | З: в Reverse Link эквивалентная смена/пересопряжение удалённого выхода при явном выборе; не принимать legacy ключ как новую доверенность | П-05: транзакционный UI/смена пары/стоп старой admission не реализованы |
| 7 обновить закреплённый IP | З: в старом Link repin закрепляет 10.77.0.2:LINK_TT_PORT ([EP]); новый — фиксированный peer endpoint/cert и guard; изменять только согласованным методом, не DNS fallback | П-05: обновление endpoint и source policy с rollback не интегрировано |
| 8 обфускация клиента Salamander/none/Gecko | В: unchanged HY_MODE в sing-box inbound, URI obfs-password ([GI]) | Клиентские старые ключи/профили и все три опции отдельно от outer; не доказано U3 |
| 9 port hopping диапазон/off | В: существующий nft redirect/DNAT к Hysteria2 listener | Проверить диапазоны, distinct ports, IPv4 dedicated DNAT и IPv6, конфликт UDP 443 |
| 10 DNS через туннель, 11 DNS напрямую | В+З: прежние DoH/DNS, порядок, Connection:close и evaluate/retry same resolver ([GW]); Link только dial/resolve для SOCKS | Убедиться DNS через нужный выход, NXDOMAIN/таймаут, no fallback, A/AAAA с прежней стратегией |
| 12 маршрутизация и списки | В (см. §4) | Проверки маршрутов/приоритетов и UDP modes через stock sing-box |
| 13 сертификаты | В: TLS клиентского участка, источники Teleport/PEM/Certbot; отдельные mTLS Link | Ротация обеих независимых цепочек, не трогать TP |
| 14 обновить HYTR, 15 обновить компоненты | В+З: действующий менеджер поколений/lock/hash/rollback ([COMP]); Link отдельная зависимость | П-06: интеграционный режим обновления/отката не реализован |
| 16 журнал, 17 тест скорости | В+З: текущий test-in и прямой curl остаются в HYTR ([NET]); Link logs | Не внедрять speedtest в binary; preserve meanings |
| 18 остановить, 19 запустить, 20 применить | В+З: управлять собственными службами, ingress/firewall/guard, apply без прямого fallback | П-06: действующий CLI пока непосредственно вызывает trusttunnel-client, migration/rollback требуется |
| 21 диагностика, 22 мониторинг/Telegram | В+З: private typed PHM, локальный status, existing Hub/Telegram (см. §4) | PHM ACK real over IPv6; штатный hub и commands не доказаны |
| 23 межсерверный транспорт | З: см. §1 | Полное соответствие действий/параметров |
| 24 сеть и производительность | В+З: см. §4 | Сохранить диагностику Linux, не изменять caps |
| 25 семейство IP входа | В: independent HY_LISTEN, CLI ipv4 [IP]/ipv6 [IP]/dual ([IN], [GI]) | См. §3; никакой связи с underlay и egress policy |
| 26 обслуживание и удаление; 0 выход | В+З: штатный UI, backup, ownership and uninstall ([UN]) | П-06: проверка удаления Link без TP/чужих компонентов; read-only exit |

## 3. Сценарии разделения IP (не сводить к выбору одного семейства)

| Измерение из A | Реальная семантика A | B / доказательство или пробел |
|---|---|---|
| VPS-1 клиентский IPv4 обычный | HY_LISTEN=0.0.0.0, DNS A/domain или auto, SNI host | В; без изменения интерфейса клиента, U3 pending |
| VPS-1 дополнительный IPv4 клиентского входа | Выбор назначенного пригодного address, не primary/admin в мастере; DNAT hop по адресу; TLS SNI прежний; dual запрещён до явного возврата wildcard | В; [IN], [GI], [IPV4]; не присваивать/удалять IP, сохранить остальные адреса. U3 pending |
| VPS-1 IPv6-only с выбранным глобальным IPv6 | HY_LISTEN=literal, DNS/profile AAAA, смена без автоматического IPv4 fallback | В; [IN], [GI]. U3 pending |
| VPS-1 dual | HY_LISTEN=::, A/AAAA, профили auto/v4/v6, без выделенного IPv4 | В; [GI]. U3 pending |
| VPS-1 underlay listener IPv4/IPv6 | Селекция отдельно от входа; IPv4 старого HY2 wildcard, IPv6 exact; свой UDP порт и допустимый public advertised IP | Я+З; [LR], [LOB]. B explicit local; NAT parity/ports/preflight pending |
| VPS-2 underlay source IPv4/IPv6 | Exit initiator; source по маршруту к VPS-1; под IPv6 проверяется пригодный source/lifetime ([IPV4], [EIP]) | Я+З; B explicit bind, actual reverse IPv6 demonstrated, route-derived selection/refresh and no fallback pending |
| VPS-2 обычный egress IPv4 | EGRESS_IP empty, IPV6_EGRESS=0 default | Я; реальный B READY через IPv6 underlay и raw guard allow v4/deny v6; пользовательский путь pending |
| VPS-2 обычный egress dual (IPV6_EGRESS=1) | разрешённые семьи при наличии маршрута, без выделенного IP | Я; raw dual guard допускает обе семьи; actual TCP/UDP/DNS pending |
| VPS-2 выделенный IPv4 | EGRESS_IP literal; только v4 независимо от флага IPV6_EGRESS, исключение infra/SSH/underlay/default | Я+З; raw dedicated4 exact source/DNS, wrong source/NAT tests partly; manager address filtering and live origin/dns pending |
| VPS-2 выделенный IPv6 | EGRESS_IP literal; только v6 независимо от IPV6_EGRESS; инфраструктурные A/AAAA, management/underlay/default исключены, адрес должен иметь общий uplink/gateway; отказ без смены source ([EIP], [ER], [SR]) | Я+З; raw dedicated6 exact source/DNS and SNAT/DNAT negative both MTUs; actual user data pending; проверка исчезновения IP и вывода native TT отдельно |
| Любое допустимое сочетание вход/underlay/egress | Не зависит от домена/административного IP; выбор egress может не совпадать с outer | П-07: необходима таблица интеграционных сочетаний и actual source, не только конфиг. Проверить TLS SNI, A/AAAA, точный origin IP, guard, direct RU unchanged |
| **IPv6 underlay vs IPv6 назначения** | A sing-box renderer явно добавляет reject ip_version:6 в маршрутизацию, DNS strategy ipv4_only; TT client has_ipv6=false ([GI], [GW], [EP]). A native TT server может иметь IPv6 egress ([SR]). Вход по IPv6 не означает пользовательский IPv6-транзит | Не менять это самовольно. 4.11 требует сохранения действующей политики; положительный B core IPv6-тест отдельно от неизменённого U3. Архитектор должен уточнить применение dedicated6 для штатного Gateway path с существующими destination rules, не принимать искусственно ослабленный sing-box за эквивалент |

Проверка всех комбинаций не означает полную декартову матрицу throughput
в 360 min. Сначала обязательные независимые свойства и отрицательные
сценарии §11.3; расширенная матрица преемственности согласуется архитектором
до допуска к следующему этапу.

## 4. Подменю и главное меню VPS-2 (Exit)

| Опция и источник | Соответствие / пробел | Проверка |
|---|---|---|
| Gateway «Маршрутизация» 1 статус, 2 вкл, 3 выкл, 4 update, 5 direct list, 6 proxy list | В: прежние транзакции/weekly обновление; direct overrides proxy → Russian/GOV → guard → suffix → GeoIP ([MR], [GW]) | Empty/overlap, failed update retains old, no route/DNS fallback |
| Там 7 UDP auto/tunnel/block; 8 .ru/.su/.рф; 9 GeoIP; 10 защитный список; 11 объяснить домен; 0 Назад | В: тот же runtime, test backend должен принять TCP/UDP RFC1928 | Проверить all options, direct UDP при block, auto probe; не заменять маршрутизатор Link |
| Сертификаты (VPS-1/2) 1 status, 2 source select на Gateway, 3 sync/renew, 0 Назад ([MC]); серверная настройка renew/force ([SS]) | В: прежние native cert/TLS и TP, mTLS отдельно | Preserve paths/hash, issuer/expiry, no TLS downgrades |
| Сеть (обе роли) 1 диагностика TCP/UDP, 2 ping status, 3 off, 4 on, 0 Назад ([NET]) | В+З: диагностика Link UDP вместо старых компонентных сокетов, ping guard scoped, ICMP errors untouched | PMTU remains valid; sysctl read only diagnostic |
| Сеть VPS-2 5 BBR, 6 system ([BBR]) | В+З: реальная настройка Linux TCP (применима origin TCP), не QUIC congestion controller. Сохранить прежнее значение/rollback, не менять CC QUIC B без решения | П-08: service switch/update semantics; инициировать применимый TCP restart только по действию владельца. Старые sysctl buffer floors A ([BUF]) не разрешают поднять буферы B, фиксировать фактические значения и одинаковые условия |
| Сеть VPS-2 7 IP выхода -> основной/отдельный, status/menu/off/set IP ([ER]) | Я+З (см. §3); сохранение выбора, IPv4/v6 precedence | Actual TCP/UDP/DNS IP and absence of wrong-family; исчезновение адреса |
| Мониторинг: общие 1 setup (Exit Telegram / Gateway telemetry), 2 status, 3 report, 4 test, 5 enable saved, 6 disable, 7/8 period5/2, 0 Назад; Exit 9/10/11 Telegram control15/30/60, 12 off ([MON]) | В+З: прежние PHM/Telegram timers and bot on Exit; Link typed private operation, no Telegram code or system probes in binary | PHM actual ACK before/after IPv6 reconnect; production hub persistence, all menu options and stale/disable/ACK loss, no gateway token pending |
| Exit main 1 users, 2 add, 3 native link, 5 passwd, 6 del ([MS], [USR]) | В для optional public TT. Для приватного шлюза З: pin/key/rotation/revoke with one authorised pair. Не связывать native TT user database с Link | П-09: сохранить native users and explicit gateway revocation/password-change semantics via approved pairing policy; old user affected only as intended |
| Exit 4 «Ключ для шлюза» | З: см. §§1–2, заменить только приватное назначение | П-05: verified pairing exchange and rekey |
| Exit 7 status, 12 logs, 13 speedtest, 16 diagnostics | В+З: existing native TT status only if enabled; Link state, source and logs separately, speedtest outside binary | No false healthy or missing native service |
| Exit 8 DNS приложений ([USR], [APPDNS]) | В только в native TT deeplink. APP_DNS feeds --dns-upstream exported tt://, not Gateway origin resolver | Не заставлять Link самому выполнять DoH/DoT для client-profile option; preserve native links; separate DNS paths validated |
| Exit 9 сертификаты, 10 HYTR update, 11 TT update | В+З: TT certificate/updates stay if native, managed Link lifecycle distinct | П-06, test rollback, no replacing shared cert |
| Exit 14 apply, 15 server settings | В+З: independent guard and egress config, transactional policy ([CLI], [SS]) | No leak or unsafe foreign service modification |
| Exit 17 transport, 18 network/perf, 19 maintenance/uninstall, 20 monitoring/Telegram, 0 Exit | В+З: mappings above; not duplicate in Link | Complete corresponding regression |
| Server Settings 1 DNS apps, 2 decoy site/theme, 3 response 403/404/405/407, 4 TT H2/H3 per-user concurrent connection limits (0 means unlimited), 5 deny CIDRs add/remove, 6 certificate, 0 Назад ([SS], [USR]) | 1–3,6 В/Н for private protocol, preserve separate public TT/decoy/TP. 4 В for native TT, **П-10** for existing nondefault limit on credential actually used by Gateway: Link resource 768/512 not semantically identical per-H2/H3 limits. 5 Я+З: deny_cidrs+guard, effective user deny list integration required | Distinguish public service decoy behavior from outer Link. Audit active TT settings at migration without collecting secrets; define equivalence of intentional gateway quota; prove deny literal and DNS resolved; never loosen controls |
| Incomplete install menu 1 continue, 2 update script, 3 logs, 4 transport, 5 maintenance, 0 exit ([M]) | В+З: safe recovery on partially configured Link, never automatic destructive reinstall | П-06; interrupt apply and resume safely |
| Maintenance 1 dry check, 2 full uninstall with backup, 3 prune old backup keep latest, 0 back ([UN]) | В+З: scoped ownership/rollback incl Link, no change to TP/foreign services | P1 ownership and later fault/rollback gates |

## 5. Реестр решений к архитектурной приёмке

1. **П-01 (блокирующий 4.11):** согласовать сохранение Gecko и Salamander
   либо измеримые функционально эквивалентные решения. Это конфликт с
   ранее принятой §9/10/F26 установкой «не добавлять obfs без отдельного
   решения». 4.11 требует устранить пробел, но не разрешает немедленно
   менять стандартный транспорт текущего кандидата. Не переносить
   код/криптографию, не проектировать obfs в этой ревизии.
2. **П-02:** H2/H3 внутри старого каскада — реальный выбор, не основание
   автоматически реализовывать H2; установить необходимые результаты
   и критерии эквивалентности, включая разные установки.
3. **П-03:** native public TT — опция Reverse Link, а не Direct TT; это
   самостоятельная внешняя функция. Доказать совместное существование,
   сохранение native credentials/links, IP/deny/port/cert, отключение по
   умолчанию и отсутствие приватной TT зависимости Link.
4. **П-04:** исходный пользовательский эффект MTU1000–1280 должен получить
   проверяемую замену, не механическое копирование WG knob; ответ с учётом
   неизменённой §5 и реальных accepted payload sizes.
5. **П-05/06:** определить exact menu/CLI mappings для смены backend,
   pinned peer, сопряжения/отзыва, apply/repair/stop, update/rollback и
   uninstall, включая прежние credentials и недопущение fallback.
6. **П-07:** подтвердить независимый выбор адресов, включая внешний
   рекламируемый IPv4 vs local source/NAT, ingress dedicated/dual
   ограничения и различие IPv6-транспорта/IPv6 назначения. Уточнить
   неоднозначность IPv6 user destination при неизменном A sing-box.
7. **П-08/09/10:** сохранить применимые Linux TCP/BBR, native users и
   политики, эквивалентный отзыв доверия gateway, определить какой
   результат требуется для per-TT-credential H2/H3 лимитов.

Архитектурный итог: **INCONCLUSIVE по текущему MVP; полнофункциональная
преемственность 4.11 пока не выполнена.** Не расширять код в этапе 2,
не увеличивать буферы, не прерывать утверждённую последовательность
испытаний. Устаревший внутренний порт, интерфейс WG, код H2/H6 и
специфический TT HTTP статус — не самоцель нового ядра; исключение
разрешено только при доказанном сохранении реально используемого
результата либо подтверждении, что соответствующая функция относится
исключительно к сохраняемому внешнему сервису. Не считать неизвестную
конфигурацию владельца доказательством, что опция не используется.

[A]: https://github.com/fLex0id/HyTr/tree/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e
[B]: https://github.com/fLex0id/HyTr/tree/b42fd3ed722981eb70078126addae596818552e9/hytr-link
[I]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/install_ui.sh#L64-L124
[L]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.sh.in
[LOB]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.sh.in#L504-L575
[LR]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.py#L360-L394
[LT]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.sh.in#L342-L446
[IMP]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/main.sh.in#L267-L297
[EP]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/py/gateway.py#L285-L355
[M]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/menu.sh#L59-L126
[MG]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/menu.sh#L79-L105
[MS]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/menu.sh#L106-L123
[MR]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/menu.sh#L127-L145
[MC]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/menu.sh#L146-L155
[CLI]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/main.sh.in#L713-L745
[IN]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.sh.in#L63-L143
[GI]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/ingress.py#L26-L155
[GW]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/py/gateway.py#L504-L649
[SR]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/py/server.py#L19-L64
[IPV4]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.py#L71-L97
[EIP]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/link.py#L259-L320
[ER]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/routing.sh#L68-L214
[NET]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/performance.sh
[BUF]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/performance.sh#L1-L35
[BBR]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/performance.sh#L98-L149
[MON]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/passive_health.sh#L198-L229
[USR]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/server.sh#L256-L384
[APPDNS]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/server.sh#L334-L340
[SS]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/src/hytr/sh/server.sh#L667-L688
[COMP]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/hytr/component_inspect.sh#L1-L45
[UN]: https://github.com/fLex0id/HyTr/blob/4b2a34fb35838f2325fddd6d52a5bb987a5bea5e/tools/hytr-uninstall.sh#L60-L80
