# HYTR — доказательная база

## Историческая приёмка 0.4.0

14 декабря 2026 г. Владелец сообщил об успешной эксплуатации исправленного Reverse Link на реальных VPS и дал отдельное разрешение на стабильную публикацию. Другие отложенные эксплуатационные сценарии не объявляются PASS.

| Проверка | Результат |
|---|---|
| Исправленный source | `cd517446cee0126028d2b56e6b30a5fff68d0144` |
| [Полный CI](https://github.com/fLex0id/HyTr/actions/runs/49223838870) | 8/8 PASS |
| [PTY CI](https://github.com/fLex0id/HyTr/actions/runs/49223838969) | 66/66, 58 неизменных + 8 согласованных |
| [Артефакт 16723616813](https://github.com/fLex0id/HyTr/actions/runs/49223838870/artifacts/16723616813) | проверен по фактическим байтам |
| SHA256 ZIP | `6064640247f15b47a75e2250de62847ca93ba82db64b42dca29c9e0a2ca4c9dc` |
| SHA256 hytr.sh | `5f3a167289bd4917d055bb398901ad1f10cbb564cc7264cd57419d240d55248e` |
| SHA256 hytr-uninstall.sh | `13860f1a902281c883b65d712fa2cfb1026bd7c175897c8c316488da83a391c5` |
| SHA256 lock | `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53` |

- [E-GATE](validation/0.4.0/E-GATE.md): окончательный проверенный кандидат.
- [F-REPORT](validation/0.4.0/F-REPORT.md): исходный независимый отчёт, оба исправления интегрированы.
- [F-ACCEPTANCE](validation/0.4.0/F-ACCEPTANCE.md): историческая программа, уточнённая владельцем.
- [OWNER-ACCEPTANCE](validation/0.4.0/OWNER-ACCEPTANCE.md): фактически выполненная владельцем приёмка и разрешение G.
- [B2-FINAL](validation/0.4.0/B2-FINAL.md), [QA-BASELINE](validation/0.4.0/QA-BASELINE-0.3.6.md).
- [Архитектура](validation/0.4.0/C-ARCHITECTURE.md).
- [Полный исторический журнал A–F+](https://github.com/fLex0id/HyTr/tree/d907ebe7cd160e8c513544f34f05ecea2c9f8a05/docs/validation/0.4.0), [исходный план](https://github.com/fLex0id/HyTr/blob/d907ebe7cd160e8c513544f34f05ecea2c9f8a05/docs/HYTR-0.4.0-MODERNIZATION.md), [валидация 0.2.3/0.3.1](https://github.com/fLex0id/HyTr/blob/d907ebe7cd160e8c513544f34f05ecea2c9f8a05/docs/VALIDATION.md).

Архивные документы сохраняются по неизменяемому SHA, а не в виде устаревших инструкций в текущем дереве. Оригинальные QA/B2 ветки, эталоны, F-REPORT и утверждённый lock не изменяются. Стабильная публикация выполняется штатным workflow после зелёного CI main. Статус фактического релиза: [Releases](https://github.com/fLex0id/HyTr/releases/latest), [Actions](https://github.com/fLex0id/HyTr/actions). Эта запись не подменяет факт успешной публикации. Архивы финального E/F+ и B2 следует сохранить вне Git до окончания хранения в марте 2027 г.

## Приёмка 0.4.1

Контрольная ревизия: `7d8a2b17c704548caba55d136387c8b6bab68eb0`. Владелец принял R01, R08, R09, заморозил функциональность и разрешил публикацию после закрытия критериев. Повторная независимая приёмка Codex не требуется.

| Проверка | Результат |
|---|---|
| [Контрольный CI](https://github.com/fLex0id/HyTr/actions/runs/49385188416) | 8/8 PASS |
| [Контроль меню](https://github.com/fLex0id/HyTr/actions/runs/49385188419) | PASS |
| [Integration Direct](https://github.com/fLex0id/HyTr/actions/runs/49385188416/job/151997096032) | TCP/UDP/DNS, IPv4/IPv6, обе роли, удаление, повторная установка VPS-2, чистый D3 bootstrap VPS-1 — PASS |
| [Integration Link](https://github.com/fLex0id/HyTr/actions/runs/49385188416/job/151997095986) | Direct/Reverse Link, реальный transport, компоненты, прерывание/продолжение, миграция, no-op — PASS |
| R08 административный доступ | Teleport 19.0.3 + Traefik 3.8.1, новые аутентифицированные SSH-сеансы до/после удаления — PASS |
| R08 независимые ресурсы | Сторонний маршрут, policy rule, nft table, systemd-служба, регистрация/хук/PEM и маршрут TP — PASS |
| R08 сертификатный API | Реальный tp-gateway-cert unregister, оба потребителя HYTR — PASS |
| R09 | Три темы, 18 HTML-страниц, Chromium 1280/390 px, light/dark; проверка локального HTML/CSS (без сетевой навигации); отдельные unit-тесты и фактический HTTPS сервер — PASS |
| [Артефакт кандидата](https://github.com/fLex0id/HyTr/actions/runs/49385188416/artifacts/16808088169) | ZIP SHA256 `457bb558b488df5c37cc6dc636dd4b267de7c582c3bc96eeb56d19a8454bcd76` |
| SHA256 проверенного установщика | `bad8f080745544cecffadfc0ae2bccc0110d6dbf22b24c8745c4ec8b12af68ae` |
| SHA256 lock | `26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53` |

Предыдущий DNS EOF в 49371473847 не воспроизвёлся при повторе Direct на той же ревизии (затем остановка на старом CA), и все шесть сетевых сценариев 49385188416 прошли. DNS-код не изменён. Исправление PTY: канонический деинсталлятор выполняется из собственного файла, а не через сериализацию declare -f. Исправление CA — только тестовое, без отключения TLS. Отдельная целевая native проверка очистки firewalld/UFW добавлена в существующий preflight, поскольку штатный firewall-тест не проверял блок удаления. [Контрольный CI 49393423977](https://github.com/fLex0id/HyTr/actions/runs/49393423977) — 8/8 PASS; [preflight](https://github.com/fLex0id/HyTr/actions/runs/49393423977/job/152045823487): PASS R08 native firewalld и PASS R08 native UFW, независимые ресурсы и TP сохранены. [Меню 49393424102](https://github.com/fLex0id/HyTr/actions/runs/49393424102) — PASS.

Ограничения: лабораторные испытания на одноразовых GitHub runner с реальными бинарниками и systemd; действующие VPS владельца не изменялись. Публичный ACME и реальные внешние сценарии не объявляются PASS. Исторические UDP sysctl, общие DNS, hosts, swap и другие параметры без исходных данных не угадываются; чужие изменения сохраняются. Для неизвестных исторических сайтов/nginx может понадобиться актуальный установщик или ручная проверка; частичное удаление возвращает 3 с сохранением метаданных. Публикация — только существующим workflow после зелёного main, фактическое состояние и SHA256 — на странице Releases.

## 0.4.2 — разработка

База стабильная v0.4.1, `6ce14affdc104aa15f3e9bd27e7cfb891737a106`. Изменения ограничены начальным меню, выделенным IPv4 входа и defaults новых установок. Проверки кандидата — существующий CI и целевые проверки изменённых контрактов. Независимые DNS leak, TP и три лабораторные VM находятся вне полномочий разработчика. Не публиковать до отдельного разрешения.
