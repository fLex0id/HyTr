# Данные диагностики HYTR 0.4.7

[Отчёт и рекомендации](../HYTR-047-UDP-2026-12-31.md).

| Файл | Содержание |
| --- | --- |
| [raw.tar.gz](raw.tar.gz) | Исходные данные измерений и проверки восстановления |
| [measurements.csv](measurements.csv) | Все сквозные позиции, потери, скорость, jitter и задержки |
| [sockets.csv](sockets.csv) | PID, FD, inode, локальная и удалённая стороны, буфер, пиковая очередь и счётчики потерь |
| [derived.json](derived.json) | Результаты, CPU, RSS, RAM, дельты UDP/IP, фрагментация и транспорт |
| [summarize.py](summarize.py) | Расчёт таблиц из каталога `raw` |
| [SHA256SUMS](SHA256SUMS) | Контрольные суммы файлов |

В архиве `raw/direct-*` — прямые тесты, `aa-*` и `baseline-*` — исходный HTTP/2, `gate-h*` — проверки транспорта с заголовками пакетов, `ab-*` — шесть штатных пар, `mtu-gate-*` и `mtu-p*` — опыт с MTU. `window.json` и `cleanup-verification.json` задают начало и конец измерения. `production-before.json` и `production-after.json` содержат сравнимые сведения о рабочих службах. `provenance.txt` и `test-versions-*` фиксируют сборки и контрольные суммы. Диагностические IPv6-адреса ULA, IPv4-адреса тестовых пространств и эфемерные номера портов сохранены. В данных iperf3 значения TX и RX выражены в бит/с, в сводных файлах — в десятичных Мбит/с.

```bash
sha256sum -c SHA256SUMS
tar -xzf raw.tar.gz
python3 summarize.py raw recalculated
```
