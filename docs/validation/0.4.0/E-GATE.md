# E — контрольные ворота HYTR 0.4.0 и интеграция F

**Актуальное состояние:** исправленный после F кандидат CLOSED / PASS, готов к эксплуатационной приёмке владельцем. G не начат. См. финальную запись ниже.

Дата: 13 декабря 2026 г. **E CLOSED / PASS. Кандидат заморожен, только для независимой приёмки F; не production/stable. F и G NOT STARTED.** Владелец поручил закрыть E при успешной проверке фактического артефакта. Все обязательные инженерные ворота E пройдены; отдельное разрешение владельца на F/G сохраняется.

## 1. Неизменяемая идентичность кандидата

| Поле | Значение |
|---|---|
| Версия | 0.4.0 |
| Испытанный исходный SHA | `b05bf28d03416eb036f45325df8055d52e752dda` |
| Исходники | [exact source](https://github.com/fLex0id/HyTr/tree/b05bf28d03416eb036f45325df8055d52e752dda) |
| Полный CI, attempt 1 | [49133750734](https://github.com/fLex0id/HyTr/actions/runs/49133750734) — 8/8 SUCCESS |
| Упаковочное задание | [151153348610](https://github.com/fLex0id/HyTr/actions/runs/49133750734/job/151153348610) — SUCCESS |
| Артефакт | [16685658769](https://github.com/fLex0id/HyTr/actions/runs/49133750734/artifacts/16685658769) — hytr-0.4.0-candidate-not-for-production |
| Размер ZIP | 91 994 148 bytes |
| ZIP SHA256 | `748d4faf865d30b512c83a4636168118b2b980bec926d7a685e2b72dfb180c10` |
| hytr.sh SHA256 | `7af378f2dda2f948cc04aa81ba4c5d2d4af84ca52dda96593b09c8ef8b6b59c4` |
| hytr-uninstall.sh SHA256 | `13860f1a902281c883b65d712fa2cfb1026bd7c175897c8c316488da83a391c5` |
| components.lock.json SHA256 | `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53` |
| candidate-provenance.json SHA256 | `0caf5beba951c8c2f91ede7d0b3ddba721dbadb635afe57a41f770dc6706c6d7` |
| Direct manifest | [16685220231](https://github.com/fLex0id/HyTr/actions/runs/49133750734/artifacts/16685220231) |
| Link manifest | [16685682912](https://github.com/fLex0id/HyTr/actions/runs/49133750734/artifacts/16685682912) |
| SHA256 каждого ZIP манифеста | `ced69535ba5db12595ab8bb70a2a862ae1ffd49bccbc13ea90b0f91129f1b4fa` |

Архив и оба манифеста истекают 2027-03-13 16:23:46 UTC. Сохранять оригинальные байты; не перепаковывать и не заменять артефакт. Никакой новый тег, GitHub Release или stable/latest не создаётся. Документационный HEAD может быть новее испытанного SHA, но не является новым runtime-кандидатом.

## 2. Подтверждённые контрольные испытания

| Задание | ID | Результат |
|---|---:|---|
| Hysteria2 immutable reuse | 151142656406 | PASS |
| TTClient r2 aarch64 immutable reuse | 151142656618 | PASS |
| TTClient r2 x86_64 immutable reuse | 151142656705 | PASS |
| preflight | 151142656774 | PASS |
| hysteria-arm-smoke | 151142758260 | PASS |
| integration (direct) | 151142799430 | PASS |
| integration (link) | 151142799486 | PASS |
| candidate | 151153348610 | PASS |

Дополнительные workflow на том же exact SHA: [menu 49133750753](https://github.com/fLex0id/HyTr/actions/runs/49133750753) 1/1; [registry/native 49133750772](https://github.com/fLex0id/HyTr/actions/runs/49133750772) 11/11; [source-patch 49133750758](https://github.com/fLex0id/HyTr/actions/runs/49133750758) 2/2. Ранее закрытые ворота [D3 49124349663](https://github.com/fLex0id/HyTr/actions/runs/49124349663) 8/8 и [B2 49130806303](https://github.com/fLex0id/HyTr/actions/runs/49130806303) 3/3 повторно сверены. D2/D3 runtime и lock сохранены; изменение версии и E engineering/tests/workflows задокументировано. Не было rerun или ослабления тестов.

По фактическим логам preflight, Direct, Link и candidate checkout напечатал один и тот же SHA b05bf28d03416eb036f45325df8055d52e752dda; четыре отдельных сборки из канонического дерева напечатали один и тот же SHA256 установщика 7af378f2dda2f948cc04aa81ba4c5d2d4af84ca52dda96593b09c8ef8b6b59c4. Package заново вызвал python3 hytr/build.py и получил две строки dist/hytr.sh: OK, две строки components.lock.json: OK для Direct/Link, затем ещё одну проверку lock после копирования. Package также проверил оба утверждённых r2 и оба q2048. Это подтверждает воспроизводимость standalone в четырёх отдельных CI jobs. Локальный git clone в текущем окружении невозможен (DNS github.com); отдельная локальная сборка не заявляется. Независимый rebuild в F остаётся обязательным.

## 3. Проверка фактических байтов вне упаковочного job

Заново скачаны оригинальные ZIP кандидата, Direct и Link. Локально Python zipfile/hashlib и Bash:
- SHA256 всех трёх архивов совпал с GitHub digest; CRC всех членов PASS.
- 28 уникальных файлов, без дублирующихся имён и опасных путей; 27 записей provenance покрывают все члены, кроме самого provenance; каждый SHA256 совпал.
- Все 7 вложенных checksum-манифестов проверены по содержимому; оба внешних tested manifests прочитаны отдельно и сверены с фактическими hytr.sh и lock.
- candidate-provenance.json: schema 1, classification candidate-not-for-production, exact source_sha, run_id, version 0.4.0, B2 recipe a4c80a6d2284dd84291b2995c73e7c031ba85022 и run_id 49130806303 — PASS. Provenance не является отдельной криптографической подписью.
- SELF_VERSION=0.4.0; bash -n обоих скриптов PASS, безопасный version CLI вернул hytr 0.4.0.
- EMBEDDED_LOCK декодирован и побайтово совпал с внешним components.lock.json; EMBEDDED_LOCK_SHA256 совпал с утверждённым lock.
- 8 скопированных файлов (lock, uninstall, README, B2-FINAL, E-VALIDATION, F-ACCEPTANCE, два исходных patch-скрипта) независимо сопоставлены по Git blob SHA с exact source tree — все 8 PASS.
- Все 4 ELF, лицензии и support assets сверены с утверждённым lock, ранее также сверены с опубликованными release digests. Утверждённые upstream архивы официальных sing-box/TT Server/TTClient не входят в ZIP; их identity/native tests и GPG для TT проверены отдельным CI и интеграцией, не выдаваться за локально скачанные в этой проверке.
- Никаких новых B2 ELF среди производственных компонентов.

| Утверждённый бинарник | SHA256 |
|---|---|
| r2 x86_64 | 490b9208dbee3f193ca7f6b20463ea071a555c1d5cdfc68189ad8eae4033a826 |
| r2 aarch64 | 042758d28e10a19436e16132c15cd35795ecff0010a08d449d2ad4c0c242f5a0 |
| q2048 amd64 | 8e525e23ef6edbb94a282577f9f00025e0b52c1daadbdbf9d207bfaa8acb128e |
| q2048 arm64 | c484b682f3b1cc88241b30247ade4026a5431cf6f5d4644d7cc3200d6d36a045 |

Утверждённый lock Git blob 735079dab62ded8b160acd14d711307e791386ff совпадает с D3 closure. Никаких расхождений при проверке архивов не выявлено.

## 4. B2 и сохранность данных

[B2-FINAL.md](B2-FINAL.md): обе пары полных ELF совпали в контролируемой offline среде; историческая идентичность опубликованному r2 не доказана, не является блокером согласованного B2. Не заменять утверждённые ELF. Доказательства: [x86_64 16682734848](https://github.com/fLex0id/HyTr/actions/runs/49130806303/artifacts/16682734848) SHA256 e1d357482d939e4bca06c0ee9cde3dea401545137e5541912ef512b1130162d2; [aarch64 16683494549](https://github.com/fLex0id/HyTr/actions/runs/49130806303/artifacts/16683494549) SHA256 c86fce15daba1425f73185642d97db429473556d4e7f44faa16d6b93a826e588. Срок хранения 2027-03-13 15:56:12 UTC. Постоянное резервное хранение именно этих финальных B2 ZIP не подтверждено; владелец должен сохранить их вместе с E ZIP и двумя манифестами вне Git до истечения срока. Старая диагностика B2 не заменяет финальные доказательства.

## 5. Заморозка и независимая приёмка

Зафиксированный runtime: b05bf28d03416eb036f45325df8055d52e752dda. Документационные изменения после exact source не изменяют испытанные программные байты. Не запускать повторный CI лишь ради docs. main e19754db6668e836804e85883c326455c02c0b97, QA 77924975f02eea5e88a47463d306371e52462062, B2 a7e57db97f0b96329b55574881aa61dfeb2b11e2, stable v0.3.6 tag 62901ee7575712962ccbccc76ca224033038db9c сохранены. Рабочие VPS, stable installer и опубликованные компоненты не изменялись. Никакого merge/tag/release.

Окончательная программа независимой приёмки: [F-ACCEPTANCE.md](F-ACCEPTANCE.md) в документационной ветке после закрытия E. Внутри неизменяемого ZIP находится исходная версия программы до фиксации E; Codex должен использовать обновлённую внешнюю программу и этот E-GATE без перепаковки кандидата. Физические VM power-off, публичный ACME, публичная сеть, реальные VNC/SELinux/миграции/нагрузка и другие стендовые сценарии F не объявляются PASS по CI; BLOCKED при отсутствии ресурсов. Отдельно отметить предупреждение GitHub Actions о Node.js 20 (pinned actions принудительно исполнены на Node.js 24); текущие задания успешны, это не runtime-дефект, не менять workflow сейчас. Независимая подпись provenance и произвольная будущая воспроизводимость B2 не доказаны. Не утверждать отсутствие любых дефектов или производственную готовность.

**E CLOSED. F NOT STARTED. G NOT STARTED. Следующий шаг — отдельное поручение владельца Codex на F.**

## F integration — 2026-12-14 (superseding candidate gate OPEN)

Owner accepted the clarified independent F programme; [F-REPORT.md](F-REPORT.md) is the original Codex report. The E candidate above remains historical evidence and is not the final corrected candidate. F-D01 and F-D02 are the only approved runtime changes, original commits 357a406e20730b38526b926a03d3df6c6de64e7d and 75a98d49986c674fc8eeb1038eb2568b7bbb90ed. Integrated separately as 09a9cf502adcb413bc2e0590076b1e26e46b8928 and 78089d5fedcb4e07b2e2e04903b1ccab5cda567a. New exact CI and actual package verification required before owner live testing. No stable publication/merge. F clarified technical programme accepted; owner-deferred scenarios remain open. No full independent F repetition. Do not treat the original E artifact as corrected.

## F integration — verified regression checkpoint, 2026-12-14

Owner accepted clarified independent F programme; no repeat of the entire F matrix. Exact corrected source `cd517446cee0126028d2b56e6b30a5fff68d0144`. F report Git blob 896193dd2e63885f1676a17d55b66165afe4b3fd identical to report at QA SHA 64af4113ff5674d600d26a59239b0d30653277d7. Only runtime blobs changed: src/hytr/sh/menu.sh fa316ac82d628f81096ad4d21878f96b12710d87 (approved F-D01), hytr/link.sh.in 4d9199d627c48d3dada74859980a7dd412501a07 (approved F-D02). Separate commits 09a9cf502adcb413bc2e0590076b1e26e46b8928 and 78089d5fedcb4e07b2e2e04903b1ccab5cda567a; third commit adds tests and docs. Single fast-forward triggers exactly one full CI and one existing menu workflow. No runtime edits beyond reviewed blobs, no change to registry or frozen 0.3.6 fixture tree (99b8259e450020b8b152046f7f20b620c6b36c46).

Corrected installer SHA256 `5f3a167289bd4917d055bb398901ad1f10cbb564cc7264cd57419d240d55248e` matches Codex F report, independently reconstructed by applying only the two exact changes to verified E installer; bash -n and version hytr 0.4.0 PASS. Canonical full preflight and menu workflow rebuild, plus canonical-only clean tree build, all produced the same SHA256. Approved lock unchanged `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53`. Local F-D01 and CI preflight actual predicate test: all three modes pass with only correct executable, reject wrong executable, reject missing hy-users.json, pass after restoration; test filesystem relocation only, service-liveness check forbidden. Original E installer fails the Reverse Link complete case (negative control). Preflight 151431394897 PASS, TP/Teleport/Traefik integration checks PASS.

[Targeted menu CI 49223838969](https://github.com/fLex0id/HyTr/actions/runs/49223838969) 1/1 PASS, job 151431396498. 11 CLI/PTY, 51 contracts, comparator negative check, 66 transitions: 58 unchanged, exactly 8 F-D02 changes, all 66 strict UTF-8. Downloaded actual [PTY evidence archive 16722490630](https://github.com/fLex0id/HyTr/actions/runs/49223838969/artifacts/16722490630), SHA256 9f38066b228303bd9e3b514a51feaca0fed9fd938b51d46c8eab58f6daff6e84 (155487 bytes, expires 2027-03-14 06:01:47 UTC). Independent ZIP/CRC/hash checks, all 66 reference digests, exact eight allowed transcript values, all 66 candidate UTF-8 and unchanged command dispatch for all 66 PASS. Four original narrow captures had invalid UTF-8, none corrected.

[Full CI 49223838870](https://github.com/fLex0id/HyTr/actions/runs/49223838870), exact source cd517446cee0126028d2b56e6b30a5fff68d0144, observed five jobs SUCCESS (preflight, r2 x86/arm, q2048, ARM smoke); Direct 151431545769 and Link 151431545762 running, package pending. No observed failures and no reruns. This is a checkpoint, NOT a completed corrected candidate gate. Do not reuse the E ZIP or mark the new ZIP checked before it exists. Next: require full 8/8 on this exact SHA; download final candidate and both Direct/Link manifest ZIPs; independently hash ZIP/CRC/all member hashes and provenance, check exact source/run/version, lock/embedded lock/approved 4 ELF/support materials, compare both tested hashes with 5f3a167289bd4917d055bb398901ad1f10cbb564cc7264cd57419d240d55248e and lock, check copied source blobs and canonical builds. Then record new archive ID/digest/expiry, final gate and short commands for owner. No repeat full CI solely for documentation changes. No change to main, stable, QA branches or working VPS. F technical programme accepted; owner-deferred scenarios remain as in F-REPORT; G not started.

## F integration — FINAL PASS / owner acceptance READY — 2026-12-14

**Corrected candidate gate CLOSED / PASS. Clarified independent technical F accepted by owner and integration complete. Owner operational acceptance NOT STARTED; G NOT STARTED; stable/main publication forbidden until separate explicit owner approval.** This section supersedes earlier pending checkpoints and the original E candidate, whose evidence is retained. Developer modernization task complete; no further product edits, CI rerun or independent F repetition.

| Identifier | Verified value |
|---|---|
| Corrected exact source | [cd517446cee0126028d2b56e6b30a5fff68d0144](https://github.com/fLex0id/HyTr/tree/cd517446cee0126028d2b56e6b30a5fff68d0144) |
| Full CI | [49223838870](https://github.com/fLex0id/HyTr/actions/runs/49223838870) — 8/8 PASS |
| Candidate job | [151444544219](https://github.com/fLex0id/HyTr/actions/runs/49223838870/job/151444544219) |
| Candidate ZIP | [16723616813](https://github.com/fLex0id/HyTr/actions/runs/49223838870/artifacts/16723616813), 91 995 609 bytes |
| ZIP SHA256 | `6064640247f15b47a75e2250de62847ca93ba82db64b42dca29c9e0a2ca4c9dc` |
| Installer SHA256 | `5f3a167289bd4917d055bb398901ad1f10cbb564cc7264cd57419d240d55248e` |
| Uninstaller SHA256 | `13860f1a902281c883b65d712fa2cfb1026bd7c175897c8c316488da83a391c5` |
| Lock SHA256 | `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53` |
| Provenance SHA256 | `7206c1d880102e78961d814c92864c1648c7379f7615b4f682bdf94650e9b81e` |
| Direct | [16721839286](https://github.com/fLex0id/HyTr/actions/runs/49223838870/artifacts/16721839286), ZIP SHA256 7eb2cc7ee6e0301fed2dc1596b77d59a02b395d580dd82dd4e38c9c29b0daf0c |
| Link | [16723018329](https://github.com/fLex0id/HyTr/actions/runs/49223838870/artifacts/16723018329), ZIP SHA256 fa1fb22e68977659f6c0e1a319cf13751e7fcdb5eb6a921c37e9347383015dbb |
| PTY | [49223838969](https://github.com/fLex0id/HyTr/actions/runs/49223838969) 1/1; [16722490630](https://github.com/fLex0id/HyTr/actions/runs/49223838969/artifacts/16722490630) |
| Delivery | [owner-0.4.0](https://github.com/fLex0id/HyTr/tree/owner-0.4.0), immutable commit [2320cf003b235e361dc74427ad638c4abf1c8821](https://github.com/fLex0id/HyTr/tree/2320cf003b235e361dc74427ad638c4abf1c8821) |

Both external manifests downloaded as original ZIPs, 427 bytes each. ZIP SHA256 differ but tested-hytr.sha256 and tested-lock.sha256 contents are byte-identical across Direct/Link and match actual archive. Package log checked exact checkout, four approved ELF, canonical build SHA equal to Codex corrected installer, both installer and both lock checks OK, packaged lock check OK, exact artifact upload digest. All eight jobs completed SUCCESS (preflight, r2 x86_64/aarch64 reuse, q2048 reuse, ARM smoke, Direct, Link, candidate). No additional tests or CI runs launched.

Actual downloaded ZIP: all three ZIP CRC PASS; 28 unique safe regular member names; all 27 provenance records cover all members other than provenance itself; every digest matches. All 7 internal checksum manifests PASS. Provenance schema 1, classification candidate-not-for-production, exact source, run_id, version 0.4.0 and B2 recipe/run correct; provenance is a digest manifest, not an independent cryptographic signature. Embedded lock decoded equals external lock, embedded SHA matches; 4 ELF and all support assets checked against canonical lock. Eight source-copy blobs (lock, uninstall, README, B2-FINAL, E-VALIDATION, F-ACCEPTANCE, two patch scripts) match exact source tree. Bash syntax and safe version query PASS. Upstream official binaries not bundled, immutable lock and existing CI coverage remain authoritative. F-D01/F-D02 exact approved patches, no other runtime change; 0.3.6 baseline unchanged, report preserved byte-for-byte, all 12 predicate assertions and 66 PTY captures accepted, 58 unchanged and 8 exact MTU deltas. F report corrected SHA matches all builds and ZIP.

Separate delivery branch contains only the byte-identical standalone installer, uninstaller, SHA256SUMS and README. Installer Git blob e9f9a1c52cecd9a8fe9571187144550dc9fc3a72 (448994 bytes), uninstaller adaddc4a8edb5943fbb98564e3082be4bc4a30b9 (17077 bytes), both match independently computed Git blob IDs of actual ZIP bytes. To transfer without release-asset upload support, canonical composition was reproduced and its stored blob verified against actual ZIP; no source or runtime changes and no extra CI. GitHub public branch/tree and checksum file verified via API; anonymous raw HTTPS from this environment could not be verified because DNS resolution is unavailable (external fetch also unavailable); owner VPS connectivity is part of live acceptance. No stable release or tag created. Do not move delivery ref; use immutable commit for strict pinning. [OWNER-ACCEPTANCE.md](OWNER-ACCEPTANCE.md) contains short commands and checks. The ZIP is retained until 2027-03-14 06:01:47 UTC; archive original ZIP and manifests permanently before expiration; B2 final evidence retention remains 2027-03-13 15:56:12 UTC. Public delivery scripts persist in Git separately; they do not replace full original evidence. Package includes F-ACCEPTANCE snapshot of exact source before final docs; F-REPORT and final gate maintained externally without repacking.

Protected main e19754db6668e836804e85883c326455c02c0b97, QA baseline 77924975f02eea5e88a47463d306371e52462062, independent F QA 64af4113ff5674d600d26a59239b0d30653277d7, B2 a7e57db97f0b96329b55574881aa61dfeb2b11e2, latest v0.3.6 and stable asset SHA unchanged. Owner-deferred operational scenarios remain exactly as listed in F-REPORT, not declared PASS. Future Codex suggestions preserved only. No VPS modified. Developer work finished; next action exclusively owner live test, then explicit authorization for G.
