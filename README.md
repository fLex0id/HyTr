# HYTR — Hysteria2 & TrustTunnel Gateway

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![CI](https://github.com/fLex0id/HyTr/actions/workflows/hytr-alpha.yml/badge.svg?branch=main)](https://github.com/fLex0id/HyTr/actions/workflows/hytr-alpha.yml)

HYTR — автономный установщик сетевого шлюза для двух собственных VPS. Hysteria2, TrustTunnel и sing-box; прямой или межсерверный транспорт, независимый выбор IPv4/IPv6, раздельная маршрутизация и совместимость с Teleport/Traefik.

**Версия исходников: 0.4.0.** [Стабильный релиз](https://github.com/fLex0id/HyTr/releases/latest) · [Инженерная проверка](docs/VALIDATION.md) · [План развития](docs/ROADMAP.md).

## Возможности

- Три режима: Direct TrustTunnel, Reverse Link, Direct Link.
- IPv4-only, IPv6-only и Dual Stack на входе; независимое семейство внешнего межсерверного транспорта.
- Раздельное управление клиентским и межсерверным Hysteria2, port hopping, штатный экспорт профилей.
- Управление пользователями, DNS, правилами маршрутизации и TLS.
- Опциональный выделенный исходящий адрес на VPS-2.
- Единый реестр утверждённых компонентов, проверка SHA256/GPG и транзакционные обновления с восстановлением.
- Модульные исходники и воспроизводимый standalone-установщик; компилятор на VPS не требуется.

## Архитектура

```text
Клиент → Hysteria2 → sing-box (VPS-1) → прямой выход
                          │
                    TrustTunnelClient
                          │
             Direct TT или приватный WG-канал
                   поверх Hysteria2
                          │
                 TrustTunnel (VPS-2) → Интернет
```

В link-режимах приватная сеть WireGuard 10.77.0.0/30 используется для межсерверной связности; TrustTunnel по умолчанию не выставляется публично. Direct TT не требует этого дополнительного транспорта.

## Требования

Два выделенных VPS на Debian/Ubuntu или Rocky Linux с systemd; x86_64 или aarch64; root, доступ к консоли восстановления, корректные DNS-имена и TLS. Не устанавливать поверх чужих TT/HYT/RP или sing-box. Предварительная установка Teleport/Traefik через [tp.sh](https://github.com/fLex0id/teleport) поддерживается. Перед изменением рабочей пары сохраните конфигурации и доступ к консоли.

| Назначение | Порт по умолчанию / условия |
|---|---|
| HTTPS TP/Traefik | TCP/443 |
| Hysteria2, вход клиентов | UDP/443, при занятости — другой свободный порт, обычно 4433 |
| Межсерверный Hysteria2 | UDP/443 либо иной свободный порт |
| TrustTunnel | TCP+UDP/8443 либо иной допустимый порт |

На одном узле вход клиентов и межсерверный UDP-слушатель используют разные порты. Не занимайте UDP/443 через HTTP/3 Traefik одновременно с Hysteria2. TCP/80 нужен только при использовании HTTP-01.

## Установка

На обоих VPS, от root. Скачайте стабильный установщик и его контрольную сумму, затем запустите мастер:

```bash
curl -4fLO https://github.com/fLex0id/HyTr/releases/latest/download/hytr.sh && curl -4fLO https://github.com/fLex0id/HyTr/releases/latest/download/hytr.sh.sha256 && sha256sum -c hytr.sh.sha256 && bash hytr.sh install
```

Для установки строго версии 0.4.0 замените `latest/download` на `download/v0.4.0`.

| Режим | Первый VPS | Второй VPS | Завершение |
|---|---|---|---|
| 1 — Direct TrustTunnel | VPS-2: пункт 1, сервер | VPS-1: пункт 1, шлюз; ключ TT | Проверить клиент |
| 2 — Reverse Link | VPS-1: пункт 2; код сопряжения | VPS-2: пункт 4; код, TrustTunnel и ключ | VPS-1: `hytr install`, ввести ключ |
| 3 — Direct Link | VPS-2: пункт 3, код и TrustTunnel | VPS-1: пункт 4, код и ключ | Проверить клиент |

Пункт 4 — только для второго узла link-пары. Код H2/H6 и ключ `ttgw:` различны и конфиденциальны. Не публикуйте секреты, QR и необработанные журналы. Смена архитектурного режима действующей пары не является автоматической миграцией.

## Управление

| Команда | Назначение |
|---|---|
| `hytr` / `hytr version` | Меню / версия |
| `hytr status` / `hytr doctor` | Состояние / диагностика |
| `hytr logs` / `hytr logs install` | Рабочий / установочный журнал |
| `hytr list` / `hytr show ИМЯ` | Клиенты VPS-1 |
| `hytr users` / `hytr key ИМЯ` | Пользователи и ключи VPS-2 |
| `hytr ingress status` | Семейство клиентского входа |
| `hytr transport status` | Межсерверная связь |
| `hytr transport code` | Код сопряжения на слушателе |
| `hytr cert status` | TLS |
| `hytr perf` / `hytr speedtest` | Сетевые параметры / проверка загрузки |
| `hytr update` | Обновление самого HYTR из стабильного релиза |
| `hytr components status` / `check` / `verify` | Инспекция утверждённых компонентов |
| `hytr components update [NAME]` | Транзакционное обновление |
| `hytr components rollback` | Откат только на авторизованное поколение |

Не используйте удаление как способ штатного обновления. Переходы с опубликованных 0.2.8, 0.3.5 и 0.3.6 проверены в независимой лаборатории. На конкретном VPS необходимы резервная копия и проверка после обновления.

### IPv4/IPv6 и маршрутизация

На шлюзе `hytr ingress dual|ipv4|ipv6` меняет семейство входа независимо от межсерверного транспорта. `hytr show ИМЯ auto|ipv4|ipv6` экспортирует соответствующий профиль при наличии адреса. A/AAAA должны указывать на доступные адреса шлюза. Внутренний WG остаётся IPv4.

`hytr dns remote` и `hytr dns direct` задают независимые DNS-политики шлюза; `hytr dns` на сервере — DNS нативного приложения. Правила маршрутизации доступны через меню; `hytr ru explain example.org` объясняет выбор политики. `hytr egress status` и `hytr egress menu` на VPS-2 управляют отдельным выходным адресом, если он предусмотрен конфигурацией. Не выбирайте адрес административного доступа или инфраструктурного домена для выделенного выхода; при недоступности выбранного IP применяется блокировка, а не неявная смена адреса.

### Teleport и Traefik

Лабораторно подтверждена связка TP 2.3.3, Teleport 19.0.3 и Traefik 3.8.1. HYTR использует штатный экспорт PEM и существующие механизмы синхронизации, не требует отключения Teleport или включения OpenSSH для сопряжения. TCP/443 Traefik и UDP/443 Hysteria2 независимы. При общей HTTPS-инфраструктуре маршруты Teleport сохраняются, маршрут HYTR обслуживает собственный сайт. Публичный ACME и реальные публичные адреса требуют эксплуатационной проверки.

## Удаление

```bash
curl -4fLO https://github.com/fLex0id/HyTr/releases/latest/download/hytr-uninstall.sh && curl -4fLO https://github.com/fLex0id/HyTr/releases/latest/download/hytr-uninstall.sh.sha256 && sha256sum -c hytr-uninstall.sh.sha256 && bash hytr-uninstall.sh
```

`bash hytr-uninstall.sh --check` — предварительный просмотр. Интерактивное удаление сохраняет закрытую резервную копию по выбору пользователя; чужие службы и сертификаты не удаляются. Архивы могут содержать секреты.

## Утверждённые компоненты

| Компонент | Версия |
|---|---|
| sing-box | 1.14.8 |
| TrustTunnel Server | 1.3.1 |
| Официальный TrustTunnelClient (Direct) | 1.3.0 |
| HYTR TrustTunnelClient (Link) | 1.3.0-r2 |
| Hysteria2 (межсерверный) | 2.14.0-q2048-r1 |

Источники и SHA256 закреплены в [components.lock.json](components.lock.json). Установка и обновление используют только утверждённые компоненты. Не заменяйте их произвольными latest-версиями. Исторические бинарники r2 остаются утверждёнными; новые ELF этапа B2 не предназначены для подмены.

## Разработка и качество

```bash
python3 build/component_registry.py check
python3 hytr/build.py
bash -n dist/hytr.sh
```

- [Канонические исходники](src/hytr/) и [модули сборки](hytr/).
- [Шаблоны конфигураций](config/), [реестр и исходные материалы компонентов](components/).
- [Тесты](tests/) и [CI](.github/workflows/).
- [Итоговая верификация 0.4.0](docs/VALIDATION.md), [отчёт Codex](docs/validation/0.4.0/F-REPORT.md), [план развития](docs/ROADMAP.md).

Исправленный кандидат прошёл [полный CI 8/8](https://github.com/fLex0id/HyTr/actions/runs/49223838870), независимые испытания трёх режимов и успешный Reverse Link на реальных VPS владельца. Отсутствие регрессии подтверждено только в испытанном диапазоне нагрузки; другие внешние сценарии не объявляются проверенными автоматически.

## Лицензия

[MIT](LICENSE). Сторонние компоненты распространяются на условиях их собственных лицензий.
