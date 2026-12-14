# HYTR 0.4.0 — передача разработки между сессиями

Контроль состояния: 13 декабря 2026 г. **F уточнённая техническая программа принята, исправленный кандидат CLOSED / PASS и готов к живой приёмке; G не начат.** Исторические разделы ниже сохраняются как журнал; актуальный статус определяет финальная запись и E-GATE.md. Причина передачи: исчерпана длина предыдущего обсуждения, а не техническая остановка проекта. Это руководство по возобновлению, не новый план и не новый этап разработки. Источники истины: фактическая вершина feature/hytr-0.4.0, инженерный план в этой ветке, отчёты и фактические CI. При изменении ветки после этой записи использовать более свежие проверенные данные. Не сбрасывать её до приведённого SHA.

## Исходная окончательная контрольная точка E (историческая)

Все этапы A, B1, B2, C, D1, D2, D3 и E CLOSED. [E-GATE.md](E-GATE.md) — окончательные результаты и контрольные суммы. [F-ACCEPTANCE.md](F-ACCEPTANCE.md) — актуальная независимая программа. Exact tested SHA b05bf28d03416eb036f45325df8055d52e752dda; [CI 49133750734](https://github.com/fLex0id/HyTr/actions/runs/49133750734) 8/8; [candidate 16685658769](https://github.com/fLex0id/HyTr/actions/runs/49133750734/artifacts/16685658769), SHA256 748d4faf865d30b512c83a4636168118b2b980bec926d7a685e2b72dfb180c10. Никаких дальнейших изменений runtime, F или G без отдельного поручения. Все указания ниже о продолжении D1/D2/D3/B2/E — исторические, не выполнять заново.

## 1. Роль и задача

ChatGPT — самостоятельный разработчик и инженер проекта, отвечает за код, архитектуру, сборку, тесты, диагностику и устранение ошибок. Codex — независимый испытатель (отдельная сессия и отдельный стенд), не заменяет разработчика и не изменяет продукт при независимой приёмке. Владелец уже утвердил план и последовательность, включая разделение B1/B2, переход C → D и D1–D3. Не запрашивать повторное согласование обычных инженерных решений. Продолжать реальную работу доступными GitHub-инструментами, не выдавать планы за исполнение. Если цикл исполнения заканчивается, сохранить проверенный SHA, журнал, ссылки, фактические статусы и один точный следующий шаг. Не обещать фонового исполнения в чате.

## 2. Ссылки, которые обязательно прочитать

- [Актуальный инженерный план и журнал](../../HYTR-0.4.0-MODERNIZATION.md) — **из feature, не main**. main содержит раннюю редакцию плана, не отражающую все утверждённые решения.
- [D1-GATE.md](D1-GATE.md) — текущие проверенные результаты и критерии принятия.
- [D2-DESIGN.md](D2-DESIGN.md) — согласованный проект транзакций, непосредственная следующая работа.
- [D-INVENTORY.md](D-INVENTORY.md) — существующие функции и их замена.
- [C-ARCHITECTURE.md](C-ARCHITECTURE.md), [C-GATE.md](C-GATE.md) — новая каноническая структура, доказательства полного C PASS.
- [B1-GATE.md](B1-GATE.md), [B-PROGRESS.md](B-PROGRESS.md), [B-R2-RECONSTRUCTION.md](B-R2-RECONSTRUCTION.md) — реестр и исходная история B2.
- [Независимый эталон QA](https://github.com/fLex0id/HyTr/blob/77924975f02eea5e88a47463d306371e52462062/docs/validation/0.4.0/QA-BASELINE-0.3.6.md) — исходный независимый контур.
- [A-GATE.md](A-GATE.md), [A-INVENTORY.md](A-INVENTORY.md), [A-MENU-CHARACTERIZATION.md](A-MENU-CHARACTERIZATION.md) — эталон и ограничения.
- [B2-HANDOFF.md](https://github.com/fLex0id/HyTr/blob/a5785d68d1877790c58e64ae4f176837e2ea73e9/docs/validation/0.4.0/B2-HANDOFF.md) — отдельная инженерная задача до E.

## 3. Проверенные refs и контрольные суммы

| Назначение | Ref |
|---|---|
| Репозиторий | fLex0id/HyTr |
| Рабочая ветка до документа передачи | feature/hytr-0.4.0, d0ec3556afa9768e4c2a717fe1087cdff311d625 |
| main (не изменять до разрешённой публикации) | e19754db6668e836804e85883c326455c02c0b97 |
| QA, неизменяемый эталон | qa/hytr-0.3.6-baseline, 77924975f02eea5e88a47463d306371e52462062 |
| Независимая инженерная ветка B2 | engineering/hytr-r2-b2, a5785d68d1877790c58e64ae4f176837e2ea73e9 |
| latest stable | v0.3.6, 62901ee7575712962ccbccc76ca224033038db9c |
| Эталонный hytr.sh SHA256 | 6ec5dd7094ade11a302736af6e49ebb66685a337ec5e3d20c42991702086bfff |
| Эталонный hytr-uninstall.sh SHA256 | 13860f1a902281c883b65d712fa2cfb1026bd7c175897c8c316488da83a391c5 |
| Утверждённый lock SHA256 | 26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53 |
| D1 candidate hytr.sh SHA256 | e486482aaceaa652bdc8fcade86862f359e8ff45ee286e8669d746053079d05a |

Пять замороженных компонентов: sing-box 1.14.8, TrustTunnel Server 1.3.1, штатный TrustTunnelClient 1.3.0, HYTR TrustTunnelClient 1.3.0-r2, Hysteria2 2.14.0-q2048-r1, для x86_64/aarch64. TP 2.3.3/Traefik 3.8.1 — интеграционная контрольная база. Версии и хеши брать из существующего lock, не искать latest и не компилировать их на VPS.

## 4. Что завершено и что не завершено

- A PASS: инвентаризация, независимый эталон Codex и тесты. CI 48844387525 8/8, PTY 48846586656 1/1. Контрольный отчёт eb0b381.
- B1 PASS: единый components.toml и детерминированный components.lock.json, строгий resolver, подписи GPG и SHA256, безопасное извлечение и кэш, независимый CI, проверка выбора только затронутых компонентов. Ворота cd2f523; 48860562828 11/11, 10 unit tests, интеграция 48850607412 8/8. Исторический q2048 независимо пересобран побайтово на обеих архитектурах в 48852517513. Сборка не зависит от истекающего A/B-архива.
- B2 OPEN/FAIL, не блокирует C/D, обязателен до окончательной приёмки E. CI 48858153232: обе архитектуры скомпилированы, по 33 конфигурационных теста на первом и offline repeat прогоне PASS, но оба исторических и оба новых repeat byte cmp FAIL. Не считать B2 завершённым и не заменять approved r2. Исходники/рецепты/графы и диагностические отчёты в отдельной ветке. Архивы 16561518718 (x86_64, SHA256 9201499aa4ac08221b8927334cfb256bbcc882845128b5f56e7c27ce5fc85074), 16561144749 (aarch64, SHA256 deb7258f04eb5a0a9dc6c750b86fa85fb30126a219983ebce47c170aeb01befa), retention 2027-03-11. По отчёту предыдущей сессии обе проверенные копии также сохранены в [библиотеке HYTR/B2](https://chatgpt.com/library/d/6b1c5578e2f88191bd52bcf11a9df7ef). При необходимости E проверить наличие и хеши. Не возвращаться к B2 во время C/D; на E выявить причину недетерминированности и обеспечить практически достаточную закреплённую сборку; историческая идентичность отдельно, не требовать невозможного без доказательств, не ослаблять авторизацию артефактов.
- C PASS: C1–C7 завершены, глобальный отчёт 11111f9cf80721ef47dc0a06fc5a47544812e901, точный runtime e9960e10215880f34e407f1f3854a787ad6bd60d. CI 48872232464 8/8 и 48872232489 PASS; 11 CLI, 51 контракт, 66 PTY; Direct/Link, реальный TCP/UDP, IPv4/IPv6/Dual Stack, рестарт, обе mixed-version очередности Hysteria2. Независимая сборка без исходников TT/HYT выдаёт точный опубликованный hytr.sh 0.3.6. Это уже выполнено, не повторять рефакторинг C. Архив кандидата 16569333921, SHA256 87d80de3e49fc539cb017196ef754b317ab6bcef022954aaaf7a4b90d8f9b128.
- D1 реализован, **OPEN** до итогового CI. Продуктовый коммит c925a7b5566e489f07c5dcabbe15cfe28cfea08e; исправление нового теста df13837742b438f45fcfd0c7fc962955e3e8c4b0; focused workflow path fix 10c994f8b85b46c0cb8a21932a7064875f2599c7. D1 встроил точный lock + digest + доверенный AdGuard key и read-only status/check/verify [NAME]. Раздельная идентификация archive SHA, installed executable, реально запущенного /proc/PID/exe. Official offline status unknown до получения аутентифицированного reference; VERSION не доказывает идентичность. Не исполнять непроверенный installed binary для версии. Старый no-argument components update пока оставлен, не выдавать D1 за полностью approved-only manager. Python runtime 3.9 compatible, TOML только build time.
- D2 — проект подготовлен, продуктовый код ещё не реализован.
- D3, E, F, G — не начаты.

## 5. Первый шаг новой сессии

1. Получить актуальный HEAD feature, main, QA, B2 и latest через GitHub. Не создавать новую ветку разработки, не rebase/reset/force-push, не возвращаться к старым кодам. Этот handoff — docs-only.
2. Проверить [основной D1 CI 48876765994](https://github.com/fLex0id/HyTr/actions/runs/48876765994) для df13837. На момент проверки preflight, r2 x86/arm, q2048, ARM smoke и Direct PASS (6/8); Link job 150307874876 in_progress, candidate ещё не начат. [Компонентный CI 48876624449](https://github.com/fLex0id/HyTr/actions/runs/48876624449) PASS 11/11, [focused 48876869066](https://github.com/fLex0id/HyTr/actions/runs/48876869066) PASS, 9 новых unit tests, 11 Link, 11 CLI/51/66 сравнений, 5 native artifact checks, unchanged lock и reproducible assembly. Первый D1 run отменён/неуспешен по причине нового теста lexical order; повторный preflight прошёл. Не считать отменённые запуски зелёными.
3. При успешном завершении Link/package проверить точные tested installer/lock manifests и отсутствие runtime diff между протестированным и текущим SHA; записать D1 PASS и durable digests/links в D1-GATE и журнал. При FAIL анализировать фактический лог, исправить первопричину и повторить тесты. При ещё работающем CI выполнять только независимые подготовительные действия, не менять D2 runtime до ворот. Не запускать повторный CI только из-за новой сессии.
4. После D1 PASS сразу реализовать D2 по D2-DESIGN, без нового общего планирования, затем D3. Не считать завершение одного цикла исполнения выполнением всего задания. Продолжать по E/F/G с обязательной независимой приёмкой и разрешением на стабильный выпуск.

## 6. Карта актуального исходного кода

- Каноническая сборка: hytr/build.py, hytr/python_payload.py, hytr/shell_payload.py, hytr/config_templates.py.
- Shell: src/hytr/sh/{core.sh.in,gateway.sh.in,main.sh.in,server.sh,ui.sh,menu.sh,certificates.sh}, hytr/link.sh.in и существующие специализированные hytr/*.sh. Не возвращать TT/HYT overlay-подстановки.
- Python: src/hytr/py/{common.py,cli.py,gateway.py,render.py,server.py,wireguard.py}, hytr/ingress.py, hytr/link.py.
- Шаблоны config/ (22 файла на C7).
- Компоненты: components.toml, components.lock.json, build/component_registry.py (build time), build/component_common.py (shared verification/preparation), hytr/component_runtime.py и hytr/component_inspect.sh (D1). Доверенный ключ src/keys/adguard-trusttunnel.asc.
- Tests: tests/baseline/0.3.6/{cli.json,contracts.json}, tests/baseline/{compare_cli.py,contracts.py,check_comparator.py}, .github/scripts/hytr-menu-transitions.py, tests/test_component_registry.py, tests/test_component_runtime.py, hytr/test_link.py и hytr/check_*.
- CI: .github/workflows/hytr-alpha.yml (полный candidate), hytr-menu-characterization.yml (focused), hytr-components.yml, hytr-component-sources.yml, hytr-hysteria-rebuild.yml, hytr-r2-rebuild.yml (только B2), hytr-publish.yml (main only; E обязателен аудит/разделение prerelease/stable).

Команды базовой проверки в Linux checkout (сначала прочитать текущие workflow, использовать точные проверенные inputs):
```bash
python3 build/component_registry.py check
python3 hytr/build.py
bash -n dist/hytr.sh
python3 -m unittest discover -s hytr -p test_link.py -v
python3 -m unittest discover -s tests -p test_component_runtime.py -v
python3 -m unittest discover -s tests -p test_component_registry.py -v
sha256sum dist/hytr.sh components.lock.json
```
Не считать локальные unit тесты эквивалентом реальных Direct/Link. При недоступности прямого GitHub clone/DNS использовать GitHub API и одноразовые CI runners; не скрывать ограничение. Для коммитов получить свежую вершину, создавать коммит на ней, update_ref expected_sha без force; не конфликтовать с другими исполнителями.

## 7. D2/D3: обязательные инварианты

Существующий глобальный lock, одна транзакционная модель, подготовить и аутентифицировать все совместимые артефакты до записи. Снимок прежних файлов (включая отсутствие), права, владельцы, SELinux, systemd active/enabled, точная запись journal с fsync до первой мутации, атомарный rename на целевой FS, fsync каталогов, проверка целостности и role health, рестарт только затронутых активных служб, commit или проверенный rollback. Прерывание SIGKILL и power-loss: устойчивый журнал и восстановление при следующей явной мутации, без демона/watchdog. При ошибке восстановления блокировать дальнейшие мутации, не удалять доказательства. Защита journal paths, unsafe links, hash/ownership, проверка ёмкости. Не менять ключи, TLS, пользователей, pairing, WG, firewall и маршруты ради обновления компонента. Failure rollback восстанавливает прежнее рабочее состояние, а не утверждает legacy binary; явный rollback требует совместимости/авторизации. No silent downgrade, latest, official/patched fallback. Тестировать отказ подписи/хеша, prepare failure, multi-component interruption, health failure, rollback failure, no-op, сохранение inactive/disabled unit, старых данных. Различать fixture fault injection, real systemd/network и фактическое испытание отключения питания. D3 — единый путь всех прежних install/update/apply/menu/CLI, миграция 0.3.5/0.3.6 обеих ролей, явное update/rollback, совместимость двух очередностей, сохранение интерфейса.

## 8. Неизменные правила и остаточная приёмка

- Цель: самостоятельный модульный HYTR, удобное независимое сопровождение компонентов. Один автономный hytr.sh и команда hytr, короткая установка в VNC, без компиляции на VPS и новых фоновых служб. Не добавлять новых транспортов, новых режимов, ненужных оптимизаций; сохранять все существующие режимы, механизмы безопасности, настройки и TP совместимость.
- Byte identity всей сборки была обязательной при механическом C переносе. D закономерно меняет installer SHA: теперь сравнивать функциональные контракты, фиксировать новый SHA и воспроизводимость его собственной сборки. Не изменять frozen эталон и approved hashes ради зелёного CI. Допустимые расширения интерфейса описывать отдельно; адаптеры тестов могут измениться, проверяемые контракты — нет. Версия 0.3.6 в промежуточных кандидатах служит сравнению, не публиковать и не устанавливать на production; номер 0.4.0 и prerelease policy в D3/E.
- Сохранить регрессии меню и известные дефекты baseline (TERM=dumb не даёт полноценный ASCII, четыре narrow UTF-8 случая). Исправлять отдельно после эквивалентности, с регрессиями; не путать с новой ошибкой. Остались непокрытые интерактивные переходы.
- Final F/G: физическая VNC, полноценные Teleport session/public ACME renewal, VPS reboot, реальные IP-A/IP-B, Rocky 10/SELinux, Debian/Ubuntu, полный arm64 scope, производительность на сопоставимом стенде, полная миграция 0.3.5/0.3.6 → 0.4.0 и rollback обеих ролей. CI fixtures и local CA не заменяют эти проверки. Codex получает точный кандидат и отдельную программу тестов, код не меняет.
- E: B2 остаётся обязательной открытой задачей, независимые component workflows, проверка новых build identities, candidate exact bytes + lock, prerelease без автоматического production update, проверка публикации. F: независимая приёмка. G: документация, final suite, только после разрешения merge/release. main/latest/stable/QA/рабочие VPS не трогать до разрешённого этапа. Не публиковать частичный результат.
- После каждого завершённого подэтапа — точный SHA tested source (не путать с docs-only checkpoint), installer/lock hashes, CI links, доказательства PASS/FAIL/BLOCKED/NOT RUN, различия, ограничения, следующий шаг в docs/validation/0.4.0 и журнале плана. Не повторять уже принятые блоки без технической причины; новые проверки должны иметь конкретную цель. Если после окончания очередного цикла нужен новый чат, обновить этот handoff (или новый отчёт со ссылкой) без изменения эталона и начать с первого незавершённого шага.

## 9. Дополнение после возобновления — D1 PASS

Основной CI 48876765994 завершился 8/8 SUCCESS, включая Direct/Link и candidate. Испытанный SHA df13837742b438f45fcfd0c7fc962955e3e8c4b0. Обе пары manifests подтверждены в job 150319095013. Архив 16571841575, SHA256 b00f3f9448e1c374411f4fb219f1c8293907432793e9014a8d28e8c69711f8a6. См. актуальный D1-GATE и журнал: D1 закрыт, следующий шаг — реализация D2 по D2-DESIGN. Не повторять D1 без причины. Прямой clone в среде разработки недоступен (DNS github.com); использовать GitHub API и реальные CI runners. main/QA/B2/stable проверены, не изменены.

## 10. D2a checkpoint

D1 PASS saved in 49c54dd. D2a implementation 94d2d07e8c0fec7b96b5fbf5a48cd30d26828921 (embedded durable transaction kernel). Focused 48881321449 and preflight 48881321411 PASS, 13/13 new Linux tests, actual SIGKILL recovery, unchanged lock and baseline. Direct PASS; Link/package not yet accepted. Details in D2-GATE.md. D2 remains OPEN; no live update adapter yet. Next D2b: fixed compatible role manifest, authenticate all dependencies, stage native config validation, systemd capture/restart/restore and existing role/link health. Gateway primary stopped + active interserver link is a valid prior state. Explicit historical version migration/rollback and old entry point unification are D3. No main/production changes.

## 11. Final D2a gate

Owner accepted. Main CI 48881321411 8/8, artifact 16574660305, exact installer and lock verified. D2a PASS, D2b is next; do not rerun accepted D2a separately. D2 remains open until actual adapter/service/network acceptance, then D3 and E/B2. Stop before F for independent QA. See D2-GATE.

## 12. D2b checkpoint (not accepted)

D2a fully closed c360774, CI 48881321411 8/8, artifact 16574660305. D2b initial adapter 05607a2 and real paired fixture c946735, lock-scope/disabled-gateway correction f994ad6, runner-path diagnostics b3297a6, explicit rollback/staging 8885bba, additional actual fixture assertions in next commit. Initial 48885787569 Direct FAIL at unsafe directory before any live component replacement; inherited Direct tests passed; run cancelled after new correction, not PASS. b3297a6 preflight and focused 48887037823 PASS, 15 kernel+8 adapter tests, unchanged lock, 11/51/66, exact installer b2bfff9b4548c3624c0a70063ee112f4d448ea40e20a585ff848c359faa6b813. New final source has additional explicit rollback/staging and real systemd tests; verify its actual CI, do not claim D2 PASS until Direct/Link/package complete and actual D2b tests pass. Production internal adapter only; public CLI/install/apply/update paths still D3. New stages do not authorize any historical alternate binaries. Root-owned staging cleanup occurs only after successful pending recovery; retention limit eight directories with accepted predecessor pruning, unresolved evidence never erased. No main/QA/B2/stable/VPS change. Next: review current exact CI and fix actual failures, close D2 only on full evidence, then D3/E/B2 without additional approval. Stop before F.

## 13. Exact next CI checkpoint

Current product/test SHA 6f29d9d531633334544b29efcd65dc8fb2708c98; main CI 48887905644, focused 48887905593. Preflight 18 kernel + 8 adapter PASS; installer d35ae41a015c6564d3e89c584fa7f8d0d7d98f402377d53739b3a5938c6329be; lock unchanged. Direct 150346938364 and Link 150346938355 still not accepted, candidate not accepted. Earlier main 48887037836 cancelled; retain exact evidence. See D2-GATE for current status and known limitations. Do not start D3 runtime until full D2 PASS; no need to rerun accepted D2a. Verify current CI, fix actual defects, continue sequentially. Main/QA/B2/stable checked unchanged.

## 14. D2b Direct diagnostic continuation

Exact source 6f29d9d focused 48887905593 full PASS; 48887905644 Direct failed after runner ancestors /opt and /usr/local/bin root:root 0777 corrected only on CI. Managed dirs root:root 0755. New unsafe transaction file refusal lacks exact file metadata. New commit strengthens diagnostics, private sidecar modes and tests; no live normalization/security relaxation. Preserve current Link job evidence, then exact new CI (modernization branch concurrency queues rather than cancels). D2 not accepted, D3/E not started. See D2-GATE for exact evidence and hashes. Do not claim physical SELinux/power-loss tests. All protected refs/approved binaries remain unchanged.

## 15. Current corrective source and CI

fc4897ba45ffd91e364c35aeab789cf4e589294a, main 48889461456, focused 48889461542. Earlier 48887905644 Direct failed after ancestor hardening; Link preserved, not accepted. Review exact new file stat logs, fix actual predicate if failure recurs. New focused initial stages passed; no final SHA or D2 PASS yet. No D3/E runtime before gate. Main/QA/B2/stable checked unchanged; direct clone still DNS unavailable. Physical acceptance F remains mandatory.

## 16. Corrective focused CI passed

fc4897ba45ffd91e364c35aeab789cf4e589294a, 48889461542 complete PASS, 21 kernel + 9 adapter, 11/51/66; installer 067ad02f09c7f769aed19c42e54d4870dfc7a4bef3af61b62832a3c98b3c82d4, unchanged lock. Transcript artifact 16575861772. Main 48889461456 remains pending behind previous Link 150346938355; review both exact logs, especially second unsafe-file predicate. D2 OPEN; no D3/E runtime until gate. No production changes.

## 17. Metadata audit and targeted diagnosis

See METADATA-AUDIT.md. Local controlled ACL experiment proves a potential VERSION creation defect; actual second Direct failure not yet attributed. Exact fc4897b targeted diagnostic workflow checks actual installation and all fixed-path metadata, independent of full CI. Preserve previous Link and queued full candidate. Do not mark D2 closed or begin D3 runtime until full exact gate PASS.

## 18. Confirmed metadata root cause and recovery correction

48891159781 actual fc4897b diagnostic confirms /opt/trusttunnel/VERSION root:root 0666 from inherited default ACL despite parent 0755. Corrected only newly generated HYTR VERSION via atomic explicit root:root/0644. New ACL test. 48887905644 Link full inherited matrix PASS but D2b SIGKILL recovery FAIL (unnecessary transport restart with old bytes still running); new restore compares active process SHA and restored disk, avoids restart if equal; exact inode already restored not replaced. New unit and actual fixture PID assertions. Actual normal activation still requires verification. 48889461456 preflight TP TCP/443 conflict; Direct/Link pending. Keep all evidence, no D3/E before full D2 PASS. No stable/protected refs/lock/production modifications.

Corrective product SHA a1213b5c480ed803599ea4f900d9ab40b9f622fb. Targeted workflow pins exact source and tests actual Direct and paired D2b only. Full main CI remains mandatory; no production or protected branch changes.

## 19. Actual correction results and convergence

a1213b5 targeted 48891977958 Direct PASS with actual VERSION 0644, no-op/restart/rollback/TLS/user preservation. Paired SIGKILL-before-activation recovery PASS all PIDs and full network, actual activation/rollback FAIL with remote reconnect ~60s after initial listener restart. Added bounded synchronous 150s convergence after actual transport restart only, same role/real network checks; no new daemon, peer action or config change. Verify exact new targeted and full CI. D2 still OPEN; D3/E not started. Prior failures remain evidence.

## 20. Exact convergence correction checkpoint

Product 6db3ce030a0e98aed7bdf87251cc390080b4aebe, candidate head a7a131e96d74060b80c5d221d467e34f44987380 (pinned targeted workflow only). Main 48892794656, targeted 48892794653, focused 48892794627. Prior a1213b5 full focused 48891977924 PASS 22+11 and 11/51/66, installer 69bb6a5a55cd958d979dbd341c1eb3303ccb788973a197859c0482dcdb64894b, target Direct PASS and SIGKILL-before-activation PASS, actual post-restart rollback health FAIL. New bounded 150s real health checks, no repair/peer restart/transport param change. Prior queued full 48891977878 cancelled before execution by newer pending candidate; older running Link preserved. See D2-GATE. Do not start D3/E/B2 until exact full D2 gate PASS. Protected refs and stable unchanged, F physical tests mandatory.

## 21. Gateway convergence and metadata correction

6db3ce0 / a7a131e installer 1db889de3eac05b4f1ab225412cb61280af8420224afd60681942bb4218f2dd0, focused 48892794627 PASS; target Direct PASS. Paired gateway SIGKILL, actual activation 86.93s / rollback 87.87s / upgrade 87.85s PASS; later multi-component staged metadata FAIL, rollback succeeded. Server not reached. Real Linux ACL mask mismatch reproduced; new mode/ACL reconciliation and metadata field diagnostics. Health shell and process identity now share deadline, no protocol changes. Verify new exact CI. D2 OPEN; no D3/E before gate. Preserve prior evidence and F physical tests.

## 22. Exact ACL and deadline correction checkpoint

Product 9f86035c250210041557d97c2faa544d76490b03, candidate head 66258a8b174ecc2892c64cfa0e1119c262516a13. Installer 867c393824905d9a0b7e047f11903d71a7913c4abe5fbb3c9cc315061e8b4b98, unchanged lock. Targeted 48894130345 actual Direct PASS 150368103718, paired 150368104090 pending; focused 48894130358 pending; full 48894130791 queued. Prior 6db3ce0 gateway actual 86.93/87.87/87.85s PASS; later metadata mismatch, server not reached. Mode/ACL reconciliation and deadline checks implemented. Prior full 48892794656 preflight 150367563444 actual TP PASS, prior bind conflict owner unknown; no TP changes. D3 safe historical VERSION migration required but no D3/E before exact gate. See D2-GATE. Protected refs and F unchanged.

## 23. Current focused gate passed

48894130358 job 150368102281 full PASS, 23+15, 11/51/66, installer 867c393824905d9a0b7e047f11903d71a7913c4abe5fbb3c9cc315061e8b4b98 and transcript artifact 16579514859. Targeted actual Direct PASS; exact paired/full still pending. D2 not closed. No further source change without actual test evidence. D3 historical VERSION migration remains required after D2.

## 24. Exact targeted both roles passed

48894130345 complete 2/2 PASS; actual paired 150368104090 gateway 87.86/85.51/87.66/88.35 s and server 14.30/10.31/15.21 s, SIGKILL all PIDs preserved, multi-component ACL/capability successful, only affected primary PIDs changed, disabled gateway preserved, both roles actual update/rollback and full TCP/UDP IPv4/IPv6. Exact installer 867c393824905d9a0b7e047f11903d71a7913c4abe5fbb3c9cc315061e8b4b98, source 66258a8 (runtime 9f86035). Fixed 150 s unchanged. No further D2 investigations/source changes unless full CI reveals actual defect. Full 48894130791 still required; prior 48892794656 Direct and preflight PASS, Link running. Do not start D3/E runtime until exact full acceptance. See D2-GATE for detailed evidence. Protected refs/stable unchanged; physical F pending.

## 25. Full exact gate running; D3 route checklist

Current 48894130791 preflight 150379639241 and Direct 150379813854 PASS, reuse and ARM PASS; Link 150379813781 original matrix running then paired tests and packaging. Previous 48892794656 FAIL known multi-component metadata defect on older source; no new current defect. D3-INTEGRATION.md read-only preparation specifies actual entry points, bootstrap phase/lock, historical VERSION monotonic secure regeneration, old client path and frozen fixture boundaries. D2 runtime unchanged. Do not start D3 runtime until exact current Link+package verified. Owner authorizes D3/E/B2 without additional approval, report only architecture conflict or E; save intermediate evidence in GitHub.

## 26. Full CI failure localized to ingress health deadline

48894130791 exact 66258a8 full 6 PASS, Link 150379813781 FAIL, candidate skipped. Prior inherited matrix and gateway SIGKILL + activation 87.28s / rollback 85.61s / upgrade 87.59s PASS. Multi-component ACL/capability replacement completed; at 23:47:25 new TT connected + sing-box restarted; marker returned 23:47:57 during rollback health, no extra restart. Fixture 30s total nontransport health inadequate for long-lived Gecko clients (pinned sing-quic 30s idle and disabled stateless reset). Exact per-client cause not observable in old logs. CI-only correction uses existing 125s bound only after actual sing-box PID change, stage diagnostics and direct TT SOCKS diagnostic not acceptance; 30s ordinary and 150s transport unchanged, runtime bytes/lock unchanged. Repeat exact full CI; no D3 until package PASS. See D2-GATE.

## 27. Corrective fixture CI checkpoint

9b305f0787c2381cf24fb63704fff30fcfefb364 test source, da5af87cee911a37d9986086f5b710005a7f6a2a exact CI candidate. Full 48942405910 preflight/reuse/ARM PASS, Direct 150530387774 and Link 150530387759 ongoing; targeted 48942405940 paired 150530249070 and Direct 150530249318; focused 48942405947. Product source and lock unchanged, exact prior installer bytes to be bound by current CI. Check actual stage-specific diagnostics and persistent ingress elapsed, verify full package before D2 PASS, then D3/E/B2. Protected refs unchanged. Owner approved D3 checklist. No extra production changes or protocol/150s changes.

## 28. D2 FINAL PASS / start D3

48942405910 8/8 SUCCESS, target 48942405940 2/2, focused 48942405947 SUCCESS. Exact D2 frozen runtime 9f86035c250210041557d97c2faa544d76490b03, actual full candidate da5af87cee911a37d9986086f5b710005a7f6a2a. Installer 867c393824905d9a0b7e047f11903d71a7913c4abe5fbb3c9cc315061e8b4b98, lock unchanged. Candidate 16604472253 archive df1c2b41ae01142e82cce65c4d992e152278b0ed1618e15673fed68c067d7799, exact Direct and Link manifest verification in packaging job 150537883443. All real D2b checks PASS. D2 closed. Start D3 per approved D3-INTEGRATION.md. No further D2 changes absent defect; preserve accepted core invariants and exact evidence. E/B2 only after D3 gate. No protected refs/release/production changes.

## 29. D3A implementation

D2 CLOSED, D3A public unified component commands and narrow authenticated VERSION migration implemented with real filesystem and actual Direct tests; D2 kernel unchanged. Remaining D3 bootstrap and all install/apply/repair routes, historical prior-version/path transition, exact gates. See D3-INTEGRATION.md. No E/B2 before D3 acceptance.

## 30. D3B bootstrap and old path integration

D3A targeted Direct and preflight PASS. D3B uses unified manager for clean install/resume and first pairing; validates absent unit, no foreign unit adoption, all compatible artifacts and same durable journal, existing unit activation preserved. Legacy binary download/update shell paths removed, config-only render verifies approved patched client, Link apply config transaction then unified transport update. New exact fresh Direct/legacy separate tests, default ACL and common transport fixture. Need exact D3B verification and remaining historical prior-version/r1 path migration, complete existing-install/repair/clean pairing and final gate before E/B2. No D2 core edits.

## 31. D3B actual clean-unit diagnosis

D3A target 48945514945 2/2 and focused 48945515073 PASS. D3B initial fbc2a1c installer 5f9ef291…, focused 48946628763 PASS; actual Direct 48946628761 FAIL. Diagnostic 48946893316 job 150544736256 shows systemd not-found omits ExecStart, all other properties present, explicit incomplete unit error. Correct only bootstrap not-found shape, preserve exact loaded-state checks. Retest real fresh/historical Direct and remaining D3C prior-version migration. D2 frozen.


### D3B corrective verification and D3C implementation checkpoint

- Exact D3B corrective runtime `5fbee5e57bdfb2f4aad2e53a692d72b36794cc5b`, installer `01f153094175c8f2bf50837f9ec7ad19f22c7594a2ca86e003ea5b301e1599a5`: focused 48947165473 PASS; targeted Direct job 150545624439 PASS (fresh bootstrap, pinned stable migration, VERSION normalization without PID change, real public CLI and rollback). D3B is not the final D3 candidate.
- D3C `7db7a8e` authenticates historical r1 fixed path from the frozen v0.3.0 checksum and sing-box 1.14.6 from its pinned archive; prior identity only, not a rollback/install authorization. Exact legacy ExecStart token is replaced as a journal member, original r1 retained, daemon-reload only for the unit path transition. `fa7866d` routes historical apply through the manager and protects pending recovery from current self-update rollback. `66c87a9` adds real paired migration fixture with interrupted unit commit, failed activation, successful migration, no-op and historical rollback refusal. `0accfc3` recovers pending journal under global lock before explicit service mutations, without timer/guard recovery. All D2 kernel bytes, lock and approved assets remain frozen.
- D3C real CI and full package are pending, not accepted; clean paired bootstrap and partial lifecycle acceptance must also be verified before closing D3. E/B2 must not start before D3 gate. No production changes.


### D3 actual bootstrap coverage and current gate

D3A full 48945514963 8/8 PASS; corrected D3B targeted 48947165494 2/2 PASS; D3B full preflight/reuse/ARM/Direct PASS, Link running at checkpoint. D3C focused 48948273258 PASS and actual Direct 150549161125 PASS; historical paired migration still running. `492be65` adds both-role real paired clean bootstrap with SIGKILL before the first unit, offline recovery, all-absent resume, active-link/absent-primary state and complete TCP IPv4/IPv6+UDP after startup. `4f9a811` adds real native Direct gateway bootstrap using official client without transport, actual systemd and full synthetic data path. These fixtures use the same embedded manager, no production hooks; the existing frozen network matrix remains. CI job cap 35 min for expanded targeted job only, no runtime health or network deadlines changed. Final D3 gate requires all newly added actual tests, full CI and exact artifact checks; E/B2 not yet started.


### Exact current D3 acceptance run

Runtime/test source `604a095a043ca2c72f3a48da4b77d8a32630d296`; exact workflow candidate `97b1fd4c0fdae3f2542c813ffe313f9915bb18b2`. Added actual absent client shell check and recovery guard before explicit ingress/MTU/public changes. Historical r1 official release digest independently checked against the frozen prior hashes for both architectures; not an approved replacement asset. Full run [48949081372](https://github.com/fLex0id/HyTr/actions/runs/48949081372), targeted [48949081342](https://github.com/fLex0id/HyTr/actions/runs/48949081342), focused [48949081338](https://github.com/fLex0id/HyTr/actions/runs/48949081338). All still nonterminal at checkpoint. D3A full 8/8 PASS; corrected D3B target 2/2 PASS; D3C previous focused and Direct PASS, paired legacy test running. Final D3 acceptance not established; no E/B2 candidate or version bump. Preserve completed D2, wait for actual gate results before accepting. Main `e19754db6668e836804e85883c326455c02c0b97`, B2 `a5785d68d1877790c58e64ae4f176837e2ea73e9`, stable v0.3.6 `62901ee7575712962ccbccc76ca224033038db9c` verified unchanged. No production VPS access or changes.


## D3 historical migration failure analysis — 2026-12-13

Exact previous full run 48949081372 Link job 150555820261, and independent targeted jobs 150549161508, 150550815192, 150551741035 reproduced the same failure. Full Direct/preflight/reuse/ARM PASS, package skipped. No D2 regression: before activation SIGKILL restores exact old generation without restart, full initial network passes. Full Link timeline UTC: 08:31:26 interrupted recovery PASS; 08:31:30 new transport starts, direct TT SOCKS exit=97 and ingress exit=52; peer reconnect 08:32:54 (+84 s), no recovery by 150 s; rollback 08:34:01 old transport starts, r1 PID16121 exits gracefully at 08:34:26, systemd reports Deactivated successfully, peer reconnect 08:35:01 (+60 s). sing-box PID16114 continues logging 127.0.0.1:1080 connection refused until 08:36:31. Other three jobs also show graceful r1 exit about 25 s after restoration, without restart. Old and new transport reconnect, so the persistent failure is absence of local SOCKS, not merely ingress QUIC or transport convergence.

Concrete fixture discrepancy: LinkTransactionFixture.start used Restart=on-failure/1s for all units, but canonical config/systemd/trusttunnel-client.service.in uses Restart=always/3s and WorkingDirectory=TTC_DIR. Existing product lifecycle permits client clean exit on failed initial connection; fixture stranded it until transaction deadline. Original tail of 30 client journal lines lost startup diagnosis, so precise application-side failure before graceful exit is not established by old logs. Fix fixture to use the exact shipped TT restart policy and working directory (not a change to production unit or extra repair loop). Add real state/ExecStart/PID/result/NRestarts/SOCKS listening/config digest snapshots and earlier filtered client journal; retain both fault injection and full TCP/IPv4+IPv6/UDP checks. Correct additional adapter defect: previous verify_running used strict state even during bounded health and treated stopped process as valid, despite saved active state. Now capture records the lifecycle that kernel verified against saved state, health returns false for transient restart or lost activity/enable state, without relaxing strict capture or path/hash checks; no new retries or change of 125/150/30s deadlines. New negative lifecycle test passes. D2 durable kernel unchanged.

Runtime commit 486869d2b72f94137eda53e40e024d23069e52ed, CI 8f7fe5e5094b3ffcb82dffb5b44d54243c17ffbe. Target 49123482278 uses independent runners for same four existing scenarios; full 49123482284, focused 49123482268. Focused/preflight fail only outdated mock call assertion (new observation passes recovery=True; deadline unchanged); correct assertion to reflect required parameter without weakening any behavior. Real migration still running; do not claim root-cause correction verified until actual migration, rollback and interruption pass, exact full CI and package gate. No E/B2 start yet. No protected refs, assets or VPS changes.


### Confirmed migration correction and independent Direct fixture race (2026-12-13)

Targeted migration job [151109854699](https://github.com/fLex0id/HyTr/actions/runs/49123482278/job/151109854699) PASS: initial r1 PID3253 unchanged across interrupted commit; r2 activation recovered in 85.63s (3 native systemd restarts), forced failure restored r1 in 46.73s (1 native restart), final migration recovered in 85.47s (3 native restarts). Same config SHA256 b7a85fff8930a933e8affc96b3a062666d6f9d71c758b72be22522905ded3cde throughout, correct ExecStart and SOCKS_listening=True at each completed phase, exact file/metadata rollback, full TCP IPv4/IPv6+UDP, no-op and unauthorized rollback refusal. Upstream pinned source trusttunnel/src/trusttunnel_client.cpp at 232f151e lines 393-400 and 311-323 proves VPN_SS_DISCONNECTED stops the CLI, which returns 0; historical v0.3.0 src/lib/gateway.sh lines 88-92 already used Restart=always/3s. No production service policy change; fixture now faithfully matches historical and current policy. Corrected runtime adapter refuses lost active state during health. Target clean both-role bootstrap job 151109854568 PASS including absent-unit SIGKILL and partial link, Direct gateway bootstrap 151109854631 PASS, Direct server/legacy VERSION 151109854472 PASS. Focused 49123602872 PASS 23+22/11/51/66, independently reproduced installer a8485eaa50d17caff3e25e2062b01456d20eb73d548527f6c9e1a43cb26b5a74. Full 49123482284 preflight failed stale mock assertion (fixed b818f45). Separate original Direct DNS test job 151109976910: Salamander and none PASS; Gecko initial TCP OK 14:48:17.785, DNS EOF 14:48:17, TT network change 14:48:17.794 triggers system DNS proxy restart and VPN_SS_WAITING_RECOVERY, CONNECTED again 14:48:18.798. The unchanged standalone fixture adds direct-origin host route *after* launching TT and wait_tcp(1080). This is an actual setup-vs-DNS race candidate; no proof that the route was the sole notification source. Move only that fixed synthetic origin address/route setup before starting TT, preserving all DNS assertions, timeouts, later negative cases, no retries, network algorithms and approved bytes. Verify exact full run; no frozen baseline files modified (tests/check_hyt.py is current inherited test source, frozen reference retained in QA branch). No new runtime changes. D3 remains OPEN pending full exact CI and packaging; E/B2 gated.


### Exact final D3 corrective gate checkpoint

All five targeted jobs 49123482278 SUCCESS (Direct metadata, paired clean bootstrap, Direct gateway bootstrap, historical migration, both-role component transaction). Both-role component job 151109854686 confirmed original PIDs on interrupted commit, gateway convergence 87.59/88.28/85.86/86.09s, multi-component update 0.46s after ingress restart, unchanged unaffected transport, disabled primary preserved; server convergence 14.37/10.33/12.27s, exact restored state and full data path. Focused 49123602872 SUCCESS, transcript archive 16679264473 SHA256 93d2bd85d9f18239f93277666eeb486f3e8abb609cd54824afcb371212f4d8f8. Runtime candidate remains 486869d2b72f94137eda53e40e024d23069e52ed, installer a8485eaa50d17caff3e25e2062b01456d20eb73d548527f6c9e1a43cb26b5a74; Git compare proves changes since runtime are only tests/workflow/docs. Current exact full candidate 4012fb09345e371e20ba2bd1bb86410bb8c3b3bb, run [49124349663](https://github.com/fLex0id/HyTr/actions/runs/49124349663) pending behind 49123482284 per non-cancelling concurrency; prior pending run 49123602793 superseded by latest test correction. Verify exact preflight, Direct DNS (static route moved before start), real Link full matrix + all D3 scenarios and package; no further changes absent demonstrated defect. D2 durable kernel, component lock, production TT and sing-box unit templates unchanged vs accepted D2. Verified main e19754db6668e836804e85883c326455c02c0b97, QA 77924975f02eea5e88a47463d306371e52462062, B2 a5785d68d1877790c58e64ae4f176837e2ea73e9, stable tag 62901ee7575712962ccbccc76ca224033038db9c unchanged. D3 OPEN only until full exact gate; E/B2 must follow immediately after D3 PASS, not previously. No new user decisions needed.

## B2 read-only diagnosis during final D3 CI

See [B2-ELF-ANALYSIS.md](B2-ELF-ANALYSIS.md): both ZIPs independently verified, changed RUNPATH and header paths proven, archived Conan source shows UUID build layout vs deterministic restored package layout. Two clean offline restores of identical cache at identical paths planned after D3 PASS. No B2 implementation or acceptance yet.


## D3 FINAL PASS — 2026-12-13

Owner accepts D3 targeted results and authorizes E/B2. Exact runtime 486869d2b72f94137eda53e40e024d23069e52ed; tested full candidate 4012fb09345e371e20ba2bd1bb86410bb8c3b3bb. [Full CI 49124349663](https://github.com/fLex0id/HyTr/actions/runs/49124349663) 8/8 SUCCESS. Installer SHA256 a8485eaa50d17caff3e25e2062b01456d20eb73d548527f6c9e1a43cb26b5a74; unchanged lock 26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53. Direct 151120320777, Link 151120320857, package 151130916110 all PASS. Package independently rebuilt installer and checked both exact tested installer/lock manifests (all OK). [Artifact 16681934607](https://github.com/fLex0id/HyTr/actions/runs/49124349663/artifacts/16681934607) SHA256 ba024939d403cda675732f06e37c7128632bd9cc32a5fe9ac03e5a97bf9ec157, not expired. Direct manifest 16681946197 sha256:d879c2fd99b18c84e3a03d5a197879c9a2ab4a60640d518bf16f23d19e2bd568; Link manifest 16682279071 sha256:0725f30a826589f18435c11a16914454c60e3b6c8b4690cd35dd9d61f1878ec3. Version deliberately still 0.3.6 at D3; E prepares 0.4.0 candidate, not stable release.

Full real migration: SIGKILL before activation, same PIDs PASS; r2 activation 85.15s, forced rejection restored r1 46.85s, final migration 85.08s, unit/metadata/bytes/config/network PASS, no-op and unauthorized historical rollback refusal. Both roles clean absent-unit interruption/resume, partial link with unchanged PID, full IPv4/IPv6 TCP+UDP PASS. Direct DNS UDP+TCP all six variants PASS after fixture setup correction, actual Direct server and gateway bootstrap, public manager/no-op/rollback PASS. Both-role D2b regressions PASS. Target 49123482278 5/5, focused 49123602872 PASS 23 kernel +22 adapter, 11/51/66. No additional product changes required. D3 CLOSED. Freeze accepted runtime and D2 kernel. D3 test evidence is CI synthetic namespaces, not physical public VPS acceptance; F remains mandatory.

Protected refs checked: main e19754db6668e836804e85883c326455c02c0b97, QA 77924975f02eea5e88a47463d306371e52462062, stable v0.3.6 62901ee7575712962ccbccc76ca224033038db9c. B2 starts at a5785d68d1877790c58e64ae4f176837e2ea73e9 in independent engineering branch. Owner explicitly approves two clean offline whole-ELF identical builds per architecture, separate historical comparison, approved binaries unchanged. E final gate includes B2 and new exact candidate. No main/stable/production mutations.

## B2 FINAL / E implementation

B2 49130806303 3/3 PASS, exact recipe a4c80a6, engineering closure a7e57db; independently downloaded and streamed byte-compared both ELF pairs, verified all input/archive hashes. See B2-FINAL.md. D3 CLOSED 434d279. E version 0.4.0 and workflow isolation, failure-closed tests, candidate provenance and F checklist implemented. Exact full CI + independent workflows and artifact verification required before E PASS. No main/stable/QA/production changes.


## E — resumed verification checkpoint, 2026-12-13

E remains OPEN. Exact tested source `b05bf28d03416eb036f45325df8055d52e752dda`; main run [49133750734](https://github.com/fLex0id/HyTr/actions/runs/49133750734), attempt 1. Live observation: 6 completed SUCCESS (preflight, three immutable reuse jobs, ARM smoke, Direct 151142799430), Link 151142799486 in progress at real paired integration; D2b/D3 scenarios and package still pending. No failed jobs observed; no rerun, timeout adjustment or product change. Additional runs 49133750753 (1/1), 49133750772 (11/11), 49133750758 (2/2) SUCCESS. Rechecked D3 49124349663 8/8 and B2 49130806303 3/3 SUCCESS.

Actual downloaded ZIP 16685220231 (Direct tested manifest) SHA256 ced69535ba5db12595ab8bb70a2a862ae1ffd49bccbc13ea90b0f91129f1b4fa matches Actions digest. Both files read locally: tested installer SHA256 7af378f2dda2f948cc04aa81ba4c5d2d4af84ca52dda96593b09c8ef8b6b59c4; lock 26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53. Link manifest and final archive not yet available.

Downloaded and independently hashed all three current immutable-reuse ZIPs and checked archive CRCs and four binary members against the approved registry AND published release asset digests:
- 16684084148 x86_64 r2 ZIP e18335707f0edd482f42ca46d995734cff6cd99f800906558cf061ed9def8d6e; ELF 490b9208dbee3f193ca7f6b20463ea071a555c1d5cdfc68189ad8eae4033a826 PASS.
- 16684427624 aarch64 r2 ZIP 6917a5ca76e8f69edaea7adad29adc26b038df1db9a710a08f18b1bfba66ff4c; ELF 042758d28e10a19436e16132c15cd35795ecff0010a08d449d2ad4c0c242f5a0 PASS.
- 16684277722 q2048 ZIP 3fb8d50b7ec873cc94d1040a6562af5f5b78ed3ab9c7e199a13ed304c824e85d; amd64 ELF 8e525e23ef6edbb94a282577f9f00025e0b52c1daadbdbf9d207bfaa8acb128e and arm64 ELF c484b682f3b1cc88241b30247ade4026a5431cf6f5d4644d7cc3200d6d36a045 PASS. Support file digests match registry. These are approved historical assets, not the new offline B2 ELF. Final archive must still be checked in full after packaging.

Compare 434d279..b05bf28: one commit, no changes to lock (same blob 735079dab62ded8b160acd14d711307e791386ff), runtime implementation or network configuration; version, engineering reconstruction, tests, workflows, docs changed. Stable v0.3.6 tag 62901ee7575712962ccbccc76ca224033038db9c and release installer/uninstaller digests match recorded baseline; main e19754db6668e836804e85883c326455c02c0b97, QA 77924975f02eea5e88a47463d306371e52462062, engineering B2 a7e57db97f0b96329b55574881aa61dfeb2b11e2 confirmed. No modifications to those refs, releases, or VPS. Local git network DNS unavailable; authenticated GitHub connector can read repository and download actual Actions ZIPs. Standalone independent rebuild still required; CI package checks exact rebuilt installer against both manifests.

B2 archives 16682734848 (365966360 bytes) and 16683494549 (364384802 bytes) confirmed available with previously documented digests; expire 2027-03-13 15:56:12 UTC. No permanent approved external backup destination confirmed. Owner must preserve both full ZIPs outside Git before expiry; previous byte verification documented in B2-FINAL.md. No historical identity claim or approval of new ELF.

Next gate: check exact run 49133750734, not this docs-only checkpoint SHA. If 8/8 PASS, download final candidate and Link ZIP, hash actual archive and all members, verify provenance/lock/both manifests/approved bytes, prove canonical rebuild, then finalize E-GATE and F inputs. If a job fails, diagnose its actual logs first. F and G not authorized. This checkpoint touches documentation only and is excluded by candidate workflow push path filters.

## E FINAL PASS — 2026-12-13

Exact source b05bf28d03416eb036f45325df8055d52e752dda, CI 49133750734 8/8, package job 151153348610. Final ZIP 16685658769 SHA256 748d4faf865d30b512c83a4636168118b2b980bec926d7a685e2b72dfb180c10; installer 7af378f2dda2f948cc04aa81ba4c5d2d4af84ca52dda96593b09c8ef8b6b59c4; lock 26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53. Actual downloaded ZIP and both manifests, 28 files/27 provenance hashes/7 internal manifests, 4 approved ELF, support materials, embedded lock, exact Git tree blobs and version CLI all PASS. Four distinct CI canonical builds identical; local clone DNS blocked, F independent rebuild remains mandatory. See [E-GATE.md](E-GATE.md) and [F-ACCEPTANCE.md](F-ACCEPTANCE.md). Main/stable/QA/B2 unchanged; no code change or rerun. B2/ E archive preservation required before 2027-03-13; no permanent final B2 backup verified. E CLOSED, development task complete. F/G NOT STARTED, wait for separate owner assignment (no background work).

## F integration — 2026-12-14

Owner accepted independent technical F report at 64af4113ff5674d600d26a59239b0d30653277d7. Report copied byte-for-byte, two approved runtime blobs integrated in separate commits 09a9cf502adcb413bc2e0590076b1e26e46b8928 and 78089d5fedcb4e07b2e2e04903b1ccab5cda567a. Limited completion regression: all three modes, selected executable only, wrong executable, missing state; eight exact MTU captures derived from a disposable reference copy, 58 unchanged, strict UTF-8. Frozen 0.3.6 reference unmodified. One branch fast-forward triggers full CI and menu workflow for final integrated revision. Corrected candidate gate OPEN until full CI, exact manifests and ZIP validation. F report's deferred-to-owner scenarios remain untested here. Future suggestions preserved in report only. No main/stable/QA changes or VPS access. G not started.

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
