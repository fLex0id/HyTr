# A — Инвентаризация и подключение независимого эталона

Дата: 2026-12-11. Статус ворот A: **NOT RUN для расширенного рабочего CI; BLOCKED до закрытия обязательного покрытия меню**. Контрольные испытания исходного 0.3.6: PASS в рамках выполненной программы. Не является приёмкой 0.4.0.

## Неизменяемые точки

- Релиз [v0.3.6](https://github.com/fLex0id/HyTr/releases/tag/v0.3.6), код `62901ee7575712962ccbccc76ca224033038db9c`.
- main на момент сверки: `e19754db6668e836804e85883c326455c02c0b97`.
- Входной SHA feature: `fca257d9540a1f53a54ebe8a20d9c9f1b9d6fb88`. Относительно v0.3.6: +2 коммита, без изменений runtime; план, кандидатный CI, CLI comparator, fixture и два хеша Hysteria2.
- Независимая QA: `77924975f02eea5e88a47463d306371e52462062`. Относительно feature: +2 коммита, только QA-контур и отчёты. Не изменять эту ветку.
- Эталонный установщик SHA256 `6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff`, деинсталлятор `13860f1a902281c883b65d712fa2cfb1026bd7c175897c8c316488da83a391c5`.
- QA-файлы перенесены в feature путём повторного использования исходных Git blob SHA, без пересохранения снимков. Исходная QA-ветка и main не изменяются. В существующий direct integration job добавлен запуск расширенного comparator и проверки его чувствительности после прежнего byte-for-byte gate. Точный итоговый SHA брать из коммита реализации, а результат — из Actions этого SHA, не из предыдущих запусков.

## Карта компонентов (замороженная версия; не lock)

SHA256 ниже сверены с метаданными конкретных release assets через GitHub API; для sing-box также совпадают с константами overlay, для r2 и q2048 — с файлами checksum в feature. Это хеши именно архивов для официальных компонентов и бинарников для собственных. Фактическое исполнение бинарников и GPG проверены прежним CI в пределах его матрицы, а не заново в этой сессии.

| Компонент / версия | Asset | SHA256 |
|---|---|---|
| sing-box 1.14.8 | sing-box-1.14.8-linux-amd64.tar.gz | `6e8f1df4be5a483351e55a2e6ab24e21b7a2c804d2d787a7899c7a969ee9f9b7` |
| sing-box 1.14.8 | sing-box-1.14.8-linux-arm64.tar.gz | `26f6c5b2d0b5aa6d7397e55dfe594bdcd4cdb2a40e196bbe01c2acacd111fd70` |
| TT Server 1.3.1 | trusttunnel-v1.3.1-linux-x86_64.tar.gz | `29fd330eafab37eb8ab668dcbd57aa8f99b46e26b268e5dc9b416a483fadca97` |
| TT Server 1.3.1 | trusttunnel-v1.3.1-linux-aarch64.tar.gz | `b82795893d50ea1ffe92fe5712d14282a024e87ee968cca25afdc4cb0aae6238` |
| TT Client 1.3.0 | trusttunnel_client-v1.3.0-linux-x86_64.tar.gz | `99e764bb2c080f7a60c441b51ad75fa7ec00e6c8a80afe36030af37201ba32f7` |
| TT Client 1.3.0 | trusttunnel_client-v1.3.0-linux-aarch64.tar.gz | `837ec64520d546cdf8e7a327614589f64dc6c4f30e408e3788de7bfaef05b52b` |
| HYTR Client 1.3.0-r2 | trusttunnel_client-hytr-1.3.0-r2-x86_64 | `490b9208dbee3f193ca7f6b20463ea071a555c1d5cdfc68189ad8eae4033a826` |
| HYTR Client 1.3.0-r2 | trusttunnel_client-hytr-1.3.0-r2-aarch64 | `042758d28e10a19436e16132c15cd35795ecff0010a08d449d2ad4c0c242f5a0` |
| Hysteria2 2.14.0-q2048-r1 | hysteria-q2048-amd64 | `8e525e23ef6edbb94a282577f9f00025e0b52c1daadbdbf9d207bfaa8acb128e` |
| Hysteria2 2.14.0-q2048-r1 | hysteria-q2048-arm64 | `c484b682f3b1cc88241b30247ade4026a5431cf6f5d4644d7cc3200d6d36a045` |

Источники: [sing-box](https://github.com/SagerNet/sing-box/releases/tag/v1.14.8), [TT Server](https://github.com/TrustTunnel/TrustTunnel/releases/tag/v1.3.1), [TT Client](https://github.com/TrustTunnel/TrustTunnelClient/releases/tag/v1.3.0), [r2](https://github.com/fLex0id/HyTr/releases/tag/hytr-client-v1.3.0-r2), [q2048](https://github.com/fLex0id/HyTr/releases/tag/hytr-hysteria-v2.14.0-q2048-r1). Ключ AdGuard `src/keys/adguard-trusttunnel.asc`, fingerprint `28645AC9776EC4C00BCE2AFC0FE641E7235E2EC6`. Исторические r1-хеши — `hytr/client-checksums.txt`. TP 2.3.3 checkout `26cf37038fc1d99d9d69e10a841efc8c94a80a64`; Traefik 3.8.1 согласно плану. Не включать TP в менеджер HYTR. Точная provenance/toolchain patched builds — обязательная работа B, не выдумывать отсутствующие идентификаторы.

## Карта исходников и контрактов

| Область | Источник и критичный интерфейс | Состояние / проверка |
|---|---|---|
| Сборка | `hyt/build.py` собирает TT-исходники и HYT; `hytr/build.py` вызывает его, выполняет replace/regex, `install_overlay.py`, `traefik_overlay.py`, встраивает Python/ключ. `hytr/VERSION`, checksum files | C: переносить последовательно; byte equality пока обязательна |
| Ядро | `src/lib/core.sh`: conf_load/conf_set, settings_transaction, snapshot_files/restore_files, apply_manifest/apply_actions, unit_up, os_detect, pkg_install, arch, fetch, bin_install, gpg_verify | D: lock, атомарность, rollback, режимы файлов, ownership, exit status |
| CLI/UI | `hyt/main.sh`, `hyt/menu.sh`, `src/lib/ui.sh`, `hytr/install_ui.sh`, `hytr/secret_input.sh`, `hytr/link.sh:main`, обе overlay | A/C: точные stdout/stderr/PTY, номера, условия, возвраты, non-TTY, секреты |
| TrustTunnel server | `src/lib/server.sh`: srv_stage/apply/health, creds, user operations, cert_issue/renew, export; `src/py/tt.py:render_server/creds_cmd/key_encode` | TOML, TLS, пользователи, unit/permissions, DNS |
| Gateway | `src/lib/gateway.sh`: gw_stage/apply/guard/rules/health, pin, updates; `src/py/tt.py:ep_cmd/render_client/build_singbox`; `hyt/ingress.py`, `hyt/main.sh` | JSON/TOML, ingress auth/URI/QR, split routing, DNS, no fallback |
| Link | `hytr/link.sh`, `hytr/link.py`: pairing encode/decode, render, link_apply, guard, component pinning/upgrades, MTU, ingress address choice | direct/reverse, schema, ownership, both families, mixed versions, HTTP2/3 |
| Routing & network | `hytr/routing.sh`, `src/lib/gateway.sh`, `hytr/link.py`: egress_addresses, infrastructure_addresses, corrected_hosts/repair_hosts, `hytr/performance.sh` | Egress IP-B, DNS A/AAAA vs NSS, UDP, TCP, MTU, sysctl ownership |
| Certificates/TP | `hyt/certificates.sh`, `hytr/server_certificates.sh`, `hytr/traefik.sh`, `hytr/traefik_overlay.py` | TLS identity, ACME/manual/TP, hooks, web root, no port conflict |
| Components | `src/lib/core.sh:bin_install/gpg_verify`, `src/lib/gateway.sh:sb_install/gw_update_*`, `src/lib/server.sh:srv_update`, `hytr/link.sh:hytr_link_binary/hytr_client_prepare/hytr_link_upgrade_apply` | B/D: unify without weakening verification; current official latest resolution and q2048/r2 pins are separate |
| Deinstall | `tools/hytr-uninstall.sh` | Preserve EDITION ownership checks, role-specific paths, backup, firewall ledger, TP, restore TCP |
| CI | `.github/workflows/hytr-alpha.yml`, `.github/workflows/hytr-publish.yml`, `hytr/check_*`, `hytr/test_link.py`, `tests/check_*`, `tests/test_hyt.sh` | Preserve all existing tests; publish only main push (workflow unchanged). |

### Modes, commands and state

- Modes: direct-tt (VPS-2 first), reverse-hy2 (VPS-1 first), direct-hy2 (VPS-2 first), join by pairing code (second node). Roles server/gateway; incomplete and complete install states; noninteractive invocation must not start interactive install. Existing menu catalog of 51 records in `contracts.json`, exact first menu items in `cli.json`; further transition coverage remains open.
- CLI groups: install/menu/status/apply/update/components/help/version/logs/doctor/speedtest; server users/add/del/passwd/key/link/settings/dns; gateway list/add/del/remove/revoke/show/qr/endpoint/repin/obfs/hop/udp/ru/notify/enable/disable/renew; cert; transport (status/code/restart/enable/repair/stop/logs/components/public/mtu), ingress, egress, perf, ping, tcp and internal service hooks. Final generated dispatch must be authoritative; inherited sources have overridden functions and command aliases. See `hytr/README.md`, `hyt/main.sh`, `hytr/link.sh`, overlays. Do not equate this group inventory with every prompt/argument contract.
- Shared durable state intentionally remains `/etc/tt/tt.conf` (EDITION=hytr, ROLE, LINK_MODE etc.), `/etc/tt/endpoint.json`, endpoint.ip, hy-users.json; `/var/lib/tt` (backup/rulesets), `/usr/local/lib/tt/tt.py`, `/usr/local/sbin/hytr`, `/var/log/tt.log`, `/var/log/hytr/install`, `/etc/hytr-link`, `/etc/wireguard/wg-hytr.conf`, `/etc/sing-box/config.json`, `/opt/trusttunnel`, `/opt/trusttunnel_client`, `/usr/local/bin/sing-box`, `/usr/local/bin/hytr-hysteria`. Locks `/run/hytr.lock` and `/run/hytr-link-setup.lock`; firewall ownership ledgers `/etc/tt/hytr-firewall` and `/etc/hytr-link/firewall`. Preserve existing credentials, flags and files, do not rename on first refactor.
- Existing lifecycle: trusttunnel.service / trusttunnel-client.service / sing-box.service; hytr-transport, hytr-link-guard, wg-quick@wg-hytr; existing cert and routing/watchdog units where applicable. No new daemon. TP consumer/hook files under /etc/traefik and managed-state separation; avoid modifying other owners.
- OS detection code `src/lib/core.sh:os_supported`: Rocky 9/10, Debian 12/13 labeled checked in code; Alma/RHEL 9/10 and Ubuntu 22/24 labeled expected; this is not evidence of full installation tests for those OS. systemd, apt/dnf, Python3, arch aliases x86_64/amd64, aarch64/arm64. CI network matrix Ubuntu x86_64, native component smoke arm64. No extra runtime dependencies.

## Evidence and gate status

| ID | Baseline / previous evidence | Current result |
|---|---|---|
| A-build/CI | [48833336887](https://github.com/fLex0id/HyTr/actions/runs/48833336887), 8 jobs green; byte-for-byte installer | PASS on input SHA; expanded working CI not yet verified |
| A-QA | [48841665173](https://github.com/fLex0id/HyTr/actions/runs/48841665173), exact fixtures, negative comparator | PASS in independent branch; imported exact blobs, new working CI NOT RUN |
| A-network/metrics | 34 scenarios, two parallel 4 MiB TCP transfers and checksums; 83.57–146.79 Mbit/s aggregate, see [QA report](QA-BASELINE-0.3.6.md) and [raw summary](qa-baseline-ci.json) | PASS for existing CI, not a VPS benchmark |
| A-interface-completeness | QA notes incomplete coverage of all possible transitions and input errors; TERM=dumb still contains non-ASCII and control bytes | BLOCKED for full 10.2 baseline until remaining mandatory transition transcripts are captured; physical VNC later F |
| A-candidate regression | Existing suite + expanded differential tests in same direct job, candidate packaging compares direct/link hashes | NOT RUN on new SHA at time of record; do not treat push as pass |
| A-rollback | No product source changed; original QA fixtures and input ref retained | rollback by reverting feature-only commit; full candidate rollback not applicable until D/F |
| F physical / G acceptance | Rocky/SELinux, Debian, arm64 full install, public ACME, actual Teleport sessions, distinct public IPs, load and full 0.3.5/0.3.6 → 0.4.0 migration | NOT RUN; deferred to specified future gates, not represented as passed |

The execution container cannot resolve github.com (git ls-remote failed DNS); repository metadata and source reads work via GitHub connector, with CI available remotely. This record is a static inventory, not evidence that local runtime tests were executed.

Next: inspect new CI exact SHA; close outstanding 10.2 characterization coverage using immutable released installer and isolated PTY fixtures, without rewriting existing snapshots. Confirm all mandatory A checks and record green SHA before B. Then B: build registry/lock against table above with authenticated artifacts and explicit source/toolchain provenance, preserving baseline.
