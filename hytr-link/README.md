# HYTR-Link stage 2 — недопущенный к эксплуатации кандидат MVP

Независимый Go module. Норматив: [спецификация](../docs/HYTR-LINK-STAGE1.md)
(принятая ревизия eb8d0b76ad0e0d86c755590bec063737c78cd629).
Статус/известные пробелы: [отчёт этапа 2](../docs/HYTR-LINK-STAGE2.md).
Не устанавливать на рабочие HYTR/VPS. Нет переключателя стабильного HYTR,
HTTP/2, дополнительного транспорта, релиза или автоматического перехода на
стабильный каскад. Не создавать ручную фиктивную guard receipt.

## Сборка

Необходим именно Go 1.27.5. Официальный архив Linux AMD64:
https://go.dev/dl/go1.27.5.linux-amd64.tar.gz
SHA-256 `174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91`.
В каталоге hytr-link:

```sh
export GOTOOLCHAIN=local
go version
go mod download
go mod verify
go vet ./...
go test -race -count=1 ./...
CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o hytr-link-amd64 ./cmd/hytr-link
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -o hytr-link-arm64 ./cmd/hytr-link
./hytr-link-amd64 version
go version -m ./hytr-link-amd64
```

Race detector требует native AMD64 и C compiler. В рабочем Git checkout
оставить VCS stamp. Для scratch копии без Git допустим `-buildvcs=false` и
отдельный source manifest. Проверки без передачи пользовательских данных через
ядро: wire, очередь/reassembly, SOCKS rejection, pinned QUIC standalone.
`lab/guard_smoke.sh` — ограниченная негативная проверка в disposable runner,
не полный P1. Требует root только для создания двух namespaces; сам процесс
Link работает без root. Не запускать на VPS владельца.

## Роли и конфигурация

Gateway слушает numeric UDP underlay; Exit устанавливает соединение обратно.
Одинаковый бинарник. Gateway предоставляет исключительно SOCKS5/RFC1929 на
127.0.0.1. Exit разрешает origin и открывает literal numeric sockets согласно
принятой политике. PHM через Unix IPC, если включён на обоих узлах.

Команды:
- `version` — версия/wire/Go/quic-go;
- `keygen --role gateway --out <new-root-staging-directory>` — создать пару и leaf;
- `keygen --role exit --pair-id <gateway-pair-id> --out <new-root-staging-directory>`;
- `check-config --config /etc/hytr-link-v1/config.json` — offline;
- `run --config /etc/hytr-link-v1/config.json` — непривилегированный service UID,
  только с корректной root-managed receipt;
- `status` — локальный root-only IPC.

Private keys не копировать между узлами. Обменять только публичные сертификаты и
сверенные SHA-256 по уже доверенному каналу, установить root:role 0640 secrets,
root:role 0750 каталоги. SOCKS-пароль: ровно 43 байта base64url от 32 случайных
байтов, без newline, username hytr-link. 
Пример **структуры**, значения адресов лабораторные, pin/secret/manifest не
сгенерированы; placeholders намеренно не проходят preflight.

Gateway:

```json
{
  "config_version": 1,
  "role": "gateway",
  "pair_id": "<32 lowercase hex>",
  "transport": "quic",
  "local_underlay": {"ip": "198.18.0.1", "port": 24443},
  "peer_source_cidrs": ["198.18.0.2/32"],
  "cert_file": "/etc/hytr-link-v1/secrets/cert.pem",
  "key_file": "/etc/hytr-link-v1/secrets/key.pem",
  "peer_cert_files": ["/etc/hytr-link-v1/peer/exit.pem"],
  "phm_enabled": false,
  "socks_port": 1080,
  "relay_first": 20000,
  "relay_last": 21023,
  "socks_secret_file": "/etc/hytr-link-v1/secrets/socks",
  "policy_generation": "<64 lowercase hex>"
}
```

Exit:

```json
{
  "config_version": 1,
  "role": "exit",
  "pair_id": "<same 32 lowercase hex>",
  "transport": "quic",
  "local_underlay": {"ip": "198.18.0.2", "port": 24443},
  "peer_endpoint": {"ip": "198.18.0.1", "port": 24443},
  "cert_file": "/etc/hytr-link-v1/secrets/cert.pem",
  "key_file": "/etc/hytr-link-v1/secrets/key.pem",
  "peer_cert_files": ["/etc/hytr-link-v1/peer/gateway.pem"],
  "phm_enabled": false,
  "egress_ip": "198.19.0.2",
  "ipv6_egress": false,
  "deny_cidrs": [],
  "infra_ips": [],
  "resolver_ips": ["198.19.0.53"],
  "dns_first": 22000,
  "dns_last": 22255,
  "policy_generation": "<64 lowercase hex>"
}
```

Зарезервированные порты и уникальные role/sing-box UIDs заранее проверяет
независимый root manager. Lab candidate `lab/guard.py render` формирует scoped
таблицу, `manifest` вычисляет digest в фактическом namespace с resolver files,
`apply` отказывается работать вне нового named hytr-link-lab-* и отдельного
mount-private /run либо при существующих правилах/слушателях. После независимой
проверки живых правил сохраняет root-owned receipt; Go сверяет UID, inode
namespace, exact config SHA и policy generation. Не считать этот helper
готовым migration manager: полноценный P1, SELinux, реальные чужие правила/NAT,
policy generation orchestration и фактические sing-box/PHM не приняты. В
дисп limitations, если guard не доказан, не запускать передачу через core.

После P1 в отдельном стенде с официальным sing-box 1.14.12, его существующими
списками/DNS/маршрутизацией и test-in, применить SOCKS outbound по §4.1.
Никакой direct fallback. Для отмены — остановить оба Link-процесса и удалить
только контролируемый disposable fixture; стабильные конфиги/службы не менялись.

## Лицензии

Собственный код MIT; сохранены license/patent notices реальных compiled
dependencies: quic-go MIT, Go runtime и golang.org/x/{crypto,net,sys} BSD-style.
Runtime module graph отличается от test/tool graph. До release — повторная
проверка фактических бинарников и полный SBOM.
