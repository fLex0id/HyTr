# HYTR 0.4.0 — доказательная база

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

## Контрольная точка 0.4.1

База: main 89b20a8dd2cf43eb8ddb3fdbaa12db36c7b5b1d7, stable v0.4.0. Утверждённый lock не меняется. R01/R08/R09 находятся в разработке на feature/hytr-0.4.1. Добавлены целевые проверки; результаты не объявляются PASS до фактического завершения. Реальный Proxmox/Teleport, удаление обеих ролей, восстановление принадлежащих HYTR сетевых изменений и визуальная проверка тем остаются обязательными воротами. Не публиковать до их подтверждения.

### 0.4.1: corrective R08

Both direct integration runs reached all three successful read-only removal plans and failed at the first PTY assertion. A local Bash reproduction demonstrated that `declare -f` serializes heredoc followed by `||` into invalid shell syntax. The canonical module now runs from its original file (or the private temporary copy written by the installer), without function serialization. The previous renderer version gate is replaced with reuse of the current downloaded/installed renderer; incomplete removal retains role and ownership metadata. No release authorization until actual integration and TP admission are confirmed.

R09 visual review: exact v2 renderer excerpt (verified matching content fingerprint) rendered locally in Chromium at 1280 and 390 CSS pixels in light/dark mode. All 18 HTML pages checked for horizontal overflow; all three homepage layouts reviewed visually. Browser network navigation was blocked by the local sandbox, so the exact CSS was inlined for this presentation-only review. Native file/link and migration unit tests remain the separate check. Added an actual Teleport/Traefik fixture to the direct removal test: new authenticated SSH connections on both sides of each removal, with independent route/rule/nft preservation. Results are not assumed until CI passes.

The corrective revision records the immediately preceding UDP runtime values in one boot-local, root-only file, mirroring the existing BBR policy. It restores only values still equal to those applied by HYTR. Historical or externally modified values are not guessed. The downloaded installer retains a private copy of its own renderer for removal even if the historical installed command is missing. Raw standalone removal with no available renderer still preserves uncertain historical website/nginx data and returns a partial result rather than guessing.
