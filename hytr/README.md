# HYTR 0.4.2 — кандидат

Автономный сетевой шлюз для двух VPS. Полное актуальное руководство, режимы, команды, требования и описание структуры: [README проекта](https://github.com/fLex0id/HyTr#readme).

Исправленный кандидат: source `cd517446cee0126028d2b56e6b30a5fff68d0144`; [CI 8/8](https://github.com/fLex0id/HyTr/actions/runs/49223838870), [независимый отчёт](https://github.com/fLex0id/HyTr/blob/64af4113ff5674d600d26a59239b0d30653277d7/docs/validation/0.4.0/F-REPORT.md). Владелец успешно проверил Reverse Link на реальных VPS и разрешил стабильную публикацию. Проверки других публичных сценариев и предельной производительности остаются отдельными.

Установка (root): скачать `hytr.sh` и `hytr.sh.sha256` из [релиза](https://github.com/fLex0id/HyTr/releases/latest), выполнить `sha256sum -c hytr.sh.sha256 && bash hytr.sh install`. Управление: `hytr`. Удаление: `bash hytr-uninstall.sh` после проверки его SHA256. При обновлении существующей пары использовать `hytr update`, не деинсталлятор.

Исходники собираются `python3 hytr/build.py`; установщик не требует сборки на VPS. Утверждённые компоненты определены lock-файлом. Подробности и планы: [VALIDATION](https://github.com/fLex0id/HyTr/blob/main/docs/VALIDATION.md), [ROADMAP](https://github.com/fLex0id/HyTr/blob/main/docs/ROADMAP.md).

Изменения кандидата и порядок нового меню: [README](../README.md). Стабильная версия 0.4.1 до отдельного разрешения на выпуск.
