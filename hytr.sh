#!/usr/bin/env bash
# hytr: standalone Hysteria2 + TrustTunnel
set -uo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
umask 022
SELF_VERSION=0.4.0
HYTR_TTC_HASH_X86_64=490b9208dbee3f193ca7f6b20463ea071a555c1d5cdfc68189ad8eae4033a826
HYTR_TTC_HASH_AARCH64=042758d28e10a19436e16132c15cd35795ecff0010a08d449d2ad4c0c242f5a0
HYTR_RELEASE_REPO=fLex0id/hytr
HYTR_HY_HASH_AMD64=8e525e23ef6edbb94a282577f9f00025e0b52c1daadbdbf9d207bfaa8acb128e
HYTR_HY_HASH_ARM64=c484b682f3b1cc88241b30247ade4026a5431cf6f5d4644d7cc3200d6d36a045
PY_SHA=b475f4fc3dff2560
# shellcheck shell=bash
# ── Единый интерфейс: сообщения, шаги, вопросы, меню, карточки ─────────────────

# UTF-8 нужен для рамок и ровных колонок с кириллицей
[[ $(locale charmap 2>/dev/null) == UTF-8 ]] || export LC_ALL=C.UTF-8 2>/dev/null || true

if [[ -t 1 && -z ${NO_COLOR:-} && ${TERM:-dumb} != dumb ]]; then
  c_acc=$'\e[38;5;39m'; c_ok=$'\e[38;5;42m'; c_warn=$'\e[38;5;214m'; c_err=$'\e[38;5;203m'
  c_dim=$'\e[38;5;245m'; c_b=$'\e[1m'; c_0=$'\e[0m'
else
  c_acc=; c_ok=; c_warn=; c_err=; c_dim=; c_b=; c_0=
fi
UI_TTY=0; [[ -t 0 && -t 1 ]] && UI_TTY=1
LOG=${LOG:-/dev/null}

ok()   { printf '  %s✓%s %s\n' "$c_ok" "$c_0" "$*"; }
log()  { ok "$@"; }
note() { printf '  %s%s%s\n' "$c_dim" "$*" "$c_0"; }
warn() { printf '  %s!%s %s\n' "$c_warn" "$c_0" "$*" >&2; }
err()  { printf '  %s✗%s %s\n' "$c_err" "$c_0" "$*" >&2; }
hytr_original_die()  { printf '\n' >&2; err "$*"; printf '\n' >&2; exit 1; }

trim() { local s=$*; s=${s#"${s%%[![:space:]]*}"}; s=${s%"${s##*[![:space:]]}"}; printf '%s' "$s"; }
pad()  { local s=$1 w=$2; printf '%s%*s' "$s" $(( w > ${#s} ? w - ${#s} : 0 )) ''; }   # ширина в символах
rule() { printf '  %s%s%s\n' "$c_dim" "──────────────────────────────────────────────────────" "$c_0"; }
cls()  { [[ $UI_TTY == 1 ]] && printf '\e[H\e[2J' || true; }

banner() { # banner "Продукт" "роль"
  printf '\n  %s◆%s %s%s%s  %s%s%s\n' "$c_acc" "$c_0" "$c_b" "$1" "$c_0" "$c_dim" "${2:-}" "$c_0"
  rule
}

# Шаги установки: steps N, затем step "Название" → «3/7  Название»
UI_STEP=0; UI_STEPS=0
steps() { UI_STEPS=$1; UI_STEP=0; }
step() {
  UI_STEP=$((UI_STEP + 1))
  hytr_event INFO "Шаг $UI_STEP/$UI_STEPS: $*"
  printf '\n  %s%d/%d%s  %s%s%s\n' "$c_dim" "$UI_STEP" "$UI_STEPS" "$c_0" "$c_b" "$*" "$c_0"
  printf '\n=== %s %s\n' "$(date '+%F %T')" "$*" >>"$LOG" 2>/dev/null || true
}
hytr_original_section() { printf '\n  %s%s%s\n' "$c_b$c_acc" "$1" "$c_0"; shift; local l; for l in "$@"; do note "$l"; done; }

ui_dur() { local s=$1; if (( s >= 60 )); then printf '%d мин %d с' $((s / 60)) $((s % 60)); else printf '%d с' "$s"; fi; }

# run "Что делаем" команда… — вывод команды уходит в журнал $LOG, на экране спиннер и итог
hytr_original_run() {
  local msg=$1 t0=$SECONDS rc=0 pid i=0 fr='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
  shift
  printf -- '--- %s: %s\n' "$(date +%T)" "$msg" >>"$LOG" 2>/dev/null || true
  if [[ $UI_TTY == 1 ]]; then
    ( "$@" ) >>"$LOG" 2>&1 </dev/null &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
      printf '\r  %s%s%s %s' "$c_acc" "${fr:i++%10:1}" "$c_0" "$msg"
      sleep 0.1
    done
    wait "$pid" || rc=$?
    printf '\r\e[K'
  else
    ( "$@" ) >>"$LOG" 2>&1 </dev/null || rc=$?
  fi
  if (( rc == 0 )); then
    if (( SECONDS - t0 >= 3 )); then
      printf '  %s✓%s %s  %s%s%s\n' "$c_ok" "$c_0" "$msg" "$c_dim" "$(ui_dur $((SECONDS - t0)))" "$c_0"
    else
      printf '  %s✓%s %s\n' "$c_ok" "$c_0" "$msg"
    fi
  else
    err "$msg"
    if [[ -f $LOG ]]; then
      tail -n 12 "$LOG" | sed "s/^/      $c_dim/; s/\$/$c_0/" >&2
      note "  полный журнал: $LOG" >&2
    fi
  fi
  return "$rc"
}

# Подсказки вопросов. Escape-последовательности обёрнуты в \001…\002, чтобы readline верно считал ширину.
ui_prompt() { # текст [умолчание] → готовая строка для read -p
  local q=$1 d=${2:-} p
  p="  "$'\001'"$c_b"$'\002'"$q"$'\001'"$c_0"$'\002'
  [[ -n $d ]] && p+=" "$'\001'"$c_dim"$'\002'"[$d]"$'\001'"$c_0"$'\002'
  p+=" "$'\001'"$c_acc"$'\002'"›"$'\001'"$c_0"$'\002'" "
  printf '%s' "$p"
}

# ask ПЕРЕМЕННАЯ "Вопрос" [умолчание] [regex] [текст ошибки] [функция-проверка]
# Значение, заранее заданное в окружении, принимается без вопроса (если корректно).
# Все локальные переменные — с префиксом _u: функции пишут в переменную вызывающего по имени,
# и совпадение имён (например, «k» у вызывающего и у choose) иначе ломало бы ответ.
ask() {
  local _uv=$1 _uq=$2 _ud=${3:-} _ure=${4:-} _um=${5:-Неверный формат} _uf=${6:-} _ua _up=${!1:-}
  if [[ -n $_up ]]; then
    _up=$(trim "$_up")
    if [[ -z $_ure || $_up =~ $_ure ]] && { [[ -z $_uf ]] || "$_uf" "$_up"; }; then printf -v "$_uv" '%s' "$_up"; return 0; fi
    warn "Заданное значение $_uv=«$_up» не подходит"
  fi
  if [[ ! -t 0 ]]; then
    if [[ -n $_ud ]] && [[ -z $_ure || $_ud =~ $_ure ]] && { [[ -z $_uf ]] || "$_uf" "$_ud"; }; then printf -v "$_uv" '%s' "$_ud"; return 0; fi
    die "Нет ответа на вопрос «$_uq» (запуск без терминала)"
  fi
  while :; do
    IFS= read -r -e -p "$(ui_prompt "$_uq" "$_ud")" _ua || die "Ввод прерван"
    _ua=$(trim "$_ua"); _ua=${_ua:-$_ud}
    if [[ -z $_ure || $_ua =~ $_ure ]] && { [[ -z $_uf ]] || "$_uf" "$_ua"; }; then printf -v "$_uv" '%s' "$_ua"; return 0; fi
    warn "$_um"
  done
}

# ask_secret ПЕРЕМЕННАЯ "Вопрос" — ввод скрыт, пустое значение не принимается
ask_secret() {
  local _uv=$1 _uq=$2 _ua
  [[ -n ${!1:-} ]] && return 0
  [[ -t 0 ]] || die "Нет ответа на вопрос «$_uq» (запуск без терминала)"
  while :; do
    hytr_read_masked _ua "$(ui_prompt "$_uq")" 65536 || die "Ввод прерван"
    [[ -n $_ua ]] && { printf -v "$_uv" '%s' "$_ua"; return 0; }
    warn "Пустое значение не подходит"
  done
}

# yesno "Вопрос" y|n   (0 = да). ASSUME_YES=1 или запуск без терминала — ответ по умолчанию.
yesno() {
  local _uq=$1 _ud=${2:-n} _ua _uh
  [[ $_ud == y ]] && _uh='Y/n' || _uh='y/N'
  if [[ ${ASSUME_YES:-0} == 1 || ! -t 0 ]]; then [[ $_ud == y ]]; return; fi
  while :; do
    IFS= read -r -p "$(ui_prompt "$_uq" "$_uh")" _ua || die "Ввод прерван"
    _ua=${_ua,,}; _ua=${_ua:-$_ud}
    case $_ua in
      y|yes|д|да) return 0 ;;
      n|no|н|нет) return 1 ;;
      *) warn "Ответьте y (да) или n (нет)" ;;
    esac
  done
}

# choose ПЕРЕМЕННАЯ "Заголовок" "ключ-по-умолчанию" "ключ|Название|пояснение" …
# Заранее заданное (в окружении) значение-ключ принимается без вопроса.
choose() {
  local _uv=$1 _ut=$2 _ud=$3 _ui _uk _un _ux _uc=0 _uw=0 _udn=1 _ua _upre=${!1:-}
  shift 3
  local -a _ukeys=()
  for _ui in "$@"; do IFS='|' read -r _uk _un _ux <<<"$_ui"; _ukeys+=("$_uk"); (( ${#_un} > _uw )) && _uw=${#_un}; done
  if [[ -n $_upre ]]; then
    for _uk in "${_ukeys[@]}"; do [[ $_uk == "$_upre" ]] && return 0; done
    warn "Заданное значение $_uv=«$_upre» не подходит"
  fi
  if [[ ! -t 0 ]]; then printf -v "$_uv" '%s' "$_ud"; return 0; fi
  [[ -n $_ut ]] && printf '  %s%s%s\n' "$c_b" "$_ut" "$c_0"
  for _ui in "$@"; do
    IFS='|' read -r _uk _un _ux <<<"$_ui"
    _uc=$((_uc + 1)); [[ $_uk == "$_ud" ]] && _udn=$_uc
    printf '    %s%2d%s  %s  %s%s%s\n' "$c_acc" "$_uc" "$c_0" "$(pad "$_un" "$_uw")" "$c_dim" "$_ux" "$c_0"
  done
  while :; do
    IFS= read -r -p "$(ui_prompt "Выбор" "$_udn")" _ua || die "Ввод прерван"
    _ua=$(trim "$_ua"); _ua=${_ua:-$_udn}
    if [[ $_ua =~ ^[0-9]{1,6}$ ]] && (( 10#$_ua >= 1 && 10#$_ua <= ${#_ukeys[@]} )); then
      _ua=$((10#$_ua))
      printf -v "$_uv" '%s' "${_ukeys[_ua - 1]}"
      return 0
    fi
    warn "Введите число от 1 до ${#_ukeys[@]}"
  done
}

# Карточки: card "Заголовок"; kv "ключ" "значение"; card_end
card()     { printf '\n  %s┌─%s %s%s%s\n' "$c_dim" "$c_0" "$c_b" "$1" "$c_0"; }
kv()       { printf '  %s│%s %s%s%s %s\n' "$c_dim" "$c_0" "$c_dim" "$(pad "$1" "${KV_W:-17}")" "$c_0" "$2"; }
card_line(){ printf '  %s│%s %s\n' "$c_dim" "$c_0" "$*"; }
card_end() { printf '  %s└──────────────────────────────────────────────────────%s\n' "$c_dim" "$c_0"; }

# Меню: mhead "Группа"; mi N "Пункт" ["значение справа"]; mpick ПЕРЕМЕННАЯ
mhead() { printf '\n  %s%s%s\n' "$c_dim" "$1" "$c_0"; }
mi()    { printf '    %s%2s%s  %s%s%s%s\n' "$c_acc" "$1" "$c_0" "$(pad "$2" "${MI_W:-30}")" "$c_dim" "${3:-}" "$c_0"; }
mpick() { local a; echo; IFS= read -r -p "$(ui_prompt "Выбор")" a || a=0; printf -v "$1" '%s' "$(trim "$a")"; }
pause() { [[ -t 0 ]] || return 0; echo; read -r -s -n 1 -p "  ${c_dim}Любая клавиша — назад${c_0}" _ || true; echo; }

dot_state() { # dot_state служба → цветной «● работает» / «● остановлена»
  if systemctl is-active --quiet "$1" 2>/dev/null; then printf '%s●%s работает' "$c_ok" "$c_0"
  else printf '%s●%s остановлена' "$c_err" "$c_0"; fi
}

# pick_from ПЕРЕМЕННАЯ "Вопрос" элемент… — выбор из списка по номеру или имени (один элемент — по Enter)
pick_from() {
  local _pv=$1 _pq=$2 _pa _pi=0 _px
  shift 2
  (( $# )) || { warn "Список пуст"; return 1; }
  echo
  for _px in "$@"; do _pi=$((_pi + 1)); printf '    %s%2d%s  %s\n' "$c_acc" "$_pi" "$c_0" "$_px"; done
  IFS= read -r -p "$(ui_prompt "$_pq" "$( (( $# == 1 )) && echo 1)")" _pa || return 1
  _pa=$(trim "$_pa"); [[ -z $_pa && $# == 1 ]] && _pa=1
  [[ -n $_pa ]] || return 1
  if [[ $_pa =~ ^[0-9]{1,6}$ ]] && (( 10#$_pa >= 1 && 10#$_pa <= $# )); then _pa=$((10#$_pa)); _pa=${!_pa}; fi
  for _px in "$@"; do [[ $_px == "$_pa" ]] && { printf -v "$_pv" '%s' "$_pa"; return 0; }; done
  warn "«$_pa» нет в списке"; return 1
}

# shellcheck shell=bash
# ── Ядро: пути, настройки, система, загрузки, применение конфигураций ─────────

ETC=/etc/tt
CONF=$ETC/tt.conf
LIB=/usr/local/lib/tt
PY=$LIB/tt.py
BIN=/usr/local/sbin/hytr
STATE=/var/lib/tt
BK_DIR=$STATE/backup
export LOG=/var/log/tt.log
TT_DIR=/opt/trusttunnel
TTC_DIR=/opt/trusttunnel_client
SB_BIN=/usr/local/bin/sing-box
TT_PINNED=v1.3.1     # версии из утверждённого реестра
TTC_PINNED=v1.3.0
SB_PINNED=v1.14.8
SOCKS_PORT=1080
TEST_PORT=18080
DECOY_PORT=8008
WG_IF=wg0

# ── настройки: /etc/tt/tt.conf — единственный источник правды ────────────────
declare -gA CFG=()
conf_load() {
  CFG=()
  [[ -r $CONF ]] || return 0
  local k v
  while IFS='=' read -r k v; do
    [[ $k =~ ^[A-Z][A-Z0-9_]*$ ]] || continue
    v=${v#\"}; v=${v%\"}
    CFG[$k]=$v
  done <"$CONF"
}
cf() { local v=${CFG[$1]:-}; printf '%s' "${v:-${2:-}}"; }     # cf КЛЮЧ [умолчание]
conf_set() {
  (( $# > 0 && $# % 2 == 0 )) || return 1
  local i j k tmp
  for ((i=1; i<$#; i+=2)); do
    j=$((i+1))
    [[ ${!i} =~ ^[A-Z][A-Z0-9_]*$ ]] || return 1
    [[ ${!j} == *[\"\$\`\\]* || ${!j} == *$'\n'* ]] && { warn "Недопустимые символы в значении ${!i}"; return 1; }
  done
  while (( $# >= 2 )); do CFG[$1]=$2; shift 2; done
  install -d -m 700 "$ETC" || { conf_load; return 1; }
  tmp=$(mktemp "$ETC/.tt.conf.XXXXXX") || { conf_load; return 1; }
  { echo "# Настройки HYTR. Меняйте командами hytr — после правки вручную выполните: hytr apply"
    for k in $(printf '%s\n' "${!CFG[@]}" | sort); do printf '%s=\"%s\"\n' "$k" "${CFG[$k]}"; done
  } >"$tmp" && chmod 600 "$tmp" && mv -f "$tmp" "$CONF" || { rm -f "$tmp"; conf_load; return 1; }
}
role() { cf ROLE; }
settings_transaction() {
  local apply=$1 bk
  shift
  bk=$(mktemp -d) || return 1
  snapshot_files "$bk" "$ETC" tt.conf || { rm -rf "${bk:?}"; return 1; }
  if conf_set "$@" && "$apply"; then rm -rf "${bk:?}"; return 0; fi
  if restore_files "$bk" "$ETC" tt.conf && conf_load && "$apply" >>"$LOG" 2>&1; then
    rm -rf "${bk:?}"; warn "Предыдущие настройки восстановлены"
  else
    warn "Откат настроек не подтверждён; копия: $bk"
  fi
  return 1
}

# ── встроенный Python-модуль ─────────────────────────────────────────────────
py_install() { # встроенный tt.py → /usr/local/lib/tt/tt.py, если содержимое изменилось (сверка по SHA256)
  local tmp
  if [[ ! -f $PY ]] || ! grep -qx "# tt-build: $PY_SHA" "$PY"; then
    install -d -m 755 "$LIB" || return 1
    tmp=$(mktemp "$LIB/.tt.py.XXXXXX") || return 1
    { py_source; echo "# tt-build: $PY_SHA"; } >"$tmp" && chmod 644 "$tmp" && mv -f "$tmp" "$PY" || { rm -f "$tmp"; return 1; }
  fi
}
py() { python3 -I "$PY" "$@"; }

# ── система ──────────────────────────────────────────────────────────────────
os_detect() {
  OS_ID=; OS_VER=; OS_NAME=Linux; PM=
  if [[ -r /etc/os-release ]]; then
    OS_ID=$(. /etc/os-release; echo "${ID:-}"); OS_VER=$(. /etc/os-release; echo "${VERSION_ID%%.*}")
    OS_NAME=$(. /etc/os-release; echo "${PRETTY_NAME:-Linux}")
  fi
  if command -v dnf >/dev/null 2>&1; then PM=dnf; elif command -v apt-get >/dev/null 2>&1; then PM=apt; fi
}
os_supported() { # 0 — проверено; 1 — «должно работать»; 2 — нет
  case $OS_ID:$OS_VER in
    rocky:9|rocky:10|debian:12|debian:13) return 0 ;;
    almalinux:9|almalinux:10|rhel:9|rhel:10|ubuntu:22|ubuntu:24) return 1 ;;
  esac
  [[ -n $PM ]] && return 1
  return 2
}
APT_UPDATED=0
hytr_original_pkg_install() {
  case $PM in
    dnf) dnf -y install "$@" ;;
    apt) if (( APT_UPDATED == 0 )); then apt-get update -y || return 1; APT_UPDATED=1; fi
         DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$@" ;;
    *) return 1 ;;
  esac
}
arch() { case $(uname -m) in x86_64|amd64) echo x86_64 ;; aarch64|arm64) echo aarch64 ;; *) return 1 ;; esac; }
mem_mb() { awk '/^MemTotal:/{print int($2/1024)}' /proc/meminfo; }
sys_line() {
  printf '%s · %s · RAM %s ГБ · свободно %s ГБ' "$OS_NAME" "$(uname -m)" \
    "$(LC_ALL=C awk '/^MemTotal:/{printf "%.1f", $2/1048576}' /proc/meminfo)" \
    "$(df -Pm / | LC_ALL=C awk 'NR==2{printf "%.1f", $4/1024}')"
}
ensure_swap() { # маленький VPS без swap: менеджер пакетов убивает OOM-killer (код 137)
  local mem swap free f=/swapfile
  mem=$(mem_mb); swap=$(awk '/^SwapTotal:/{print $2}' /proc/meminfo)
  (( mem < 2000 && swap == 0 )) || return 0
  if [[ -e $f || -L $f ]]; then
    if [[ -f $f && ! -L $f ]] && swapon "$f" 2>/dev/null; then ok "Подключён swap $f"; else warn "Существующий $f не изменён: не удалось подключить swap"; fi
    return 0
  fi
  free=$(df -Pm / | awk 'NR==2{print $4}')
  (( free >= 2048 )) || { warn "RAM $mem МБ без swap и мало места на диске — установка пакетов может прерваться"; return 0; }
  if dd if=/dev/zero of="$f" bs=1M count=1024 status=none && chmod 600 "$f" && mkswap "$f" >/dev/null && swapon "$f"; then
    grep -q "^$f " /etc/fstab || echo "$f none swap defaults 0 0" >>/etc/fstab
    ok "RAM $mem МБ — добавлен swap 1 ГБ, чтобы установке хватило памяти"
  else
    rm -f "$f"; warn "Не удалось создать swap"
  fi
}
public_ip() {
  local ip u
  for u in https://api.ipify.org https://ifconfig.me/ip https://icanhazip.com; do
    ip=$(curl -4 -fsS --max-time 6 "$u" 2>/dev/null | tr -d '[:space:]') || ip=
    [[ $ip =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] && { echo "$ip"; return 0; }
  done
  ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1
}
resolve4() { getent ahostsv4 "$1" 2>/dev/null | awk '{print $1; exit}'; }
port_users() { ss -H -l"${1:0:1}"np "sport = :$2" 2>/dev/null | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | sort -u | tr '\n' ' ' | sed 's/ $//'; }

# Файрвол: firewalld или ufw, если включены; иначе правила не нужны
fw_kind() {
  if command -v firewall-cmd >/dev/null 2>&1 && systemctl is-active --quiet firewalld; then echo firewalld
  elif command -v ufw >/dev/null 2>&1 && LC_ALL=C ufw status 2>/dev/null | grep -q "Status: active"; then echo ufw
  else echo none; fi
}

# ── загрузки с GitHub и проверка подписи ─────────────────────────────────────
fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 --retry-delay 3 --connect-timeout 15 -m 600 -o "$2" "$1"; }
gh_latest() { # репозиторий → последний стабильный тег (бета-версии в «latest» не попадают)
  # Через перенаправление страницы релизов: у API GitHub лимит 60 запросов в час на IP (за общим NAT кончается быстро)
  local v
  v=$(curl -fsS -o /dev/null --retry 2 --max-time 15 -w '%{redirect_url}' "https://github.com/$1/releases/latest" 2>/dev/null)
  v=${v##*/tag/}
  if [[ ! $v =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    v=$(curl -fsS --max-time 15 "https://api.github.com/repos/$1/releases/latest" 2>/dev/null \
        | sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -1)
  fi
  [[ $v =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] && echo "v${v#v}"
  return 0
}
bin_version() { cat "${1}/VERSION" 2>/dev/null || echo "?"; }

# Снимок файлов одного каталога. Отсутствие файла также является частью снимка.
snapshot_files() {
  local backup=$1 dir=$2 name
  shift 2
  for name in "$@"; do
    if [[ -e $dir/$name || -L $dir/$name ]]; then
      cp -a -- "$dir/$name" "$backup/$name" || return 1
    else
      : >"$backup/$name.absent" || return 1
    fi
  done
}
restore_files() {
  local backup=$1 dir=$2 name rc=0
  shift 2
  for name in "$@"; do
    if [[ -f $backup/$name.absent ]]; then
      rm -f -- "$dir/$name" || rc=1
    elif [[ -e $backup/$name || -L $backup/$name ]]; then
      cp -a --remove-destination -- "$backup/$name" "$dir/$name" || rc=1
    else
      rc=1
    fi
  done
  return "$rc"
}

# ── применение конфигурации: собрать → сравнить → подменить → перезапустить → проверить → откатить ──
# Роль печатает манифест строк «файл|путь|режим|владелец|действие», где действие:
#   daemon — перечитать юниты; restart:юнит; reload:юнит; nginx — проверка + reload; wg — синхронизация wg0
# Минимальные образы Rocky могут не содержать cmp (diffutils).
files_equal() {
  local a b
  [[ -f $1 && -f $2 ]] || return 1
  if command -v cmp >/dev/null 2>&1; then cmp -s "$1" "$2"; return $?; fi
  a=$(sha256sum "$1") && b=$(sha256sum "$2") || return 1
  [[ ${a%% *} == "${b%% *}" ]]
}
APPLY_CHANGED=0
apply_manifest() { # каталог-сборки манифест функция-проверки
  local stage=$1 manifest=$2 health=$3 bk line f dst mode own act i=0 rc=0 done_count=0 activated=0 rollback_rc=0
  local -a changed=() acts=()
  local -A old_active=() old_enabled=() old_load=()
  while IFS='|' read -r f dst mode own act; do
    [[ -n $f ]] || continue
    [[ -f $stage/$f && -n $dst ]] || { warn "Не найден файл сборки: $f"; return 1; }
    files_equal "$stage/$f" "$dst" && continue
    changed+=("$f|$dst|$mode|$own|$act")
  done <<<"$manifest"
  APPLY_CHANGED=${#changed[@]}
  if (( APPLY_CHANGED == 0 )); then "$health"; return $?; fi
  install -d -m 700 "$BK_DIR" || return 1
  bk=$(mktemp -d "$BK_DIR/$(date +%Y%m%d-%H%M%S).XXXXXX") || return 1
  # Сначала сохранить ВСЕ файлы: при ошибке резервирования ничего не меняется.
  for line in "${changed[@]}"; do
    IFS='|' read -r f dst mode own act <<<"$line"
    i=$((i + 1))
    if [[ -e $dst || -L $dst ]]; then
      cp -a -- "$dst" "$bk/$i" || { warn "Не удалось создать копию $dst"; return 1; }
    else
      : >"$bk/$i.absent" || return 1
    fi
    printf '%s\n' "$dst" >"$bk/$i.path" || return 1
    [[ " ${acts[*]} " == *" $act "* ]] || acts+=("$act")
  done
  local action u
  for action in "${acts[@]}"; do
    case $action in restart:*|reload:*) u=${action#*:};; nginx) u=nginx;; *) continue;; esac
    old_active[$u]=$(systemctl is-active "$u" 2>/dev/null || true)
    old_enabled[$u]=$(systemctl is-enabled "$u" 2>/dev/null || true)
    old_load[$u]=$(systemctl show "$u" -p LoadState --value 2>/dev/null || true)
  done
  for line in "${changed[@]}"; do
    IFS='|' read -r f dst mode own act <<<"$line"
    done_count=$((done_count + 1))
    if ! install -d "$(dirname "$dst")" ||
       ! install -m "$mode" -o "${own%%:*}" -g "${own##*:}" "$stage/$f" "$dst.tt-new" ||
       ! mv -f "$dst.tt-new" "$dst"; then
      rm -f -- "$dst.tt-new"
      warn "Не удалось установить $dst"
      rc=1; break
    fi
  done
  if (( rc == 0 )); then
    command -v restorecon >/dev/null 2>&1 && restorecon -R "$ETC" /etc/systemd/system /etc/nginx /etc/sing-box 2>/dev/null || true
    activated=1
    apply_actions "${acts[@]}" && "$health" || rc=1
  fi
  if (( rc )); then
    if (( activated )); then
      journalctl -u trusttunnel-client -u sing-box -u trusttunnel -n 40 --no-pager >>"$LOG" 2>&1 || true
      for u in "${!old_load[@]}"; do
        if [[ ${old_load[$u]} == not-found || -z ${old_load[$u]} ]]; then
          systemctl stop "$u" >>"$LOG" 2>&1 || true
          systemctl disable "$u" >>"$LOG" 2>&1 || true
        fi
      done
    fi
    for ((i = done_count; i >= 1; i--)); do
      dst=$(cat "$bk/$i.path")
      if [[ -e $bk/$i.absent ]]; then
        rm -f -- "$dst" || rollback_rc=1
      else
        cp -a --remove-destination -- "$bk/$i" "$dst" || rollback_rc=1
      fi
    done
    if (( activated )); then
      systemctl daemon-reload >>"$LOG" 2>&1 || rollback_rc=1
      for u in "${!old_load[@]}"; do
        [[ ${old_load[$u]} != not-found && -n ${old_load[$u]} ]] || continue
        if [[ ${old_enabled[$u]} == disabled ]]; then systemctl disable "$u" >>"$LOG" 2>&1 || rollback_rc=1; fi
        if [[ ${old_active[$u]} == active ]]; then systemctl restart "$u" >>"$LOG" 2>&1 || rollback_rc=1
        else systemctl stop "$u" >>"$LOG" 2>&1 || rollback_rc=1; fi
      done
    fi
    if (( rollback_rc )); then
      warn "Откат неполный — нужна ручная проверка (копия: $bk)"
    else
      warn "Новые настройки не заработали — прежние файлы возвращены (копия: $bk)"
    fi
    return 1
  fi
  { ls -1dt "$BK_DIR"/*/ 2>/dev/null | tail -n +11 | xargs -r rm -rf; } || true
  return 0
}
apply_actions() {
  local a u
  if [[ " $* " == *" daemon "* ]]; then systemctl daemon-reload || return 1; fi
  for a in "$@"; do
    case $a in
      daemon|none|"") ;;
      restart:*) u=${a#restart:}; systemctl is-enabled --quiet "$u" 2>/dev/null || systemctl enable "$u" >>"$LOG" 2>&1 || true
                 systemctl restart "$u" >>"$LOG" 2>&1 || return 1 ;;
      reload:*)  u=${a#reload:}; systemctl reload-or-restart "$u" >>"$LOG" 2>&1 || return 1 ;;
      nginx)     nginx -t >>"$LOG" 2>&1 || return 1; systemctl enable nginx >>"$LOG" 2>&1 || true
                 systemctl reload-or-restart nginx >>"$LOG" 2>&1 || return 1 ;;
      wg)        wg_sync || return 1 ;;
      sysctl)    sysctl -q -p /etc/sysctl.d/99-tt.conf >>"$LOG" 2>&1 || return 1 ;;
    esac
  done
}
unit_up() { # unit_up юнит [секунд] — служба активна 3 проверки подряд
  local i n=0
  for ((i = 0; i < ${2:-10}; i++)); do
    sleep 1
    if systemctl is-active --quiet "$1"; then n=$((n + 1)); else n=0; fi
    (( n >= 3 )) && return 0
  done
  return 1
}

# ── Telegram (по желанию) ─────────────────────────────────────────────────────
tg_send() { # текст — через туннель, если он работает, иначе напрямую
  local tok chat
  [[ -r $ETC/telegram.conf ]] || return 0
  tok=$(sed -n 's/^TOKEN=//p' "$ETC/telegram.conf"); chat=$(sed -n 's/^CHAT=//p' "$ETC/telegram.conf")
  [[ -n $tok && -n $chat ]] || return 0
  local px=()
  ss -Hlnt "sport = :$SOCKS_PORT" 2>/dev/null | grep -q . && px=(-x "socks5h://127.0.0.1:$SOCKS_PORT")
  curl -fsS -m 15 "${px[@]}" "https://api.telegram.org/bot$tok/sendMessage" -d chat_id="$chat" \
       --data-urlencode text="$(hostname -s): $1" >/dev/null 2>&1 \
    || curl -fsS -m 15 "https://api.telegram.org/bot$tok/sendMessage" -d chat_id="$chat" \
       --data-urlencode text="$(hostname -s): $1" >/dev/null 2>&1
}
tg_setup() { # вопрос при установке; токен и chat_id → /etc/tt/telegram.conf
  local tok='' chat=''
  section "Уведомления в Telegram" "Сообщат, если туннель перестанет работать и когда он восстановится." \
    "Нужны токен бота (у @BotFather) и ваш chat_id (например, у @userinfobot)."
  yesno "Включить уведомления?" n || { rm -f "$ETC/telegram.conf"; return 0; }
  ask tok "Токен бота" "" '^[0-9]+:[A-Za-z0-9_-]{30,}$' "Токен вида 123456789:AA…"
  ask chat "chat_id" "" '^-?[0-9]{5,}$' "Число, например 123456789"
  install -d -m 700 "$ETC"
  (umask 077; printf 'TOKEN=%s\nCHAT=%s\n' "$tok" "$chat" >"$ETC/telegram.conf")
  if tg_send "Уведомления TrustTunnel подключены ✓"; then ok "Тестовое сообщение отправлено"
  else warn "Тестовое сообщение не дошло — проверьте токен и chat_id (позже: tt notify)"; fi
}

# ── самообновление скрипта ───────────────────────────────────────────────────
SELF_UPDATED=0

# shellcheck shell=bash
# ── Роль «сервер»: TrustTunnel за рубежом + сайт-заглушка + сертификат ────────

ACME_HOME=/opt/acme.sh
ACME_BIN=$ACME_HOME/acme.sh
DECOY_ROOT=/var/www/tt-decoy
ACME_ROOT=/var/www/tt-acme
NAME_RE='^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$'
DOMAIN_RE='^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}$'

srv_domain() { cf DOMAIN; }
srv_port() { cf PORT 443; }
srv_port_suffix() { [[ $1 == 443 ]] || printf ':%s' "$1"; return 0; }
srv_valid_port() {
  v_port "$1" && (( 10#$1 != 80 && 10#$1 != DECOY_PORT && 10#$1 != 1987 ))
}
srv_select_port() {
  section "Порт зарубежного сервера" "TrustTunnel слушает TCP и UDP. По умолчанию 443, при занятом порте — 8443." "80/tcp нужен для ACME; 8008 и 1987 — внутренние порты."
  local default_port
  default_port=$(cf PORT "$(hytr_default_tt_port)")
  if [[ -n ${PORT:-} ]]; then
    srv_valid_port "$PORT" || die "Недопустимый порт TrustTunnel: $PORT"
  else
    PORT=
    ask PORT "Порт TrustTunnel (TCP + UDP)" "$default_port" "" "Выберите допустимый порт, не принадлежащий TP/Traefik" hytr_tt_port_selectable
  fi
  PORT=$((10#$PORT))
}
cert_dir() { hytr_srv_cert_dir; }
creds() { py creds "$@"; }
user_names() { creds list 2>/dev/null | cut -f1; }

dns_name() {
  case ${1:-} in
    "") echo "как в приложении" ;; tls://1.1.1.1) echo "Cloudflare" ;; tls://9.9.9.9) echo "Quad9" ;;
    tls://8.8.8.8) echo "Google" ;; tls://208.67.222.222) echo "OpenDNS" ;; *) echo "$1" ;;
  esac
}
theme_name() { case ${1:-random} in studio) echo "студия дизайна" ;; blog) echo "личный блог" ;; workshop) echo "мастерская" ;; *) echo "по имени домена" ;; esac; }
choose_theme() { # ПЕРЕМЕННАЯ умолчание
  choose "$1" "" "$2" \
    "studio|Студия дизайна|портфолио небольшой веб-студии" \
    "blog|Личный блог|заметки о технике, велосипеде и кофе" \
    "workshop|Мастерская|мебель ручной работы" \
    "random|По имени домена|выбор по домену, всегда один и тот же"
}
pick_app_dns() { # → APP_DNS (по текущему значению)
  local k cur=${APP_DNS:-} u def
  case $cur in tls://1.1.1.1) def=cloudflare ;; tls://9.9.9.9) def=quad9 ;; tls://8.8.8.8) def=google ;;
    tls://208.67.222.222) def=opendns ;; "") def=${1:-cloudflare} ;; *) def=custom ;; esac
  k=
  choose k "" "$def" \
    "cloudflare|Cloudflare|1.1.1.1 · DoT" \
    "quad9|Quad9|9.9.9.9 · DoT, фильтрация вредоносных доменов" \
    "google|Google|8.8.8.8 · DoT" \
    "opendns|OpenDNS|208.67.222.222 · DoT (Cisco)" \
    "app|Как в приложении|ничего не менять" \
    "custom|Свой сервер|tls://… (DoT), https://… (DoH), quic://… (DoQ)"
  case $k in
    cloudflare) APP_DNS=tls://1.1.1.1 ;; quad9) APP_DNS=tls://9.9.9.9 ;; google) APP_DNS=tls://8.8.8.8 ;;
    opendns) APP_DNS=tls://208.67.222.222 ;; app) APP_DNS= ;;
    custom) u=; [[ $def == custom ]] && u=$cur; APP_DNS=
            ask APP_DNS "Адрес DNS-сервера" "$u" '^(https|tls|quic)://[A-Za-z0-9._:/@%-]+$' "Нужен адрес вида tls://9.9.9.9 или https://dns.example/dns-query" ;;
  esac
}
dns_explain_app() {
  section "DNS для приложений" \
    "DNS в экспортируемых ссылках tt:// для нативных приложений TrustTunnel." \
    "Стандартные варианты: DoT (TCP/853); свой сервер: DoT, DoH или DoQ. Не влияет на DNS шлюза Hysteria2, ключ ttgw: или системный DNS VPS."
}

# ── сборка конфигурации ──────────────────────────────────────────────────────
hytr_original_srv_nginx_main() {
  local usr=nginx
  getent passwd nginx >/dev/null || usr=www-data
  cat <<EOF
# Создано tt. Порт 80 — проверка Let's Encrypt; сайт-заглушку показывает TrustTunnel на $(srv_port).
user $usr;
worker_processes auto;
pid /run/nginx.pid;
error_log /var/log/nginx/error.log warn;
events { worker_connections 1024; }
http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    server_tokens off;
    sendfile on;
    keepalive_timeout 65;
    access_log /var/log/nginx/access.log;
    gzip on;
    gzip_types text/plain text/css application/javascript image/svg+xml;
    server {
        listen 80 default_server;
$([[ -e /proc/net/if_inet6 ]] && echo "        listen [::]:80 default_server;")
        server_name _;
        location ^~ /.well-known/acme-challenge/ { root $ACME_ROOT; default_type text/plain; }
        location / { return 301 https://\$host$(srv_port_suffix "$(srv_port)")\$request_uri; }
    }
    server {
        listen 127.0.0.1:$DECOY_PORT;
        server_name _;
        root $DECOY_ROOT;
        index index.html;
        error_page 404 /404.html;
        add_header X-Content-Type-Options nosniff always;
        add_header Referrer-Policy strict-origin-when-cross-origin always;
        location / { try_files \$uri \$uri/ =404; }
        location ~ /\. { return 404; }
    }
}
EOF
}
srv_unit() {
  cat <<EOF
[Unit]
Description=TrustTunnel (сервер)
After=network-online.target nginx.service
Wants=network-online.target
$(if hytr_is_link; then printf '%s\n' 'Requires=hytr-link-guard.service' 'After=hytr-link-guard.service wg-quick@wg-hytr.service'; fi)

[Service]
WorkingDirectory=$TT_DIR
$(hytr_egress_unit "${1:-}")
ExecStartPre=+$BIN tune-tcp
ExecStart=$TT_DIR/trusttunnel_endpoint $TT_DIR/vpn.toml $TT_DIR/hosts.toml
ExecReload=/bin/kill -HUP \$MAINPID
Restart=on-failure
RestartSec=3
LimitNOFILE=1048576
NoNewPrivileges=true
ProtectSystem=full
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
}
srv_renew_units() { # $1 — каталог
  local cmd
  case $(cf CERT_CLIENT) in
    certbot) cmd="$(certbot_bin) renew --quiet --deploy-hook $LIB/cert-hook.sh" ;;
    acme) cmd="$ACME_BIN --home $ACME_HOME --cron" ;;
    teleport|external|traefik) cmd="$BIN cert renew" ;;
    *) return 0 ;;
  esac
  printf '[Unit]\nDescription=TrustTunnel: продление сертификата\n[Service]\nType=oneshot\nExecStart=%s\n' "$cmd" >"$1/tt-cert.service"
  printf '[Unit]\nDescription=TrustTunnel: ежедневная проверка сертификата\n[Timer]\nOnCalendar=*-*-* 03:17:00\nRandomizedDelaySec=1h\nPersistent=true\n[Install]\nWantedBy=timers.target\n' >"$1/tt-cert.timer"
}
srv_stage() { # каталог → манифест
  local s=$1
  py render server "$s" || return 1
  srv_nginx_main >"$s/nginx.conf"
  hytr_egress_stage "$s" || return 1
  srv_unit "$s" >"$s/trusttunnel.service"
  srv_renew_units "$s"
  cat <<EOF
trusttunnel.service|/etc/systemd/system/trusttunnel.service|644|root:root|daemon
$([[ -f $s/tt-cert.service ]] && printf "%s\n" "tt-cert.service|/etc/systemd/system/tt-cert.service|644|root:root|daemon" "tt-cert.timer|/etc/systemd/system/tt-cert.timer|644|root:root|restart:tt-cert.timer")
nginx.conf|/etc/nginx/nginx.conf|644|root:root|nginx
egress.nft|$ETC/egress.nft|600|root:root|restart:trusttunnel
$([[ ! -f $s/egress-resolv.conf ]] || printf '%s\n'   "egress-resolv.conf|$ETC/egress-resolv.conf|644|root:root|restart:trusttunnel"   "egress-nsswitch.conf|$ETC/egress-nsswitch.conf|644|root:root|restart:trusttunnel")
vpn.toml|$TT_DIR/vpn.toml|600|root:root|restart:trusttunnel
hosts.toml|$TT_DIR/hosts.toml|600|root:root|restart:trusttunnel
rules.toml|$TT_DIR/rules.toml|600|root:root|restart:trusttunnel
EOF
}
srv_health() {
  local c d=${CFG[DECOY_DOMAIN]:-$(srv_domain)}
  unit_up trusttunnel 10 || { err "TrustTunnel не запустился"; journalctl -u trusttunnel -n 15 --no-pager >>"$LOG" 2>&1; return 1; }
  ss -Hlnt "sport = :$(srv_port)" | grep -q . || { err "TrustTunnel не слушает TCP $(srv_port)"; return 1; }
  ss -Hlnu "sport = :$(srv_port)" | grep -q . || { err "TrustTunnel не слушает UDP $(srv_port)"; return 1; }
  c=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$d:$(srv_port):127.0.0.1" "https://$d:$(srv_port)/" 2>/dev/null || true)
  [[ $c == 200 ]] || { err "Сайт-заглушка не открывается (ответ: ${c:-нет})"; return 1; }
}
srv_decoy() { # пересоздать сайт, если сменились домен или тема
  local want out
  want="$(cf DECOY_DOMAIN "$(srv_domain)") $(cf THEME random)"
  [[ -d $DECOY_ROOT && $(cat "$STATE/decoy.stamp" 2>/dev/null) == "$want" ]] && return 0
  out=$(py decoy "$DECOY_ROOT" $want) || return 1
  echo "$want" >"$STATE/decoy.stamp"
  command -v restorecon >/dev/null 2>&1 && restorecon -R "$DECOY_ROOT" 2>/dev/null
  DECOY_INFO=$out
}
# IPv6 на выходе сервера выключен: у TrustTunnel нет перехода на IPv4, и при нерабочем или частично
# рабочем IPv6 каждое соединение к сайту с IPv6-адресом ждёт 30 с и обрывается (проверено на реальном VPS).
# Сайты открываются по IPv4; шлюз IPv6 не пропускает. Включить вручную: IPV6_EGRESS="1" в tt.conf + tt apply.
ipv6_ok() {
  ip -6 route get 2001:4860:4860::8888 >/dev/null 2>&1 || return 1
  curl -6 -fsS -o /dev/null -m 6 https://www.google.com/generate_204 2>/dev/null \
    || curl -6 -fsS -o /dev/null -m 6 https://cloudflare.com/cdn-cgi/trace 2>/dev/null
}
srv_apply() {
  local s m rc=0
  if [[ -n ${CFG[IPV6]:-} ]]; then   # Перенос сохранённого параметра IPV6 в IPV6_EGRESS.
    unset 'CFG[IPV6]'; conf_set IPV6_EGRESS "$(cf IPV6_EGRESS 0)"
    echo "$(date '+%F %T') IPv6 на выходе сервера выключен (ключ IPV6 заменён на IPV6_EGRESS=0)" >>"$LOG"
  fi
  install -d -m 755 "$STATE"; install -d -m 755 "$ACME_ROOT"
  srv_decoy || { err "Не удалось создать сайт-заглушку"; return 1; }
  s=$(mktemp -d)
  m=$(srv_stage "$s") || { rm -rf "${s:?}"; return 1; }
  apply_manifest "$s" "$m" srv_health || rc=1
  rm -rf "${s:?}"
  return "$rc"
}
srv_restart_checked() {
  local bk=$1
  if systemctl restart trusttunnel >>"$LOG" 2>&1 && srv_health; then rm -f "$bk"; return 0; fi
  if cp -a -- "$bk" "$TT_DIR/credentials.toml" && systemctl restart trusttunnel >>"$LOG" 2>&1 && srv_health; then
    rm -f "$bk"; warn "Изменение не применилось — прежние пользователи возвращены"
  else
    warn "Откат пользователей не подтверждён; копия: $bk"
  fi
  return 1
}
creds_backup() {
  local b
  b=$(mktemp "$STATE/creds.XXXXXX") || return 1
  cp -a "$TT_DIR/credentials.toml" "$b" || { rm -f "$b"; return 1; }
  echo "$b"
}

# ── сертификат ───────────────────────────────────────────────────────────────
certbot_bin() { command -v certbot 2>/dev/null || echo /opt/certbot/bin/certbot; }
acme_install() {
  [[ -x $ACME_BIN ]] && return 0
  local tmp; tmp=$(mktemp -d)
  fetch https://github.com/acmesh-official/acme.sh/archive/refs/heads/master.tar.gz "$tmp/a.tgz" && tar -xzf "$tmp/a.tgz" -C "$tmp" \
    && (cd "$tmp"/acme.sh-master && sh ./acme.sh --install --home "$ACME_HOME" --nocron --no-profile ${CFG[EMAIL]:+--accountemail "${CFG[EMAIL]}"}) \
    || { rm -rf "${tmp:?}"; return 1; }
  rm -rf "${tmp:?}"
  "$ACME_BIN" --home "$ACME_HOME" --set-default-ca --server letsencrypt
}
certbot_install() {
  command -v certbot >/dev/null 2>&1 || [[ -x /opt/certbot/bin/certbot ]] && return 0
  pkg_install certbot && return 0
  python3 -m venv /opt/certbot && /opt/certbot/bin/pip install --quiet --upgrade pip certbot
}
cert_hook_write() { # копия сертификата + SIGHUP: TrustTunnel перечитывает его без разрыва подключений
  install -d -m 755 "$LIB"
  cat >"$LIB/cert-hook.sh" <<EOF
#!/bin/sh
D=\$(sed -n 's/^DOMAIN="\\(.*\\)"/\\1/p' $CONF)
if [ -n "\${RENEWED_LINEAGE:-}" ] && [ -f "\$RENEWED_LINEAGE/fullchain.pem" ]; then
  mkdir -p "$ETC/certs/\$D" && chmod 700 "$ETC/certs/\$D"
  cp -L "\$RENEWED_LINEAGE/fullchain.pem" "$ETC/certs/\$D/fullchain.pem"
  cp -L "\$RENEWED_LINEAGE/privkey.pem" "$ETC/certs/\$D/privkey.pem"; chmod 600 "$ETC/certs/\$D/privkey.pem"
fi
systemctl is-active trusttunnel >/dev/null 2>&1 && systemctl reload trusttunnel || true
EOF
  chmod 755 "$LIB/cert-hook.sh"
}
cert_names_ok() {
  local crt have want
  crt=$(cert_dir)/fullchain.pem
  [[ -s $crt ]] || return 1
  have=$(openssl x509 -in "$crt" -noout -ext subjectAltName 2>/dev/null | grep -o 'DNS:[^,[:space:]]*' | cut -d: -f2 | sort -u | tr '\n' ' ')
  want=$(printf '%s\n' "$(srv_domain)" ${CFG[DECOY_DOMAIN]:+"${CFG[DECOY_DOMAIN]}"} | sort -u | tr '\n' ' ')
  [[ $have == "$want" ]]
}
cert_days() {
  local e; e=$(openssl x509 -enddate -noout -in "$(cert_dir)/fullchain.pem" 2>/dev/null | cut -d='' -f2) || { echo "-"; return; }
  [[ -n $e ]] || { echo "-"; return; }
  echo $(( ( $(date -d "$e" +%s) - $(date +%s) ) / 86400 ))
}
hytr_original_cert_label() { [[ $(cf CERT_CLIENT) == self ]] && echo "самоподписанный (тест)" || echo "Let's Encrypt · $([[ $(cf CERT_CLIENT) == certbot ]] && echo certbot || echo acme.sh)"; }
cert_issue() { # вывод — в журнал
  local d args=() em cdir rc=0
  cdir=$(cert_dir)
  for d in "$(srv_domain)" ${CFG[DECOY_DOMAIN]:+"${CFG[DECOY_DOMAIN]}"}; do args+=(-d "$d"); done
  install -d -m 700 "$ETC/certs" "$cdir"
  cert_hook_write
  if [[ $(cf ACME_CLIENT acme) == certbot ]]; then
    em=(--register-unsafely-without-email); [[ -n $(cf EMAIL) ]] && em=(-m "$(cf EMAIL)")
    "$(certbot_bin)" certonly --webroot -w "$ACME_ROOT" "${args[@]}" --cert-name "$(srv_domain)" --expand --keep-until-expiring \
      --non-interactive --agree-tos "${em[@]}" --deploy-hook "$LIB/cert-hook.sh" || return 1
    RENEWED_LINEAGE=/etc/letsencrypt/live/$(srv_domain) sh "$LIB/cert-hook.sh"
  else
    "$ACME_BIN" --home "$ACME_HOME" --issue --server letsencrypt "${args[@]}" -w "$ACME_ROOT" || rc=$?
    [[ $rc -eq 0 || $rc -eq 2 ]] || return 1   # 2 — сертификат ещё действителен
    "$ACME_BIN" --home "$ACME_HOME" --install-cert -d "$(srv_domain)" --fullchain-file "$cdir/fullchain.pem" \
      --key-file "$cdir/privkey.pem" --reloadcmd "$LIB/cert-hook.sh" || return 1
  fi
  [[ -s $cdir/fullchain.pem && -s $cdir/privkey.pem ]] && chmod 600 "$cdir/privkey.pem"
}
cert_self() {
  local cdir san
  san="DNS:$(srv_domain)"
  cdir=$(cert_dir)
  [[ -n ${CFG[DECOY_DOMAIN]:-} ]] && san+=",DNS:${CFG[DECOY_DOMAIN]}"
  install -d -m 700 "$ETC/certs" "$cdir"
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 90 -subj "/CN=$(srv_domain)" \
    -addext "subjectAltName=$san" -keyout "$cdir/privkey.pem" -out "$cdir/fullchain.pem" && chmod 600 "$cdir/privkey.pem"
  cert_hook_write
}
cert_renew_check() { if [[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external || $(cf CERT_CLIENT) == traefik ]]; then hytr_srv_cert_sync; elif [[ $(cf CERT_CLIENT) == certbot ]]; then "$(certbot_bin)" renew; else "$ACME_BIN" --home "$ACME_HOME" --cron; fi; }
cert_renew_force() { if [[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external || $(cf CERT_CLIENT) == traefik ]]; then hytr_srv_cert_sync; elif [[ $(cf CERT_CLIENT) == certbot ]]; then "$(certbot_bin)" renew --force-renewal; else "$ACME_BIN" --home "$ACME_HOME" --renew -d "$(srv_domain)" --force; fi; }

# ── пользователи, ссылки, ключ шлюза ─────────────────────────────────────────
tt_link() {
  local out l args=("$TT_DIR/vpn.toml" "$TT_DIR/hosts.toml" -c "$1" -a "$(srv_domain):$(srv_port)" --name "$(srv_domain)" --format deeplink)
  [[ -n $(cf APP_DNS) ]] && args+=(--dns-upstream "$(cf APP_DNS)")
  out=$(cd "$TT_DIR" && ./trusttunnel_endpoint "${args[@]}" 2>/dev/null) || return 1
  while IFS= read -r l; do [[ $l == tt://* ]] && { printf '%s\n' "$l"; return 0; }; done <<<"$out"   # без конвейера: SIGPIPE
  return 1
}
tt_export() { (cd "$TT_DIR" && ./trusttunnel_endpoint "$TT_DIR/vpn.toml" "$TT_DIR/hosts.toml" -c "$1" -a "$(srv_domain):$(srv_port)" --format toml 2>/dev/null); }
gw_key() { tt_export "$1" | py key-encode; }
show_user() {
  local n=$1 l
  l=$(tt_link "$n") && [[ -n $l ]] || { err "Не удалось сформировать ссылку для $n"; return 1; }
  card "Пользователь $n"
  KV_W=9 kv "Сервер" "$(srv_domain):$(srv_port)"
  KV_W=9 kv "Логин" "$n"
  KV_W=9 kv "Пароль" "$(creds get "$n" 2>/dev/null)"
  card_end
  printf '\n  %s\n' "$l"
  command -v qrencode >/dev/null 2>&1 && { echo; qrencode -t ansiutf8 -m 2 "$l" 2>/dev/null | sed 's/^/  /'; }
  note "Приложение TrustTunnel или AdGuard VPN: «Добавить по ссылке» или отсканируйте QR-код."
}
show_key() {
  local k; k=$(gw_key "$1") || { err "Не удалось сформировать ключ"; return 1; }
  card "Ключ подключения шлюза · $1"
  card_line "На шлюзе запустите установку и вставьте эту строку, когда она спросит"
  card_line "«Ключ подключения» (на готовом шлюзе: hytr endpoint)."
  card_end
  printf '\n%s\n\n' "$k"
  note "В ключе пароль — не публикуйте его. Показать снова: hytr key $1"
}
pick_user() { local -a us; mapfile -t us < <(user_names); pick_from "$1" "${2:-Пользователь}" "${us[@]}"; }
users_table() { C_OK="$c_ok" C_DIM="$c_dim" C_0="$c_0" py users; }

u_add() {
  local n=${1:-} p=${2:-} b
  if [[ -z $n ]]; then
    note "Латиница, цифры, точка, _ и -. Для шлюза удобно отдельное имя, например gw."
    ask n "Имя нового пользователя" "" "$NAME_RE" "До 32 символов: латиница, цифры, . _ -"
  fi
  creds exists "$n" 2>/dev/null && die "Пользователь $n уже есть"
  b=$(creds_backup) || { warn "Не удалось сохранить пользователей"; return 1; }
  creds add "$n" "$p" >/dev/null || return 1
  srv_restart_checked "$b" || return 1
  ok "Пользователь $n добавлен"
  show_user "$n"
}
u_del() {
  local n=${1:-} b
  [[ -n $n ]] || { pick_user n "Кого удалить" && yesno "Удалить $n? Его устройства отключатся" n; } || return 0
  creds exists "$n" 2>/dev/null || die "Пользователя «$n» нет"
  b=$(creds_backup) || { warn "Не удалось сохранить пользователей"; return 1; }
  creds del "$n" || return 1
  srv_restart_checked "$b" && ok "Пользователь $n удалён"
}
u_pass() {
  local n=${1:-} p=${2:-} b
  [[ -n $n ]] || pick_user n "Чей пароль сменить" || return 1
  creds exists "$n" 2>/dev/null || die "Пользователя «$n» нет"
  b=$(creds_backup) || { warn "Не удалось сохранить пользователей"; return 1; }
  creds passwd "$n" "$p" >/dev/null || return 1
  srv_restart_checked "$b" || return 1
  ok "Пароль $n изменён — прежние ссылки больше не работают"
  show_user "$n"
}
u_limits() {
  local n h2 h3 b
  pick_user n "Кому задать лимит" || return 1
  note "Сколько одновременных подключений разрешено (0 — без ограничений)."
  ask h2 "HTTP/2 (TCP)" "0" '^[0-9]{1,4}$' "Число от 0 до 1000"
  ask h3 "HTTP/3 (QUIC)" "0" '^[0-9]{1,4}$' "Число от 0 до 1000"
  b=$(creds_backup) || { warn "Не удалось сохранить пользователей"; return 1; }
  creds limits "$n" "$h2" "$h3" || return 1
  srv_restart_checked "$b" && ok "Лимиты $n заданы"
}

# ── настройки ────────────────────────────────────────────────────────────────
srv_set() { settings_transaction srv_apply "$@"; }
s_dns() {
  dns_explain_app; note "Сейчас: $(dns_name "$(cf APP_DNS)")"
  APP_DNS=$(cf APP_DNS); pick_app_dns app
  [[ $APP_DNS == "$(cf APP_DNS)" ]] && { note "Без изменений"; return 0; }
  conf_set APP_DNS "$APP_DNS"
  ok "DNS для приложений: $(dns_name "$APP_DNS")"
  note "Он попадает в ссылки: отправьте пользователям новые (пункт «Ссылка и QR-код»)."
}
s_theme() {
  local t
  section "Сайт-заглушка" "Его видит любой, кто откроет $(hytr_site_url "$(cf DECOY_DOMAIN "$(srv_domain)")" "$(srv_port)" "$(cf CERT_CLIENT)") в браузере." "Сейчас: $(theme_name "$(cf THEME)")"
  choose_theme t "$(cf THEME random)"
  conf_set THEME "$t"
  srv_decoy && ok "Сайт обновлён: $(theme_name "$t")"
}
s_authcode() {
  local v
  section "Ответ на чужие запросы" "Что сервер отвечает на попытку подключиться без пароля (в том числе CONNECT)." \
    "404 выглядит как обычный сайт; 407 — стандартный ответ прокси, он выдаёт VPN." "Сейчас: $(cf AUTH_CODE 404)"
  choose v "" "$(cf AUTH_CODE 404)" \
    "404|404 Not Found|как у обычного сайта · рекомендуется" \
    "403|403 Forbidden|доступ запрещён" \
    "405|405 Method Not Allowed|метод не поддерживается" \
    "407|407 Proxy Auth Required|только если старое приложение не подключается"
  [[ $v == "$(cf AUTH_CODE 404)" ]] && { note "Без изменений"; return 0; }
  run "Применение" srv_set AUTH_CODE "$v" && ok "Ответ на чужие запросы: $v"
}
deny_list() { grep -vE '^\s*(#|$)' "$ETC/deny.list" 2>/dev/null || true; }
s_deny() {
  local c a
  while :; do
    section "Запрещённые адреса" "Сети, куда пользователи VPN не смогут подключаться (например, локальная сеть сервера)." \
      "Служебные 169.254.0.0/16 и fe80::/10 запрещены всегда."
    if [[ -n $(deny_list) ]]; then deny_list | sed 's/^/    /'; else note "  своих запретов нет"; fi
    echo; MI_W=28
    mi 1 "Запретить сеть или адрес"; mi 2 "Снять запрет"; mi 0 "Назад"
    mpick c
    case $c in
      1) a=; ask a "Сеть или адрес (например 192.168.0.0/16)" "" '^[0-9a-fA-F:.]+(/[0-9]{1,3})?$' "Нужен IP-адрес или сеть"
         grep -qxF "$a" "$ETC/deny.list" 2>/dev/null || echo "$a" >>"$ETC/deny.list"
         run "Применение" srv_apply && ok "Запрещено: $a" ;;
      2) a=; ask a "Какой запрет снять" "" '^[0-9a-fA-F:./]+$' "Введите адрес из списка"
         grep -qxF "$a" "$ETC/deny.list" 2>/dev/null || { warn "Такой записи нет"; continue; }
         grep -vxF "$a" "$ETC/deny.list" >"$ETC/deny.list.new"; mv -f "$ETC/deny.list.new" "$ETC/deny.list"
         run "Применение" srv_apply && ok "Запрет снят: $a" ;;
      0|"") return 0 ;;
      *) warn "Введите 0, 1 или 2" ;;
    esac
  done
}
s_cert() {
  section "Сертификат" "$(cert_label) · $(srv_domain)${CFG[DECOY_DOMAIN]:+, ${CFG[DECOY_DOMAIN]}} · осталось $(cert_days) дн." \
    "Продлевается сам (проверка раз в сутки); сервер подхватывает его без разрыва подключений."
  if [[ $(cf CERT_CLIENT) == teleport || $(cf CERT_CLIENT) == external || $(cf CERT_CLIENT) == traefik ]]; then note "Продлением управляет внешний источник; HYTR только проверяет и синхронизирует копию."; cert_renew_check; return; fi
  [[ $(cf CERT_CLIENT) == self ]] && { note "Тестовый сертификат не продлевается."; return 0; }
  echo; MI_W=24
  mi 1 "Проверить продление" "продлит, только если пора"
  mi 2 "Перевыпустить сейчас" "расходует квоту Let's Encrypt"
  mi 0 "Назад"
  local c; mpick c
  case $c in
    1) run "Проверка продления сертификата" cert_renew_check ;;
    2) yesno "Перевыпустить? У Let's Encrypt лимит — 5 одинаковых сертификатов в неделю" n && run "Перевыпуск сертификата" cert_renew_force ;;
  esac
  return 0
}

# ── состояние, обновление, удаление ──────────────────────────────────────────
srv_status() {
  local c d ip dnsip
  section "Сервер $(srv_domain)"
  KV_W=16
  kv "TrustTunnel" "$(dot_state trusttunnel) · $(bin_version "$TT_DIR")"
  kv "Адрес" "$(srv_domain):$(srv_port) (TCP + UDP)"
  kv "Пользователи" "$(creds count) · онлайн $(py users --online)"
  kv "DNS приложений" "$(dns_name "$(cf APP_DNS)")"
  kv "Сертификат" "$(cert_label) · $(cert_days) дн."
  if [[ $(cf CERT_CLIENT) == traefik ]]; then kv "Сайт Traefik" "$(hytr_site_url "$(cf DECOY_DOMAIN "$(srv_domain)")" "$(srv_port)" traefik)"; fi
  kv "IPv6 на выходе" "$([[ $(cf IPV6_EGRESS 0) == 1 ]] && echo включён || echo 'выключен (сайты открываются по IPv4)')"
  section "Проверки"
  chk() { if eval "$2"; then ok "$1"; else err "$1"; fi; }
  chk "TrustTunnel работает" 'systemctl is-active --quiet trusttunnel'
  chk "Порт $(srv_port): TCP (HTTP/2) и UDP (HTTP/3)" 'ss -Hlnt "sport = :$(srv_port)" | grep -q . && ss -Hlnu "sport = :$(srv_port)" | grep -q .'
  chk "nginx работает (сайт и продление сертификата)" 'systemctl is-active --quiet nginx'
  for d in "$(srv_domain)" ${CFG[DECOY_DOMAIN]:+"${CFG[DECOY_DOMAIN]}"}; do
    c=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 8 --resolve "$d:$(srv_port):127.0.0.1" "https://$d:$(srv_port)/" 2>/dev/null || true)
    chk "Внутренний HTTPS TrustTunnel: $d:$(srv_port)" '[[ $c == 200 ]]'
  done
  if [[ $(cf CERT_CLIENT) != self ]]; then
    ip=$(public_ip)
    for d in "$(srv_domain)" ${CFG[DECOY_DOMAIN]:+"${CFG[DECOY_DOMAIN]}"}; do
      if dnsip=$(hytr_server_dns_check "$d" "$ip"); then ok "DNS: $d: $dnsip"
      else err "DNS: $d: $dnsip"; fi
    done
  fi
  section "Подключения"; users_table
}
# ── установка ────────────────────────────────────────────────────────────────
srv_preflight_ports() {
  local p who svc
  local -a ports=("$PORT")
  if hytr_srv_uses_webroot; then ports=(80 "$PORT"); fi
  for p in "${ports[@]}"; do
    who=$(port_users tcp "$p")
    [[ -z $who || $who == *nginx* || $who == *trusttunnel* ]] && continue
    warn "Порт $p/tcp занят: $who"
    svc=; case $who in *apache2*) svc=apache2 ;; *httpd*) svc=httpd ;; esac
    if [[ -n $svc ]] && yesno "Остановить и отключить $svc? Порты 80 и $PORT нужны серверу" n; then
      systemctl disable --now "$svc" >>"$LOG" 2>&1 || true; sleep 1
      [[ -z $(port_users tcp "$p") ]] && { ok "$svc остановлен и отключён"; continue; }
    fi
    yesno "Продолжить с занятым портом? Сервер может не запуститься" n || die "Освободите порт $p и запустите установку снова"
  done
  who=$(port_users udp "$PORT")
  [[ -n $who && $who != *trusttunnel* ]] && warn "Порт $PORT/udp занят ($who) — HTTP/3 работать не будет"
  if hytr_srv_uses_webroot; then ok "Проверка портов 80/tcp и $PORT tcp+udp завершена"; else ok "Проверка порта $PORT tcp+udp завершена; TCP/80 для сертификата не нужен"; fi
}
norm_domain() { local d=${1,,}; d=${d//[[:space:]]/}; d=${d#http://}; d=${d#https://}; d=${d%%/*}; d=${d%%:*}; printf '%s' "${d%.}"; }
v_domain() { [[ $(norm_domain "$1") =~ $DOMAIN_RE ]]; }
v_domain_or_dash() { [[ $1 == - ]] || v_domain "$1"; }
v_port() { [[ $1 =~ ^[0-9]{1,5}$ ]] && (( 10#$1 >= 1 && 10#$1 <= 65535 )); }
v_users() { local n seen=" "; for n in $1; do [[ $n =~ $NAME_RE && $seen != *" $n "* ]] || return 1; seen+="$n "; done; [[ $seen != " " ]]; }

srv_questions() {
  local ip r existing t dd ac
  ip=$(public_ip)
  section "Домен" \
    "DNS: A → ${ip:-IPv4 этого сервера}; AAAA → глобальный IPv6 этого VPS. Для IPv6-only достаточно AAAA." \
    "По этому имени подключается VPN, а посторонние видят обычный сайт." \
    "Лучше нейтральное имя: www, cdn, mail. В Cloudflare — режим «DNS only»."
  DOMAIN=${DOMAIN:-}; [[ -n $DOMAIN ]] || DOMAIN=
  ask DOMAIN "Домен сервера" "$(cf DOMAIN)" "" "Нужно доменное имя, например www.example.com" v_domain
  DOMAIN=$(norm_domain "$DOMAIN")
  hytr_hosts_prepare "$DOMAIN"
  if r=$(hytr_server_dns_check "$DOMAIN" "$ip"); then ok "$DOMAIN: $r"
  else warn "$DOMAIN: $r. Перед новым выпуском сертификата DNS будет проверен повторно."; fi

  EMAIL=${EMAIL:-$(cf EMAIL)}

  existing=$(user_names | tr '\n' ' ' | sed 's/ $//')
  if [[ -n $existing ]]; then
    USERS=; section "Пользователи"; ok "Сохраняются: $existing"
  else
    section "Пользователи" "Имена через пробел — каждому своя ссылка и пароль." \
      "Для шлюза заведите отдельного пользователя, например gw."
    USERS=${USERS:-}; ask USERS "Пользователи" "phone gw" "" "Латиница, цифры, . _ - (до 32 символов), без повторов" v_users
  fi

  hytr_app_dns_install

  THEME=${THEME:-$(cf THEME random)}; ACME_CLIENT=${ACME_CLIENT:-$(cf ACME_CLIENT acme)}
  DECOY_DOMAIN=${DECOY_DOMAIN:-$(cf DECOY_DOMAIN)}
  echo
  if yesno "Дополнительные параметры сайта-заглушки?" n; then
    section "Сайт-заглушка" "Его видит любой, кто откроет домен в браузере."
    t=$THEME; THEME=; choose_theme THEME "$t"
    section "Второе имя для сайта" "Обычно не нужно: сайт открывается по тому же домену." \
      "Если указать второе имя, оба попадут в сертификат. «-» — не нужно."
    dd=${DECOY_DOMAIN:--}; DECOY_DOMAIN=; ask DECOY_DOMAIN "Второе имя" "$dd" "" "Доменное имя или «-»" v_domain_or_dash
  fi
  [[ $DECOY_DOMAIN == - ]] && DECOY_DOMAIN=
  DECOY_DOMAIN=$(norm_domain "$DECOY_DOMAIN"); [[ $DECOY_DOMAIN == "$DOMAIN" ]] && DECOY_DOMAIN=
  hytr_hosts_prepare "$DECOY_DOMAIN"
  if [[ ${CERT_SELF_SIGNED:-0} != 1 ]]; then
    hytr_srv_choose_cert || die "Не удалось подготовить сертификат"
    if hytr_srv_uses_webroot && [[ -t 0 && -z $EMAIL ]]; then
      section "E-mail" "Для выпуска сертификата Let's Encrypt; можно пропустить."
      ask EMAIL "E-mail" "$(cf EMAIL)" '^([^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+)?$' "Похоже, в адресе ошибка"
    fi
    if hytr_srv_uses_webroot && [[ $PORT != 443 ]]; then warn "Проверка Let's Encrypt идёт через 80/tcp"; fi
  fi

  hytr_egress_select HYTR_EGRESS_IP || die "Не удалось получить список выходных IP"
  card "Проверьте настройки"
  kv "Выход пользователей" "${HYTR_EGRESS_IP:-основной IP-адрес}"
  kv "Сервер" "$DOMAIN:$PORT  (TCP + UDP)"
  kv "Сайт-заглушка" "$(hytr_site_url "${DECOY_DOMAIN:-$DOMAIN}" "$PORT" "$HYTR_SRV_CERT_MODE") · тема: $(theme_name "$THEME")"
  if [[ ${CERT_SELF_SIGNED:-0} == 1 ]]; then kv "Сертификат" "самоподписанный (тестовый стенд)"
  else
    case $HYTR_SRV_CERT_MODE in
      teleport) kv "Сертификат" "Teleport ACME" ;;
      traefik) kv "Сертификат" "Traefik ACME" ;;
      external) kv "Сертификат" "Готовые PEM-файлы" ;;
      *) kv "Сертификат" "Let's Encrypt · $([[ $ACME_CLIENT == certbot ]] && echo certbot || echo acme.sh)${EMAIL:+ · $EMAIL}" ;;
    esac
  fi
  kv "Пользователи" "${USERS:-$existing}"
  kv "DNS приложений" "$(dns_name "$APP_DNS")"
  kv "TrustTunnel" "${TT_VERSION:-последняя стабильная версия}"
  card_end
  echo
  yesno "Начать установку?" y || die "Отменено — ничего не изменено"
}

srv_install() {
  local HYTR_SRV_CERT_MODE=${HYTR_SERVER_CERT_MODE:-} HYTR_SRV_SOURCE= HYTR_SRV_KEY= HYTR_SRV_STAGE= ACME_CLIENT_OVERRIDE=${ACME_CLIENT:-}
  local old_client old_dir old_source old_pem old_key old_egress HYTR_EGRESS_IP
  if [[ ${CERT_SELF_SIGNED:-0} == 1 ]]; then HYTR_SRV_CERT_MODE=self; fi
  case $HYTR_SRV_CERT_MODE in ""|teleport|external|traefik|acme|certbot|self) ;; *) die "Недопустимый HYTR_SERVER_CERT_MODE" ;; esac
  old_client=$(cf CERT_CLIENT); old_dir=$(cf HYTR_SERVER_CERT_DIR); old_source=$(cf HYTR_SERVER_TP_SOURCE)
  old_pem=$(cf HYTR_SERVER_PEM_CERT); old_key=$(cf HYTR_SERVER_PEM_KEY); old_egress=$(cf EGRESS_IP)
  steps 7
  step "Проверка системы"
  ok "$(sys_line)"
  arch >/dev/null || die "Процессор $(uname -m) не поддерживается: нужен x86_64 или aarch64"
  if hytr_is_link; then
    PORT=$(cf LINK_TT_PORT)
    srv_valid_port "$PORT" || die "Некорректный порт пары"
    note "Порт TrustTunnel: $PORT (TCP + UDP, из сопряжения)"
  else srv_select_port; fi
  hytr_traefik_tt_port_check "$PORT" || die "Конфликт с TP"
  srv_questions
  srv_preflight_ports
  conf_set ROLE server DOMAIN "$DOMAIN" DECOY_DOMAIN "$DECOY_DOMAIN" PORT "$PORT" EMAIL "$EMAIL" ACME_CLIENT "$ACME_CLIENT" \
    THEME "$THEME" APP_DNS "$APP_DNS" AUTH_CODE "$(cf AUTH_CODE 404)" \
    IPV6_EGRESS "$(cf IPV6_EGRESS 0)" EGRESS_IP "$HYTR_EGRESS_IP" || die "Не удалось сохранить параметры сервера"

  step "Подготовка системы"
  ensure_swap
  run "Установка пакетов (nginx, python3, openssl, gnupg)" srv_pkgs || die "Пакеты не установились"
  [[ -f $ETC/nginx.conf.orig || ! -f /etc/nginx/nginx.conf ]] || cp -a /etc/nginx/nginx.conf "$ETC/nginx.conf.orig"
  if [[ ${CERT_SELF_SIGNED:-0} != 1 ]] && hytr_srv_uses_webroot; then
    if [[ $ACME_CLIENT == certbot ]]; then run "Установка certbot" certbot_install || die "Не удалось установить certbot"
    else run "Установка acme.sh" acme_install || die "Не удалось установить acme.sh (нет доступа к github.com?)"; fi
  fi

  step "TrustTunnel"
  local ver=${TT_VERSION:-$TT_PINNED}
  [[ "v${ver#v}" == "$TT_PINNED" ]] || die "Версия TrustTunnel не утверждена реестром"
  run "Загрузка и проверка утверждённых компонентов" hytr_components_bootstrap || die "Не удалось установить TrustTunnel"
  conf_set TT_VERSION "$TT_PINNED" || die "Не удалось сохранить версию"
  ok "TrustTunnel: $TT_PINNED"

  step "Сайт-заглушка"
  install -d -m 755 "$STATE" "$ACME_ROOT"
  srv_decoy || die "Не удалось создать сайт"
  ok "Сайт готов — $(theme_name "$(cf THEME random)")"
  local s; s=$(mktemp -d); srv_nginx_main >"$s/nginx.conf"
  apply_manifest "$s" "nginx.conf|/etc/nginx/nginx.conf|644|root:root|nginx" true || die "nginx не принял настройки. Журнал: $LOG"
  rm -rf "${s:?}"
  case $(fw_kind) in
    none) if hytr_srv_uses_webroot; then note "TCP/80 нужен для ACME"; fi
      if hytr_is_link; then note "TrustTunnel — приватный канал (nft guard)"; else note "Проверьте доступность $PORT tcp+udp у хостера"; fi ;;
    *) if hytr_srv_uses_webroot; then fw_open 80/tcp || die "ACME firewall"; ok "TCP/80 для ACME открыт"; fi
      if hytr_is_link; then ok "TrustTunnel — приватный канал"; else fw_open "$PORT/tcp" "$PORT/udp" || die "Не удалось открыть порты"; ok "Файрвол: открыты $PORT tcp+udp"; fi ;;
  esac

  step "Сертификат"
  if [[ ${CERT_SELF_SIGNED:-0} == 1 ]]; then
    if [[ $(cf CERT_CLIENT) != self ]] || ! cert_names_ok; then run "Самоподписанный сертификат" cert_self || die "Не удалось создать сертификат"; else cert_hook_write; fi
    conf_set CERT_CLIENT self
    warn "Тестовый режим: самоподписанный сертификат (уходит в ссылки и ключ шлюза)"
  elif [[ $HYTR_SRV_CERT_MODE == teleport || $HYTR_SRV_CERT_MODE == external || $HYTR_SRV_CERT_MODE == traefik ]]; then
    [[ -s $HYTR_SRV_STAGE/fullchain.pem && -s $HYTR_SRV_STAGE/privkey.pem ]] || die "Снимок TLS отсутствует"
    if [[ $HYTR_SRV_CERT_MODE == teleport ]]; then
      conf_set CERT_CLIENT teleport HYTR_SERVER_CERT_DIR "$HYTR_SRV_STAGE" HYTR_SERVER_TP_SOURCE "$HYTR_SRV_SOURCE" HYTR_SERVER_PEM_CERT "" HYTR_SERVER_PEM_KEY "" || die "Сохранение источника TLS"
    else
      conf_set CERT_CLIENT "$HYTR_SRV_CERT_MODE" HYTR_SERVER_CERT_DIR "$HYTR_SRV_STAGE" HYTR_SERVER_TP_SOURCE "" HYTR_SERVER_PEM_CERT "$HYTR_SRV_SOURCE" HYTR_SERVER_PEM_KEY "$HYTR_SRV_KEY" || die "Сохранение источника TLS"
    fi
    ok "Сертификат проверен; копия синхронизируется автоматически"
  elif [[ $(cf CERT_CLIENT) == "$ACME_CLIENT" ]] && cert_names_ok && (( $(cert_days) > 20 )); then
    cert_hook_write; ok "Действующий сертификат: ещё $(cert_days) дн. — Let's Encrypt не трогаю"
  else
    local ip r bad d
    ip=$(public_ip)
    while :; do
      bad=0
      for d in "$DOMAIN" ${DECOY_DOMAIN:+"$DECOY_DOMAIN"}; do
        if r=$(hytr_server_dns_check "$d" "$ip"); then ok "DNS: $d: $r"
        else err "DNS: $d: $r"; bad=1; fi
      done
      (( bad )) || break
      note "  Let's Encrypt проверит домен по этой записи. Обычно она появляется за 1–10 минут."
      yesno "Проверить ещё раз?" y || die "Исправьте A/AAAA и запустите установку снова"
    done
    for d in "$DOMAIN" ${DECOY_DOMAIN:+"$DECOY_DOMAIN"}; do
      hytr_server_acme_ipv6 "$d" "$ip" || die "IPv6 HTTP-01: проверьте DNS и доступность TCP/80"
    done
    until run "Выпуск сертификата Let's Encrypt" cert_issue; do
      note "  Частые причины: закрыт 80/tcp у хостера, домен за CDN-прокси, запись ещё не обновилась."
      yesno "Попробовать ещё раз?" y || die "Без сертификата сервер не запустится. Исправьте и запустите установку снова"
    done
    conf_set CERT_CLIENT "$ACME_CLIENT"
    ok "Сертификат на $(cert_days) дн., продлевается сам"
  fi

  step "Запуск сервера"
  local u
  for u in $USERS; do creds exists "$u" 2>/dev/null || { creds add "$u" >/dev/null && ok "Пользователь $u создан"; }; done
  [[ $(creds count) -gt 0 ]] || die "Нет ни одного пользователя"
  if ! run "Настройка и запуск TrustTunnel" srv_apply; then
    conf_set EGRESS_IP "$old_egress" || warn "Не удалось вернуть выходной IP"
    if [[ -n $old_client ]]; then
      conf_set CERT_CLIENT "$old_client" HYTR_SERVER_CERT_DIR "$old_dir" HYTR_SERVER_TP_SOURCE "$old_source" HYTR_SERVER_PEM_CERT "$old_pem" HYTR_SERVER_PEM_KEY "$old_key" || warn "Не удалось вернуть параметры TLS"
    fi
    die "Сервер не запустился. Журнал: $LOG"
  fi
  systemctl enable trusttunnel >>"$LOG" 2>&1
  [[ -f /etc/systemd/system/tt-cert.timer ]] && systemctl enable --now tt-cert.timer >>"$LOG" 2>&1
  ok "TrustTunnel слушает $PORT: HTTP/2 (TCP) и HTTP/3 (QUIC)"

  if [[ $(cf CERT_CLIENT) == traefik ]]; then
    hytr_traefik_site "${DECOY_DOMAIN:-$DOMAIN}" || { err "Traefik: не удалось зарегистрировать маршрут сайта"; return 1; }
    ok "Traefik: зарегистрирован маршрут $(hytr_site_url "${DECOY_DOMAIN:-$DOMAIN}" "$PORT" traefik)"
  fi
  step "Проверка"
  srv_status >/dev/null 2>&1 || true
  srv_health && ok "Сервер отвечает, сайт-заглушка открывается" || warn "Проверьте состояние: hytr status"

  printf '\n  %s✓ Сервер TrustTunnel готов%s\n' "$c_ok$c_b" "$c_0"
  card "Сервер"
  kv "Адрес" "$DOMAIN:$PORT"
  if [[ $(cf CERT_CLIENT) == traefik ]]; then kv "Сайт" "$(hytr_site_url "${DECOY_DOMAIN:-$DOMAIN}" "$PORT" traefik)"; elif hytr_is_link && [[ $(cf LINK_PUBLIC_TT 0) != 1 ]]; then kv "Сайт" "Доступен внутри приватного канала"; else kv "Сайт" "$(hytr_site_url "${DECOY_DOMAIN:-$DOMAIN}" "$PORT" "$(cf CERT_CLIENT)")"; fi
  kv "Сертификат" "$(cert_label)"
  kv "Управление" "hytr"
  kv "Ключ шлюза" "ttgw: — ниже, для VPS-1"
  kv "Ссылки" "tt:// — ниже, для приложений"
  kv "Журнал" "$LOG"
  card_end
  note "Маскировка: сервер выглядит как обычный сайт, но при пристальном анализе (объём и время трафика,"
  note "отпечаток TLS) VPN можно распознать. Это свойство любого VPN, а не настройки."
  hytr_server_exports || return 1
}
srv_pkgs() {
  case $PM in
    apt) pkg_install curl tar gnupg ca-certificates nginx python3 openssl iproute2; pkg_install qrencode || return 1 ;;
    dnf) pkg_install epel-release || true
         pkg_install curl tar gnupg2 ca-certificates nginx python3 openssl iproute; pkg_install qrencode policycoreutils-python-utils || true ;;
  esac
  local m; for m in nginx python3 openssl curl gpg ss; do command -v "$m" >/dev/null 2>&1 || { echo "нет $m"; return 1; }; done
}

# ── меню ─────────────────────────────────────────────────────────────────────
srv_settings_menu() {
  local c
  while :; do
    cls; banner "TrustTunnel" "настройки · $(srv_domain)"
    MI_W=32
    mi 1 "DNS для приложений" "$(dns_name "$(cf APP_DNS)")"
    mi 2 "Сайт-заглушка" "$(theme_name "$(cf THEME)")"
    mi 3 "Ответ на чужие запросы" "$(cf AUTH_CODE 404)"
    mi 4 "Лимит подключений пользователя"
    mi 5 "Запрещённые адреса" "$(deny_list | wc -l)"
    mi 6 "Сертификат" "$(cert_days) дн."
    mi 0 "Назад"
    mpick c
    case $c in
      1) (s_dns) ;; 2) (s_theme) ;; 3) (s_authcode) ;; 4) (u_limits) ;;
      5) (s_deny); conf_load; continue ;; 6) (s_cert) ;;
      0|"") return 0 ;;
      *) warn "Введите число от 0 до 6"; sleep 1; continue ;;
    esac
    conf_load; pause
  done
}
srv_menu() {
  local c n
  while :; do
    cls; banner "TrustTunnel" "сервер · $(srv_domain)"
    printf '  %s  %s%s · %s польз. · онлайн %s · сертификат %s дн.%s\n' "$(dot_state trusttunnel)" "$c_dim" \
      "$(bin_version "$TT_DIR")" "$(creds count)" "$(py users --online)" "$(cert_days)" "$c_0"
    MI_W=26
    mhead "Пользователи"
    mi 1 "Список и подключения"; mi 2 "Добавить"; mi 3 "Ссылка и QR-код"; mi 4 "Ключ для шлюза"
    mi 5 "Сменить пароль"; mi 6 "Удалить"
    mhead "Сервер"
    mi 7 "Проверка состояния"; mi 8 "Настройки" "DNS, сайт, сертификат ›"; mi 9 "Обслуживание" "обновления, журнал ›"
    mi 0 "Выход"
    mpick c
    case $c in
      1) echo; users_table ;;
      2) (u_add) ;;
      3) pick_user n "Чью ссылку показать" && (show_user "$n") ;;
      4) note "Ключ переносит на шлюз адрес сервера, логин и пароль одной строкой."; pick_user n "Для какого пользователя" && (show_key "$n") ;;
      5) (u_pass) ;;
      6) (u_del) ;;
      7) srv_status ;;
      8) srv_settings_menu; continue ;;
      9) maint_menu; continue ;;
      0|q|Q) echo; exit 0 ;;
      *) warn "Введите число от 0 до 9"; sleep 1; continue ;;
    esac
    conf_load; pause
  done
}

onoff() { [[ ${1:-0} == 1 ]] && echo "да" || echo "нет"; }

ep_host() { py ep host 2>/dev/null || echo "?"; }

ep_info() { py ep info 2>/dev/null || echo "?"; }

doh_name() {
  case ${1:-cloudflare} in
    cloudflare) echo "Cloudflare" ;; quad9) echo "Quad9" ;; google) echo "Google" ;; opendns) echo "OpenDNS" ;;
    custom) [[ ${2:-} == https://dns.nextdns.io/* ]] && echo "NextDNS" || echo "${2:-свой}" ;; *) echo "$1" ;;
  esac
}

ru_dns_name() {
  case ${1:-yandex} in
    yandex) echo "Яндекс" ;; yandex-doh) echo "Яндекс DoH" ;; system) echo "DNS хостера" ;;
    cloudflare-doh) echo "Cloudflare DoH" ;; quad9-doh) echo "Quad9 DoH" ;; google-doh) echo "Google DoH" ;;
    opendns-doh) echo "OpenDNS DoH" ;; custom) echo "${2:-свой}" ;; *) echo "$1" ;;
  esac
}

dns_explain_tunnel() {
  section "DNS для зарубежных и заблокированных сайтов" \
    "DNS-over-HTTPS (DoH, обычно TCP/443): используется sing-box для DNS-запросов, направленных через зарубежный выход." \
    "Запросы идут через TrustTunnel. Не изменяет системный DNS VPS и DNS в нативных ссылках tt://."
}

dns_explain_ru() {
  section "DNS для российских сайтов" \
    "Только для доменов из российских списков (банки, Госуслуги, маркетплейсы…)." \
    "Запросы идут напрямую с этого сервера, чтобы сайты отдавали российские адреса и открывались быстро." \
    "Протокол: DoH (HTTPS), UDP/53 либо системный DNS — в зависимости от выбора."
}

pick_doh() { # → DOH DOH_URL
  local k='' def=${DOH:-cloudflare} url
  [[ $def == custom && ${DOH_URL:-} == https://dns.nextdns.io/* ]] && def=nextdns
  choose k "" "$def" \
    "cloudflare|Cloudflare|1.1.1.1 · DoH" \
    "quad9|Quad9|9.9.9.9 · DoH, фильтрация вредоносных доменов" \
    "google|Google|8.8.8.8 · DoH" \
    "opendns|OpenDNS|208.67.222.222 · DoH (Cisco)" \
    "nextdns|NextDNS|DoH, ваш профиль с фильтрами" \
    "custom|Свой DoH|https://…"
  case $k in
    nextdns) url=; [[ ${DOH_URL:-} == https://dns.nextdns.io/* ]] && url=$DOH_URL; DOH_URL=
             note "Адрес профиля — в настройках NextDNS (my.nextdns.io), вида https://dns.nextdns.io/abc123"
             ask DOH_URL "Адрес профиля NextDNS" "$url" '^https://dns\.nextdns\.io/[A-Za-z0-9]+$' "Нужен адрес вида https://dns.nextdns.io/abc123"
             DOH=custom ;;
    custom) url=${DOH_URL:-}; DOH_URL=; ask DOH_URL "Адрес DoH" "$url" "$RE_DOH_URL" "Нужен адрес вида https://dns.example/dns-query"; DOH=custom ;;
    *) DOH=$k; DOH_URL= ;;
  esac
}

v_ru_custom() { [[ $1 =~ $RE_IPV4 || $1 =~ $RE_DOH_URL ]]; }

pick_ru_dns() { # → RU_DNS RU_DNS_CUSTOM
  local k='' c
  choose k "" "${RU_DNS:-yandex}" \
    "yandex|Яндекс|77.88.8.8 · UDP/53, без шифрования" \
    "yandex-doh|Яндекс DoH|российский, шифрованный" \
    "system|DNS хостера|настройки этого сервера" \
    "cloudflare-doh|Cloudflare DoH|1.1.1.1 · зарубежный, шифрованный" \
    "quad9-doh|Quad9 DoH|9.9.9.9 · зарубежный, шифрованный" \
    "google-doh|Google DoH|8.8.8.8 · зарубежный, шифрованный" \
    "opendns-doh|OpenDNS DoH|208.67.222.222 · зарубежный, шифрованный" \
    "custom|Свой|IPv4 или https://…"
  RU_DNS=$k; RU_DNS_CUSTOM=
  if [[ $k == custom ]]; then c=$(cf RU_DNS_CUSTOM); ask RU_DNS_CUSTOM "IPv4 или адрес DoH" "$c" "" "Нужен IPv4-адрес или https://…" v_ru_custom; fi
}

gw_exit_ip() { curl -q -fsS --noproxy '' -m 15 -x "socks5h://127.0.0.1:$TEST_PORT" https://api.ipify.org 2>/dev/null; }

gw_apply() {
  local s m rc=0
  [[ $(cf RU_DIRECT 0) == 1 ]] || true
  s=$(mktemp -d) || return 1
  m=$(gw_stage "$s") || { rm -rf "${s:?}"; return 1; }
  apply_manifest "$s" "$m" gw_reconcile || rc=1
  rm -rf "${s:?}"
  (( rc == 0 )) || return "$rc"
  if [[ $(cf RU_DIRECT 0) == 1 ]]; then systemctl enable --now tt-ru.timer >>"$LOG" 2>&1 || warn "Не удалось запустить таймер списков"; else systemctl disable --now tt-ru.timer >>"$LOG" 2>&1 || warn "Не удалось остановить таймер списков"; fi
  return "$rc"
}

gw_set() { settings_transaction gw_apply "$@"; }

gw_guard() {
  local data kind addr port endpoints='' dns='' a='' link_oif=''
  conf_load
  if hytr_is_link; then link_oif='oifname "wg-hytr" '; fi
  data=$(py guard-targets "$TTC_DIR/trusttunnel_client.toml") || return 1
  while read -r kind addr port; do
    [[ -n $kind ]] || continue
    case $kind in
      endpoint) endpoints+="${endpoints:+, }$addr . $port" ;;
      dns) dns+="${dns:+, }$addr" ;;
      *) return 1 ;;
    esac
  done <<<"$data"
  if [[ -n $endpoints ]]; then
    a+="meta skuid ttclient ${link_oif}ip daddr . tcp dport { $endpoints } accept"$'\n'
    a+="meta skuid ttclient ${link_oif}ip daddr . udp dport { $endpoints } accept"$'\n'
  else
    warn "hytr guard: нет разрешённых адресов сервера"
  fi
  if [[ -n $dns ]] && ! hytr_is_link; then
    a+="meta skuid ttclient ip daddr { $dns } udp dport 53 accept"$'\n'
    a+="meta skuid ttclient ip daddr { $dns } tcp dport 53 accept"$'\n'
  fi
  nft -f - <<NFT
table inet tt_guard
delete table inet tt_guard
table inet tt_guard {
  chain output {
    type filter hook output priority filter; policy accept;
    meta skuid ttclient oifname "lo" ct state established,related accept
    $a
    meta skuid ttclient counter reject
  }
  chain input {
    type filter hook input priority filter; policy accept;
    iifname != "lo" tcp dport $SOCKS_PORT drop
    iifname != "lo" udp dport $SOCKS_PORT drop
  }
}
NFT
}

ru_count() { # kind, SRS file → number of validated entries
  local decoded count
  decoded=$(mktemp) || return 1
  if ! timeout 60 "$SB_BIN" rule-set decompile --output "$decoded" "$2" >>"$LOG" 2>&1 ||
     ! count=$(py rule-count "$1" "$decoded" 2>>"$LOG"); then
    rm -f "$decoded"; return 1
  fi
  rm -f "$decoded"
  [[ $count =~ ^[1-9][0-9]*$ ]] || return 1
  printf '%s\n' "$count"
}

ru_fetch() { # url file kind — verify complete SRS, not just its header
  local i count
  for i in 1 2 3 4 5; do
    if curl -q -fsSL --proto '=https' --proto-redir '=https' --noproxy '' --connect-timeout 20 -m 180 --max-filesize 67108864 -x "socks5h://127.0.0.1:$TEST_PORT" -o "$2" "$1" 2>>"$LOG" &&
       count=$(ru_count "$3" "$2"); then
      printf '%s\n' "$count"; return 0
    fi
    echo "$(date '+%F %T') список: попытка $i не удалась ($1)" >>"$LOG"
    (( i < 5 )) && sleep $((i * 3))
  done
  return 1
}

ru_active_dir() {
  local gen
  gen=$(cf RU_GENERATION)
  if [[ -z $gen ]]; then printf '%s\n' "$RULES_DIR"
  elif [[ $gen =~ ^gen-[0-9]{14}-[a-zA-Z0-9]{6}$ ]]; then printf '%s\n' "$RULES_DIR/$gen"
  else return 1; fi
}

ru_gc() { # keep recent generations and every generation referenced by rollback/config
  local dir rc active
  active=$(ru_active_dir) || return 1
  while IFS= read -r dir; do
    [[ -n $dir && $dir != "$active" ]] || continue
    grep -RFq -- "$dir/" "$BK_DIR" /etc/sing-box/config.json 2>/dev/null; rc=$?
    if (( rc == 1 )); then rm -rf -- "$dir"; fi
  done < <(find "$RULES_DIR" -mindepth 1 -maxdepth 1 -type d -name 'gen-*' | sort -r | tail -n +13)
  return 0
}

ru_download() { # effective policy overrides (pairs), one immutable generation
  local kind tag url dst new old stage sets gen active validation fail=0 batch_changed=0
  RU_CHANGED=0
  install -d -m 755 "$RULES_DIR" || return 1
  py sets-init || return 1
  sets=$(py sets "$@") || return 1
  [[ -n $sets ]] || return 1
  active=$(ru_active_dir) || return 1
  stage=$(mktemp -d "$RULES_DIR/gen-$(date +%Y%m%d%H%M%S)-XXXXXX") || return 1
  gen=${stage##*/}
  printf '%s\n' "$sets" >"$stage/sources.conf" || { rm -rf "${stage:?}"; return 1; }
  files_equal "$stage/sources.conf" "$active/sources.conf" || batch_changed=1
  while read -r kind tag url; do
    [[ $tag =~ ^[a-z0-9][a-z0-9-]{0,80}$ && $url == https://* ]] || { fail=1; break; }
    dst=$active/$tag.srs
    if ! new=$(ru_fetch "$url" "$stage/$tag.srs" "$kind"); then
      warn "Не удалось скачать или проверить $tag (подробности: $LOG)"; fail=1; continue
    fi
    if ! files_equal "$stage/$tag.srs" "$dst"; then
      batch_changed=1
      if [[ -f $dst ]] && old=$(ru_count "$kind" "$dst"); then
        if (( new * 2 < old )); then
          warn "Список $tag уменьшился больше чем вдвое ($old → $new записей)"; fail=1; continue
        fi
      fi
    fi
    note "  ↓ $tag ($new записей, проверен)"
  done <<<"$sets"
  if (( fail )); then
    rm -rf "${stage:?}"; warn "Пакет отклонён, рабочее поколение не изменено"; return 1
  fi
  chmod 755 "$stage" && chmod 644 "$stage"/*.srs "$stage/sources.conf" || { rm -rf "${stage:?}"; return 1; }
  validation=$(mktemp -d) || { rm -rf "${stage:?}"; return 1; }
  if ! TT_SB_VERSION="$(sb_version)" py render singbox "$validation" RU_GENERATION "$gen" RU_DIRECT 1 "$@" ||
     ! "$SB_BIN" check -c "$validation/config.json" >>"$LOG" 2>&1; then
    rm -rf "${stage:?}" "${validation:?}"; warn "Новый набор не прошёл sing-box check"; return 1
  fi
  rm -rf "${validation:?}"
  if (( ! batch_changed )); then
    rm -rf "${stage:?}"
    # Keep reconciliation/health checks; apply_manifest skips identical files.
    if (( $# )); then gw_set "$@" || return 1; else gw_apply || return 1; fi
    date -Is >"$STATE/ru-last-check" || warn "Не удалось сохранить время проверки списков"
    return 0
  fi
  command -v restorecon >/dev/null 2>&1 && restorecon -R "$stage" 2>/dev/null || true
  # Only the config points to the new generation; the running instance sees no mixed batch.
  if gw_set RU_GENERATION "$gen" "$@"; then
    RU_CHANGED=1
    date -Is >"$STATE/ru-last-check" || warn "Не удалось сохранить время проверки списков"
    ru_gc
    return 0
  fi
  warn "Поколение не активировано; сохранено для диагностики: $stage"
  return 1
}

ru_update() {
  [[ $(cf RU_DIRECT 0) == 1 ]] || { note "Режим «российские сайты напрямую» выключен — обновлять нечего"; return 0; }
  ru_download || { warn "Обновление списков не выполнено"; return 1; }
  if (( RU_CHANGED )); then ok "Новое поколение списков проверено и применено"; else ok "Списки актуальны"; fi
}

ru_enable() {
  systemctl is-active --quiet sing-box || die "sing-box не запущен: списки скачиваются через туннель"
  note "Загружаю списки через туннель…"
  ru_download RU_DIRECT 1 || die "Режим не включён — прежняя конфигурация сохранена"
  ok "Российские сайты идут напрямую · DNS: $(ru_dns_name "$(cf RU_DNS yandex)" "$(cf RU_DNS_CUSTOM)") · списки обновляются раз в неделю"
}

ru_disable() { gw_set RU_DIRECT 0 && ok "Режим выключен: весь трафик идёт через TrustTunnel (списки и исключения сохранены)"; }

norm_dom() { py domain-normalize "$1"; }

ru_exc_change() {
  local kind=$1 d=$2 bk
  bk=$(mktemp -d) || return 1
  snapshot_files "$bk" "$ETC" ru-direct.list ru-proxy.list || { rm -rf "${bk:?}"; return 1; }
  if py domain-change "$kind" "$d" &&
     { [[ $(cf RU_DIRECT 0) != 1 ]] || gw_apply >>"$LOG" 2>&1; }; then
    rm -rf "${bk:?}"; return 0
  fi
  if restore_files "$bk" "$ETC" ru-direct.list ru-proxy.list &&
     { [[ $(cf RU_DIRECT 0) != 1 ]] || gw_apply >>"$LOG" 2>&1; }; then
    rm -rf "${bk:?}"; warn "Прежние исключения восстановлены"
  else
    warn "Откат исключений не подтверждён; копия: $bk"
  fi
  return 1
}

ru_exc_add() {
  local kind=$1 d=${2:-}
  [[ -n $d ]] || ask d "Домен (поддомены тоже)" "" "" ""
  d=$(norm_dom "$d") || return 1
  ru_exc_change "$kind" "$d" || return 1
  ok "$d и поддомены: $([[ $kind == direct ]] && echo напрямую || echo 'через туннель')$([[ $(cf RU_DIRECT 0) == 1 ]] || echo ' (после включения режима РФ)')"
}

ru_exc_del() {
  local d=${1:-}
  [[ -n $d ]] || { ru_exc_list; echo; ask d "Какой домен убрать" "" "" ""; }
  d=$(norm_dom "$d") || return 1
  ru_exc_change del "$d" || return 1
  ok "$d убран из исключений"
}

ru_exc_list() {
  section "Исключения"
  printf '  %sНапрямую (если нет более приоритетного защитного правила)%s\n' "$c_dim" "$c_0"; if [[ -s $EXC_D ]]; then sed 's/^/    /' "$EXC_D"; else note "    —"; fi
  printf '  %sВсегда через туннель%s\n' "$c_dim" "$c_0"; if [[ -s $EXC_P ]]; then sed 's/^/    /' "$EXC_P"; else note "    —"; fi
}

ru_set_policy() {
  local k=$1 v=$2
  case $k in RU_SUFFIX|RU_GEOIP|RU_GUARD) ;; *) return 1;; esac
  [[ $v == 0 || $v == 1 ]] || return 1
  [[ $k == RU_GUARD && $v == 0 ]] && warn "Защитный набор выключается по явному запросу"
  if [[ $(cf RU_DIRECT 0) != 1 ]]; then
    conf_set "$k" "$v" || return 1
  elif [[ $v == 1 && $k != RU_SUFFIX ]]; then
    ru_download "$k" "$v" || die "Нужный список не скачался или не применился"
  else
    gw_set "$k" "$v" || die "Не удалось применить"
  fi
  ok "Готово"
}

ru_status() {
  section "Российские сайты напрямую"; KV_W=23
  if [[ $(cf RU_DIRECT 0) == 1 ]]; then kv "Режим" "${c_ok}●${c_0} включён"; else kv "Режим" "${c_dim}○${c_0} выключен — всё идёт через туннель"; fi
  kv "DNS российских сайтов" "$(ru_dns_name "$(cf RU_DNS yandex)" "$(cf RU_DNS_CUSTOM)") · напрямую"
  kv "Домены .ru .su .рф" "$(onoff "$(cf RU_SUFFIX 1)")"
  kv "IP-адреса России" "$(onoff "$(cf RU_GEOIP 0)")"
  kv "Защита заблокированных" "$(onoff "$(cf RU_GUARD 1)")"
  local directory
  directory=$(ru_active_dir) || return 1
  if compgen -G "$directory/*.srs" >/dev/null; then
    kv "Поколение" "${directory##*/}"
    kv "Загружено SRS" "$(find "$directory" -maxdepth 1 -name '*.srs' | wc -l)"
    kv "Поколение создано" "$(date -r "$directory" '+%d.%m %H:%M')"
    local active
    active=$(python3 -c 'import json,sys; print(", ".join(x["tag"] for x in json.load(open(sys.argv[1])).get("route",{}).get("rule_set",[])) or "нет")' "${SB_CONF_PATH:-/etc/sing-box/config.json}" 2>/dev/null) || active=недоступно
    kv "Активные в конфиге" "$active"
    kv "Последняя проверка" "$(cat "$STATE/ru-last-check" 2>/dev/null || echo неизвестно)"
  fi
  return 0
}

tunnel_alive() { # по IP, без DNS: любой HTTP-ответ — туннель работает
  local u c
  for u in https://1.1.1.1/cdn-cgi/trace https://9.9.9.9/; do
    c=$(curl -q -s --noproxy '' -o /dev/null -w '%{http_code}' -m 12 -x "socks5h://127.0.0.1:$SOCKS_PORT" "$u" 2>/dev/null)
    [[ -n $c && $c != 000 ]] && return 0
  done
  return 1
}

watchdog() { # раз в минуту по таймеру: туннель жив? нет — перезапуск клиента и уведомление
  local st=$STATE/watchdog fails=0 since=0 now
  now=$(date +%s)
  [[ -r $st ]] && read -r fails since <"$st"
  if tunnel_alive; then
    if (( fails >= 3 )); then
      tg_send "✅ Туннель снова работает (простой $(( (now - since) / 60 )) мин)"
      echo "$(date '+%F %T') туннель восстановлен" >>"$LOG"
    fi
    echo "0 0" >"$st"; return 0
  fi
  fails=$((fails + 1)); (( since )) || since=$now
  echo "$fails $since" >"$st"
  echo "$(date '+%F %T') сторож: туннель не отвечает (попытка $fails)" >>"$LOG"
  (( fails == 2 || fails % 10 == 0 )) && systemctl restart trusttunnel-client
  (( fails == 3 )) && tg_send "⚠️ Туннель TrustTunnel не работает с $(date -d "@$since" '+%H:%M'). Перезапуск клиента не помог; устройства без интернета."
  return 0
}

endpoint_rollback() {
  local bk=$1
  if restore_files "$bk" "$ETC" endpoint.json endpoint.ip && gw_apply >>"$LOG" 2>&1; then
    rm -rf "${bk:?}"; warn "Прежний сервер и IP восстановлены"
  else
    warn "Откат не подтверждён; резервная копия: $bk"
  fi
  return 1
}

gw_repin() {
  [[ $(cf PIN_MODE pin) == pin ]] || { warn "Закрепление IP выключено"; return 1; }
  local bk; bk=$(mktemp -d) || return 1
  snapshot_files "$bk" "$ETC" endpoint.json endpoint.ip || { rm -rf "${bk:?}"; return 1; }
  if py ep pin >>"$LOG" 2>&1 && run "Переподключение" gw_apply; then
    rm -rf "${bk:?}"; ok "IP сервера закреплён заново: $(cat "$ETC/endpoint.ip" | tr '\n' ' ')"; return 0
  fi
  endpoint_rollback "$bk"
}

udp_works() { py udp-test "$SOCKS_PORT"; }

gw_udp() { # auto|tunnel|block
  local m=${1:-auto}
  case $m in auto|tunnel|block) ;; *) die "Режим UDP: auto, tunnel или block" ;; esac
  if [[ $m == auto ]]; then if udp_works; then m=tunnel; else m=block; fi; fi
  gw_set UDP_MODE "$m" || die "Не удалось применить"
  ok "Режим UDP: $m — $([[ $m == tunnel ]] && echo 'UDP идёт через туннель' || echo 'UDP наружу не выпускается, браузеры переходят на TCP')"
}

sb_version() { "$SB_BIN" version 2>/dev/null | awk 'NR==1{print "v"$3}'; }

# shellcheck shell=bash
# Separate edition entry point. Shared service paths are deliberately exclusive.
RULES_DIR=$STATE/rulesets
EXC_D=$ETC/ru-direct.list
EXC_P=$ETC/ru-proxy.list
RE_DOH_URL='^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~%/-]*)?$'
RE_IPV4='^([0-9]{1,3}\.){3}[0-9]{1,3}$'
HY_CONFIG=/etc/sing-box/config.json
FW_LEDGER=$ETC/hytr-firewall
HY_MARK=0x54544832
# 1 — изменение не затрагивает туннель: его недоступность не должна откатывать результат.
HY_TUNNEL_OPTIONAL=0

# Port ownership: never close a rule that was already present before installation.
fw_open() {
  local p kind zone iface
  kind=$(fw_kind)
  case $kind in
    firewalld)
      iface=${HYTR_FW_IF:-}; if [[ -z $iface ]]; then iface=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i=="dev"){print $(i+1);exit}}'); fi
      zone=$(firewall-cmd --get-zone-of-interface="$iface" 2>/dev/null) || zone=
      [[ -n $zone && $zone != "no zone" ]] || zone=$(firewall-cmd --get-default-zone) || return 1
      [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]] || return 1
      for p in "$@"; do
        [[ $p =~ ^[0-9]{1,5}/(tcp|udp)$ ]] || return 1
        if ! firewall-cmd --permanent --zone="$zone" --query-port="$p" >/dev/null 2>&1; then
          firewall-cmd --permanent --zone="$zone" --add-port="$p" >>"$LOG" 2>&1 || return 1
          printf 'firewalld-perm %s %s\n' "$zone" "$p" >>"$FW_LEDGER" || { firewall-cmd --permanent --zone="$zone" --remove-port="$p" >>"$LOG" 2>&1; return 1; }
        fi
        if ! firewall-cmd --zone="$zone" --query-port="$p" >/dev/null 2>&1; then
          firewall-cmd --zone="$zone" --add-port="$p" >>"$LOG" 2>&1 || return 1
          printf 'firewalld-runtime %s %s\n' "$zone" "$p" >>"$FW_LEDGER" || { firewall-cmd --zone="$zone" --remove-port="$p" >>"$LOG" 2>&1; return 1; }
        fi
      done ;;
    ufw)
      for p in "$@"; do
        [[ $p =~ ^[0-9]{1,5}/(tcp|udp)$ ]] || return 1
        # The comment identifies the exact rule owned by this edition.
        if LC_ALL=C ufw status | grep -Eq "^$p[[:space:]]+ALLOW"; then continue; fi
        ufw allow "$p" comment "hytr-${p//\//-}" >>"$LOG" 2>&1 || return 1
        printf 'ufw - %s\n' "$p" >>"$FW_LEDGER" || return 1
      done ;;
    none)
      note "Нет активного UFW/firewalld; существующий nftables не изменяется. Проверьте входные правила и firewall хостера." ;;
  esac
}
fw_close() {
  local kind zone p requested n tmp rc=0
  [[ -f $FW_LEDGER ]] || return 0
  tmp=$(mktemp "$ETC/.firewall.XXXXXX") || return 1
  while read -r kind zone p; do
    requested=0
    for n in "$@"; do [[ $n == "$p" ]] && requested=1; done
    if (( ! requested )); then printf '%s %s %s\n' "$kind" "$zone" "$p" >>"$tmp"; continue; fi
    case $kind in
      firewalld-perm)
        if systemctl is-active --quiet firewalld; then
          if firewall-cmd --permanent --zone="$zone" --query-port="$p" >/dev/null 2>&1; then
            firewall-cmd --permanent --zone="$zone" --remove-port="$p" >>"$LOG" 2>&1 || requested=0
          fi
        else requested=0; fi ;;
      firewalld-runtime)
        if systemctl is-active --quiet firewalld; then
          if firewall-cmd --zone="$zone" --query-port="$p" >/dev/null 2>&1; then
            firewall-cmd --zone="$zone" --remove-port="$p" >>"$LOG" 2>&1 || requested=0
          fi
        else requested=0; fi ;;
      ufw)
        if command -v ufw >/dev/null; then
          # Delete numbered rules from highest to lowest, only with our comment.
          while read -r n; do
            [[ -n $n ]] || continue
            ufw --force delete "$n" >>"$LOG" 2>&1 || requested=0
          done < <(LC_ALL=C ufw status numbered | awk -v tag="hytr-${p//\//-}" '$0 ~ ("# " tag "$") {x=$0; sub(/^\[[[:space:]]*/,"",x);sub(/\].*/,"",x);print x}' | sort -rn)
          if ! LC_ALL=C ufw status | grep -q '^Status: active'; then requested=0; fi
        else requested=0; fi ;;
      *) requested=0 ;;
    esac
    if (( ! requested )); then printf '%s %s %s\n' "$kind" "$zone" "$p" >>"$tmp"; rc=1; fi
  done <"$FW_LEDGER"
  mv -f "$tmp" "$FW_LEDGER" || return 1
  return "$rc"
}

hy_cert_check() {
  local host=$1 cert=$2 key=$3 ca pub1 pub2
  ca=/etc/ssl/certs/ca-certificates.crt
  [[ -r $ca ]] || ca=/etc/pki/tls/certs/ca-bundle.crt
  [[ -r $cert && -r $key && -r $ca ]] || return 1
  openssl x509 -in "$cert" -noout -checkend 3600 >/dev/null || return 1
  openssl verify -purpose sslserver -verify_hostname "$host" -CAfile "$ca" -untrusted "$cert" "$cert" >/dev/null || return 1
  pub1=$(openssl x509 -in "$cert" -pubkey -noout) && pub2=$(openssl pkey -in "$key" -passin pass: -pubout) || return 1
  [[ -n $pub1 && $pub1 == "$pub2" ]]
}
# Port hopping: клиент меняет UDP-порт назначения, nftables перенаправляет весь диапазон на порт Hysteria2.
# Диапазон не пересекается с эфемерными портами ядра: там живут исходящие сокеты самих служб.
hy_ephemeral() { cat /proc/sys/net/ipv4/ip_local_port_range 2>/dev/null || echo "32768 60999"; }
hy_hop_range() {
  local a b lo hi
  [[ $1 =~ ^([1-9][0-9]{3,4})-([1-9][0-9]{3,4})$ ]] || return 1
  a=${BASH_REMATCH[1]} b=${BASH_REMATCH[2]}
  (( a >= 1024 && a < b && b <= 65535 )) || return 1
  read -r lo hi < <(hy_ephemeral)
  (( b < lo || a > hi ))
}
v_hop() { [[ $1 == - || $1 == off ]] || hy_hop_range "$1"; }
hy_hop_help() { local lo hi; read -r lo hi < <(hy_ephemeral); echo "Нужен диапазон A-B в пределах 1024–65535 вне $lo-$hi, например 20000-30000"; }
hy_hop_busy() { # диапазон порт-Hysteria → чужие UDP-службы внутри диапазона
  local list
  list=$(ss -H -lun) || return 1
  awk -v a="${1%-*}" -v b="${1#*-}" -v main="$2" '
    $4 !~ /^(127\.|\[::1\])/ { p=$4; sub(/.*:/,"",p); p+=0; if (p>=a && p<=b && p!=main) print p }' <<<"$list" |
    sort -un | tr '\n' ' '
}
hy_hop_check() { # диапазон порт-Hysteria
  local busy
  hy_hop_range "$1" || { err "$(hy_hop_help)"; return 1; }
  busy=$(hy_hop_busy "$1" "$2") || { err "Не удалось проверить занятые порты"; return 1; }
  [[ -z $busy ]] || { err "В диапазоне $1 уже слушают другие UDP-службы: $busy"; return 1; }
}
hy_guard() {
  local dns uid hop port table='' table6='' listen
  listen=$(cf HY_LISTEN 0.0.0.0)
  if [[ $listen != :: && $listen != 0.0.0.0 ]]; then hytr_ipv6_assigned "$listen" || { err "Недоступен IPv6 входа"; return 1; }; fi
  uid=$(id -u sing-box) || return 1
  dns=$(python3 -I - "$HY_CONFIG" <<'PY'
import ipaddress,json,sys
for s in json.load(open(sys.argv[1]))["dns"]["servers"]:
    if s.get("tag")!="dns-ru": continue
    if s.get("type")=="local":
        print("ip daddr 127.0.0.0/8 tcp dport 53 accept")
        print("ip daddr 127.0.0.0/8 udp dport 53 accept")
    else:
        try: ip=ipaddress.IPv4Address(s["server"])
        except (ValueError,KeyError): continue
        p=int(s.get("server_port",53 if s.get("type")=="udp" else 443))
        assert 1<=p<=65535
        if s.get("type") in ("udp","tcp","https","tls"):
            proto="udp" if s["type"]=="udp" else "tcp"
            print(f"ip daddr {ip} {proto} dport {p} accept")
PY
) || return 1
  hop=$(cf HY_HOP); port=$(cf HY_PORT 4433)
  if [[ -n $hop ]]; then
    # Revalidate on every apply and service restart, not only in the interactive command.
    hy_valid_port "$port" || { err "Недопустимый порт Hysteria2"; return 1; }
    port=$((10#$port))
    hy_hop_check "$hop" "$port" || return 1
    table="table ip hytr_hop {
  chain prerouting {
    type nat hook prerouting priority dstnat; policy accept;
    iifname != \"lo\" fib daddr type local udp dport $hop counter redirect to :$port
  }
}"
  fi
  if [[ -n $hop && $listen != 0.0.0.0 ]]; then
    if [[ $listen == :: ]]; then
      table6="table ip6 hytr_hop {
  chain prerouting {
    type nat hook prerouting priority dstnat; policy accept;
    iifname != \"lo\" fib daddr type local udp dport $hop counter redirect to :$port
  }
}"
    else
      table=''
      table6="table ip6 hytr_hop {
  chain prerouting {
    type nat hook prerouting priority dstnat; policy accept;
    iifname != \"lo\" ip6 daddr $listen udp dport $hop counter dnat to [$listen]:$port
  }
}"
    fi
  fi
  # Обе семьи обновляются одной транзакцией; чужие таблицы не затрагиваются.
  nft -f - <<NFT
table ip hytr_hop
delete table ip hytr_hop
table ip6 hytr_hop
delete table ip6 hytr_hop
$table
$table6
table inet hytr_guard
delete table inet hytr_guard
table inet hytr_guard {
  chain output {
    type filter hook output priority filter; policy accept;
    meta skuid $uid jump singbox_output
  }
  chain singbox_output {
    ct state established,related accept
    meta mark $HY_MARK ip daddr 127.0.0.1 tcp dport $SOCKS_PORT accept
    meta mark $HY_MARK ip daddr 127.0.0.1 meta l4proto udp accept
    meta mark $HY_MARK counter reject
    $dns
    meta nfproto ipv6 counter reject
    fib daddr type local counter reject
    ip daddr { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4, 240.0.0.0/4 } counter reject
  }
  chain input {
    type filter hook input priority filter; policy accept;
    iifname != "lo" tcp dport $TEST_PORT counter drop
    iifname != "lo" udp dport $TEST_PORT counter drop
  }
}
NFT
}
gw_units() {
  local d=$1 client_bin
  client_bin=$(hytr_client_path) || return 1
  cat >"$d/trusttunnel-client.service" <<EOF
[Unit]
Description=TrustTunnel client (hytr)
After=network-online.target firewalld.service
Wants=network-online.target
$(if hytr_is_link; then printf '%s\n' 'Requires=hytr-link-guard.service' 'After=hytr-link-guard.service wg-quick@wg-hytr.service hytr-transport.service'; fi)
[Service]
User=ttclient
Group=ttclient
WorkingDirectory=$TTC_DIR
ExecStartPre=+$BIN guard
ExecStart=$client_bin --config $TTC_DIR/trusttunnel_client.toml
Restart=always
RestartSec=3
LimitNOFILE=1048576
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
[Install]
WantedBy=multi-user.target
EOF
  cat >"$d/sing-box.service" <<EOF
[Unit]
Description=Hysteria2 ingress and TrustTunnel routing (hytr)
After=network-online.target trusttunnel-client.service firewalld.service
Wants=network-online.target trusttunnel-client.service
[Service]
User=sing-box
Group=sing-box
StateDirectory=sing-box
WorkingDirectory=/var/lib/sing-box
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_BIND_SERVICE
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_BIND_SERVICE
ExecStartPre=+$BIN guard-sb
ExecStartPre=$SB_BIN check -c $HY_CONFIG
ExecStart=$SB_BIN -D /var/lib/sing-box -c $HY_CONFIG run
Restart=on-failure
RestartSec=5
LimitNOFILE=1048576
NoNewPrivileges=true
ProtectSystem=full
ProtectHome=true
PrivateTmp=true
[Install]
WantedBy=multi-user.target
EOF
  printf '[Unit]\nDescription=hytr watchdog\n[Service]\nType=oneshot\nExecStart=%s watchdog\n' "$BIN" >"$d/tt-watchdog.service"
  printf '[Timer]\nOnActiveSec=1min\nOnUnitInactiveSec=1min\n[Install]\nWantedBy=timers.target\n' >"$d/tt-watchdog.timer"
  printf '[Service]\nType=oneshot\nExecStart=%s ru update\n' "$BIN" >"$d/tt-ru.service"
  printf '[Timer]\nOnCalendar=weekly\nRandomizedDelaySec=1h\nPersistent=true\n[Install]\nWantedBy=timers.target\n' >"$d/tt-ru.timer"
  printf '[Service]\nType=oneshot\nExecStart=%s renew\n' "$BIN" >"$d/hytr-cert.service"
  printf '[Timer]\nOnActiveSec=2min\nOnUnitInactiveSec=10min\n[Install]\nWantedBy=timers.target\n' >"$d/hytr-cert.timer"
}
gw_stage() {
  local s=$1
  if hytr_is_link; then hytr_client_prepare || return 1; fi
  hy_cert_check "$(cf HY_HOST)" "$(cf HY_CERT)" "$(cf HY_KEY)" || { err "TLS-сертификат не прошёл проверку"; return 1; }
  py render client "$s" && TT_SB_VERSION="$(sb_version)" py render singbox "$s" || return 1
  "$SB_BIN" check -c "$s/config.json" >>"$LOG" 2>&1 || return 1
  gw_units "$s" || return 1
  cat <<EOF
trusttunnel-client.service|/etc/systemd/system/trusttunnel-client.service|644|root:root|daemon
sing-box.service|/etc/systemd/system/sing-box.service|644|root:root|daemon
tt-watchdog.service|/etc/systemd/system/tt-watchdog.service|644|root:root|daemon
tt-watchdog.timer|/etc/systemd/system/tt-watchdog.timer|644|root:root|daemon
tt-ru.service|/etc/systemd/system/tt-ru.service|644|root:root|daemon
tt-ru.timer|/etc/systemd/system/tt-ru.timer|644|root:root|daemon
hytr-cert.service|/etc/systemd/system/hytr-cert.service|644|root:root|daemon
hytr-cert.timer|/etc/systemd/system/hytr-cert.timer|644|root:root|daemon
trusttunnel_client.toml|$TTC_DIR/trusttunnel_client.toml|640|root:ttclient|restart:trusttunnel-client
config.json|$HY_CONFIG|640|root:sing-box|restart:sing-box
EOF
}
gw_health() {
  local i ip=""
  unit_up trusttunnel-client 10 && unit_up sing-box 8 || return 1
  ss -H -lunp "sport = :$(cf HY_PORT)" | grep -Fq 'sing-box' || return 1
  nft list table inet tt_guard >/dev/null && nft list table inet hytr_guard >/dev/null || return 1
  if [[ -n $(cf HY_HOP) ]]; then
    local listen
    listen=$(cf HY_LISTEN 0.0.0.0)
    if [[ $listen == 0.0.0.0 || $listen == :: ]]; then
      nft list table ip hytr_hop | grep -F "redirect to :$(cf HY_PORT)" >/dev/null || { err "IPv4 Port hopping не включился"; return 1; }
    fi
    if [[ $listen == :: ]]; then
      nft list table ip6 hytr_hop | grep -F "redirect to :$(cf HY_PORT)" >/dev/null || { err "IPv6 Port hopping не включился"; return 1; }
    elif [[ $listen != 0.0.0.0 ]]; then
      nft list table ip6 hytr_hop | grep -F "dnat to [$listen]:$(cf HY_PORT)" >/dev/null || { err "IPv6 Port hopping не включился"; return 1; }
    fi
  fi
  for i in {1..4}; do
    ip=$(gw_exit_ip) && [[ -n $ip ]] && return 0
    (( HY_TUNNEL_OPTIONAL )) && break
    sleep 2
  done
  if (( HY_TUNNEL_OPTIONAL )); then warn "TrustTunnel сейчас не отвечает; изменение, не касающееся туннеля, применено"; return 0; fi
  journalctl -u trusttunnel-client -u sing-box -n 40 --no-pager >>"$LOG" 2>&1 || true
  err "Нет выхода через TrustTunnel"; return 1
}
hy_set_optional() { # команда подкоманда
  HY_TUNNEL_OPTIONAL=0
  case $1:${2:-} in
    add:*|del:*|remove:*|revoke:*|obfs:*|hop:*|renew:*|cert:*|enable:*|udp:tunnel|udp:block|ru:add-direct|ru:add-proxy|ru:del|ru:disable)
      HY_TUNNEL_OPTIONAL=1 ;;
    # apply (в том числе после обновления): не требуем туннель, только если он не работал и до изменения
    apply:*) tunnel_alive || HY_TUNNEL_OPTIONAL=1 ;;
  esac
}
gw_reconcile() {
  { ! hytr_is_link || hytr_link_check; } && gw_guard && hy_guard && gw_health
}
hy_valid_port() {
  v_port "$1"
}
hy_pkgs() {
  case $PM in
    apt) pkg_install python3 python3-venv openssl ca-certificates curl tar gnupg nftables iproute2 qrencode util-linux || return 1 ;;
    dnf) pkg_install epel-release || true
         pkg_install python3 openssl ca-certificates tar gnupg2 nftables iproute qrencode util-linux policycoreutils || return 1 ;;
    *) return 1 ;;
  esac
  command -v curl >/dev/null || pkg_install curl || return 1
  local m; for m in python3 openssl curl gpg nft ss ip flock qrencode; do command -v "$m" >/dev/null || return 1; done
}
hy_import() {
  local key=${TT_KEY:-} address=${TT_HOST:-} user=${TT_USER:-} pass=${TT_PASS:-} proto=${TT_PROTO:-} p=${TT_PORT:-$(cf LINK_TT_PORT 443)}
  if [[ -n $key ]]; then
    if printf '%s' "$key" | py ep import -; then return 0; fi
    [[ -t 0 ]] || return 1
    key=
  fi
  while :; do
    if [[ -z $address ]]; then
      [[ -t 0 ]] || { err "Задайте TT_KEY или TT_HOST, TT_USER, TT_PASS"; return 1; }
      note "На зарубежном сервере: hytr key ИМЯ или tt key ИМЯ."
      note "Вставьте ttgw:, tt:// или путь к TOML. Enter без ключа — ручной ввод. Ctrl+C — выход."
      hytr_read_masked key "$(ui_prompt 'Ключ подключения TrustTunnel')" 65536 || return 1
      if [[ -n $key ]]; then
        if printf '%s' "$key" | py ep import -; then return 0; fi
        warn "Ключ не принят. Повторите ввод или нажмите Enter для ручной настройки."
        key=
        continue
      fi
      ask address "Адрес TrustTunnel (домен или IPv4, с портом)" "" '^[A-Za-z0-9.-]+(:[0-9]{1,5})?$' "Пример: vpn.example.com:443"
    fi
    if [[ $address == *:* ]]; then p=${address##*:}; address=${address%:*}; fi
    if ! v_port "$p"; then warn "Некорректный порт"; [[ -t 0 ]] || return 1; address=; p=$(cf LINK_TT_PORT 443); continue; fi
    ask user "Логин TrustTunnel" "" '^[^[:space:]]+$' "Логин без пробелов"
    ask_secret pass "Пароль TrustTunnel (маскируется)"
    choose proto "Протокол TrustTunnel" http2 "http2|HTTP/2|TCP" "http3|HTTP/3|UDP"
    if TT_HOST="$address" TT_PORT="$((10#$p))" TT_USER="$user" TT_PASS="$pass" TT_PROTO="$proto" py ep set; then return 0; fi
    [[ -t 0 ]] || return 1
    address=; user=; pass=; proto=; p=$(cf LINK_TT_PORT 443)
  done
}
hy_links() { # в stdout только ссылки, пояснения — в stderr
  local uri alt family=${2:-auto} f
  if [[ $family == all ]]; then
    hy_links "$1" auto || return 1
    for f in ipv4 ipv6; do
      if ! hy_links "$1" "$f"; then warn "Профиль $f недоступен: проверьте DNS" >&2; fi
    done
    return 0
  fi
  uri=$(py hy uri "$1" "$family") || return 1
  if [[ $(cf HY_LISTEN 0.0.0.0) == :: ]]; then note "Профиль: $family" >&2; fi
  printf '%s\n' "$uri"
  [[ -n $(cf HY_HOP) ]] || return 0
  alt=$(py hy uri-ports "$1" "$family") || return 1
  note "Выше — ссылка с параметром mport; ниже — для официального клиента Hysteria:" >&2
  printf '%s\n' "$alt"
}
hy_show() {
  local uri
  if [[ $(cf HY_LISTEN 0.0.0.0) == :: ]]; then hy_links "$1" all || return 1; else hy_links "$1" || return 1; fi
  uri=$(py hy uri "$1") || return 1
  if [[ -t 1 ]]; then printf '%s' "$uri" | qrencode -t ANSIUTF8 -l M -m 2 || warn "QR не выведен"; fi
}
hy_user_change() {
  local action=$1 name=$2 bk
  bk=$(mktemp -d) || return 1
  snapshot_files "$bk" "$ETC" hy-users.json || return 1
  if ! py hy "$action" "$name"; then rm -rf "$bk"; return 1; fi
  if gw_apply; then
    rm -rf "$bk"
    if [[ $action == add ]]; then hy_show "$name"; else ok "Клиент удалён"; fi
    return
  fi
  if restore_files "$bk" "$ETC" hy-users.json && gw_apply; then rm -rf "$bk"; else warn "Откат не подтверждён: $bk"; fi
  return 1
}
gw_hop() { # [A-B|off]
  local r=${1:-}
  if [[ -n $r ]]; then
    if [[ $r == off || $r == - ]]; then r=
    else hy_hop_check "$r" "$(cf HY_PORT)" || return 1; fi
    gw_set HY_HOP "$r" || return 1
  fi
  r=$(cf HY_HOP)
  if [[ -z $r ]]; then ok "Port hopping выключен · клиенты используют UDP/$(cf HY_PORT)"; return 0; fi
  ok "Port hopping: UDP $r → $(cf HY_PORT)"
  note "Откройте UDP $r в firewall хостера и заново выдайте клиентам ссылки (hytr show ИМЯ)."
}
gw_install() {
  local host port mode names='' cert key cmode=external hop tp_source='' existing=0 listen
  [[ ! -f $HY_CONFIG ]] || existing=1
  section "1. Вход Hysteria2" "Hysteria2 работает напрямую по UDP. Порт выбирается с учётом уже запущенного транспорта."
  host=${HY_HOST:-}; port=${HY_PORT:-}; mode=${HY_MODE:-}; hop=${HY_HOP:-}
  # Saved values are defaults, not automatic answers. On resume the user can correct them.
  # Без терминала неверный диапазон — ошибка, а не молчаливое выключение.
  if [[ -n $hop && ! -t 0 ]] && ! v_hop "$hop"; then die "$(hy_hop_help)"; fi
  ask host "Домен Hysteria2-шлюза" "$(cf HY_HOST)" "" "Требуется FQDN" v_domain
  v_domain "$host" || die "Некорректный FQDN"
  host=$(norm_domain "$host") || die "Некорректный FQDN"
  hytr_hosts_prepare "$host"
  listen=$(cf HY_LISTEN 0.0.0.0)
  if (( ! existing )); then
    listen=$(hytr_pick_ingress_address "$listen") || die "IPv6 входа не готов"
  elif [[ $listen == :: ]]; then
    hytr_ipv6_source >/dev/null || die "IPv6 входа недоступен"
  elif [[ $listen != 0.0.0.0 ]]; then
    hytr_ipv6_routed "$listen" || die "Сохранённый IPv6 входа недоступен"
  fi
  if [[ $listen == :: ]]; then note "Вход: Dual Stack; TLS SNI $host"; elif [[ $listen != 0.0.0.0 ]]; then note "Вход: IPv6 $listen; TLS SNI остаётся $host"; fi
  if (( existing )); then
    port=${port:-$(cf HY_PORT)}
    hy_valid_port "$port" && [[ $((10#$port)) == "$(cf HY_PORT)" ]] || die "Изменение порта существующей установки не поддерживается"
  else
    hytr_ingress_port_note
    ask port "UDP-порт клиентского Hysteria2" "$(hytr_ingress_port_default)" "" "Порт недопустим или занят. Выберите другой свободный UDP-порт." hytr_ingress_port_available
  fi
  hy_valid_port "$port" || die "Недопустимый UDP-порт Hysteria2"
  if hytr_is_link && [[ $(hytr_link_get listener) == True && $((10#$port)) == "$(hytr_link_get port)" ]]; then die "UDP/$port зарезервирован межсерверным транспортом; используйте другой порт"; fi
  port=$((10#$port))
  choose mode "Обфускация" "$(cf HY_MODE salamander)" "salamander|Salamander|" "none|Без обфускации|" "gecko|Gecko (экспериментальный)|Требуется поддержка клиента"
  [[ $mode == salamander || $mode == none || $mode == gecko ]] || die "Неверный режим"
  if (( existing )) && [[ $(cf HY_PORT) != "$port" ]]; then die "Изменение порта существующей установки не поддерживается"; fi
  if [[ -n $(ss -H -lun "sport = :$port") ]] && [[ $(cf HY_PORT) != "$port" ]]; then die "UDP/$port занят"; fi
  note "Port hopping (по желанию): клиент меняет UDP-порт внутри диапазона; UDP/$port продолжает работать."
  ask hop "Диапазон port hopping, например 20000-30000 (- — выключен)" "$(cf HY_HOP -)" "" "$(hy_hop_help)" v_hop
  [[ $hop == - || $hop == off ]] && hop=
  if [[ ! -f $ETC/hy-users.json ]]; then
    names=${HY_CLIENTS:-}
    ask names "Клиенты через пробел" phone "" "Латиница, цифры, . _ -" v_users
  fi
  section "2. Подготовка системы"
  ensure_swap
  run "Установка зависимостей" hy_pkgs || die "Не удалось установить зависимости"
  if [[ -n $hop ]]; then hy_hop_check "$hop" "$port" || die "Port hopping не настроен"; fi
  section "3. Сервер TrustTunnel" "Используйте готовый зарубежный сервер, tt или hytr."
  if hytr_is_link; then note "Приватный канал: 10.77.0.2:$(cf LINK_TT_PORT); имя TLS сохранено."; fi
  # Конфиг sing-box есть только после успешного запуска. Пока его нет, сохранённый ключ можно заменить.
  if [[ -f $ETC/endpoint.json && -f $HY_CONFIG ]]; then
    [[ -z ${TT_KEY:-}${TT_HOST:-} ]] || die "Для смены сервера используйте hytr endpoint"
  elif [[ -f $ETC/endpoint.json && -z ${TT_KEY:-}${TT_HOST:-} ]] && yesno "Оставить сохранённый сервер TrustTunnel ($(ep_info))?" y; then
    ok "Сервер: $(ep_info)"
  else hy_import || die "Некорректный ключ"; fi
  # Endpoint pinning is mandatory, only the configured TrustTunnel IPv4 addresses are allowed.
  py ep pin || die "Не удалось определить IPv4 сервера"
  section "4. Сертификат Hysteria2" "$(hytr_cert_source_hint)"
  while ! hy_cert_select "$host"; do
    [[ -t 0 ]] || die "Не удалось подготовить сертификат"
    hytr_event ERROR "TLS Hysteria2: источник не прошёл проверку"
    yesno "Вернуться к выбору сертификата?" y || die "Установка прервана; повторите hytr install gateway"
    unset HY_CERT HY_KEY HY_CERT_MODE HY_TP_SOURCE
  done
  section "5. Компоненты"
  getent group sing-box >/dev/null || groupadd -r sing-box || die "groupadd sing-box"
  id sing-box >/dev/null 2>&1 || useradd -r -g sing-box -d /var/lib/sing-box -s /sbin/nologin -M sing-box || die "useradd sing-box"
  getent group ttclient >/dev/null || groupadd -r ttclient || die "groupadd ttclient"
  id ttclient >/dev/null 2>&1 || useradd -r -g ttclient -d /nonexistent -s /sbin/nologin -M ttclient || die "useradd ttclient"
  [[ $(id -gn sing-box) == sing-box && $(id -gn ttclient) == ttclient ]] || die "Неверные группы сервисных пользователей"
  run "Загрузка и проверка утверждённых компонентов" hytr_components_bootstrap || die "Компоненты шлюза не установлены"
  ok "sing-box: $SB_PINNED"
  if hytr_is_link; then ok "TrustTunnelClient: проверенная сборка HYTR 1.3.0-r2"; else ok "TrustTunnelClient: штатный компонент"; fi
  # Повторный install сохраняет ранее выбранные настройки.
  section "6. DNS и маршрутизация"
  if [[ -z ${DOH:-} && $existing == 0 && -z $(cf DOH) && -t 0 ]]; then
    DOH=quad9; DOH_URL=; dns_explain_tunnel; pick_doh
  else DOH=${DOH:-$(cf DOH quad9)}; DOH_URL=${DOH_URL:-$(cf DOH_URL)}; fi
  if [[ -z ${RU_ENABLE:-} && $existing == 0 ]]; then
    if yesno "Российские ресурсы напрямую, остальное через TrustTunnel?" y; then RU_ENABLE=1; else RU_ENABLE=0; fi
  fi
  if [[ -z ${RU_DNS:-} && $existing == 0 && -z $(cf RU_DNS) && ${RU_ENABLE:-1} == 1 && -t 0 ]]; then
    RU_DNS=yandex-doh; RU_DNS_CUSTOM=; dns_explain_ru; pick_ru_dns
  else RU_DNS=${RU_DNS:-$(cf RU_DNS yandex-doh)}; RU_DNS_CUSTOM=${RU_DNS_CUSTOM:-$(cf RU_DNS_CUSTOM)}; fi
  local install_backup=''
  if (( existing )); then
    install_backup=$(mktemp -d) || die "Не удалось создать резервную копию"
    snapshot_files "$install_backup" "$ETC" tt.conf || die "Не удалось сохранить прежние настройки"
  fi
  conf_set ROLE gateway HY_HOST "$host" HY_PORT "$port" HY_MODE "$mode" HY_LISTEN "$listen" HY_CERT "$cert" HY_KEY "$key" HY_CERT_MODE "$cmode" HY_TP_SOURCE "$tp_source" PIN_MODE pin DOH "$DOH" DOH_URL "$DOH_URL" RU_DNS "$RU_DNS" RU_DNS_CUSTOM "$RU_DNS_CUSTOM" HY_HOP "$hop" RU_DIRECT "$(cf RU_DIRECT 0)" RU_GUARD "$(cf RU_GUARD 1)" RU_GEOIP "$(cf RU_GEOIP 0)" RU_SUFFIX "$(cf RU_SUFFIX 1)" UDP_MODE "$(cf UDP_MODE tunnel)" LOG_LEVEL "$(cf LOG_LEVEL warn)" || die "Не удалось сохранить настройки"
  # shellcheck disable=SC2086
  py hy init $names || die "Не удалось создать клиентов"
  systemctl is-active --quiet sing-box || { if [[ -f $HY_CONFIG ]]; then systemctl start trusttunnel-client sing-box || die "Не удалось возобновить службы"; fi; }
  section "7. Запуск и проверка"
  if ! hytr_ingress_apply; then
    if [[ -n $install_backup ]]; then
      if restore_files "$install_backup" "$ETC" tt.conf && conf_load && gw_apply; then rm -rf "$install_backup"; else warn "Проверьте откат настроек: $install_backup"; fi
    fi
    die "Шлюз не запустился; журнал $LOG. После исправления запустите install снова"
  fi
  [[ -z $install_backup ]] || rm -rf "$install_backup"

  systemctl enable --now tt-watchdog.timer hytr-cert.timer || die "Таймеры не запустились"
  # Только первое включение: после «hytr ru disable» повторный install его не отменяет.
  if [[ $(cf RU_DIRECT 0) != 1 && -z $(cf RU_GENERATION) && $existing == 0 && ${RU_ENABLE:-1} == 1 ]]; then
    # В подоболочке: ru_enable завершается через die, а ссылки клиентов нужно показать в любом случае.
    ( ru_enable ) || warn "Списки не активированы: пока весь трафик идёт через TrustTunnel. Повторите: hytr ru enable"
    conf_load
  fi
  ok "Hysteria2 $host:$port/UDP · $mode; TCP/443 не изменялся"
  [[ -z $hop ]] || gw_hop
  local n clients
  clients=$(py hy list) && [[ -n $clients ]] || die "Не удалось получить список клиентов; проверьте hytr list"
  while read -r n; do hy_show "$n" || return 1; done <<<"$clients"
  note "Управление: hytr (меню); hytr status — состояние."
}
gw_renew() {
  if [[ $(cf HY_CERT_MODE) == certbot ]]; then
    "$(certbot_bin)" renew --cert-name "$(cf HY_HOST)" --quiet || return 1
  fi
  if [[ $(cf HY_CERT_MODE) == teleport ]]; then hy_tp_sync
  elif hy_cert_config_matches "$(cf HY_CERT)" "$(cf HY_KEY)" && hy_cert_check "$(cf HY_HOST)" "$(cf HY_CERT)" "$(cf HY_KEY)" 2>/dev/null; then ok "Сертификат не изменился"
  else gw_apply; fi
}
gw_status() {
  kv "Вход" "$(cf HY_HOST):$(cf HY_PORT)/UDP · $(cf HY_MODE)"
  local dns_summary
  if dns_summary=$(hytr_server_dns_check "$(cf HY_HOST)" "$(public_ip)"); then ok "DNS/NSS: $dns_summary"; else warn "DNS/NSS: $dns_summary"; fi
  kv "Адрес входа" "$(cf HY_LISTEN 0.0.0.0)"
  kv "TrustTunnel" "$(ep_info)"
  kv "Port hopping" "$(cf HY_HOP выключен)"
  systemctl is-active sing-box trusttunnel-client tt-watchdog.timer hytr-cert.timer || true
  ss -lunp "sport = :$(cf HY_PORT)"
  ru_status
  kv "Выход через туннель" "$(gw_exit_ip || echo недоступен)"
}
role_apply() { case $(role) in server) srv_apply ;; gateway) gw_apply ;; *) return 1 ;; esac; }
self_update() {
  local tmp ver current=$SELF_VERSION sum expected
  SELF_UPDATED=0
  tmp=$(mktemp -d) || return 1
  local tag
  tag=$(gh_latest "$HYTR_RELEASE_REPO")
  ver=${tag#v}
  if [[ -z $ver ]]; then rm -rf "$tmp"; warn "Стабильный релиз HYTR недоступен"; return 1; fi
  if [[ ! $ver =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then rm -rf "$tmp"; return 1; fi
  if [[ $ver == "$current" ]]; then rm -rf "$tmp"; ok "Актуальная версия $ver"; return 0; fi
  [[ $(printf '%s\n' "$current" "$ver" | sort -V | tail -1) == "$ver" ]] || { rm -rf "$tmp"; return 1; }
  if ! fetch "https://github.com/$HYTR_RELEASE_REPO/releases/download/v$ver/hytr.sh" "$tmp/hytr.sh" ||
     ! fetch "https://github.com/$HYTR_RELEASE_REPO/releases/download/v$ver/hytr.sh.sha256" "$tmp/hytr.sh.sha256"; then
    rm -rf "$tmp"; warn "Релиз $ver недоступен или ещё не опубликован; установленный скрипт не изменён"; return 1
  fi
  sum=$(cat "$tmp/hytr.sh.sha256")
  if [[ ! $sum =~ ^([a-f0-9]{64})[[:blank:]]{2}hytr\.sh$ ]]; then rm -rf "$tmp"; return 1; fi
  expected=${BASH_REMATCH[1]}
  sum=$(sha256sum "$tmp/hytr.sh")
  if [[ ${sum%% *} != "$expected" || $(sed -n 's/^SELF_VERSION=//p' "$tmp/hytr.sh") != "$ver" ]] || ! bash -n "$tmp/hytr.sh"; then rm -rf "$tmp"; return 1; fi
  cp -a "$BIN" "$tmp/old" && install -m 755 "$tmp/hytr.sh" "$BIN.new" && mv -f "$BIN.new" "$BIN" || { rm -rf "$tmp"; return 1; }
  if ! hy_installed || { [[ $(role) == gateway ]] && ! systemctl is-active --quiet sing-box; }; then
    rm -rf "$tmp"; SELF_UPDATED=1; ok "Обновлено: $ver · продолжите install или enable"; return 0
  fi
  if HYTR_INHERITED_LOCK=1 "$BIN" apply; then
    if [[ $(role) == gateway ]] && systemctl is-active --quiet hytr-cert.timer; then systemctl restart hytr-cert.timer || warn "Проверьте hytr-cert.timer"; fi
    rm -rf "$tmp"; SELF_UPDATED=1; ok "Обновлено: $ver"; return 0
  fi
  # Do not let an installer rollback overwrite the manager needed for
  # a retained pending component recovery. Keep the candidate and evidence.
  if ! hytr_components_pending; then
    warn "Компонентная транзакция не завершена; установленный менеджер и резервная копия сохранены: $tmp"
    return 1
  fi
  if install -m 755 "$tmp/old" "$BIN.new" && mv -f "$BIN.new" "$BIN" && py_install && conf_load && role_apply; then
    rm -rf "$tmp"; warn "Обновление не применилось, откат подтверждён"
  else warn "Откат не подтверждён; резервная копия $tmp"; fi
  return 1
}
hytr_endpoint() {
  local bk
  bk=$(mktemp -d) || return 1
  snapshot_files "$bk" "$ETC" endpoint.json endpoint.ip || return 1
  if hy_import && py ep pin && gw_apply; then rm -rf "$bk"; return 0; fi
  endpoint_rollback "$bk"
}
hytr_usage() {
  cat <<EOF
hytr $SELF_VERSION · Hysteria2 + TrustTunnel
  install [server|gateway]   установка на свободном VPS
  hytr без параметров — меню (при установленной роли); без терминала — справка.
  menu | status | apply | update | components | version | logs | speedtest | doctor
  cert [status|select|renew]   источник TLS-сертификатов и продление
  dns [remote|direct]          настройки DNS
  server: add NAME | del NAME | users | key NAME | link NAME
          egress [status|menu|off|set IP]
  gateway: add NAME | del NAME | list | show NAME | qr NAME
           obfs salamander|none|gecko | hop [A-B|off] | endpoint | repin | ru status|update|enable|disable
           ru add-direct DOMAIN | add-proxy DOMAIN | del DOMAIN | exceptions
           udp auto|tunnel|block | disable | enable | renew
           ingress [status|ipv4|ipv6|dual] [IPv6]
           show NAME [auto|ipv4|ipv6|all] | qr NAME [auto|ipv4|ipv6]
EOF
}
need_role() { [[ $(role) == "$1" ]] || die "Команда для роли $1"; }
hytr_manage() {
  local cmd=${1:-} r=${2:-}
  [[ $cmd == version || $cmd == --version ]] && { echo "hytr $SELF_VERSION"; return; }
  [[ $cmd == help || $cmd == --help || $cmd == -h ]] && { hytr_usage; return; }
  # A noninteractive invocation without arguments is informational, never an installer.
  if [[ -z $cmd || $cmd == menu ]] && [[ ! -t 0 || ! -t 1 ]]; then
    hytr_usage; return 0
  fi
  [[ $EUID == 0 ]] || die "Нужны права root"
  conf_load
  if [[ -z $cmd ]]; then
    # Presence of configuration, not service health, selects management.
    if [[ -e $CONF || -L $CONF ]]; then cmd=menu; else cmd=install; fi
  fi
  if [[ $cmd == install ]]; then hytr_install_start; fi
  if [[ $cmd == menu ]]; then
    [[ $(cf EDITION) == hytr ]] || die "Нет конфигурации HYTR. Для новой установки: hytr install. Чужие данные не изменены."
    case $(role) in server|gateway) ;; *) die "Некорректная роль в $CONF; проверьте настройки. Автоматическая установка запрещена." ;; esac
    [[ -x $BIN ]] || die "Управляющий файл $BIN отсутствует; используйте проверенный установщик с install."
    # Read-only menu entry: no package manager, Python installation, or global lock.
    # Each selected command obtains its own lock and checks ownership again.
    hy_menu; return
  fi
  # Shared paths are intentional. Never adopt or overwrite existing tt/mods implicitly.
  if [[ $cmd == guard || $cmd == guard-sb ]]; then :
  else
  if [[ $cmd == apply && ${HYTR_INHERITED_LOCK:-0} == 1 && /proc/self/fd/9 -ef /run/hytr.lock ]]; then
    flock -n 9 || return 1
  else
    exec 9>/run/hytr.lock
    if [[ $cmd == watchdog ]]; then flock -n 9 || return 0; else flock -w 120 9 || die "hytr занят"; fi
  fi
  fi
  conf_load
  if [[ $(cf EDITION) != hytr ]]; then
    [[ ! -e $CONF && ! -e /usr/local/sbin/tt && ! -e /usr/local/sbin/tt-hy2 && ! -e /usr/local/sbin/tt-ovpn &&
       ! -e /etc/tt-hy2 && ! -e /etc/sing-box/config.json && ! -e /etc/systemd/system/trusttunnel.service &&
       ! -e /etc/systemd/system/trusttunnel-client.service && ! -e $TT_DIR && ! -e $TTC_DIR ]] ||
       die "Обнаружена прежняя установка tt/другой шлюз. hytr предназначен для отдельного чистого VPS; существующая установка не изменена."
    [[ $cmd == install ]] || { hytr_usage; return 1; }
  fi
  case $cmd in
    guard) [[ $(role) == gateway && $(cf EDITION) == hytr ]] && gw_guard; return ;;
    guard-sb) [[ $(role) == gateway && $(cf EDITION) == hytr ]] && hy_guard; return ;;
  esac
  # All component commands share the global lock and bypass the active-
  # gateway guard: deliberately stopped services must remain stopped.
  # Read-only operations still precede py_install and package/service changes.
  if [[ $cmd == components ]]; then
    case ${r:-update} in
      status|check|verify) [[ $# -le 3 ]] || return 1
        hytr_components_inspect "$r" "${3:-}"; return ;;
      update) [[ $# -le 3 ]] || return 1
        hytr_components_update "${3:-}"; return ;;
      rollback) [[ $# == 2 ]] || return 1
        hytr_components_rollback; return ;;
      help|--help|-h) [[ $# == 2 ]] || return 1
        hytr_components_usage; return ;;
      *) err "Неизвестная операция components: $r"; return 1 ;;
    esac
  fi
  if [[ $(cf EDITION) == hytr ]]; then
    case $cmd in
      install|apply|update|enable|disable|add|del|remove|revoke|passwd|dns|settings|egress|obfs|hop|endpoint|repin|udp|renew)
        hytr_components_recover || return 1 ;;
      transport)
        case $r in repair|restart|stop|enable|disable|configure|apply|install|public) hytr_components_recover || return 1 ;; esac ;;
      cert)
        [[ $r == status ]] || { hytr_components_recover || return 1; } ;;
      ru)
        case ${r:-status} in status|exceptions) ;; *) hytr_components_recover || return 1 ;; esac ;;
      watchdog)
        # A timer never recovers an interrupted explicit operation.
        if [[ -e $STATE/component-transactions || -L $STATE/component-transactions ]]; then
          hytr_components_pending || return 0
        fi ;;
    esac
  fi
  os_detect
  install -d -m 700 "$ETC" && install -d -m 755 "$STATE" && touch "$LOG" && chmod 600 "$LOG" || die "Не удалось подготовить каталоги"
  if [[ $cmd == install ]]; then
    case $(role) in ""|server|gateway) ;; *) die "Некорректная сохранённая роль; установка не выполняется" ;; esac
    [[ -d /run/systemd/system ]] || die "Требуется systemd"
    [[ -n $PM ]] || die "Требуется Debian/Ubuntu или Rocky Linux"
    hy_welcome "$r"
    pkg_install python3 ca-certificates || die "Не удалось установить базовые зависимости"
    hytr_dns_dependencies || die "Не удалось установить DNS-диагностику"
    command -v curl >/dev/null || pkg_install curl || die "Не удалось установить curl"
    if [[ -z $(role) ]]; then
      choose r "Роль этого VPS" server "server|VPS-2 — зарубежный сервер TrustTunnel|первый этап Direct TrustTunnel" "gateway|VPS-1 — шлюз Hysteria2|после получения ключа с VPS-2" "exit|Выход|"
      [[ $r != exit ]] || return 0
      [[ $r == server || $r == gateway ]] || die "Неверная роль"
      conf_set EDITION hytr ROLE "$r" || die "Не удалось сохранить роль"
    elif [[ -n $r && $r != "$(role)" ]]; then die "Смена роли не поддерживается"; fi
    if [[ ! ${BASH_SOURCE[0]} -ef $BIN ]]; then install -m 755 "${BASH_SOURCE[0]}" "$BIN.new" && mv -f "$BIN.new" "$BIN" || die "Не удалось установить hytr"; fi
  fi
  py_install || die "Не удалось установить Python-модуль"
  conf_load
  if hytr_is_link && [[ $cmd == install ]]; then
    section "Проверка межсерверного транспорта"
    if [[ ${HYTR_LINK_PREPARED:-0} != 1 ]] || ! hytr_link_check; then
      hytr_link_pkgs && hytr_components_bootstrap && hytr_link_apply >>"$LOG" 2>&1 || die "Транспорт не готов; повторите install или hytr transport repair"
    fi
    ok "Межсерверные службы готовы"
  fi
  if [[ $cmd == transport ]]; then hytr_transport_cmd "$r"; return; fi
  if [[ $(role) == gateway && $cmd != install && $cmd != enable && $cmd != disable && $cmd != status && $cmd != list && $cmd != show && $cmd != qr && $cmd != help && $cmd != cert && $cmd != update && $cmd != logs && $cmd != doctor && $cmd != notify ]]; then
    systemctl is-active --quiet sing-box || die "Шлюз остановлен; сначала hytr enable"
  fi
  [[ $(role) != gateway ]] || hy_set_optional "$cmd" "$r"
  case $cmd in
    install) hytr_ipv6_report
      hytr_event INFO "Роль: $(role); режим: $(cf LINK_MODE direct-tt)"
      if [[ $(role) == server ]]; then srv_install; else gw_install; fi
      local install_rc=$?
      if (( install_rc == 0 )); then hytr_install_memo; fi
      return "$install_rc" ;;
    status) if [[ $(role) == server ]]; then srv_status; else gw_status; fi ;;
    cert) hy_cert_cmd "$r" ;;
    dns) if [[ $(role) == server ]]; then s_dns; else hy_dns_cmd "$r"; fi ;;
    passwd) need_role server; u_pass "$r" ;;
    logs) if [[ $r == install ]]; then hytr_install_log_latest; else tail -n 60 "$LOG"; fi ;;
    speedtest) hy_speedtest ;;
    doctor) hy_diagnostics ;;
    notify) need_role gateway; tg_setup ;;
    settings) need_role server; srv_settings_menu ;;
    egress) need_role server; hytr_egress_cmd "$r" "${3:-}" ;;
    apply) hytr_dns_dependencies || return 1
      hytr_hosts_prepare "$(cf DOMAIN)" "$(cf DECOY_DOMAIN)" "$(cf HY_HOST)"
      hytr_link_upgrade_apply ;;
    update) self_update ;;
    users) need_role server; users_table ;;
    key) need_role server; creds exists "$r" || die "Нет пользователя"; gw_key "$r" ;;
    link) need_role server; show_user "$r" ;;
    add) if [[ $(role) == server ]]; then u_add "$r"; else need_role gateway; hy_user_change add "$r"; fi ;;
    del|remove|revoke) if [[ $(role) == server ]]; then [[ $(creds count) -gt 1 ]] || die "Нельзя удалить последнего пользователя"; u_del "$r"; else need_role gateway; hy_user_change del "$r"; fi ;;
    list) need_role gateway; py hy list ;;
    show) need_role gateway; if [[ -n ${3:-} ]]; then hy_links "$r" "$3"; elif [[ $(cf HY_LISTEN 0.0.0.0) == :: ]]; then hy_links "$r" all; else hy_links "$r"; fi ;;
    qr) need_role gateway; local uri; uri=$(py hy uri "$r" "${3:-auto}") || return 1; printf '%s' "$uri" | qrencode -t ANSIUTF8 -l M -m 2 ;;
    obfs) need_role gateway; [[ $r == salamander || $r == none || $r == gecko ]] || die "obfs salamander|none|gecko"; gw_set HY_MODE "$r" ;;
    hop) need_role gateway; gw_hop "$r" ;;
    endpoint) need_role gateway; hytr_endpoint ;;
    repin) need_role gateway; gw_repin ;;
    udp) need_role gateway; gw_udp "${r:-auto}" ;;
    ru) need_role gateway
      case ${r:-status} in
        status) ru_status ;; update) ru_update ;; enable) ru_enable ;; disable) ru_disable ;;
        add-direct) ru_exc_add direct "${3:-}" ;; add-proxy) ru_exc_add proxy "${3:-}" ;;
        del) ru_exc_del "${3:-}" ;; exceptions) ru_exc_list ;;
        suffix|geoip|guard) [[ ${3:-} == 0 || ${3:-} == 1 ]] || die "Укажите 0 или 1"
          case $r in suffix) ru_set_policy RU_SUFFIX "$3";; geoip) ru_set_policy RU_GEOIP "$3";; guard) ru_set_policy RU_GUARD "$3";; esac ;;
        *) die "Неизвестная команда ru" ;;
      esac ;;
    watchdog) need_role gateway; watchdog ;;
    renew) need_role gateway; gw_renew ;;
    disable) need_role gateway; systemctl disable --now tt-watchdog.timer tt-ru.timer hytr-cert.timer sing-box trusttunnel-client && { nft delete table ip hytr_hop 2>/dev/null || true; nft delete table ip6 hytr_hop 2>/dev/null || true; } && fw_close "$(cf HY_PORT)/udp" ;;
    enable) need_role gateway; systemctl enable --now trusttunnel-client sing-box && gw_apply && hytr_open_ingress "$(cf HY_PORT)/udp" && systemctl enable --now tt-watchdog.timer hytr-cert.timer ;;
    help|--help|-h) hytr_usage ;;
    *) hytr_usage; return 1 ;;
  esac
}

# shellcheck shell=bash
# Teleport owns and renews its ACME certificate. HYTR only reads a cache snapshot.
hy_tp_default() { printf '/var/lib/teleport/acme/%s\n' "$1"; }
hy_tp_stage() (
  set -e
  umask 077
  local host=$1 source=$2 base="$ETC/hytr-certs" stage
  [[ $source == /* && -f $source && ! -L $source && $(stat -c %u "$source") == 0 ]] || { err "Не найден защищённый файл ACME Teleport"; exit 1; }
  install -d -m 700 "$base" || exit 1
  stage=$(mktemp -d "$base/gen-XXXXXXXX") || exit 1
  trap 'rm -rf -- "$stage"' EXIT
  # Read once: the cache may be atomically replaced by Teleport during renewal.
  python3 -I - "$source" "$stage/cache" <<'PY' || exit 1
import os,stat,sys
fd=os.open(sys.argv[1],os.O_RDONLY|os.O_NOFOLLOW)
with os.fdopen(fd,"rb") as f:
    s=os.fstat(f.fileno())
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=0 or s.st_mode&0o077:
        raise SystemExit("ACME cache must be root-owned and private")
    data=f.read(1048577)
    if not data or len(data)>1048576: raise SystemExit("Invalid ACME cache size")
with open(sys.argv[2],"xb") as f: f.write(data)
PY
  awk '/^-----BEGIN CERTIFICATE-----$/,/^-----END CERTIFICATE-----$/' "$stage/cache" >"$stage/fullchain.pem" || exit 1
  openssl pkey -in "$stage/cache" -passin pass: -out "$stage/privkey.pem" 2>/dev/null || exit 1
  rm -f "$stage/cache" || exit 1
  chmod 600 "$stage/fullchain.pem" "$stage/privkey.pem" || exit 1
  hy_cert_check "$host" "$stage/fullchain.pem" "$stage/privkey.pem" >&2 || exit 1
  trap - EXIT
  printf '%s\n' "$stage"
)
hy_tp_sync() {
  local host source stage oldcert oldkey
  host=$(cf HY_HOST); source=$(cf HY_TP_SOURCE "$(hy_tp_default "$host")")
  if ! stage=$(hy_tp_stage "$host" "$source"); then
    warn "Сертификат Teleport не прочитан или не прошёл проверку; действующая конфигурация сохранена"
    return 1
  fi
  oldcert=$(cf HY_CERT); oldkey=$(cf HY_KEY)
  if files_equal "$stage/fullchain.pem" "$oldcert" && files_equal "$stage/privkey.pem" "$oldkey"; then
    rm -rf -- "$stage"
    if hy_cert_config_matches "$oldcert" "$oldkey"; then ok "Сертификат Teleport не изменился"; return 0; fi
    HY_TUNNEL_OPTIONAL=1; gw_apply; return
  fi
  # Generation paths are switched through the existing rollback-aware settings transaction.
  HY_TUNNEL_OPTIONAL=1
  if gw_set HY_CERT "$stage/fullchain.pem" HY_KEY "$stage/privkey.pem"; then
    ok "Новый сертификат Teleport применён в Hysteria2"; return 0
  fi
  warn "Синхронизация не применена; предыдущие настройки возвращены либо требуется проверка журнала"
  return 1
}
hy_cert_select() {
  # Returns cert/key/cmode/tp_source through Bash dynamic scope.
  local h=$1 default=$(cf HY_CERT_MODE certbot) source stage chosen=${HY_CERT_MODE:-}
  local -a traefik_option=() teleport_option=("teleport|Teleport ACME|использовать сертификат Teleport и автоматически обновлять копию")
  cert=${HY_CERT:-}; key=${HY_KEY:-}; tp_source=
  if [[ -n $cert || -n $key ]]; then
    [[ -n $cert && -n $key ]] || { err "Нужны оба HY_CERT и HY_KEY"; return 1; }
    chosen=external
  fi
  source=${HY_TP_SOURCE:-$(cf HY_TP_SOURCE "$(hy_tp_default "$h")")}
  if [[ -z $(cf HY_CERT_MODE) && -f $source ]]; then default=teleport; fi
  if hytr_traefik_available; then
    traefik_option=("traefik|Traefik ACME|готовый сертификат или выпуск через TCP/443; автоматическое обновление PEM")
    if [[ -z $chosen && ( -z $(cf HY_CERT_MODE) || $default == teleport ) ]]; then default=traefik; fi
    if [[ $chosen != teleport ]]; then teleport_option=(); fi
  elif [[ $chosen == traefik || $default == traefik ]]; then
    err "Traefik недоступен; действующий источник не изменён"; return 1
  fi
  if [[ -n $chosen && $chosen != teleport && $chosen != external && $chosen != certbot && $chosen != traefik ]]; then err "HY_CERT_MODE: traefik, teleport, external или certbot"; return 1; fi
  choose chosen "Источник TLS-сертификата" "$default" "${traefik_option[@]}" "${teleport_option[@]}" \
    "external|Готовые PEM-файлы|внешнее продление" \
    "certbot|Let's Encrypt (Certbot)|новый выпуск через TCP/80 только при необходимости"
  cmode=$chosen
  case $cmode in
    traefik)
      stage=$(hytr_traefik_cert hytr-ingress "$h") || return 1
      cert=$stage/fullchain.pem; key=$stage/privkey.pem ;;
    teleport)
      tp_source=$source
      if [[ ! -f $tp_source && -t 0 ]]; then tp_source=; ask tp_source "Файл ACME-кэша Teleport" "$source" '^/[^[:cntrl:]]+$' "Абсолютный путь"; fi
      stage=$(hy_tp_stage "$h" "$tp_source") || { err "Не удалось получить сертификат Teleport; проверьте домен и путь"; return 1; }
      cert=$stage/fullchain.pem; key=$stage/privkey.pem ;;
    external)
      if [[ -z $cert ]]; then ask cert "Файл полной цепочки сертификатов" "$(cf HY_CERT)" '^/[^[:cntrl:]]+$' "Абсолютный путь"; fi
      if [[ -z $key ]]; then ask key "Файл приватного ключа" "$(cf HY_KEY)" '^/[^[:cntrl:]]+$' "Абсолютный путь"; fi ;;
    certbot)
      cert=/etc/letsencrypt/live/$h/fullchain.pem
      key=/etc/letsencrypt/live/$h/privkey.pem
      if ! hy_cert_check "$h" "$cert" "$key" 2>/dev/null; then
        [[ -z $(ss -H -ltn 'sport = :80') ]] || { err "TCP/80 занят — выберите доступный источник готового сертификата"; return 1; }
        certbot_install || { err "Не удалось установить Certbot"; return 1; }
        fw_open 80/tcp || return 1
        # Do not retry issuance automatically; Certbot prints the actual ACME error and retry-after.
        if ! "$(certbot_bin)" certonly --standalone --non-interactive --agree-tos --register-unsafely-without-email --cert-name "$h" -d "$h"; then
          err "Certbot завершился ошибкой ACME (см. сообщение выше и /var/log/letsencrypt/letsencrypt.log). Можно выбрать другой источник сертификата."
          return 1
        fi
      fi ;;
    *) return 1 ;;
  esac
  [[ $cert == /* && $key == /* ]] && hy_cert_check "$h" "$cert" "$key" || { err "TLS: проверьте цепочку, домен, срок и соответствие ключа"; return 1; }
}
# Both roles have different persisted certificate-source keys.
hy_cert_source() {
  local mode
  case $(role) in
    gateway) mode=$(cf HY_CERT_MODE external) ;;
    server) mode=$(cf CERT_CLIENT) ;;
    *) mode= ;;
  esac
  case $mode in
    external|teleport|certbot|traefik) printf '%s\n' "$mode" ;;
    acme) printf '%s\n' 'acme.sh' ;;
    self) printf '%s\n' 'self (тестовый)' ;;
    *) printf '%s\n' 'не указан' ;;
  esac
}
hy_cert_cmd() {
  local action=${1:-status} cert key cmode tp_source
  if [[ $(role) == server ]]; then
    case $action in
      status) kv "Источник" "$(hy_cert_source)"; openssl x509 -in "$(cert_dir)/fullchain.pem" -noout -subject -issuer -dates ;;
      renew) if [[ $(cf CERT_CLIENT) == self ]]; then note "Тестовый самоподписанный сертификат не продлевается"; return 0; fi; cert_renew_check ;;
      *) note "На зарубежном сервере источник выбирается при установке (hytr install server)"; return 1 ;;
    esac
    return
  fi
  need_role gateway
  case $action in
    status) kv "Источник" "$(hy_cert_source)"
      [[ $(cf HY_CERT_MODE) != teleport ]] || kv "ACME-кэш" "$(cf HY_TP_SOURCE)"
      openssl x509 -in "$(cf HY_CERT)" -noout -subject -issuer -dates || return 1
      systemctl list-timers hytr-cert.timer --no-pager ;;
    select) systemctl is-active --quiet sing-box || { err "Шлюз не запущен — продолжите hytr install gateway"; return 1; }
      hy_cert_select "$(cf HY_HOST)" || return 1
      gw_set HY_CERT_MODE "$cmode" HY_CERT "$cert" HY_KEY "$key" HY_TP_SOURCE "$tp_source" &&
        systemctl enable --now hytr-cert.timer ;;
    renew) systemctl is-active --quiet sing-box || { err "Шлюз остановлен"; return 1; }; gw_renew ;;
    *) err "cert status|select|renew"; return 1 ;;
  esac
}

hy_cert_config_matches() {
  python3 -I - "$HY_CONFIG" "$1" "$2" <<'PY'
import json,sys
try:
    with open(sys.argv[1]) as f: cfg=json.load(f)
    tls=next(x["tls"] for x in cfg["inbounds"] if x.get("tag")=="hy2-in")
    with open(sys.argv[2]) as c,open(sys.argv[3]) as k:
        sys.exit(0 if tls["certificate"]==c.read().splitlines() and tls["key"]==k.read().splitlines() else 1)
except (OSError,ValueError,KeyError,StopIteration,TypeError):
    sys.exit(1)
PY
}

# shellcheck shell=bash
hy_installed() {
  # Completion is a filesystem check, never a service-liveness check.
  case $(role) in server) [[ -s $TT_DIR/vpn.toml && -s $TT_DIR/hosts.toml && -x $TT_DIR/trusttunnel_endpoint && -s /etc/systemd/system/trusttunnel.service ]] ;;
    gateway)
      local client_bin
      client_bin=$(hytr_client_path) || return 1
      [[ -s $HY_CONFIG && -s $ETC/hy-users.json && -s $ETC/endpoint.json && -s $ETC/endpoint.ip &&
         -x $SB_BIN && -x $client_bin && -s /etc/systemd/system/sing-box.service &&
         -s /etc/systemd/system/trusttunnel-client.service ]] ;;
    *) return 1 ;;
  esac
}
hy_welcome() { hytr_welcome "$@"; }
hy_dns_cmd() {
  case ${1:-remote} in
    remote) DOH=$(cf DOH quad9); DOH_URL=$(cf DOH_URL); dns_explain_tunnel; pick_doh
      gw_set DOH "$DOH" DOH_URL "$DOH_URL" ;;
    direct) RU_DNS=$(cf RU_DNS yandex-doh); RU_DNS_CUSTOM=$(cf RU_DNS_CUSTOM); dns_explain_ru; pick_ru_dns
      gw_set RU_DNS "$RU_DNS" RU_DNS_CUSTOM "$RU_DNS_CUSTOM" ;;
    *) return 1 ;;
  esac
}
hy_speedtest() {
  local url=https://speed.cloudflare.com/__down?bytes=25000000
  if [[ $(role) == gateway ]]; then
    curl -q --noproxy '' -fsS -o /dev/null -m 40 -x "socks5h://127.0.0.1:$TEST_PORT" -w 'Through tunnel: %{speed_download} bytes/s\n' "$url" || return 1
  fi
  curl -q -fsS -o /dev/null -m 40 -w 'Direct: %{speed_download} bytes/s\n' "$url"
}
# Read the validated client registry without running a mutating command or taking the apply lock.
hy_delete_menu() {
  local names answer n i
  local -a clients=()
  if ! names=$(py hy list); then warn "Не удалось получить список клиентов"; return 1; fi
  if [[ -z $names ]]; then note "Список клиентов пуст"; return 0; fi
  mapfile -t clients <<<"$names"
  section "Удаление клиента Hysteria2" "Всего клиентов: ${#clients[@]}"
  for i in "${!clients[@]}"; do
    mi "$((i+1))" "${clients[i]}"
  done
  mi 0 "Назад"
  if (( ${#clients[@]} == 1 )); then
    note "Последнего клиента нельзя удалить; используйте hytr disable"
    return 0
  fi
  while :; do
    mpick answer
    case $answer in 0|q|Q|"") return 0;; esac
    if [[ $answer =~ ^[0-9]{1,6}$ ]] && (( 10#$answer >= 1 && 10#$answer <= ${#clients[@]} )); then
      n=${clients[10#$answer-1]}
      break
    fi
    warn "Выберите номер клиента из списка или 0 для отмены"
  done
  # The existing locked delete command revalidates the name and last-client guard.
  if yesno "Удалить $n?" n; then "$BIN" del "$n"; else return 0; fi
}
hy_menu() {
  local c n value
  while :; do
    conf_load
    [[ $(cf EDITION) == hytr ]] || { warn "Конфигурация HYTR больше недоступна"; return 1; }
    case $(role) in server|gateway) ;; *) err "Некорректная роль HYTR"; return 1 ;; esac
    cls; banner "HYTR" "$SELF_VERSION · $(role)"
    if ! hy_installed; then
      note "Установка не завершена или отсутствуют компоненты. Автоматической переустановки нет."
      mi 1 "Продолжить установку"; mi 2 "Обновить скрипт"; mi 3 "Журнал"; mi 4 "Межсерверный транспорт"; mi 0 "Выход"; mpick c
      case $c in
        1) "$BIN" install "$(role)" ;;
        2) if "$BIN" update; then exec "$BIN" menu; fi ;;
        3) "$BIN" logs ;; 4) hytr_transport_menu ;;
        0|q|Q|"") return ;;
        *) warn "Неизвестный пункт" ;;
      esac
      pause; continue
    fi
    if [[ $(role) == gateway ]]; then
      kv "Hysteria2" "$(dot_state sing-box) · $(cf HY_HOST):$(cf HY_PORT)"
      kv "TrustTunnel" "$(dot_state trusttunnel-client)"
      kv "Транспорт" "$(cf LINK_MODE direct-tt)"
      mhead "Клиенты"; mi 1 "Список"; mi 2 "Добавить"; mi 3 "Ссылка / QR"; mi 4 "Удалить"
      mhead "Шлюз"; mi 5 "Состояние"; mi 6 "Сменить сервер TrustTunnel"; mi 7 "Обновить закреплённый IP"
      mi 8 "Обфускация" "$(cf HY_MODE)"; mi 9 "Port hopping" "$(cf HY_HOP off)"
      mi 10 "DNS через туннель"; mi 11 "DNS напрямую"; mi 12 "Маршрутизация и списки"
      mi 13 "Сертификаты" "$(hy_cert_source)"
      mhead "Обслуживание"; mi 14 "Обновить HYTR"; mi 15 "Обновить компоненты"; mi 16 "Журнал"; mi 17 "Тест скорости"; mi 18 "Остановить"; mi 19 "Запустить"; mi 20 "Применить"; mi 21 "Диагностика"; mi 22 "Уведомления Telegram"; mi 23 "Межсерверный транспорт"; mi 24 "Сеть и производительность"; mi 25 "Семейство IP входа"; mi 0 "Выход"
      mpick c
      case $c in
        1) "$BIN" list ;;
        2|3) n=; ask n "Имя клиента" "" "$NAME_RE" "Некорректное имя"
          case $c in 2) "$BIN" add "$n" ;; 3) "$BIN" show "$n" && "$BIN" qr "$n" ;; esac ;;
        4) hy_delete_menu ;;
        5) "$BIN" status ;; 6) "$BIN" endpoint ;; 7) "$BIN" repin ;;
        8) value=; choose value "Обфускация" "$(cf HY_MODE)" "salamander|Salamander|" "none|Без обфускации|" "gecko|Gecko (экспериментальный)|Требуется поддержка клиента"; "$BIN" obfs "$value" ;;
        9) value=; ask value "Диапазон или off" "$(cf HY_HOP off)" "" "$(hy_hop_help)" v_hop; "$BIN" hop "$value" ;;
        10) "$BIN" dns remote ;; 11) "$BIN" dns direct ;;
        12) hy_ru_menu ;; 13) hy_cert_menu ;;
        14) if "$BIN" update; then exec "$BIN" menu; fi ;; 15) "$BIN" components ;; 16) "$BIN" logs ;; 17) "$BIN" speedtest ;;
        18) yesno "Остановить шлюз?" n && "$BIN" disable ;; 19) "$BIN" enable ;; 20) "$BIN" apply ;;
        21) "$BIN" doctor ;; 22) "$BIN" notify ;; 23) hytr_transport_menu ;; 24) hytr_network_menu ;; 25) hytr_ingress_menu ;;
        0|q|Q|"") return ;; *) warn "Неизвестный пункт" ;;
      esac
    else
      kv "TrustTunnel" "$(dot_state trusttunnel) · $(srv_domain):$(srv_port)"
      kv "Транспорт" "$(cf LINK_MODE direct-tt)"
      mhead "Пользователи"; mi 1 "Список"; mi 2 "Добавить"; mi 3 "Ссылка"; mi 4 "Ключ для шлюза"; mi 5 "Сменить пароль"; mi 6 "Удалить"
      mhead "Сервер"; mi 7 "Состояние"; mi 8 "DNS приложений"; mi 9 "Сертификаты" "$(hy_cert_source)"
      mhead "Обслуживание"; mi 10 "Обновить HYTR"; mi 11 "Обновить TrustTunnel"; mi 12 "Журнал"; mi 13 "Тест скорости"; mi 14 "Применить"; mi 15 "Настройки сервера"; mi 16 "Диагностика"; mi 17 "Межсерверный транспорт"; mi 18 "Сеть и производительность"; mi 0 "Выход"
      mpick c
      case $c in
        1) "$BIN" users ;;
        2|3|4|5|6) n=; ask n "Имя пользователя" "" "$NAME_RE" "Некорректное имя"
          case $c in 2) "$BIN" add "$n" ;; 3) "$BIN" link "$n" ;; 4) "$BIN" key "$n" ;; 5) yesno "Сменить пароль $n?" n && "$BIN" passwd "$n" ;; 6) yesno "Удалить $n?" n && "$BIN" del "$n" ;; esac ;;
        7) "$BIN" status ;; 8) "$BIN" dns ;; 9) hy_cert_menu ;;
        10) if "$BIN" update; then exec "$BIN" menu; fi ;; 11) "$BIN" components ;; 12) "$BIN" logs ;; 13) "$BIN" speedtest ;; 14) "$BIN" apply ;; 15) "$BIN" settings ;; 16) "$BIN" doctor ;; 17) hytr_transport_menu ;; 18) hytr_network_menu ;;
        0|q|Q|"") return ;; *) warn "Неизвестный пункт" ;;
      esac
    fi
    pause
  done
}
hy_ru_menu() {
  local c d
  while :; do
    conf_load; banner "Маршрутизация" ""; mi 1 "Состояние"; mi 2 "Включить"; mi 3 "Выключить"; mi 4 "Обновить списки"
    mi 5 "Исключение direct"; mi 6 "Исключение proxy"; mi 7 "Удалить исключение"; mi 8 "Список исключений"; mi 9 "UDP: auto/tunnel/block"; mi 10 "Доменные суффиксы .ru/.su/.рф" "$(cf RU_SUFFIX 1)"; mi 11 "GeoIP при неизвестном домене" "$(cf RU_GEOIP 0)"; mi 12 "Защитный список" "$(cf RU_GUARD 1)"; mi 13 "Почему выбран маршрут домена"; mi 0 "Назад"; mpick c
    case $c in
      1) "$BIN" ru status ;; 2) "$BIN" ru enable ;; 3) "$BIN" ru disable ;; 4) "$BIN" ru update ;;
      5|6|7) d=; ask d "Домен" "" "" ""; case $c in 5) "$BIN" ru add-direct "$d" ;; 6) "$BIN" ru add-proxy "$d" ;; 7) "$BIN" ru del "$d" ;; esac ;;
      8) "$BIN" ru exceptions ;;
      9) d=; choose d "UDP" "$(cf UDP_MODE tunnel)" "auto|Проверить|" "tunnel|Туннель|" "block|Блокировать|"; "$BIN" udp "$d" ;;
      13) d=; ask d "Домен" "" "" ""; "$BIN" ru explain "$d" ;;
      10|11|12) d=; local default key
        case $c in 10) default=$(cf RU_SUFFIX 1); key=suffix;; 11) default=$(cf RU_GEOIP 0); key=geoip;; 12) default=$(cf RU_GUARD 1); key=guard;; esac
        choose d "Режим" "$default" "0|Выключить|" "1|Включить|"; "$BIN" ru "$key" "$d" ;;
      0|q|Q|"") return ;; *) warn "Неизвестный пункт" ;;
    esac
    pause
  done
}
hy_cert_menu() {
  local c
  while :; do
    conf_load; banner "Сертификаты" "$(hy_cert_source)"; mi 1 "Состояние"
    [[ $(role) != gateway ]] || mi 2 "Выбрать источник" "Teleport / PEM / Certbot"
    mi 3 "Проверить / синхронизировать"; mi 0 "Назад"; mpick c
    case $c in 1) "$BIN" cert status ;; 2) [[ $(role) != gateway ]] || "$BIN" cert select ;; 3) "$BIN" cert renew ;; 0|q|Q|"") return ;; esac
    pause
  done
}

hy_diagnostics() {
  section "Диагностика HYTR" "$(sys_line)"
  local u
  if [[ $(role) == gateway ]]; then
    for u in sing-box trusttunnel-client hytr-cert.timer tt-watchdog.timer tt-ru.timer; do kv "$u" "$(systemctl is-active "$u" 2>/dev/null || true)"; done
    if "$SB_BIN" check -c "$HY_CONFIG" >/dev/null 2>&1; then ok "sing-box check"; else err "sing-box check"; fi
    if hy_cert_check "$(cf HY_HOST)" "$(cf HY_CERT)" "$(cf HY_KEY)" >/dev/null 2>&1; then ok "TLS-сертификат"; else err "TLS-сертификат"; fi
    for u in hytr_guard tt_guard; do if nft list table inet "$u" >/dev/null 2>&1; then ok "nft: $u"; else err "nft: $u"; fi; done
    kv "Выход через туннель" "$(gw_exit_ip || echo недоступен)"
  else srv_status; fi
  if hytr_is_link; then hytr_link_status; fi
  note "Журнал: hytr logs. Не публикуйте ключи и необработанные журналы."
}

py_source() {
  cat <<'HYTR_PY_EOF'
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tt.py — генераторы конфигураций и служебные операции для tt (сервер и шлюз TrustTunnel).

Все настройки берутся из /etc/tt/tt.conf (единственный источник правды). Генераторы ничего
не меняют в системе: они пишут файлы в указанный каталог, а bash-часть (tt apply) сравнивает,
проверяет и атомарно подменяет рабочие конфиги с откатом при сбое.

Совместимо с Python 3.9+ (Rocky Linux 9) и без сторонних модулей.
"""
import base64
import hashlib
import html
import ipaddress
import json
import os
import random
import re
import secrets
import shutil
import socket
import string
import struct
import sys
import tempfile
import time
import zlib
from urllib.parse import urlsplit

ETC = os.environ.get("TT_ETC", "/etc/tt")
CONF = os.path.join(ETC, "tt.conf")
TT_DIR = "/opt/trusttunnel"
TTC_DIR = "/opt/trusttunnel_client"
RULES_DIR = "/var/lib/tt/rulesets"
RULE_SOURCES = os.path.join(ETC, "ru-sets.conf")
EP_FILE = os.path.join(ETC, "endpoint.json")
PIN_FILE = os.path.join(ETC, "endpoint.ip")
PEERS_DIR = os.path.join(ETC, "peers")
EXC_DIRECT = os.path.join(ETC, "ru-direct.list")
EXC_PROXY = os.path.join(ETC, "ru-proxy.list")
DENY_LIST = os.path.join(ETC, "deny.list")
TEST_PORT = 18080
SOCKS_PORT = 1080
METRICS_PORT = 1987
DECOY_PORT = 8008          # входит в http_port_t (SELinux на Rocky)
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$")
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")


# ── общее ─────────────────────────────────────────────────────────────────────
def die(msg, code=1):
    sys.stderr.write("Ошибка: %s\n" % msg)
    sys.exit(code)


def warn(msg):
    sys.stderr.write("Предупреждение: %s\n" % msg)


def load_conf(path=CONF):
    """KEY="value" построчно; кавычки и экранирование — как пишет tt (без подстановок shell)."""
    conf = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1]
                conf[k.strip()] = v
    except OSError:
        pass
    return conf


def read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def is_ip(text):
    try:
        ipaddress.ip_address(str(text).strip("[]"))
        return True
    except ValueError:
        return False


def write_file(path, text, mode=0o644):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tt.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def toml_val(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(toml_val(x) for x in v) + "]"
    die("неподдерживаемое значение: %r" % (v,))


def toml_loads(text):
    """TOML: стандартный tomllib (3.11+) либо упрощённый разбор для экспорта TrustTunnel
    (ключ = строка / многострочная строка / число / true|false / массив строк, таблицы [x])."""
    try:
        import tomllib  # noqa: WPS433
        return tomllib.loads(text)
    except ImportError:
        pass
    data, cur = {}, None
    cur = data
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            name = line.strip("[]").strip()
            cur = data.setdefault(name, {})
            continue
        if "=" not in line:
            raise ValueError("строка %d: ожидалось ключ = значение" % i)
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if v.startswith('"""') or v.startswith("'''"):
            q = v[:3]
            body = v[3:]
            if body.startswith("\n"):
                body = body[1:]
            buf = []
            if q in body:
                cur[k] = body.split(q, 1)[0]
                continue
            if body:
                buf.append(body)
            while i < len(lines):
                ln = lines[i]
                i += 1
                if q in ln:
                    buf.append(ln.split(q, 1)[0])
                    break
                buf.append(ln)
            cur[k] = "\n".join(buf)
            continue
        if v.startswith('"'):
            end = 1
            while end < len(v):
                if v[end] == "\\":
                    end += 2
                    continue
                if v[end] == '"':
                    break
                end += 1
            cur[k] = json.loads(v[: end + 1])
        elif v.startswith("'"):
            cur[k] = v[1: v.index("'", 1)]
        elif v.startswith("["):
            body = v.split("#", 1)[0].strip()
            cur[k] = json.loads(body.replace("'", '"')) if body != "[]" else []
        else:
            v = v.split("#", 1)[0].strip()
            if v in ("true", "false"):
                cur[k] = v == "true"
            elif re.fullmatch(r"[+-]?\d+", v):
                cur[k] = int(v)
            else:
                cur[k] = v
    return data


def human(n):
    n = float(n)
    for u in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024:
            return ("%.0f %s" if u == "Б" else "%.1f %s") % (n, u)
        n /= 1024.0
    return "%.1f ПБ" % n


def colors():
    e = os.environ
    return e.get("C_OK", ""), e.get("C_DIM", ""), e.get("C_0", "")


# ══ СЕРВЕР ═══════════════════════════════════════════════════════════════════
# connection_establishment_timeout_secs = 10 (у TrustTunnel по умолчанию 30): сервер берёт ПЕРВЫЙ адрес сайта
# и не пробует остальные — если этот адрес недоступен из сети хостера, соединение висит до тайм-аута.
# 10 с с запасом хватает нормальному соединению, а неудачная попытка быстрее уступает повтору браузера.
BASE_VPN = """# Создано tt. Не правьте вручную: изменения делаются через tt и /etc/tt/tt.conf.
tls_handshake_timeout_secs = 10
client_listener_timeout_secs = 600
connection_establishment_timeout_secs = 10
tcp_connections_timeout_secs = 604800
udp_connections_timeout_secs = 300

[listen_protocols.http1]

[listen_protocols.http2]
initial_stream_window_size = 524288

[listen_protocols.quic]

[forward_protocol]
direct = {}
"""
DEFAULT_DENY = ["169.254.0.0/16", "fe80::/10"]


def cert_dir(conf):
    if conf.get("CERT_CLIENT") in ("teleport", "external", "traefik"):
        path = conf.get("HYTR_SERVER_CERT_DIR", "")
        if os.path.dirname(path) != os.path.join(ETC, "hytr-certs") or not re.fullmatch(r"gen-[A-Za-z0-9]+", os.path.basename(path)):
            die("Invalid server certificate generation")
        return path
    return os.path.join(ETC, "certs", conf.get("DOMAIN", ""))


def render_server(out):
    c = load_conf()
    dom = c.get("DOMAIN", "")
    if not dom:
        die("в tt.conf не задан DOMAIN")
    port = int(c.get("PORT", "443") or 443)
    code = c.get("AUTH_CODE", "404")
    code = code if code in ("403", "404", "405", "407") else "404"
    egress_ip = c.get("EGRESS_IP")
    ipv6_egress = ":" in egress_ip if egress_ip else c.get("IPV6_EGRESS") == "1"
    head = [
        'listen_address = "0.0.0.0:%d"' % port,
        "ipv6_available = %s" % ("true" if ipv6_egress else "false"),   # по умолчанию выкл.
        "allow_private_network_connections = false",
        'credentials_file = "%s/credentials.toml"' % TT_DIR,
        'rules_file = "%s/rules.toml"' % TT_DIR,
        "speedtest_enable = false",
        "ping_enable = false",
        # 404 и для CONNECT: стандартный 407 «Proxy Authentication Required» сразу выдаёт прокси
        "non_connect_auth_failure_status_code = %s" % code,
        "auth_failure_status_code = %s" % code,
    ]
    tail = (
        '\n[reverse_proxy]\nserver_address = "127.0.0.1:%d"\npath_mask = "/"\nh3_backward_compatibility = true\n'
        '\n[metrics]\naddress = "127.0.0.1:%d"\nrequest_timeout_secs = 3\nper_client_metrics = true\n'
        % (DECOY_PORT, METRICS_PORT)
    )
    lines = BASE_VPN.splitlines()
    vpn = "\n".join(lines[:1] + head + lines[1:]).rstrip("\n") + "\n" + tail
    write_file(os.path.join(out, "vpn.toml"), vpn, 0o600)

    cd = cert_dir(c)
    hosts = '[[main_hosts]]\nhostname = "%s"\ncert_chain_path = "%s/fullchain.pem"\nprivate_key_path = "%s/privkey.pem"\n' % (dom, cd, cd)
    dd = c.get("DECOY_DOMAIN", "")
    if dd and dd != dom:
        hosts += '\n[[reverse_proxy_hosts]]\nhostname = "%s"\ncert_chain_path = "%s/fullchain.pem"\nprivate_key_path = "%s/privkey.pem"\n' % (dd, cd, cd)
    write_file(os.path.join(out, "hosts.toml"), hosts, 0o600)

    seen, rules = set(), []
    for net in DEFAULT_DENY:
        if net not in seen:
            seen.add(net)
            rules.append('[[rule]]\ncidr = "%s"\naction = "deny"\n' % net)
    write_file(os.path.join(out, "rules.toml"),
               "# Создано HYTR. Правила входящих подключений TrustTunnel.\n\n"
               + "\n".join(rules), 0o600)


def read_cidrs(path):
    res = []
    try:
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                s = raw.split("#", 1)[0].strip()
                if not s:
                    continue
                try:
                    res.append(str(ipaddress.ip_network(s, strict=False)))
                except ValueError:
                    warn("пропущен некорректный адрес в %s: %s" % (path, s))
    except OSError:
        pass
    return res


# ── пользователи (credentials.toml TrustTunnel) ──────────────────────────────
CREDS = os.path.join(TT_DIR, "credentials.toml")


def creds_load():
    if not os.path.exists(CREDS):
        return []
    clients, cur = [], None
    for raw in read_text(CREDS).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.split("#", 1)[0].strip() == "[[client]]":
            cur = {}
            clients.append(cur)
            continue
        if line.startswith("["):
            cur = None
            continue
        m = re.match(r"^([A-Za-z0-9_]+)\s*=\s*(.+)$", line)
        if cur is not None and m:
            v = m.group(2).strip()
            if v.startswith('"'):
                v = json.loads(v[: v.rindex('"') + 1])
            elif v.startswith("'"):
                v = v[1: v.index("'", 1)]
            else:
                v = v.split("#", 1)[0].strip()
            cur[m.group(1)] = v
    return [c for c in clients if "username" in c and "password" in c]


def creds_save(clients):
    out = []
    for c in clients:
        out += ["[[client]]", "username = %s" % json.dumps(c["username"]), "password = %s" % json.dumps(c["password"])]
        for k, v in c.items():
            if k not in ("username", "password"):
                out.append("%s = %s" % (k, v))
        out.append("")
    write_file(CREDS, "\n".join(out), 0o600)


def gen_password(n=24):
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(n))


def creds_cmd(args):
    if not args:
        die("creds: list|count|exists|get|add|del|passwd|limits")
    cmd, rest = args[0], args[1:]
    cl = creds_load()
    find = lambda n: next((c for c in cl if c["username"] == n), None)  # noqa: E731
    if cmd == "list":
        for c in cl:
            print("%s\t%s\t%s" % (c["username"], c.get("max_http2_conns", "-"), c.get("max_http3_conns", "-")))
        return 0
    if cmd == "count":
        print(len(cl))
        return 0
    if not rest:
        die("укажите имя пользователя")
    name = rest[0]
    if cmd == "exists":
        return 0 if find(name) else 1
    if cmd == "get":
        c = find(name) or die("пользователя «%s» нет" % name)
        print(c["password"])
        return 0
    if cmd in ("add", "passwd"):
        pw = rest[1] if len(rest) > 1 and rest[1] else gen_password()
        if not re.fullmatch(r"[A-Za-z0-9._~!@#%^*()+=-]{8,128}", pw):
            die("пароль: 8–128 символов (латиница, цифры, . _ ~ ! @ # % ^ * ( ) + = -)")
        if cmd == "add":
            if not NAME_RE.match(name):
                die("имя: латиница, цифры, точка, _ и - (до 32 символов)")
            if find(name):
                die("пользователь «%s» уже есть" % name)
            cl.append({"username": name, "password": pw})
        else:
            (find(name) or die("пользователя «%s» нет" % name))["password"] = pw
        creds_save(cl)
        print(pw)
        return 0
    if cmd == "del":
        c = find(name) or die("пользователя «%s» нет" % name)
        if len(cl) == 1:
            die("нельзя удалить последнего пользователя")
        cl.remove(c)
        creds_save(cl)
        return 0
    if cmd == "limits":
        c = find(name) or die("пользователя «%s» нет" % name)
        if len(rest) != 3:
            die("limits ИМЯ H2 H3 (0 — без ограничений)")
        for key, val in (("max_http2_conns", rest[1]), ("max_http3_conns", rest[2])):
            if val in ("0", "-", ""):
                c.pop(key, None)
            elif val.isdigit() and int(val) <= 1000:
                c[key] = str(int(val))
            else:
                die("лимит — число от 0 до 1000")
        creds_save(cl)
        return 0
    die("creds: неизвестная команда %s" % cmd)


# ── ключ подключения шлюза ───────────────────────────────────────────────────
EP_KEYS = ("hostname", "custom_sni", "addresses", "username", "password", "upstream_protocol",
           "skip_verification", "certificate", "client_random", "client_random_auth_key", "anti_dpi", "tls_profile", "dns_upstreams")


def endpoint_from_toml(text):
    data = toml_loads(text)
    src = data.get("endpoint") if isinstance(data.get("endpoint"), dict) else data
    src = dict(src)
    if src.get("client_random_prefix") and not src.get("client_random"):
        src["client_random"] = src["client_random_prefix"]   # у сервера и клиента ключ называется по-разному
    ep = {}
    for k in EP_KEYS:
        v = src.get(k)
        if isinstance(v, str):
            v = v.strip()
        if v in (None, "", []):
            continue
        ep[k] = v
    return ep


def key_encode(args):
    """stdin: экспорт сервера (TOML) → ключ ttgw:… (сжатый JSON одной строкой)."""
    ep = endpoint_from_toml(sys.stdin.read())
    if not ep.get("hostname") or not ep.get("password"):
        die("в экспорте нет адреса или пароля")
    raw = json.dumps(ep, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    print("ttgw:" + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode().rstrip("="))
    return 0


# ── сайт-заглушка ────────────────────────────────────────────────────────────
THEMES = {
    "studio": dict(
        tag="Small design & web studio",
        intro="We help small teams ship clear, fast and accessible websites. No buzzwords, just careful work.",
        nav=("Work", "Services", "About", "Contact"),
        items=[("Brand refresh", "A new identity for a regional bakery chain: logo, palette and packaging."),
               ("Booking portal", "A lightweight reservation system for a family-run guesthouse."),
               ("Docs redesign", "Restructured documentation for an open-source library, cutting search time in half."),
               ("Landing pages", "Fast static landing pages with measurable conversion goals.")],
        about="%s is a two-person studio. We keep projects small on purpose, so every client works directly with the people doing the work."),
    "blog": dict(
        tag="Notes on software, cycling and coffee",
        intro="A personal notebook. Occasional posts about things I build, break and eventually fix.",
        nav=("Posts", "Archive", "About", "Contact"),
        items=[("Rebuilding my home network", "Why I replaced three routers with one and what I learned about VLANs."),
               ("A week with a fixed-gear bike", "Fewer gears, more thinking. Notes after 400 km."),
               ("Backups you will actually restore", "A boring checklist that has saved me twice."),
               ("Espresso on a budget", "What matters, what does not, and what to skip entirely.")],
        about="Hi, I'm the person behind %s. I write when I have something worth saying, which is not often."),
    "workshop": dict(
        tag="Handmade furniture and restoration",
        intro="Custom tables, shelves and restored classics, made to order in a small local workshop.",
        nav=("Projects", "Process", "About", "Contact"),
        items=[("Oak dining table", "Solid oak, hand-cut joinery, finished with natural oil."),
               ("Restored bookcase", "A 1960s bookcase brought back from the brink, original hardware kept."),
               ("Walnut shelving", "Floating shelves sized to the room, delivered and installed."),
               ("Repairs", "Chairs, drawers and veneer repairs. Send a photo for an estimate.")],
        about="%s started in a garage and moved to a proper workshop five years ago. Every piece is built to be repaired, not replaced."),
}
CSS = """*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#222;background:#fafafa}
header,main,footer{max-width:760px;margin:0 auto;padding:1.2rem}header{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid #e5e5e5}
header a.brand{font-weight:700;font-size:1.2rem;color:#111;text-decoration:none}nav a{margin-left:1rem;color:#444;text-decoration:none}nav a:hover{text-decoration:underline}
h1{font-size:2rem;line-height:1.2}.card{background:#fff;border:1px solid #e8e8e8;border-radius:8px;padding:1rem 1.2rem;margin:1rem 0}
.card h3{margin:.2rem 0}footer{color:#777;font-size:.85rem;border-top:1px solid #e5e5e5;margin-top:2rem}a{color:#0b5cad}
"""


def decoy(args):
    """decoy КАТАЛОГ ДОМЕН ТЕМА — статический сайт; печатает «тема бренд»."""
    root, domain, theme = args[0], args[1], (args[2] if len(args) > 2 else "random")
    parts = [p for p in domain.split(".") if p != "www"]
    brand = (parts[-2] if len(parts) >= 2 else parts[0]).replace("-", " ").title()
    rnd = random.Random(int(hashlib.sha256(domain.encode()).hexdigest(), 16))
    if theme not in THEMES:
        theme = rnd.choice(sorted(THEMES))
    t = THEMES[theme]
    year = time.gmtime().tm_year
    mail = ".".join(parts[-2:])

    def page(title, body):
        navl = "".join('<a href="/%s">%s</a>' % ("" if i == 0 else n.lower() + ".html", n) for i, n in enumerate(t["nav"]))
        return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>%s</title><meta name="description" content="%s"><link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/style.css"></head><body>'
                '<header><a class="brand" href="/">%s</a><nav>%s</nav></header><main>%s</main>'
                "<footer>&copy; %d %s. All rights reserved.</footer></body></html>\n"
                % (html.escape(title), html.escape(t["tag"]), html.escape(brand), navl, body, year, html.escape(brand)))

    cards = "".join('<div class="card"><h3>%s</h3><p>%s</p></div>' % (html.escape(a), html.escape(b)) for a, b in t["items"])
    _, n1, n2, n3 = t["nav"]
    files = {
        "index.html": page(brand, "<h1>%s</h1><p>%s</p>%s" % (html.escape(t["tag"]), html.escape(t["intro"]), cards)),
        n1.lower() + ".html": page(n1 + " — " + brand, "<h1>%s</h1>%s" % (n1, cards)),
        n2.lower() + ".html": page(n2 + " — " + brand, "<h1>%s</h1><p>%s</p>" % (n2, html.escape(t["about"] % brand))),
        n3.lower() + ".html": page(n3 + " — " + brand, '<h1>%s</h1><p>The best way to reach us is by email: <a href="mailto:hello@%s">hello@%s</a>. '
                                   "We usually reply within two working days.</p>" % (n3, html.escape(mail), html.escape(mail))),
        "404.html": page("Page not found — " + brand, '<h1>404</h1><p>The page you are looking for does not exist.</p><p><a href="/">Back to the home page</a></p>'),
        "style.css": CSS,
        "favicon.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#%06x"/>'
                       '<text x="16" y="22" font-size="18" text-anchor="middle" fill="#fff" font-family="sans-serif">%s</text></svg>\n'
                       % (rnd.randrange(0x224466, 0x995533), html.escape(brand[0])),
        "robots.txt": "User-agent: *\nAllow: /\n",
    }
    new, old = root.rstrip("/") + ".new", root.rstrip("/") + ".old"
    shutil.rmtree(new, ignore_errors=True)
    os.makedirs(new)
    for name, data in files.items():
        write_file(os.path.join(new, name), data, 0o644)
    os.chmod(new, 0o755)
    shutil.rmtree(old, ignore_errors=True)
    if os.path.exists(root):
        os.rename(root, old)
    os.rename(new, root)
    shutil.rmtree(old, ignore_errors=True)
    print("%s %s" % (theme, brand))
    return 0


# ── подключения пользователей ([metrics] TrustTunnel) ───────────────────────
def users_table(args):
    ok, dim, z = colors()
    try:
        import urllib.request
        rows = json.loads(urllib.request.urlopen("http://127.0.0.1:%d/clients" % METRICS_PORT, timeout=2).read())
    except Exception:
        rows = []
    if args and args[0] == "--online":
        print(len({r["username"] for r in rows if r.get("username") and r.get("sessions", 0) > 0}))
        return 0
    live = [r for r in rows if r.get("username") and r.get("sessions", 0) > 0]
    anon = sum(r.get("sessions", 0) for r in rows if not r.get("username"))
    users = [c["username"] for c in creds_load()]
    w = max([len(u) for u in users] + [12])
    print("    %s  %-*s  %-7s %-16s %s%s" % (dim, w, "ПОЛЬЗОВАТЕЛЬ", "СЕССИИ", "IP", "ТРАФИК ↓ / ↑", z))
    for u in users:
        mine = [r for r in live if r["username"] == u]
        if not mine:
            print("    %s○%s %-*s  %s—%s" % (dim, z, w, u, dim, z))
        for i, r in enumerate(mine):
            print("    %s●%s %-*s  %-7s %-16s %s / %s" % (ok, z, w, u if i == 0 else "", r.get("sessions", 0),
                                                      r.get("ip") or "-", human(r.get("inbound", 0)), human(r.get("outbound", 0))))
    if anon:
        print("    %s  + подключений без трафика: %d (имя появится с первым запросом)%s" % (dim, anon, z))
    print("    %s  трафик — с последнего запуска службы%s" % (dim, z))
    return 0


# ══ ШЛЮЗ ═════════════════════════════════════════════════════════════════════
# Наборы списков для режима «российские сайты напрямую». Скачиваются раз в неделю через туннель.
#   domain — домены РФ напрямую; ip — IP-адреса РФ напрямую (переключатель geoip);
#   guard  — заблокированные в РФ: всегда через туннель (приоритет выше).
# category-ru (v2fly) включает банки, маркетплейсы (Ozon, Wildberries, Avito…), ритейл, госсайты,
# операторов связи (МТС, МегаФон, Билайн, T2, Ростелеком…), Яндекс, VK, Mail.ru; остальные — страховка.
SG = "https://raw.githubusercontent.com/SagerNet/sing-geosite/rule-set/"
RU_SETS = [
    ("domain", "geosite-category-ru", SG + "geosite-category-ru.srs"),
    ("domain", "geosite-yandex", SG + "geosite-yandex.srs"),
    ("domain", "geosite-vk", SG + "geosite-vk.srs"),
    ("domain", "geosite-category-gov-ru", SG + "geosite-category-gov-ru.srs"),
    ("domain", "geosite-2gis", SG + "geosite-2gis.srs"),
    ("ip", "geoip-ru", "https://raw.githubusercontent.com/SagerNet/sing-geoip/rule-set/geoip-ru.srs"),
    ("guard", "ru-blocked", "https://github.com/itdoginfo/allow-domains/releases/latest/download/russia_inside.srs"),
]

DOH_PRESETS = {   # DNS через туннель: (адрес, SNI, путь)
    "cloudflare": ("1.1.1.1", "cloudflare-dns.com", "/dns-query"),
    "quad9": ("9.9.9.9", "dns.quad9.net", "/dns-query"),
    "google": ("8.8.8.8", "dns.google", "/dns-query"),
    "opendns": ("208.67.222.222", "doh.opendns.com", "/dns-query"),
}
RU_DNS_PRESETS = {   # DNS для российских сайтов (напрямую)
    "yandex-doh": ("77.88.8.8", "common.dot.dns.yandex.net", "/dns-query"),   # IP есть в сертификате
    "cloudflare-doh": ("1.1.1.1", "cloudflare-dns.com", "/dns-query"),
    "google-doh": ("8.8.8.8", "dns.google", "/dns-query"),
    "quad9-doh": ("9.9.9.9", "dns.quad9.net", "/dns-query"),
    "opendns-doh": ("208.67.222.222", "doh.opendns.com", "/dns-query"),
}
GOV_SUFFIX = ["gosuslugi.ru", "government.ru", "kremlin.ru", "gov.ru", "nalog.ru", "sfr.gov.ru", "pfr.gov.ru",
              "fssp.gov.ru", "sudrf.ru", "arbitr.ru", "rosreestr.ru", "xn--b1aew.xn--p1ai", "mos.ru", "mosreg.ru",
              "pravo.gov.ru", "customs.gov.ru", "cbr.ru"]
PUBLIC_DOH = ["cloudflare-dns.com", "one.one.one.one", "dns.google", "dns.quad9.net", "dns.nextdns.io",
              "dns.adguard-dns.com", "dns.adguard.com", "common.dns.yandex.net", "safe.dns.yandex.net",
              "family.dns.yandex.net", "common.dot.dns.yandex.net", "safe.dot.dns.yandex.net", "family.dot.dns.yandex.net",
              "doh.opendns.com", "doh.cleanbrowsing.org", "dns.mullvad.net"]
YANDEX_DNS_IPS = [x + "/32" for x in ("77.88.8.8", "77.88.8.1", "77.88.8.88", "77.88.8.2", "77.88.8.7", "77.88.8.3")]
PRIVATE_CIDRS = ["0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
                 "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16"]


def parse_sources(path):
    out, tags = [], set()
    for line in read_text(path).splitlines():
        parts = line.split("#", 1)[0].split()
        if not parts:
            continue
        if len(parts) != 3:
            die("некорректная строка в " + path)
        kind, tag, url = parts
        u = urlsplit(url)
        if (kind not in ("domain", "ip", "guard") or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,80}", tag)
                or tag in tags or u.scheme != "https" or not u.hostname or u.username or u.password):
            die("некорректный источник SRS: " + tag)
        tags.add(tag)
        out.append((kind, tag, url))
    return out


def rule_dir(c):
    generation = c.get("RU_GENERATION", "")
    if not generation:
        return RULES_DIR
    if not re.fullmatch(r"gen-[0-9]{14}-[a-zA-Z0-9]{6}", generation):
        die("некорректное поколение SRS")
    return os.path.join(RULES_DIR, generation)


def select_sets(sources, c):
    selected = [(kind, tag, url) for kind, tag, url in sources
                if kind == "domain" or kind == "ip" and c.get("RU_GEOIP", "0") == "1"
                or kind == "guard" and c.get("RU_GUARD", "1") == "1"]
    kinds = {kind for kind, _, _ in selected}
    if "domain" not in kinds or (c.get("RU_GUARD", "1") == "1" and "guard" not in kinds) or (
            c.get("RU_GEOIP", "0") == "1" and "ip" not in kinds):
        die("нет обязательного источника SRS для выбранной политики")
    return selected


def config_overrides(c, args):
    if len(args) % 2:
        die("ожидались пары ключ значение")
    for key, value in zip(args[::2], args[1::2]):
        if key in ("RU_DIRECT", "RU_SUFFIX", "RU_GEOIP", "RU_GUARD") and value in ("0", "1"):
            c[key] = value
        elif key == "RU_GENERATION" and re.fullmatch(r"gen-[0-9]{14}-[a-zA-Z0-9]{6}", value):
            c[key] = value
        else:
            die("некорректный параметр " + key)
    return c


def wanted_sets(args):
    """Desired sources (not the active manifest), filtered by effective policy."""
    c = load_conf()
    if args and args[0] == "--all":
        c.update(RU_GEOIP="1", RU_GUARD="1")
        args = args[1:]
    config_overrides(c, args)
    sources = parse_sources(RULE_SOURCES) if os.path.exists(RULE_SOURCES) else RU_SETS
    for kind, tag, url in select_sets(sources, c):
        print("%s %s %s" % (kind, tag, url))
    return 0


def init_sources(args):
    if not os.path.exists(RULE_SOURCES):
        write_file(RULE_SOURCES, "# kind tag HTTPS-url; changes become active after hytr ru update\n" +
                   "".join("%s %s %s\n" % row for row in RU_SETS), 0o600)
    return 0


def rule_count(args):
    """Count entries in a decompiled domain/geoip list; reject unexpected selectors."""
    if len(args) != 2 or args[0] not in ("domain", "guard", "ip"):
        die("rule-count: domain|guard|ip FILE")
    kind, path = args
    keys = {"ip_cidr"} if kind == "ip" else {"domain", "domain_suffix", "domain_keyword", "domain_regex"}
    try:
        data = json.loads(read_text(path))
        rules = data["rules"]
        if not isinstance(rules, list) or not rules:
            raise ValueError("empty rule set")
        entries = set()
        for rule in rules:
            if not isinstance(rule, dict) or rule.get("type", "default") != "default" or rule.get("invert", False):
                raise ValueError("unexpected rule type or inversion")
            if set(rule) - keys - {"type", "invert"} or not keys & set(rule):
                raise ValueError("unexpected or empty selector")
            for key in keys & set(rule):
                values = rule[key]
                if isinstance(values, str):
                    values = [values]
                if not isinstance(values, list) or not values:
                    raise ValueError("empty selector")
                for val in values:
                    if not isinstance(val, str) or not val.strip():
                        raise ValueError("invalid entry")
                    if key in ("domain", "domain_suffix", "domain_keyword") and val.strip() in (".", "*"):
                        raise ValueError("universal domain selector")
                    if key == "domain_regex" and val.strip() in (".*", "^.*$", ".+", "^.+$"):
                        raise ValueError("universal domain regex")
                    if key == "ip_cidr":
                        net = ipaddress.ip_network(val, strict=False)
                        if net.prefixlen == 0:
                            raise ValueError("default route in geoip")
                        val = str(net)
                    entries.add((key, val))
        if not entries:
            raise ValueError("no entries")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        die("некорректный набор правил: %s" % exc)
    print(len(entries))
    return 0


def split_hostport(addr, default=443):
    addr = addr.strip()
    if addr.startswith("["):
        end = addr.find("]")
        host, rest = addr[1:end], addr[end + 1:]
        return host, int(rest[1:]) if rest[1:].isdigit() else default
    if addr.count(":") == 1:
        h, p = addr.rsplit(":", 1)
        if p.isdigit():
            return h, int(p)
    return addr, default


def validate_endpoint(ep):
    if not isinstance(ep, dict):
        die("некорректные параметры сервера")
    for key in ("hostname", "username", "password"):
        if not isinstance(ep.get(key), str) or not ep[key]:
            die("отсутствует поле " + key)
    if not (HOST_RE.fullmatch(ep["hostname"]) or is_ip(ep["hostname"])):
        die("некорректное имя сервера")
    if ep.get("upstream_protocol", "http2") not in ("http2", "http3"):
        die("протокол: http2 или http3")
    if ep.get("skip_verification", False) is not False:
        die("проверка сертификата обязательна; для собственного CA передайте certificate")
    if not isinstance(ep.get("addresses"), list) or not ep["addresses"]:
        die("нет адресов сервера")
    for addr in ep["addresses"]:
        if not isinstance(addr, str):
            die("некорректный адрес сервера")
        host, port = split_hostport(addr)
        if not 1 <= port <= 65535 or not (HOST_RE.fullmatch(host) or is_ip(host)):
            die("некорректный адрес сервера: " + addr)
        if is_ip(host) and ipaddress.ip_address(host).version != 4:
            die("шлюз использует IPv4 для подключения к серверу")


def guard_targets(args):
    """Emit validated IPv4/port pairs and DNS resolvers from the deployed config."""
    if len(args) != 1:
        die("guard-targets: FILE")
    ep = toml_loads(read_text(args[0])).get("endpoint", {})
    validate_endpoint(ep)
    tuples, names = set(), False
    for addr in ep["addresses"]:
        host, port = split_hostport(addr)
        if is_ip(host):
            tuples.add((str(ipaddress.IPv4Address(host)), port))
        else:
            names = True
            try:
                for info in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
                    tuples.add((info[4][0], port))
            except OSError:
                continue
    for ip, port in sorted(tuples):
        print("endpoint %s %d" % (ip, port))
    if names:
        for line in read_text("/etc/resolv.conf").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver":
                try:
                    ip = ipaddress.IPv4Address(parts[1])
                except ValueError:
                    continue
                print("dns %s 53" % ip)
    return 0


def ep_save(ep):
    for k in ("hostname", "addresses", "username", "password"):
        if not ep.get(k):
            die("в параметрах сервера нет поля %s" % k)
    if not isinstance(ep["addresses"], list):
        ep["addresses"] = [ep["addresses"]]
    validate_endpoint(ep)
    ep["has_ipv6"] = False   # IPv6 через шлюз не пропускается
    write_file(EP_FILE, json.dumps(ep, ensure_ascii=False, indent=2), 0o600)


def ep_load():
    try:
        return json.loads(read_text(EP_FILE))
    except (OSError, ValueError) as exc:
        die("нет параметров сервера TrustTunnel (%s)" % exc)


def ep_describe(ep):
    _, port = split_hostport(ep["addresses"][0])
    return "%s:%d · %s · %s" % (ep["hostname"], port, ep.get("username", "?"),
                                "HTTP/3" if ep.get("upstream_protocol") == "http3" else "HTTP/2")


def ep_cmd(args):
    if not args:
        die("ep: import|set|info|host|pin")
    cmd = args[0]
    if cmd == "import":
        src = (sys.stdin.read(65537) if len(args) > 1 and args[1] == "-" else (args[1] if len(args) > 1 else "")).strip()
        if len(src) > 65536: die("Слишком длинный ключ")
        if src.startswith("ttgw:"):
            raw = src[5:]
            try:
                dec = zlib.decompressobj()
                data = dec.decompress(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), 262145).decode("utf-8")
                if not dec.eof or dec.unused_data or len(data) > 262144: raise ValueError("invalid key size")
            except Exception:
                die("ключ повреждён — скопируйте строку ttgw:… целиком (на сервере: hytr key ИМЯ)")
            ep = json.loads(data) if data.lstrip().startswith("{") else endpoint_from_toml(data)   # v2: TOML
        elif src.startswith("tt://"):
            ep = hy_decode_deeplink(src)
        else:
            try:
                ep = endpoint_from_toml(read_text(src))
            except OSError as exc:
                die("не удалось прочитать экспорт: %s" % exc.strerror)
            except ValueError as exc:
                die("файл не является экспортом TrustTunnel")
        if not isinstance(ep, dict): die("некорректные параметры сервера")
        ep = {k: v for k, v in ep.items() if k in EP_KEYS}
        if "hostname" not in ep and ep.get("addresses"):
            ep["hostname"] = split_hostport(ep["addresses"][0])[0]
        if not (ep.get("hostname") and ep.get("password")):
            die("в ключе нет адреса или пароля сервера")
        ep_save(ep)
        print(ep_describe(ep))
        return 0
    if cmd == "set":   # из окружения TT_HOST TT_PORT TT_USER TT_PASS [TT_PROTO]
        e = os.environ
        host, port = e.get("TT_HOST", ""), int(e.get("TT_PORT") or 443)
        proto = e.get("TT_PROTO") or "http2"
        if proto not in ("http2", "http3"):
            die("протокол: http2 или http3")
        ep = {"hostname": host, "addresses": ["%s:%d" % (host if ":" not in host else "[%s]" % host, port)],
              "username": e.get("TT_USER", ""), "password": e.get("TT_PASS", ""), "upstream_protocol": proto}
        ep_save(ep)
        print(ep_describe(ep))
        return 0
    ep = ep_load()
    if cmd == "info":
        print(ep_describe(ep))
    elif cmd == "host":
        print(ep["hostname"])
    elif cmd == "pin":
        config = load_conf()
        if config.get("LINK_MODE") in ("direct-hy2","reverse-hy2"):
            port = int(config["LINK_TT_PORT"])
            if any(split_hostport(a)[1] != port for a in ep["addresses"]):
                die("TrustTunnel port does not match pairing configuration")
            write_file(PIN_FILE, "10.77.0.2:%d\n" % port, 0o600)
            print("10.77.0.2:%d (private link)" % port)
            return 0
        ips = []
        for a in ep["addresses"]:
            host, port = split_hostport(a)
            if is_ip(host):
                ips.append("%s:%d" % (host if ":" not in host else "[%s]" % host, port))
                continue
            try:
                infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
            except OSError as exc:
                die("не удалось узнать IP %s: %s" % (host, exc))
            for inf in infos:
                s = "%s:%d" % (inf[4][0], port)
                if s not in ips:
                    ips.append(s)
        if not ips:
            die("адрес сервера не определился")
        write_file(PIN_FILE, "\n".join(ips) + "\n", 0o600)
        print(", ".join(ips))
    else:
        die("ep: неизвестная команда %s" % cmd)
    return 0


def render_client(out):
    c = load_conf()
    ep = dict(ep_load())
    if c.get("PIN_MODE", "pin") == "pin":
        if not os.path.exists(PIN_FILE):
            die("нет закреплённого IP; выполните hytr repin")
        pins = [x.strip() for x in read_text(PIN_FILE).splitlines() if x.strip()]
        if not pins or any(not is_ip(split_hostport(addr)[0]) for addr in pins):
            die("некорректный закреплённый IP; выполните hytr repin")
        ep["addresses"] = pins
    validate_endpoint(ep)
    ep["skip_verification"] = False
    ep["has_ipv6"] = False
    lines = ["# Создано tt. Не правьте вручную: tt → Сервер TrustTunnel.",
             'loglevel = "info"', 'vpn_mode = "general"', "killswitch_enabled = true", "exclusions = []", "", "[endpoint]"]
    order = ["hostname", "addresses", "username", "password", "upstream_protocol"]
    for k in order + [k for k in ep if k not in order]:
        if k in ep:
            lines.append("%s = %s" % (k, toml_val(ep[k])))
    lines += ["", "[listener.socks]", 'address = "127.0.0.1:%d"' % SOCKS_PORT, ""]
    if c.get("LINK_MODE") in ("direct-hy2","reverse-hy2"):
        lines.insert(-1, 'bound_if = "wg-hytr"')
    write_file(os.path.join(out, "trusttunnel_client.toml"), "\n".join(lines), 0o640)


# ── sing-box ─────────────────────────────────────────────────────────────────
def parse_doh_url(url):
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname:
        die("некорректный адрес DoH: %s" % url)
    path = (u.path or "/dns-query") + ("?" + u.query if u.query else "")
    return u.hostname, u.hostname, path, u.port or 443


def make_doh(tag, host, sni, path, port, detour=None):
    """С detour домен DoH-сервера уходит в туннель как есть; без detour резолвится через dns-tunnel-boot."""
    srv = {"type": "https", "tag": tag, "server": host, "server_port": port, "path": path,
           "tls": {"enabled": True, "server_name": sni}}
    boot = False
    if detour:
        srv["detour"] = detour
    elif not is_ip(host):
        srv["domain_resolver"] = {"server": "dns-tunnel-boot", "strategy": "ipv4_only"}
        boot = True
    return srv, boot


def normalize_domain(raw):
    item = raw.strip().lower()
    if "://" in item:
        parsed = urlsplit(item)
        if parsed.scheme not in ("http", "https") or parsed.username or parsed.password or not parsed.hostname:
            raise ValueError("invalid URL")
        item = parsed.hostname
    item = item.lstrip(".").rstrip(".")
    item = item.encode("idna").decode("ascii")
    labels = item.split(".")
    if len(item) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels):
        raise ValueError("invalid domain")
    if is_ip(item):
        raise ValueError("IP address is not a domain")
    return item


def domain_normalize(args):
    try:
        if len(args) != 1:
            raise ValueError("expected one domain")
        print(normalize_domain(args[0]))
    except (ValueError, UnicodeError):
        die("некорректный домен")
    return 0


def read_domains(path):
    out = []
    try:
        lines = read_text(path).splitlines()
    except FileNotFoundError:
        return out
    for raw in lines:
        item = raw.split("#", 1)[0].strip()
        if not item:
            continue
        try:
            item = normalize_domain(item)
        except (ValueError, UnicodeError):
            warn("некорректный домен в %s" % path)
            continue
        if item not in out:
            out.append(item)
    return out


def domain_change(args):
    if len(args) != 2 or args[0] not in ("direct", "proxy", "del"):
        die("domain-change: direct|proxy|del DOMAIN")
    try:
        kind, dom = args[0], normalize_domain(args[1])
        for name, path in (("direct", EXC_DIRECT), ("proxy", EXC_PROXY)):
            items = [item for item in read_domains(path) if item != dom]
            if kind == name:
                items.append(dom)
            write_file(path, "".join(item + "\n" for item in items), 0o600)
    except (OSError, ValueError, UnicodeError) as exc:
        die("не удалось изменить исключения: %s" % exc)
    return 0


def build_base_singbox(c):
    tproxy_port = int(c.get("TPROXY_PORT", "14205") or 14205)
    udp_mode = c.get("UDP_MODE", "tunnel")
    if udp_mode not in ("tunnel", "block"):
        die("некорректный UDP_MODE: %s" % udp_mode)
    block = udp_mode == "block"
    proxy = {"type": "socks", "tag": "proxy", "server": "127.0.0.1", "server_port": SOCKS_PORT, "version": "5"}
    if block:
        proxy["network"] = "tcp"
    direct = {"type": "direct", "tag": "direct"}

    name = c.get("DOH", "cloudflare")
    if name in DOH_PRESETS:
        host, sni, path = DOH_PRESETS[name]
        port = 443
    elif name == "custom" and c.get("DOH_URL"):
        host, sni, path, port = parse_doh_url(c["DOH_URL"])
    else:
        die("неизвестный DNS для туннеля: %s" % name)
    servers = [make_doh("dns-remote", host, sni, path, port, "proxy")[0]]
    dns_rules, rule_sets = [], []
    rules = [
        {"inbound": ["test-in"], "action": "route", "outbound": "proxy"},   # самопроверка — всегда через туннель
        {"port": 53, "action": "hijack-dns"},
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"ip_cidr": PRIVATE_CIDRS, "action": "reject"},
    ]
    pnet = {"network": "tcp"} if block else {}

    def proxy_rule(match):
        if block:
            rules.append(dict(match, network="udp", action="reject"))
        rules.append(dict(match, action="route", outbound="proxy", **pnet))

    # Client-selected encrypted DNS must not follow domestic IP/domain rules.
    proxy_rule({"port": 853})
    proxy_rule({"ip_cidr": YANDEX_DNS_IPS, "port": 443})
    proxy_rule({"domain_suffix": PUBLIC_DOH})
    if c.get("RU_DIRECT") == "1":
        dns_rules.append({"domain_suffix": PUBLIC_DOH, "action": "route", "server": "dns-remote"})

    if c.get("RU_DIRECT") == "1":
        suffix = c.get("RU_SUFFIX", "1") == "1"
        directory = rule_dir(c)
        manifest = os.path.join(directory, "sources.conf")
        sources = parse_sources(manifest) if c.get("RU_GENERATION") else RU_SETS
        selected = select_sets(sources, c)
        dom = [tag for kind, tag, _ in selected if kind == "domain"]
        ipt = [tag for kind, tag, _ in selected if kind == "ip"]
        grd = [tag for kind, tag, _ in selected if kind == "guard"]
        for tag in dom + ipt + grd:
            p = os.path.join(directory, tag + ".srs")
            if not os.path.isfile(p):
                die("нет списка %s — обновите списки: hytr ru update" % tag)
            rule_sets.append({"type": "local", "tag": tag, "format": "binary", "path": p})
        rname = c.get("RU_DNS", "yandex")
        boot = False
        if rname == "yandex":
            ru = {"type": "udp", "tag": "dns-ru", "server": "77.88.8.8", "server_port": 53}
        elif rname == "system":
            ru = {"type": "local", "tag": "dns-ru"}
        elif rname in RU_DNS_PRESETS:
            ru, boot = make_doh("dns-ru", *RU_DNS_PRESETS[rname], 443)
        elif rname == "custom" and c.get("RU_DNS_CUSTOM", "").startswith("https://"):
            ru, boot = make_doh("dns-ru", *parse_doh_url(c["RU_DNS_CUSTOM"]))
        elif rname == "custom" and is_ip(c.get("RU_DNS_CUSTOM", "")):
            ru = {"type": "udp", "tag": "dns-ru", "server": c["RU_DNS_CUSTOM"], "server_port": 53}
        else:
            die("неизвестный DNS для российских сайтов: %s" % rname)
        servers.append(ru)
        if boot:
            servers.append({"type": "https", "tag": "dns-tunnel-boot", "server": "1.1.1.1", "server_port": 443,
                            "path": "/dns-query", "tls": {"enabled": True, "server_name": "cloudflare-dns.com"},
                            "detour": "proxy"})
        direct["domain_resolver"] = {"server": "dns-ru", "strategy": "ipv4_only"}
        exc_p, exc_d = read_domains(EXC_PROXY), read_domains(EXC_DIRECT)
        # Приоритет: исключения «через туннель» > заблокированные в РФ > исключения «напрямую» > российские
        if exc_p:
            dns_rules.append({"domain_suffix": exc_p, "action": "route", "server": "dns-remote"})
            proxy_rule({"domain_suffix": exc_p})
        if grd:
            dns_rules.append({"rule_set": grd, "action": "route", "server": "dns-remote"})
            proxy_rule({"rule_set": grd})
        if exc_d:
            dns_rules.append({"domain_suffix": exc_d, "action": "route", "server": "dns-ru"})
            rules.append({"domain_suffix": exc_d, "action": "route", "outbound": "direct"})
        dns_rules.append({"domain_suffix": GOV_SUFFIX, "action": "route", "server": "dns-ru"})
        rules.append({"domain_suffix": GOV_SUFFIX, "action": "route", "outbound": "direct"})
        dns_rules.append({"rule_set": dom, "action": "route", "server": "dns-ru"})
        rules.append({"rule_set": dom, "action": "route", "outbound": "direct"})
        if suffix:
            tld = ["ru", "su", "xn--p1ai"]
            dns_rules.append({"domain_suffix": tld, "action": "route", "server": "dns-ru"})
            rules.append({"domain_suffix": tld, "action": "route", "outbound": "direct"})
        if ipt:
            rules.append({"type": "logical", "mode": "and", "rules": [
                {"rule_set": ipt}, {"domain_regex": [".+"], "invert": True}],
                "action": "route", "outbound": "direct"})
    if block:   # UDP вне правил «напрямую» отбрасывается — браузеры откатываются на TCP
        rules.append({"network": "udp", "action": "reject"})

    dns = {"servers": servers, "final": "dns-remote", "strategy": "ipv4_only"}
    if dns_rules:
        dns["rules"] = dns_rules
        version = re.fullmatch(r"v?(\d+)\.(\d+)\.\d+", os.environ.get("TT_SB_VERSION", ""))
        if version and tuple(map(int, version.groups())) < (1, 14):
            dns["independent_cache"] = True
    route = {"rules": rules, "final": "proxy",
             "default_domain_resolver": {"server": "dns-remote", "strategy": "ipv4_only"}}
    if rule_sets:
        route["rule_set"] = rule_sets
    return {
        "log": {"level": c.get("LOG_LEVEL", "warn"), "timestamp": True},
        "dns": dns,
        "inbounds": [
            {"type": "tproxy", "tag": "tproxy-in", "listen": "0.0.0.0", "listen_port": tproxy_port},
            {"type": "mixed", "tag": "test-in", "listen": "127.0.0.1", "listen_port": TEST_PORT},
        ],
        "outbounds": [proxy, direct],
        "route": route,
    }


# ── WireGuard ────────────────────────────────────────────────────────────────
def peers():
    """[(имя, ip, pubkey, psk)] по возрастанию адреса."""
    res = []
    if os.path.isdir(PEERS_DIR):
        for f in sorted(os.listdir(PEERS_DIR)):
            if not f.endswith(".peer"):
                continue
            d = {}
            for line in read_text(os.path.join(PEERS_DIR, f)).splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    d[k.strip()] = v.strip()
            if d.get("PublicKey") and d.get("Address"):
                res.append((f[:-5], d["Address"], d["PublicKey"], d.get("PresharedKey", "")))
    res.sort(key=lambda p: ipaddress.ip_address(p[1]))
    return res


def render_wg(out):
    c = load_conf()
    base = c.get("WG_BASE", "10.11.42")
    key = read_text(os.path.join(ETC, "wg.key")).strip()
    lines = ["# Создано tt. Клиенты: tt → Клиенты WireGuard.", "[Interface]", "Address = %s.1/24" % base,
             "ListenPort = %s" % c.get("WG_PORT", "51820"), "PrivateKey = %s" % key,
             "# TPROXY port: %s" % c.get("TPROXY_PORT", "14205"), "# policy: v3.1",
             "PreUp = /usr/local/sbin/tt rules up", "PostDown = /usr/local/sbin/tt rules down", ""]
    for name, ip, pub, psk in peers():
        lines += ["# %s" % name, "[Peer]", "PublicKey = %s" % pub]
        if psk:
            lines.append("PresharedKey = %s" % psk)
        lines += ["AllowedIPs = %s/32" % ip, ""]
    write_file(os.path.join(out, "wg0.conf"), "\n".join(lines), 0o600)


def next_ip(args):
    base = load_conf().get("WG_BASE", "10.11.42")
    used = {p[1] for p in peers()}
    for n in range(2, 255):
        ip = "%s.%d" % (base, n)
        if ip not in used:
            print(ip)
            return 0
    die("свободные адреса в %s.0/24 закончились" % base)


def clients_table(args):
    ok, dim, z = colors()
    dump = {}
    for line in os.environ.get("WG_DUMP", "").splitlines():
        f = line.split("\t")
        if len(f) >= 7:
            dump[f[0]] = (int(f[4] or 0), int(f[5] or 0), int(f[6] or 0))
    rows = peers()
    if not rows:
        print("    %sклиентов нет — добавьте: tt add ИМЯ%s" % (dim, z))
        return 0

    def ago(t):
        if not t:
            return "ещё не подключался"
        s = int(time.time()) - t
        if s < 60:
            return "только что"
        if s < 3600:
            return "%d мин назад" % (s // 60)
        if s < 86400:
            return "%d ч назад" % (s // 3600)
        return "%d дн. назад" % (s // 86400)

    w = max(len(r[0]) for r in rows + [("КЛИЕНТ",)])
    print("    %s  %-*s  %-14s %-19s %s%s" % (dim, w, "КЛИЕНТ", "АДРЕС", "СВЯЗЬ", "ТРАФИК ↓ / ↑", z))
    for name, ip, pub, _ in rows:
        hs, rx, tx = dump.get(pub, (0, 0, 0))
        mark = ("%s●%s" % (ok, z)) if hs and time.time() - hs < 180 else ("%s○%s" % (dim, z))
        print("    %s %-*s  %-14s %-19s %s" % (mark, w, name, ip, ago(hs), ("%s / %s" % (human(tx), human(rx))) if hs else ""))
    return 0


# ── проверка UDP через SOCKS5 (UDP ASSOCIATE) ────────────────────────────────
def udp_test(args):
    port = int(args[0]) if args and args[0].isdigit() else TEST_PORT
    dns_q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01"
    probes = [("1.1.1.1", 53, dns_q, lambda d: len(d) > 12 and d[:2] == b"\x12\x34"),
              ("8.8.8.8", 53, dns_q, lambda d: len(d) > 12 and d[:2] == b"\x12\x34"),
              ("162.159.200.1", 123, b"\x1b" + b"\x00" * 47, lambda d: len(d) >= 48)]
    for addr, dport, payload, check in probes:
        try:
            tcp = socket.create_connection(("127.0.0.1", port), timeout=5)
        except OSError:
            return 1
        try:
            tcp.settimeout(5)
            tcp.sendall(b"\x05\x01\x00")
            if tcp.recv(2) != b"\x05\x00":
                continue
            tcp.sendall(b"\x05\x03\x00\x01\x00\x00\x00\x00\x00\x00")
            rep = tcp.recv(10)
            if len(rep) < 10 or rep[1] != 0 or rep[3] != 1:
                continue
            raddr = socket.inet_ntoa(rep[4:8])
            raddr = "127.0.0.1" if raddr == "0.0.0.0" else raddr
            rport = struct.unpack(">H", rep[8:10])[0]
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp.settimeout(4)
            pkt = b"\x00\x00\x00\x01" + socket.inet_aton(addr) + struct.pack(">H", dport) + payload
            for _ in range(3):
                udp.sendto(pkt, (raddr, rport))
                try:
                    data, _src = udp.recvfrom(4096)
                except socket.timeout:
                    continue
                if len(data) > 10 and check(data[10:]):
                    return 0
        except OSError:
            continue
        finally:
            tcp.close()
    return 1


# ══ CLI ══════════════════════════════════════════════════════════════════════
def render(args):
    if len(args) < 2:
        die("render server|client|singbox|wg КАТАЛОГ")
    what, out = args[0], args[1]
    if what == "server":
        render_server(out)
    elif what == "client":
        render_client(out)
    elif what == "singbox":
        c = config_overrides(load_conf(), args[2:])
        write_file(os.path.join(out, "config.json"), json.dumps(build_singbox(c), indent=2, ensure_ascii=False) + "\n", 0o640)
    elif what == "wg":
        render_wg(out)
    else:
        die("render: неизвестная цель %s" % what)
    return 0


# Hysteria2 edition: only ingress and local egress restrictions differ.
HY_USERS = os.path.join(ETC, "hy-users.json")
HY_MARK = 0x54544832

def hy_load():
    data = json.loads(read_text(HY_USERS))
    if not isinstance(data.get("users"), dict) or not data["users"]:
        die("нет клиентов Hysteria2")
    if not re.fullmatch(r"[a-f0-9]{64}", data.get("obfs", "")):
        die("некорректный пароль Salamander")
    for n, p in data["users"].items():
        if not NAME_RE.fullmatch(n) or not isinstance(p, str) or not re.fullmatch(r"[a-f0-9]{64}", p) or p == data["obfs"]:
            die("некорректная запись клиента")
    if len(set(data["users"].values())) != len(data["users"]):
        die("повтор паролей")
    return data

def hy_port(c):
    try:
        p = int(c.get("HY_PORT", "4433"))
        if not 1 <= p <= 65535: raise ValueError()
        return p
    except (ValueError, TypeError):
        die("неверный порт Hysteria2")

def hy_mode(c):
    m = c.get("HY_MODE", "salamander")
    if m not in ("salamander", "none", "gecko"):
        die("режим: salamander, none или gecko")
    return m

def hy_hop(c):
    v = c.get("HY_HOP", "")
    if v:
        m = re.fullmatch(r"([1-9][0-9]{3,4})-([1-9][0-9]{3,4})", v)
        if not m or not 1024 <= int(m.group(1)) < int(m.group(2)) <= 65535:
            die("некорректный диапазон port hopping")
    return v

def hy_ingress_address(c):
    value = c.get("HY_LISTEN", "0.0.0.0")
    if value in ("0.0.0.0", "::"):
        return value
    a = ipaddress.IPv6Address(value)
    if not a.is_global or a.is_multicast or a not in ipaddress.IPv6Network("2000::/3") or a.scope_id is not None:
        die("некорректный IPv6 шлюза")
    return str(a)

def hy_profile_host(c, domain, family):
    import socket
    listen = hy_ingress_address(c)
    if family == "auto":
        return domain if listen in ("0.0.0.0", "::") else "["+listen+"]"
    if family not in ("ipv4", "ipv6"):
        die("профиль: auto, ipv4 или ipv6")
    if family == "ipv4" and listen not in ("0.0.0.0", "::"):
        die("IPv4 вход отключён")
    if family == "ipv6" and listen == "0.0.0.0":
        die("IPv6 вход отключён")
    if family == "ipv6" and listen != "::":
        return "["+listen+"]"
    af = socket.AF_INET if family == "ipv4" else socket.AF_INET6
    try:
        records = socket.getaddrinfo(domain, None, af, socket.SOCK_DGRAM)
    except OSError:
        die("нет DNS-записи для профиля "+family)
    ips = sorted({ipaddress.ip_address(r[4][0]) for r in records})
    ips = [a for a in ips if a.is_global and not a.is_multicast and (a.version == 4 or (a.scope_id is None and a in ipaddress.IPv6Network("2000::/3")))]
    if not ips:
        die("нет публичного адреса для профиля "+family)
    return str(ips[0]) if family == "ipv4" else "["+str(ips[0])+"]"

def hy_cmd(args):
    from urllib.parse import quote, urlencode
    if not args: die("hy init|add|del|list|uri|uri-ports")
    action = args[0]
    if action == "init":
        if os.path.exists(HY_USERS):
            hy_load()
            return 0
        names = args[1:]
        if not names or len(set(names)) != len(names) or not all(NAME_RE.fullmatch(n) for n in names):
            die("некорректные имена клиентов")
        data = {"obfs": secrets.token_hex(32), "users": {n: secrets.token_hex(32) for n in names}}
        write_file(HY_USERS, json.dumps(data)+"\n",0o600)
        return 0
    data = hy_load()
    u = data["users"]
    if action == "list":
        print("\n".join(sorted(u)))
        return 0
    name = args[1] if len(args)>1 else ""
    if not NAME_RE.fullmatch(name): die("некорректное имя клиента")
    if action == "add":
        if name in u: die("клиент существует")
        u[name] = secrets.token_hex(32)
    elif action == "del":
        if name not in u: die("нет клиента")
        if len(u)==1: die("последнего клиента нельзя удалить; используйте disable")
        del u[name]
    elif action in ("uri", "uri-ports"):
        if name not in u: die("нет клиента")
        c = load_conf()
        host = c["HY_HOST"]
        if not HOST_RE.fullmatch(host) or "." not in host or is_ip(host):
            die("некорректное имя шлюза")
        q = {"sni":host,"insecure":"0"}
        if hy_mode(c)!="none":
            q.update({"obfs":hy_mode(c),"obfs-password":data["obfs"]})
        family = args[2].lower() if len(args) > 2 else "auto"
        if len(args) > 3: die("лишние параметры профиля")
        host = hy_profile_host(c, host, family)
        port, hop = str(hy_port(c)), hy_hop(c)
        if action == "uri-ports":
            if not hop: die("port hopping выключен")
            port = hop                      # формат официального клиента: диапазон на месте порта
        elif hop:
            q["mport"] = hop                # формат сторонних приложений: основной порт + диапазон
        print("hysteria2://%s@%s:%s/?%s#%s" % (quote(u[name],safe=""),host,port,urlencode(q),quote(name if family=="auto" else name+"-"+family,safe="")))
        return 0
    else: die("неизвестная команда")
    write_file(HY_USERS,json.dumps(data)+"\n",0o600)
    return 0

def build_singbox(c):
    import subprocess
    data = hy_load()
    mode = hy_mode(c)
    cfg = build_base_singbox(c)
    tls = {"enabled":True,"min_version":"1.3",
           "certificate":read_text(c["HY_CERT"]).splitlines(),
           "key":read_text(c["HY_KEY"]).splitlines()}
    inbound = {"type":"hysteria2","tag":"hy2-in","listen":hy_ingress_address(c),"listen_port":hy_port(c),
               "users":[{"name":n,"password":p} for n,p in sorted(data["users"].items())],"tls":tls}
    if mode!="none":
        inbound["obfs"]={"type":mode,"password":data["obfs"]}
    cfg["inbounds"] = [inbound, next(i for i in cfg["inbounds"] if i["tag"]=="test-in")]
    proxy = next(o for o in cfg["outbounds"] if o["tag"]=="proxy")
    proxy["routing_mark"] = HY_MARK
    rules = cfg["route"]["rules"]
    idx = next(i for i,r in enumerate(rules) if r.get("ip_cidr") and r.get("action")=="reject")
    local = []
    for iface in json.loads(subprocess.check_output(["ip","-j","address","show"],text=True)):
        for addr in iface.get("addr_info",[]):
            if addr.get("family")=="inet": local.append(str(ipaddress.IPv4Address(addr["local"]))+"/32")
    rules[idx]["ip_cidr"] = sorted(set(rules[idx]["ip_cidr"]+local+["224.0.0.0/4","240.0.0.0/4"]))
    rules.insert(idx,{"ip_version":6,"action":"reject"})
    return cfg


def hy_decode_deeplink(uri):
    """TrustTunnel DEEP_LINK.md v2; static endpoints only, no subscription fetch."""
    import ssl
    def varint(buf, pos):
        if pos >= len(buf): raise ValueError()
        size = 1 << (buf[pos] >> 6)
        if pos + size > len(buf): raise ValueError()
        return int.from_bytes(buf[pos:pos+size], "big") & ((1 << (size*8-2))-1), pos+size
    def chain(raw):
        result = []
        while raw:
            if len(raw)<2 or raw[0]!=48: raise ValueError()
            n=raw[1]
            if n<128: header=2
            else:
                size=n&127
                if not 1<=size<=4 or len(raw)<2+size: raise ValueError()
                header=2+size
                n=int.from_bytes(raw[2:header],"big")
            if n==0 or header+n>len(raw): raise ValueError()
            result.append(ssl.DER_cert_to_PEM_cert(raw[:header+n]))
            raw=raw[header+n:]
        if not result: raise ValueError()
        return "".join(result)
    try:
        payload=uri[6:] if uri.startswith("tt://?") else uri[5:]
        if not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}",payload): raise ValueError()
        buf=base64.b64decode(payload+"="*(-len(payload)%4),altchars=b"-_",validate=True)
        if not buf or len(buf)>49152: raise ValueError()
        ep={"addresses":[],"upstream_protocol":"http2"}
        pos=0
        version=0
        subscription=False
        strings={1:"hostname",3:"custom_sni",5:"username",6:"password",11:"client_random",15:"client_random_auth_key"}
        profiles=("chrome","chrome_canary","safari","firefox","okhttp","openssl","boringssl")
        while pos<len(buf):
            tag,pos=varint(buf,pos)
            length,pos=varint(buf,pos)
            if pos+length>len(buf): raise ValueError()
            raw=buf[pos:pos+length]
            pos+=length
            if tag==0:
                version,end=varint(raw,0)
                if end!=len(raw): raise ValueError()
            elif tag==2: ep["addresses"].append(raw.decode("utf-8"))
            elif tag in strings:
                value=raw.decode("utf-8")
                if any(ord(ch)<32 or ord(ch)==127 for ch in value): raise ValueError()
                ep[strings[tag]]=value
            elif tag in (4,7,10):
                if raw not in (b"\x00",b"\x01"): raise ValueError()
                if tag!=4: ep[{7:"skip_verification",10:"anti_dpi"}[tag]]=raw==b"\x01"
            elif tag==8: ep["certificate"]=chain(raw)
            elif tag==9:
                if raw not in (b"\x01",b"\x02"): raise ValueError()
                ep["upstream_protocol"]="http2" if raw==b"\x01" else "http3"
            elif tag==13:
                # The gateway has an independent DNS policy; validate but do not import app DNS.
                p=0
                while p<len(raw):
                    n,p=varint(raw,p)
                    if p+n>len(raw): raise ValueError()
                    raw[p:p+n].decode("utf-8")
                    p+=n
            elif tag==14:
                if not raw.decode("utf-8").startswith("https://"): raise ValueError()
                subscription=True
            elif tag==16:
                if len(raw)!=1 or raw[0]>=len(profiles): raise ValueError()
                ep["tls_profile"]=profiles[raw[0]]
        if version>2: die("неподдерживаемая версия tt://")
        if not all(ep.get(k) for k in ("hostname","addresses","username","password")):
            if subscription: die("ссылки только с подпиской не поддерживаются; экспортируйте статический endpoint")
            raise ValueError()
        if subscription: print("Примечание: импортируются статические параметры; подписка не обновляется.",file=sys.stderr)
        return ep
    except (ValueError,TypeError,UnicodeError,IndexError):
        die("некорректная ссылка tt://; скопируйте её целиком")


COMMANDS = {
    "deny-cidrs": lambda _: print("\n".join(read_cidrs(DENY_LIST))),
    'hy': hy_cmd,
    "render": render, "creds": creds_cmd, "key-encode": key_encode, "decoy": decoy, "users": users_table,
    "ep": ep_cmd, "sets": wanted_sets, "sets-init": init_sources, "rule-count": rule_count,
    "domain-normalize": domain_normalize, "domain-change": domain_change, "guard-targets": guard_targets, "next-ip": next_ip, "clients": clients_table, "udp-test": udp_test,
}


def main(argv):
    if len(argv) < 2 or argv[1] not in COMMANDS:
        die("команды: " + ", ".join(sorted(COMMANDS)))
    return COMMANDS[argv[1]](argv[2:]) or 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
HYTR_PY_EOF
}

# HYTR-specific installation interface. No interactive input is recorded.
HYTR_INSTALL_LOG=
hytr_app_dns_install() {
  # Only native TrustTunnel deeplinks use APP_DNS; keep previous or explicit value.
  if [[ ${APP_DNS+x} != x ]]; then APP_DNS=${CFG[APP_DNS]-tls://1.1.1.1}; fi
  section "DNS нативных приложений TrustTunnel"
  note "Для Hysteria2-шлюза не используется. Изменить: hytr dns на VPS-2."
  if [[ -n $APP_DNS ]]; then
    note "В ссылках tt://: $APP_DNS"
  else
    note "В ссылках tt://: настройки приложения"
  fi
}
hytr_event() {
  [[ -n $HYTR_INSTALL_LOG ]] || return 0
  printf '%s [%s] %s\n' "$(date -Is)" "$1" "$2" >>"$HYTR_INSTALL_LOG"
}
hytr_install_start() {
  [[ -z $HYTR_INSTALL_LOG ]] || return 0
  local base=/var/log/hytr/install
  install -d -m 700 "$base" || die "Не удалось создать каталог журналов"
  HYTR_INSTALL_LOG=$(umask 077; mktemp "$base/$(date +%Y%m%d-%H%M%S)-XXXXXX.log") || die "Не удалось создать журнал установки"
  chmod 600 "$HYTR_INSTALL_LOG" || die "Не удалось защитить журнал установки"
  LOG=$HYTR_INSTALL_LOG
  hytr_event INFO "HYTR $SELF_VERSION: начало установки"
  hytr_event INFO "Система: $(uname -m)"
  trap 'rc=$?; hytr_event INFO "Завершение процесса, код $rc"; if (( rc )); then printf "\n  Установка не завершена. Журнал: %s\n" "$HYTR_INSTALL_LOG" >&2; fi' EXIT
  note "Журнал этого запуска: $HYTR_INSTALL_LOG"
}
hytr_install_intro() {
  local mode=$1 action=$2
  section "Порядок установки"
  case $mode in
    reverse-hy2)
      note "1. VPS-1: подготовьте транспорт и получите код сопряжения."
      note "2. VPS-2: выберите пункт 4, введите код, установите TrustTunnel и получите ключ."
      note "3. VPS-1: выполните hytr install и введите ключ TrustTunnel." ;;
    direct-hy2)
      note "1. VPS-2: подготовьте транспорт и получите код сопряжения, установите TrustTunnel."
      note "2. VPS-1: выберите пункт 4, введите код и ключ TrustTunnel, настройте шлюз." ;;
    *)
      note "1. VPS-2: установите TrustTunnel и получите ключ для шлюза (hytr key ИМЯ)."
      note "2. VPS-1: bash hytr.sh install → пункт 1 → роль шлюза; введите ключ TrustTunnel." ;;
  esac
  note "Текущий этап: $action"
  hytr_event INFO "Режим: $mode; этап: $action"
}
hytr_welcome() {
  local r
  r=$(role); r=${r:-${1:-}}
  # Link preparation already printed its own scenario; do not repeat it.
  if [[ ${HYTR_INTRO_SHOWN:-0} == 1 ]]; then
    section "Настройка приложения" "Роль: $(if [[ $r == server ]]; then echo 'VPS-2 — TrustTunnel'; else echo 'VPS-1 — Hysteria2'; fi)"
  elif [[ -n $(role) ]] && hy_installed; then
    section "Повторная настройка HYTR $SELF_VERSION" "Сохранённая роль: $(if [[ $r == server ]]; then echo "VPS-2 — TrustTunnel"; else echo "VPS-1 — Hysteria2"; fi)" "Существующие параметры используются как значения по умолчанию."
  elif [[ $r == server ]]; then
    hytr_install_intro "$(cf LINK_MODE direct-tt)" "VPS-2 — настройка TrustTunnel"
  elif [[ $r == gateway ]]; then
    hytr_install_intro "$(cf LINK_MODE direct-tt)" "VPS-1 — настройка Hysteria2"
  else
    hytr_install_intro direct-tt "Выбор роли VPS"
  fi
}
hytr_initial_menu() {
  banner "HYTR $SELF_VERSION" "Hysteria2 · TrustTunnel · Reverse Proxy"
  section "Мастер установки" "VPS-1 — входной шлюз; VPS-2 — зарубежный выход." "Важно: выберите режим до начала работ на первом VPS."
  mhead "Новая установка"
  mi 1 "Direct TrustTunnel"
  note "     Прямое соединение без дополнительного транспорта"
  note "     Начните с VPS-2"
  note "     VPS-2 (п. 1, сервер) → VPS-1 (п. 1, шлюз)"
  mi 2 "Reverse interserver link"
  note "     Обратное межсерверное соединение"
  note "     Начните с VPS-1" 
  note "     VPS-1 (п. 2) → VPS-2 (п. 4) → VPS-1 (hytr install)"
  mi 3 "Direct interserver link"
  note "     Прямое соединение через межсерверный транспорт"
  note "     Начните с VPS-2"
  note "     VPS-2 (п. 3) → VPS-1 (п. 4)"
  mhead "Продолжение установки"
  mi 4 "Join by pairing code"
  note "     Подключить второй VPS по полученному коду"
  echo
  mi 0 "Выход"
  rule
}
hytr_install_memo() {
  section "Что делать дальше"
  case $(role) in
    gateway)
      if [[ ${1:-} == pairing ]]; then
        ok "ЭТАП 1/3 ЗАВЕРШЁН: транспорт VPS-1 подготовлен."
        note "ПЕРЕЙДИТЕ НА VPS-2: bash hytr.sh install → пункт 4 → код сопряжения."
        note "На VPS-2 установите TrustTunnel и сохраните ключ шлюза."
        note "ЗАТЕМ ВЕРНИТЕСЬ НА VPS-1 и выполните: hytr install"
        note "Введите ключ TrustTunnel для завершения этапа 3/3."
        note "Код сопряжения можно показать повторно: hytr transport code"
      else
        ok "Установка шлюза завершена. Проверьте сквозной доступ с клиентского устройства."
        note "Импортируйте ссылку Hysteria2 в клиентское приложение и проверьте доступ."
        note "hytr list — список клиентов; hytr show ИМЯ — ссылка клиента"
      fi ;;
    server)
      note "Сохраните строку ttgw: из блока данных подключения. Показать снова: hytr key ИМЯ"
      case $(cf LINK_MODE direct-tt) in
        direct-hy2)
          ok "ЭТАП 1/2 ЗАВЕРШЁН: VPS-2 готов."
          note "ПЕРЕЙДИТЕ НА VPS-1: bash hytr.sh install → пункт 4."
          note "Введите код сопряжения и ключ TrustTunnel."
          note "Если серверы уже сопряжены, повторять сопряжение не нужно."
          note "Показать код снова: hytr transport code" ;;
        reverse-hy2)
          ok "ЭТАП 2/3 ЗАВЕРШЁН: VPS-2 готов."
          note "ВЕРНИТЕСЬ НА VPS-1 и выполните: hytr install"
          note "Введите ключ TrustTunnel и завершите настройку шлюза (этап 3/3)." ;;
        *)
          ok "ЭТАП 1/2 ЗАВЕРШЁН: VPS-2 готов."
          note "ПЕРЕЙДИТЕ НА VPS-1: bash hytr.sh install → пункт 1 → роль шлюза."
          note "Введите ключ TrustTunnel; если HYTR уже установлен, используйте hytr install." ;;
      esac
      note "hytr users — пользователи; hytr key ИМЯ — ключ шлюза" ;;
  esac
  note "hytr — меню; hytr status — состояние; hytr doctor — диагностика"
  note "hytr logs — текущий журнал; hytr logs install — последний журнал установки"
  note "hytr cert status — сертификат"
  note "hytr perf — параметры сети, UDP и TCP; hytr speedtest — тест загрузки"
  note "hytr ping status|off|on — управление публичным Echo Request"
  if hytr_is_link; then note "hytr transport status — состояние межсерверного транспорта"; fi
  if [[ -n $HYTR_INSTALL_LOG ]]; then note "Журнал установки: $HYTR_INSTALL_LOG"; fi
  hytr_event INFO "Этап завершён: $(role); ${1:-application}"
}

# Only safe headings and operation labels are duplicated. The input stream,
# show_user/show_key, QR codes and pairing output are deliberately not captured.
section() {
  hytr_event INFO "$1"
  hytr_original_section "$@"
}
run() {
  local label=$1 rc=0
  hytr_event INFO "Начало: $label"
  hytr_original_run "$@" || rc=$?
  if (( rc == 0 )); then hytr_event OK "$label"; else hytr_event ERROR "$label (код $rc)"; fi
  return "$rc"
}
die() {
  hytr_event ERROR "$*"
  hytr_original_die "$@"
}
pkg_install() {
  if [[ -z $HYTR_INSTALL_LOG ]]; then hytr_original_pkg_install "$@"; return; fi
  local rc=0
  if [[ ${HYTR_PKG_QUIET:-0} != 1 ]]; then note "Проверка и установка системных пакетов..."; fi
  hytr_event INFO "Пакеты: $*"
  hytr_original_pkg_install "$@" >>"$LOG" 2>&1 || rc=$?
  if (( rc == 0 )); then
    hytr_event OK "Системные пакеты готовы"
    if [[ ${HYTR_PKG_QUIET:-0} != 1 ]]; then ok "Системные пакеты готовы"; fi
  else
    hytr_event ERROR "Пакетный менеджер завершился с кодом $rc"
    err "Не удалось установить пакеты; журнал: $LOG"
  fi
  return "$rc"
}

hytr_install_log_latest() {
  local latest
  latest=$(find /var/log/hytr/install -maxdepth 1 -type f -name '*.log' -printf '%T@ %p\n' 2>/dev/null | sort -nr | sed -n '1p' | cut -d' ' -f2-) || true
  [[ -n $latest && -f $latest ]] || { note "Журналов установки пока нет"; return 0; }
  note "Журнал: $latest"
  note "Полный файл: less $latest"
  tail -n 120 -- "$latest"
}

# Display secrets explicitly only to the installer output, never to hytr_event.
# In private mode the native link is still useful as an import format; QR
# codes and direct native access remain available through the existing menu.
hytr_server_exports() {
  local u l k failed=0
  local -a users=()
  mapfile -t users < <(user_names)
  (( ${#users[@]} )) || { err "Не найдено пользователей для экспорта"; return 1; }
  section "Данные подключения"
  note "Скопируйте ttgw: для VPS-1. Ссылка tt:// — альтернативный формат импорта."
  if hytr_is_link && [[ $(cf LINK_PUBLIC_TT 0) != 1 ]]; then
    note "Прямой доступ нативных приложений снаружи закрыт; ключи остаются пригодны для настройки шлюза."
  fi
  for u in "${users[@]}"; do
    if hytr_is_link && [[ $(cf LINK_PUBLIC_TT 0) != 1 ]]; then
      if l=$(tt_link "$u") && [[ $l == tt://* && $l != *$'\n'* ]]; then
        card "Пользователь $u · ссылка TrustTunnel"
        card_end
        printf '\n%s\n\n' "$l"
      else
        err "Не удалось сформировать tt:// для $u. Повторить: hytr link $u"
        failed=1
      fi
    elif ! show_user "$u"; then
      failed=1
    fi
    if k=$(gw_key "$u") && [[ $k == ttgw:* && $k != *$'\n'* ]]; then
      card "Ключ шлюза · $u"
      card_line "Вставьте на VPS-1 при запросе ключа TrustTunnel."
      card_end
      printf '\n%s\n\n' "$k"
      note "Показать снова: hytr key $u"
    else
      err "Не удалось сформировать ttgw: для $u. Повторить: hytr key $u"
      failed=1
    fi
  done
  note "Оба формата содержат учётные данные. Не публикуйте их и не отправляйте в журналы."
  if (( failed )); then
    warn "Служба не удалена: экспорт неполный. Проверьте hytr users, hytr key ИМЯ и hytr link ИМЯ."
    return 1
  fi
  return 0
}

# HYTR-only masked terminal input: secret is never printed, never passed
# as a process argument and never stored in the install event log.
# A fixed mask avoids revealing secret length or flooding a VNC console.
hytr_read_masked() {
  local _hm_var=$1 _hm_prompt=$2 _hm_limit=${3:-65536} _hm_value
  [[ -t 0 ]] || return 1
  _hm_value=$(python3 -I -c '
import os, signal, sys, termios
prompt, limit = sys.argv[1], int(sys.argv[2])
fd = sys.stdin.fileno()
original = termios.tcgetattr(fd)
settings = termios.tcgetattr(fd)
settings[3] &= ~(termios.ECHO | termios.ECHONL | termios.ICANON)
settings[0] &= ~termios.IXON
settings[6][termios.VMIN] = 1
settings[6][termios.VTIME] = 0
buf = bytearray()
masked = False
overflow = False
def out(s):
    sys.stderr.write(s)
    sys.stderr.flush()
def abort(signum, frame):
    raise KeyboardInterrupt
for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(sig, abort)
def mask():
    global masked
    if buf and not masked:
        out("****")
        masked = True
    elif not buf and masked:
        out("\b\b\b\b    \b\b\b\b")
        masked = False
try:
    termios.tcsetattr(fd, termios.TCSANOW, settings)
    out(prompt)
    escape = None
    while True:
        ch = os.read(fd, 1)
        if not ch or ch == b"\x04":
            sys.exit(1)
        if ch in (b"\n", b"\r"):
            break
        if escape is not None:
            escape += ch
            # Ignore terminal escape sequences (including bracketed paste
            # delimiters and arrows), never copy them into the secret.
            if len(escape) > 16 or (len(escape) > 1 and 0x40 <= ch[0] <= 0x7e):
                escape = None
            continue
        if ch == b"\x1b":
            escape = bytearray()
            continue
        if ch in (b"\x7f", b"\x08"):
            if buf:
                # Delete a complete UTF-8 character, not just its last byte.
                end = len(buf) - 1
                while end > 0 and buf[end] & 0xc0 == 0x80:
                    end -= 1
                del buf[end:]
            mask()
            continue
        if ch == b"\x15":
            buf.clear()
            overflow = False
            mask()
            continue
        if ch == b"\x03":
            raise KeyboardInterrupt
        if ch[0] < 32:
            continue
        if len(buf) >= limit:
            overflow = True
            continue
        buf.extend(ch)
        mask()
    if overflow:
        out("\nСлишком длинное значение; ввод отклонён.")
        sys.exit(1)
    sys.stdout.buffer.write(buf)
    sys.stdout.buffer.flush()
except KeyboardInterrupt:
    sys.exit(130)
finally:
    termios.tcsetattr(fd, termios.TCSANOW, original)
    out("\n")
' "$_hm_prompt" "$_hm_limit") || return 1
  printf -v "$_hm_var" '%s' "$_hm_value"
}

# HYTR server certificate sources. Existing acme/certbot/self modes keep their paths.
hytr_srv_uses_webroot() {
  case ${HYTR_SRV_CERT_MODE:-$(cf CERT_CLIENT acme)} in teleport|external|traefik) return 1;; *) return 0;; esac
}
hytr_srv_nginx() {
  if hytr_srv_uses_webroot; then hytr_original_srv_nginx_main; return; fi
  # The first block is the public ACME/redirect listener. The second is the
  # loopback site used by the endpoint. Keep all other directives unchanged.
  hytr_original_srv_nginx_main | awk '
    !seen && /^    server \{$/ { seen=1; skip=1; next }
    skip && /^    }$/ { skip=0; next }
    !skip {print}
    END {if(!seen || skip) exit 1}'
}
hytr_srv_cert_dir() {
  case ${HYTR_SRV_CERT_MODE:-$(cf CERT_CLIENT)} in
    teleport|external|traefik) cf HYTR_SERVER_CERT_DIR ;;
    *) printf '%s/certs/%s\n' "$ETC" "$(srv_domain)" ;;
  esac
}
hytr_srv_stage_cert() (
  set -e
  umask 077
  local mode=$1 host=$2 second=$3 source=$4 key=$5 stage
  case $mode in
    teleport) stage=$(hy_tp_stage "$host" "$source") || exit 1 ;;
    external|traefik)
      [[ $source == /* && $key == /* && -f $source && -f $key ]] || exit 1
      install -d -m 700 "$ETC/hytr-certs" || exit 1
      stage=$(mktemp -d "$ETC/hytr-certs/gen-XXXXXXXX") || exit 1
      ;;
    *) exit 1 ;;
  esac
  trap 'rm -rf -- "$stage"' EXIT
  if [[ $mode == external || $mode == traefik ]]; then
    install -m 600 "$source" "$stage/fullchain.pem" || exit 1
    install -m 600 "$key" "$stage/privkey.pem" || exit 1
  fi
  hy_cert_check "$host" "$stage/fullchain.pem" "$stage/privkey.pem" >&2 || exit 1
  if [[ -n $second ]]; then hy_cert_check "$second" "$stage/fullchain.pem" "$stage/privkey.pem" >&2 || exit 1; fi
  trap - EXIT
  printf '%s\n' "$stage"
)
hytr_srv_choose_cert() {
  local def source existing path
  local -a traefik_option=() teleport_option=("teleport|Teleport ACME|использовать сертификат Teleport и синхронизировать копию")
  existing=$(cf CERT_CLIENT)
  def=$ACME_CLIENT
  source=$(hy_tp_default "$DOMAIN")
  case $existing in teleport|external|traefik|certbot|acme) def=$existing;; esac
  case ${ACME_CLIENT_OVERRIDE:-} in acme|certbot) def=$ACME_CLIENT_OVERRIDE;; esac
  if [[ -z $existing && -z ${ACME_CLIENT_OVERRIDE:-} && -f $source ]]; then
    # Prefer the discovered cache only if it has a valid certificate/key.
    local probe
    if probe=$(hytr_srv_stage_cert teleport "$DOMAIN" "$DECOY_DOMAIN" "$source" "" 2>/dev/null); then
      rm -rf -- "$probe"; def=teleport
    fi
  fi
  if hytr_traefik_available; then
    traefik_option=("traefik|Traefik ACME|готовый сертификат или выпуск через TCP/443; автоматическое обновление PEM")
    if [[ -z ${ACME_CLIENT_OVERRIDE:-} && ( -z $existing || $def == teleport ) ]]; then def=traefik; fi
    if [[ $HYTR_SRV_CERT_MODE != teleport ]]; then teleport_option=(); fi
  elif [[ $HYTR_SRV_CERT_MODE == traefik || $def == traefik ]]; then
    err "Traefik недоступен; действующий источник не изменён"; return 1
  fi
  while :; do
    choose HYTR_SRV_CERT_MODE "Источник TLS-сертификата VPS-2" "$def" "${traefik_option[@]}" "${teleport_option[@]}" \
      "external|Готовые PEM-файлы|внешний выпуск и продление" \
      "acme|Let's Encrypt (acme.sh)|выпуск и продление через TCP/80" \
      "certbot|Let's Encrypt (Certbot)|выпуск и продление через TCP/80"
    case $HYTR_SRV_CERT_MODE in
      acme|certbot) ACME_CLIENT=$HYTR_SRV_CERT_MODE; return 0 ;;
      traefik)
        path=$(hytr_traefik_cert hytr-server "$DOMAIN" "$DECOY_DOMAIN") || return 1
        HYTR_SRV_SOURCE=$path/fullchain.pem; HYTR_SRV_KEY=$path/privkey.pem ;;
      teleport)
        HYTR_SRV_SOURCE=${HYTR_SERVER_TP_SOURCE:-}
        ask HYTR_SRV_SOURCE "Файл ACME-кэша Teleport" "$(cf HYTR_SERVER_TP_SOURCE "$source")" '^/[^[:cntrl:]]+$' "Абсолютный путь"
        HYTR_SRV_KEY= ;;
      external)
        HYTR_SRV_SOURCE=${HYTR_SERVER_PEM_CERT:-}; HYTR_SRV_KEY=${HYTR_SERVER_PEM_KEY:-}
        ask HYTR_SRV_SOURCE "Файл полной цепочки сертификатов" "$(cf HYTR_SERVER_PEM_CERT)" '^/[^[:cntrl:]]+$' "Абсолютный путь"
        ask HYTR_SRV_KEY "Файл приватного ключа" "$(cf HYTR_SERVER_PEM_KEY)" '^/[^[:cntrl:]]+$' "Абсолютный путь" ;;
      *) return 1 ;;
    esac
    if HYTR_SRV_STAGE=$(hytr_srv_stage_cert "$HYTR_SRV_CERT_MODE" "$DOMAIN" "$DECOY_DOMAIN" "$HYTR_SRV_SOURCE" "$HYTR_SRV_KEY"); then
      ok "Сертификат и ключ проверены; повторный выпуск не требуется"
      return 0
    fi
    err "Сертификат не прошёл проверку домена, цепочки, срока или ключа"
    [[ -t 0 ]] && yesno "Вернуться к выбору источника?" y || return 1
    HYTR_SRV_CERT_MODE=; unset HYTR_SERVER_TP_SOURCE HYTR_SERVER_PEM_CERT HYTR_SERVER_PEM_KEY
  done
}
hytr_srv_cert_sync() {
  local mode host second source key stage old
  mode=$(cf CERT_CLIENT); host=$(srv_domain); second=$(cf DECOY_DOMAIN)
  case $mode in
    teleport) source=$(cf HYTR_SERVER_TP_SOURCE "$(hy_tp_default "$host")"); key= ;;
    external|traefik) source=$(cf HYTR_SERVER_PEM_CERT); key=$(cf HYTR_SERVER_PEM_KEY) ;;
    *) return 1 ;;
  esac
  if ! stage=$(hytr_srv_stage_cert "$mode" "$host" "$second" "$source" "$key"); then
    warn "Сертификат не прошёл проверку; действующая версия сохранена"
    return 1
  fi
  old=$(cert_dir)
  if [[ -n $old ]] && files_equal "$stage/fullchain.pem" "$old/fullchain.pem" && files_equal "$stage/privkey.pem" "$old/privkey.pem"; then
    rm -rf -- "$stage"
    ok "Сертификат не изменился"
    return 0
  fi
  # Configuration uses immutable generation paths. Existing transaction restores
  # both the old settings and the previous service manifest on failure.
  systemctl is-active --quiet trusttunnel || { warn "TrustTunnel остановлен; синхронизация отложена"; rm -rf -- "$stage"; return 1; }
  if srv_set HYTR_SERVER_CERT_DIR "$stage"; then
    ok "Новый сертификат применён в TrustTunnel"
    return 0
  fi
  warn "Синхронизация не применена; проверьте журнал и состояние сервера"
  return 1
}
hytr_srv_cert_label() {
  case $(cf CERT_CLIENT) in
    teleport) echo 'Teleport ACME' ;;
    external) echo 'Готовые PEM-файлы' ;;
    traefik) echo 'Traefik ACME' ;;
    *) hytr_original_cert_label ;;
  esac
}

srv_nginx_main() { hytr_srv_nginx; }
cert_label() { hytr_srv_cert_label; }


# DNS and NSS are independent: local hosts overrides must not masquerade as DNS.
hytr_server_dns_records() {
  timeout 15 python3 -c "$(hytr_link_python)" dns-records dns "$1"
}
hytr_server_nss_records() {
  timeout 15 python3 -c "$(hytr_link_python)" dns-records nss "$1"
}
hytr_dns_dependencies() {
  command -v dig >/dev/null && return 0
  case $PM in
    apt) pkg_install dnsutils ;;
    dnf) pkg_install bind-utils ;;
    *) return 1 ;;
  esac
}
hytr_hosts_prepare() {
  local host result
  for host in "$@"; do
    [[ -n $host ]] || continue
    if result=$(timeout --signal=INT 30 python3 -c "$(hytr_link_python)" repair-hosts "$host" 2>&1); then
      [[ -z $result ]] || ok "$result"
    else
      warn "Проверка /etc/hosts: $host. Автокоррекция не подтверждена; проверьте DNS и локальные записи."
      [[ -z $result ]] || printf '%s\n' "$result" >>"$LOG"
    fi
  done
}
hytr_server_dns_validate() {
  local records=$1 public4=$2 kind addr summary= bad=0
  if [[ -z $records ]]; then printf '%s\n' 'нет A/AAAA'; return 1; fi
  while read -r kind addr; do
    [[ -n $addr ]] || continue
    summary+=" $kind=$addr"
    case $kind in
      A) [[ -n $public4 && $addr == "$public4" ]] || bad=1 ;;
      AAAA) hytr_ipv6_assigned "$addr" || bad=1 ;;
      *) bad=1 ;;
    esac
  done <<<"$records"
  if (( bad )); then
    printf '%s\n' "${summary# } (DNS не совпадает с основным IPv4 или назначенным IPv6 этого VPS)"
    return 1
  fi
  printf '%s\n' "${summary# }"
}
hytr_server_dns_check() {
  local records nss summary
  if ! records=$(hytr_server_dns_records "$1" 2>/dev/null); then
    printf '%s\n' 'не удалось проверить DNS (dig или резолвер недоступен)'
    return 1
  fi
  summary=$(hytr_server_dns_validate "$records" "$2") || { printf '%s\n' "$summary"; return 1; }
  if ! nss=$(hytr_server_nss_records "$1" 2>/dev/null); then
    printf '%s\n' "$summary; NSS недоступен"; return 1
  fi
  if [[ $records != "$nss" ]]; then
    printf '%s\n' "$summary; NSS отличается: ${nss//
}
# Existing IPv4 firewall handling stays intact. For HTTP-01 with AAAA, verify
# TCP/80 is allowed on the actual IPv6 interface (including another firewalld zone).
hytr_server_acme_ipv6() {
  local records kind addr
  records=$(hytr_server_dns_records "$1") || return 1
  hytr_server_dns_validate "$records" "$2" || return 1
  while read -r kind addr; do
    [[ $kind == AAAA ]] || continue
    hytr_ipv6_fw_open "$addr" 80/tcp || return 1
  done <<<"$records"
}
\n'/, }; проверьте /etc/hosts"
    return 1
  fi
  printf '%s\n' "$summary"
}
# Existing IPv4 firewall handling stays intact. For HTTP-01 with AAAA, verify
# TCP/80 is allowed on the actual IPv6 interface (including another firewalld zone).
hytr_server_acme_ipv6() {
  local records kind addr
  records=$(hytr_server_dns_records "$1") || return 1
  hytr_server_dns_validate "$records" "$2" || return 1
  while read -r kind addr; do
    [[ $kind == AAAA ]] || continue
    hytr_ipv6_fw_open "$addr" 80/tcp || return 1
  done <<<"$records"
}

# TP owns the TCP gateway. HYTR owns its certificate registrations and site route only.
hytr_traefik_available() {
  command -v tp-gateway-cert >/dev/null 2>&1 &&
    [[ -f /var/lib/tp-gateway/managed ]] &&
    systemctl is-active --quiet traefik.service
}
hytr_udp_free() {
  local busy
  busy=$(ss -H -lun "sport = :$1") && [[ -z $busy ]]
}
# Reserve the paired listener even when its service is temporarily stopped.
hytr_ingress_port_available() {
  hy_valid_port "$1" || return 1
  local p=$((10#$1))
  if hytr_is_link && [[ $(hytr_link_get listener) == True && $(hytr_link_get port) == "$p" ]]; then
    return 1
  fi
  hytr_udp_free "$p"
}
hytr_outer_port_available() {
  hytr_outer_port "$1" && hytr_udp_free "$((10#$1))"
}
hytr_default_ingress_port() {
  local p
  for p in 443 4433 4443; do
    if hytr_ingress_port_available "$p"; then printf '%s\n' "$p"; return 0; fi
  done
  return 0
}
hytr_ingress_port_default() {
  local p
  p=$(cf HY_PORT)
  if [[ -n $p ]] && hytr_ingress_port_available "$p"; then printf '%s\n' "$p"
  else hytr_default_ingress_port; fi
}
hytr_ingress_port_note() {
  local p
  if hytr_is_link && [[ $(hytr_link_get listener) == True ]]; then
    p=$(hytr_link_get port)
    note "Межсерверный транспорт уже использует UDP/$p. Клиентскому Hysteria2 нужен отдельный свободный UDP-порт."
  fi
  if ! hytr_ingress_port_available 443; then
    note "UDP/443 недоступен для клиентского входа; предлагается UDP/4433, если он свободен."
  fi
  if hytr_traefik_available; then
    note "Traefik обслуживает TCP/443 и не конфликтует с UDP-портами Hysteria2."
  fi
}
hytr_default_outer_port() {
  local p
  for p in 443 4444 4445; do
    if hytr_outer_port_available "$p"; then printf '%s\n' "$p"; return 0; fi
  done
  return 0
}
hytr_default_tt_port() {
  local busy
  if busy=$(ss -H -ltn 'sport = :443') && [[ -z $busy ]] && hytr_udp_free 443; then
    printf '443\n'
  else printf '8443\n'; fi
}
hytr_traefik_cert() {
  local name=$1 host=$2 second=${3:-} unit service path tmp
  hytr_traefik_available || { err "TP с активным Traefik не найден" >&2; return 1; }
  case $name in
    hytr-ingress) unit=hytr-cert.service; service=sing-box.service ;;
    hytr-server) unit=tt-cert.service; service=trusttunnel.service ;;
    *) return 1 ;;
  esac
  v_domain "$host" || return 1
  [[ -z $second ]] || v_domain "$second" || return 1
  [[ -d /etc/traefik/hooks.d && ! -L /etc/traefik/hooks.d && $(stat -c '%u:%a' /etc/traefik/hooks.d) == 0:700 ]] || return 1
  tmp=$(mktemp /etc/traefik/hooks.d/.hytr-XXXXXXXX) || return 1
  if ! printf '#!/bin/sh\nif systemctl is-active --quiet %s; then\n  systemctl start --no-block %s\nfi\n' "$service" "$unit" >"$tmp" ||
    ! chmod 700 "$tmp" || ! mv -Tf "$tmp" "/etc/traefik/hooks.d/$name"; then
    rm -f -- "$tmp"; return 1
  fi
  note "Traefik: получение или повторное использование сертификата для $host${second:+ и $second}; TCP/80 не требуется" >&2
  local -a domains=("$host")
  [[ -z $second || $second == "$host" ]] || domains+=("$second")
  path=$(tp-gateway-cert register "$name" "${domains[@]}") || return 1
  [[ $path == "/etc/traefik/certificates/$name/current" && -s $path/fullchain.pem && -s $path/privkey.pem ]] || return 1
  printf '%s\n' "$path"
}
hytr_traefik_site() {
  local domain=$1
  hytr_traefik_available && v_domain "$domain" || return 1
  python3 -I - "$(norm_domain "$domain")" "$DECOY_PORT" /var/lib/tp-gateway/managed /etc/traefik/dynamic <<'PY_SITE'
import json, os, sys, tempfile
from pathlib import Path
domain, port, marker, directory = sys.argv[1:]
domain = domain.lower()
tp, site, _ = Path(marker).read_text().split()
root = Path(directory)
# Preserve legacy TP gateways and TP-owned websites.
if domain == site.lower():
    sys.exit("Traefik: domain belongs to the legacy TP website")
if domain == tp.lower():
    config = json.loads((root / "teleport.yml").read_text())
    router = config.get("http", {}).get("routers", {}).get("tp-web", {})
    if config.get("tcp", {}).get("routers") or "PathRegexp(" not in router.get("rule", "") or router.get("priority", 0) <= 1:
        sys.exit("Traefik: same-domain website requires TP 2.3.3 path routing")
q = chr(96)
cfg = {"http": {
    "routers": {"hytr-website": {"rule": f"Host({q}{domain}{q})",
        "entryPoints": ["websecure"], "service": "hytr-website", "priority": 1, "tls": {}}},
    "services": {"hytr-website": {"loadBalancer": {"servers": [{"url": "http://127.0.0.1:"+port}]}}}
}}
fd, name = tempfile.mkstemp(prefix=".hytr-", dir=root)
try:
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f)
    os.replace(name, root / "hytr-website.yml")
finally:
    if os.path.exists(name):
        os.unlink(name)
PY_SITE
}

# Shared-gateway port ownership is checked before modifying any service.
hytr_traefik_tt_port_check() {
  local p=$1
  [[ ! -f /var/lib/tp-gateway/managed ]] || {
    case $p in
      443|3022|3025|10443) err "TCP/$p принадлежит TP/Traefik; выберите свободный TCP+UDP порт TrustTunnel"; return 1 ;;
    esac
  }
  return 0
}

hytr_site_url() {
  local host=$1 port=$2 mode=$3
  if [[ $mode == traefik ]]; then printf 'https://%s/' "$host"
  else printf 'https://%s%s' "$host" "$(srv_port_suffix "$port")"; fi
}
hytr_cert_source_hint() {
  if hytr_traefik_available; then
    printf '%s' 'Рекомендуется Traefik ACME: готовый сертификат или выпуск через TCP/443.'
  else
    printf '%s' 'Выберите доступный источник сертификата: готовые PEM, ACME или прежний кэш Teleport.'
  fi
}
hytr_tt_port_selectable() {
  srv_valid_port "$1" && hytr_traefik_tt_port_check "$((10#$1))"
}

# HYTR performance diagnostics and bounded UDP socket tuning.
# Raise runtime floors only. Do not reduce existing larger values or rewrite
# the host's sysctl configuration. New sockets use the updated limits.
hytr_udp_buffers() {
  local name target value applied max
  for name in net.core.rmem_max net.core.wmem_max net.core.rmem_default; do
    target=16777216
    if [[ $name == net.core.rmem_default ]]; then
      target=1048576
      max=$(sysctl -n net.core.rmem_max 2>/dev/null) || max=
      if [[ ! $max =~ ^[0-9]{1,10}$ ]] || (( 10#$max < target )); then
        warn "$name: не увеличен, недостаточный rmem_max"; continue
      fi
    fi
    if ! value=$(sysctl -n "$name" 2>/dev/null) || [[ ! $value =~ ^[0-9]{1,10}$ ]]; then
      warn "$name: невозможно прочитать текущее значение"; continue
    fi
    if (( 10#$value >= target )); then
      note "$name: $value (сохранено)"; continue
    fi
    if sysctl -w "$name=$target" >/dev/null 2>&1 && applied=$(sysctl -n "$name" 2>/dev/null) && [[ $applied =~ ^[0-9]{1,10}$ ]] && (( 10#$applied >= target )); then
      ok "$name: $value → $applied"
    else
      warn "$name: не удалось подтвердить увеличение $value → $target; запуск транспорта продолжается"
    fi
  done
  return 0
}

hytr_perf() {
  local name value
  section "Сеть и производительность" "Роль: $(role); режим: $(cf LINK_MODE direct-tt)"
  for name in net.core.rmem_max net.core.wmem_max net.core.rmem_default net.core.wmem_default net.ipv4.tcp_congestion_control net.core.default_qdisc; do
    value=$(sysctl -n "$name" 2>/dev/null) || value=недоступно
    kv "$name" "$value"
    if [[ $name == net.core.*mem_max && $value =~ ^[0-9]+$ ]] && (( value < 16777216 )); then
      note "Лимит ниже 16 МиБ (ориентир документации Hysteria2); проверьте журнал транспорта."
    fi
  done
  section "UDP: накопленные счётчики ядра"
  if [[ -r /proc/net/snmp ]]; then
    awk '$1=="Udp:" {if(!seen++){for(i=2;i<=NF;i++) k[i]=$i} else {for(i=2;i<=NF;i++) if(k[i] ~ /^(InDatagrams|OutDatagrams|InErrors|RcvbufErrors|SndbufErrors|NoPorts)$/) printf "  %s: %s\n", k[i], $i}}' /proc/net/snmp
  fi
  note "Снимите показания до и после теста; важен прирост ошибок, а не абсолютное число."
  if command -v ip >/dev/null; then
    section "Интерфейсы и MTU"
    ip -br link
    if hytr_is_link; then ip -s link show wg-hytr || true; fi
  fi
  if command -v ss >/dev/null; then
    section "Фактические UDP-буферы и потери сокетов HYTR"
    ss -ulnpm | awk '/users:.*"(sing-box|hytr-hysteria)"/ {print; found=1; next} found {if ($0 ~ /skmem:/) print; found=0}' || true
  fi
  section "TCP TrustTunnel: активные сокеты"
  local p
  p=$(cf LINK_TT_PORT "$(cf PORT 443)")
  if [[ $p =~ ^[0-9]+$ ]]; then ss -tin state established "( sport = :$p or dport = :$p )" || true; fi
  hytr_ping_status || true
  note "hytr speedtest — загрузка через туннель и напрямую (без участка клиент → VPS-1)."
  note "Настройки системы не изменены."
}

hytr_speed_sample() {
  local label=$1 url=$2 data rc=0 bytes rate code ttfb total extra
  shift 2
  data=$(LC_ALL=C curl -q -4 -fsS --proto "=https" --connect-timeout 10 --max-time 60 "$@" -o /dev/null -w "%{size_download} %{speed_download} %{http_code} %{time_starttransfer} %{time_total}" "$url") || rc=$?
  read -r bytes rate code ttfb total extra <<<"$data"
  if [[ ${bytes:-} =~ ^[0-9]+([.][0-9]+)?$ && ${rate:-} =~ ^[0-9]+([.][0-9]+)?$ && ${code:-} =~ ^[0-9]{3}$ && ${ttfb:-} =~ ^[0-9]+([.][0-9]+)?$ && ${total:-} =~ ^[0-9]+([.][0-9]+)?$ && -z ${extra:-} ]]; then
    LC_ALL=C awk -v label="$label" -v n="$bytes" -v r="$rate" -v http="$code" -v t="$ttfb" -v all="$total" 'BEGIN{printf "%s: %.2f Мбит/с; %.0f байт; HTTP %s; TTFB %.3f с; всего %.3f с\n",label,r*8/1000000,n,http,t,all}'
  else
    warn "$label: нет корректного результата измерения."
    return 1
  fi
  if (( rc != 0 )) || [[ $code != 200 ]] || ! LC_ALL=C awk -v n="$bytes" 'BEGIN{exit (n==25000000?0:1)}'; then
    warn "$label: неполный или неуспешный тест (curl: $rc). Не сравнивайте как завершённое измерение."
    return 1
  fi
}

hy_speedtest() {
  local url=https://speed.cloudflare.com/__down?bytes=25000000 rc=0
  section "Тест загрузки" "25 МБ на измерение; IPv4; одинаковый URL; до 60 секунд на запрос."
  if [[ $(role) == gateway ]]; then
    hytr_speed_sample "Через зарубежный выход" "$url" --noproxy "" -x "socks5h://127.0.0.1:$TEST_PORT" || rc=1
  fi
  hytr_speed_sample "Прямой выход этого VPS" "$url" --noproxy "*" || rc=1
  note "Это HTTP-загрузка с VPS, не тест всей цепочки от телефона. Anycast/CDN может выбрать разные площадки."
  return "$rc"
}

# Only the linked exit defaults to BBR. The setting is global to NEW TCP
# sockets, not to QUIC. Preserve the boot-local original value for rollback.
HYTR_TCP_ORIGINAL=/run/hytr-tcp-original
hytr_tcp_restore() {
  local original current
  [[ -f $HYTR_TCP_ORIGINAL && ! -L $HYTR_TCP_ORIGINAL ]] || return 0
  read -r original <"$HYTR_TCP_ORIGINAL" || return 1
  [[ $original =~ ^[a-zA-Z0-9_]+$ ]] || return 1
  current=$(sysctl -n net.ipv4.tcp_congestion_control) || return 1
  if [[ $current == bbr ]]; then
    sysctl -w "net.ipv4.tcp_congestion_control=$original" >/dev/null || return 1
    [[ $(sysctl -n net.ipv4.tcp_congestion_control) == "$original" ]] || return 1
  fi
  rm -f -- "$HYTR_TCP_ORIGINAL"
}
hytr_tcp_tune() {
  local current mode
  mode=$(cf HYTR_TCP_MODE "$(if hytr_is_link && [[ $(role) == server ]]; then echo bbr; else echo system; fi)")
  if [[ $mode == system ]]; then hytr_tcp_restore || warn "Не удалось восстановить исходный TCP-алгоритм"; return 0; fi
  [[ $mode == bbr ]] || { warn "Некорректный режим TCP: $mode"; return 0; }
  current=$(sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null) || { warn "TCP sysctl недоступен"; return 0; }
  [[ $current != bbr ]] || return 0
  [[ $current =~ ^[a-zA-Z0-9_]+$ ]] || return 0
  if ! sysctl -n net.ipv4.tcp_available_congestion_control | grep -qw bbr; then modprobe tcp_bbr >/dev/null 2>&1 || true; fi
  if ! sysctl -n net.ipv4.tcp_available_congestion_control | grep -qw bbr; then warn "BBR недоступен; сохранён $current"; return 0; fi
  if [[ ! -e $HYTR_TCP_ORIGINAL ]]; then
    (umask 077; set -o noclobber; printf '%s\n' "$current" >"$HYTR_TCP_ORIGINAL") || { warn "Не удалось сохранить исходный TCP-алгоритм"; return 0; }
  fi
  if sysctl -w net.ipv4.tcp_congestion_control=bbr >/dev/null 2>&1 && [[ $(sysctl -n net.ipv4.tcp_congestion_control) == bbr ]]; then
    ok "TCP: $current → BBR"
  else
    warn "BBR не применён; запуск службы продолжается"
  fi
  return 0
}
hytr_tcp_mode() {
  local mode=$1 old
  [[ $(role) == server ]] || { warn "Настройка TCP доступна на VPS-2"; return 1; }
  [[ $mode == bbr || $mode == system ]] || return 1
  old=$(cf HYTR_TCP_MODE "$(if hytr_is_link; then echo bbr; else echo system; fi)")
  conf_set HYTR_TCP_MODE "$mode" || return 1
  if systemctl is-active --quiet trusttunnel; then
    if ! systemctl restart trusttunnel || ! unit_up trusttunnel 10; then
      conf_set HYTR_TCP_MODE "$old" && systemctl restart trusttunnel || warn "Откат TCP не подтверждён"
      return 1
    fi
  else
    hytr_tcp_tune
  fi
  kv "Выбранный режим" "$mode"
  kv "Текущий TCP" "$(sysctl -n net.ipv4.tcp_congestion_control)"
}
# Opt-in public echo control. Dedicated nft table, no ICMP error/PMTUD
# rules, no changes to firewalld/UFW or private WireGuard.
hytr_ping_status() {
  local unit=/etc/systemd/system/hytr-ping-guard.service
  if [[ -f $unit ]]; then
    kv "Публичный Echo Request" "ограничение настроено"
    nft list table inet hytr_ping || return 1
  else note "HYTR не ограничивает Echo Request; действует системный firewall."; fi
}
hytr_ping_set() {
  local mode=$1 iface=${2:-} nftbin unit=/etc/systemd/system/hytr-ping-guard.service rule="$ETC/public-ping.nft" tmp
  nftbin=$(command -v nft) || { warn "nftables недоступен"; return 1; }
  if [[ $mode == on ]]; then
    if [[ -f $unit ]]; then systemctl disable --now hytr-ping-guard.service || return 1; fi
    if nft list table inet hytr_ping >/dev/null 2>&1; then nft delete table inet hytr_ping || return 1; fi
    rm -f -- "$rule" "$unit"
    systemctl daemon-reload
    note "Ограничение HYTR снято; остальные firewall-правила сохранены."
    return
  fi
  [[ $mode == off ]] || return 1
  if [[ -z $iface ]]; then
    iface=$(ip -4 route show default | awk '{for(i=1;i<NF;i++)if($i=="dev")print $(i+1)}' | sort -u)
  fi
  [[ $iface =~ ^[a-zA-Z0-9_.:-]{1,15}$ && $iface != lo && $iface != wg-hytr ]] && ip link show dev "$iface" >/dev/null || { warn "Укажите публичный интерфейс явно: hytr ping off ИНТЕРФЕЙС"; return 1; }
  # Changing interface requires explicit removal first; avoid partial replacement.
  if [[ -e $unit || -e $rule ]] || nft list table inet hytr_ping >/dev/null 2>&1; then
    warn "Ограничение уже существует. Сначала hytr ping on, затем hytr ping off ИНТЕРФЕЙС."
    return 1
  fi
  tmp=$(mktemp -d) || return 1
  cat >"$tmp/rules" <<EOF
table inet hytr_ping
flush table inet hytr_ping
table inet hytr_ping {
  chain input {
    type filter hook input priority -10; policy accept;
    iifname "$iface" icmp type echo-request counter drop
    iifname "$iface" icmpv6 type echo-request counter drop
  }
}
EOF
  cat >"$tmp/unit" <<EOF
[Unit]
Description=HYTR public ICMP echo policy
Wants=network-online.target
After=network-online.target firewalld.service ufw.service
[Service]
Type=oneshot
ExecStart=$nftbin -f $rule
ExecStop=-$nftbin delete table inet hytr_ping
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
  if ! nft -c -f "$tmp/rules" || ! install -m 600 "$tmp/rules" "$rule" || ! install -m 644 "$tmp/unit" "$unit" ||
     ! systemctl daemon-reload || ! systemctl enable --now hytr-ping-guard.service; then
    systemctl disable --now hytr-ping-guard.service >/dev/null 2>&1 || true
    if nft list table inet hytr_ping >/dev/null 2>&1; then nft delete table inet hytr_ping || true; fi
    rm -f -- "$rule" "$unit"; systemctl daemon-reload || true
    rm -rf -- "$tmp"; return 1
  fi
  rm -rf -- "$tmp"
  ok "Ограничены только Echo Request на $iface. PMTUD не изменён."
}
hytr_network_menu() {
  local c
  while :; do
    banner "Сеть и производительность" ""
    mi 1 "Диагностика сети и TCP"
    mi 2 "Состояние публичного ping"
    mi 3 "Ограничить публичный ping"
    mi 4 "Снять ограничение публичного ping"
    if [[ $(role) == server ]]; then
      mi 5 "BBR (перезапуск TrustTunnel)"
      mi 6 "Исходный алгоритм TCP (перезапуск)"
      mi 7 "IP для выхода пользователей" "$(cf EGRESS_IP 'основной IP')"
    fi
    mi 0 "Назад"; mpick c
    case $c in
      0|q|Q|"") return 0;;
      1) "$BIN" perf;; 2) "$BIN" ping status;;
      3) yesno "Ограничить входящие Echo Request на публичном интерфейсе?" n && "$BIN" ping off;;
      4) "$BIN" ping on;;
      5) [[ $(role) == server ]] && yesno "Перезапустить TrustTunnel с BBR?" n && "$BIN" tcp bbr;;
      6) [[ $(role) == server ]] && yesno "Вернуть системный алгоритм и перезапустить TrustTunnel?" n && "$BIN" tcp system;;
      7) [[ $(role) == server ]] && "$BIN" egress menu;;
      *) warn "Неизвестный пункт";;
    esac
    pause
  done
}

# Explain the installed domain-only HTTPS policy, using sing-box's own SRS matcher.
# No DNS/network request; does not claim to observe the route of a live connection.
hytr_ru_explain() {
  local domain=${1:-}
  [[ -n $domain ]] || { warn "Использование: hytr ru explain ДОМЕН"; return 1; }
  domain=$(norm_dom "$domain") || return 1
  [[ -s $HY_CONFIG && -x $SB_BIN ]] || { warn "Конфигурация sing-box недоступна"; return 1; }
  python3 - "$HY_CONFIG" "$SB_BIN" "$domain" <<'PY'
import json, subprocess, sys
config, sb, domain = sys.argv[1:]
with open(config) as stream:
    c = json.load(stream)
sets = {x["tag"]: x["path"] for x in c["route"].get("rule_set", []) if x.get("type") == "local"}
cache = {}
def seq(value):
    return value if isinstance(value, list) else [value]
def native(tag):
    if tag not in cache:
        if tag not in sets:
            raise RuntimeError("Unknown rule-set: " + tag)
        p = subprocess.run([sb, "rule-set", "match", "--format", "binary", sets[tag], domain],
                           capture_output=True, text=True, timeout=30)
        if p.returncode != 0:
            raise RuntimeError("Cannot check rule-set " + tag + ": " + p.stderr.strip())
        cache[tag] = any(x.startswith("match rules.[") for x in (p.stdout + "\n" + p.stderr).splitlines())
    return cache[tag]
def matches(rule):
    # The generated policy uses simple domain-only selectors here.
    # Exclude port/protocol/IP/inbound/logic-specific rules from this estimate.
    if rule.get("type", "default") != "default" or rule.get("invert") or any(k in rule for k in ("inbound", "protocol", "ip_cidr", "domain_regex", "port", "port_range")):
        return []
    if "network" in rule and "tcp" not in seq(rule["network"]):
        return []
    result = []
    for suffix in seq(rule.get("domain_suffix", [])):
        suffix = suffix.lstrip(".")
        if domain == suffix or domain.endswith("." + suffix):
            result.append("suffix:" + suffix)
    for tag in seq(rule.get("rule_set", [])):
        if native(tag):
            result.append("SRS:" + tag)
    return result
def explain(block, key, label):
    result = []
    for i, rule in enumerate(block.get("rules", []), 1):
        if key not in rule:
            continue
        hits = matches(rule)
        if hits:
            result.append((i, rule[key], hits))
    if result:
        first = result[0]
        print(f"{label}: {first[1]} (правило {first[0]}; {', '.join(first[2])})")
        for i, target, hits in result[1:]:
            print(f"  ниже по приоритету: {target} (правило {i}; {', '.join(hits)})")
    else:
        print(f"{label}: {block.get('final', 'не указан')} (по умолчанию)")
try:
    print("Домен:", domain)
    explain(c["route"], "outbound", "Маршрут TCP")
    explain(c["dns"], "server", "DNS")
    print("Оценка доменной политики установленного конфига; не live-трассировка. IP-only, служебные, портовые и протокольные правила не учитываются.")
except (RuntimeError, subprocess.TimeoutExpired, OSError, KeyError) as e:
    print("Диагностика не завершена:", e, file=sys.stderr)
    sys.exit(1)
PY
}
hytr_egress_addresses() {
  local client client_port admin admin_port
  read -r client client_port admin admin_port <<<"${SSH_CONNECTION:-}"
  timeout 45 python3 -c "$(hytr_link_python)" egress-addresses "$admin" \
    "${DOMAIN:-}" "${DECOY_DOMAIN:-}" "$(cf DOMAIN)" "$(cf DECOY_DOMAIN)"
}

hytr_egress_select() {
  local target=$1 current selected mode=
  local -a addresses
  current=$(cf EGRESS_IP)
  printf -v "$target" '%s' "$current"
  [[ -t 0 ]] || return 0
  hytr_dns_dependencies || return 1
  hytr_hosts_prepare "${DOMAIN:-$(cf DOMAIN)}" "${DECOY_DOMAIN:-$(cf DECOY_DOMAIN)}"
  local default=off eligible
  [[ -z $current ]] || default=dedicated
  while :; do
    mode=
    choose mode "Использовать отдельный IP-адрес для выхода пользовательского трафика в интернет?" "$default" \
      "off|Нет|использовать основной IP-адрес" \
      "dedicated|Да|выбрать дополнительный IP-адрес"
    if [[ $mode == off ]]; then printf -v "$target" '%s' ""; return 0; fi
    if ! eligible=$(hytr_egress_addresses); then
      warn "Не удалось проверить инфраструктурные DNS-имена и маршруты. Выделенный IP не изменён."
      default=off; continue
    fi
    if [[ -z $eligible ]]; then
      warn "Нет подходящих дополнительных IP: адреса инфраструктуры исключены. Выберите основной режим или настройте отдельный IP."
      default=off; continue
    fi
    mapfile -t addresses <<<"$eligible"
    [[ -z $current ]] || note "Текущий выделенный IP: $current"
    note "Выход доступен только в семействе выбранного адреса. A/AAAA инфраструктурных имён исключены."
    if pick_from selected "Дополнительный выходной IP" "${addresses[@]}"; then
      printf -v "$target" '%s' "$selected"; return 0
    fi
    if [[ -n $current ]] && grep -Fxq -- "$current" <<<"$eligible"; then return 0; fi
    warn "Выберите допустимый IP либо явно отключите выделенный выход."
  done
}

hytr_egress_status() {
  local address
  address=$(cf EGRESS_IP)
  if [[ -z $address ]]; then note "Пользовательский выход: основной IP-адрес"; return 0; fi
  kv "Выход пользователей" "$address"
  nft list table inet hytr_egress
}

hytr_egress_cmd() {
  local address eligible
  case ${1:-status} in
    status) hytr_egress_status; return ;;
    menu) hytr_egress_select address || return 1 ;;
    off) address= ;;
    set)
      address=$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_address(sys.argv[1]))' "${2:-}" 2>/dev/null) ||
        { err "Укажите IPv4 или IPv6"; return 1; }
      ;;
    *) err "hytr egress [status|menu|off|set IP]"; return 1 ;;
  esac
  if [[ -n $address ]]; then
    hytr_dns_dependencies || return 1
    hytr_hosts_prepare "$(cf DOMAIN)" "$(cf DECOY_DOMAIN)"
    eligible=$(hytr_egress_addresses) || return 1
    grep -Fxq -- "$address" <<<"$eligible" || { err "IP не подходит для выделенного выхода. Доступные адреса: ${eligible:-нет}"; return 1; }
  fi
  [[ $address != "$(cf EGRESS_IP)" ]] || return 0
  srv_set EGRESS_IP "$address" || return 1
  ok "Выход пользователей: ${address:-основной IP-адрес}"
}

hytr_egress_unit() {
  if [[ -n ${1:-} && -s $1/egress.nft ]]; then
    printf '%s\n' "ExecStartPre=+$BIN egress-load dedicated" "Group=hytr-egress"
  else printf 'ExecStartPre=+%s egress-load system\n' "$BIN"; fi
  if [[ -n $(cf EGRESS_IP) ]]; then
    printf '%s\n' "BindReadOnlyPaths=$ETC/egress-resolv.conf:/etc/resolv.conf" \
      "BindReadOnlyPaths=$ETC/egress-nsswitch.conf:/etc/nsswitch.conf" \
      "InaccessiblePaths=-/run/nscd/socket"
  fi
}

hytr_egress_stage() {
  local stage=$1 address cidrs cidr family gid port
  local -A denied=([ip]="" [ip6]="")
  address=$(cf EGRESS_IP)
  cidrs=$(py deny-cidrs) || return 1
  if [[ -z $address && -z $cidrs ]]; then
    : >"$stage/egress.nft"
    return
  fi
  command -v nft >/dev/null || pkg_install nftables >>"$LOG" 2>&1 || return 1
  getent group hytr-egress >/dev/null || groupadd -r hytr-egress || return 1
  IFS=: read -r _ _ gid _ < <(getent group hytr-egress)
  [[ $gid =~ ^[0-9]+$ ]] || return 1
  port=$(srv_port)
  [[ $port =~ ^[0-9]+$ ]] || return 1
  {
    printf '%s\n' 'table inet hytr_egress' 'delete table inet hytr_egress' 'table inet hytr_egress {'
    if [[ -n $cidrs ]]; then
      while IFS= read -r cidr; do
        family=ip; [[ $cidr != *:* ]] || family=ip6
        denied[$family]+="${denied[$family]:+, }$cidr"
      done <<<"$cidrs"
      cat <<EOF
  chain deny {
    type filter hook output priority -10; policy accept;
    meta skgid $gid ct direction original jump destinations
  }
  chain destinations {
    udp sport $port return
    ip daddr 127.0.0.1 tcp dport $DECOY_PORT return
EOF
      for family in ip ip6; do
        if [[ -n ${denied[$family]} ]]; then
          printf '    %s daddr { %s } counter reject\n' "$family" "${denied[$family]}"
        fi
      done
      printf '  }\n'
    fi
    if [[ -n $address ]]; then hytr_egress_snat "$stage" "$address" "$gid" "$port" || return 1; fi
    printf '}\n'
  } >"$stage/egress.nft" || return 1
  nft -c -f "$stage/egress.nft"
}

hytr_egress_snat() {
  local stage=$1 address=$2 gid=$3 port=$4 family proto neighbor=
  local -a nameservers
  address=$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_address(sys.argv[1]))' "$address") || return 1
  if [[ $address == *:* ]]; then
    family=ip6; proto=ipv6; nameservers=(2606:4700:4700::1111 2606:4700:4700::1001)
    neighbor='icmpv6 type { nd-neighbor-solicit, nd-neighbor-advert } accept'
  else
    family=ip; proto=ipv4; nameservers=(1.1.1.1 1.0.0.1)
  fi
  # Resolve names in the TrustTunnel process so its DNS sockets share the
  # same source policy. The host resolver remains available to other units.
  printf 'nameserver %s\n' "${nameservers[@]}" >"$stage/egress-resolv.conf" || return 1
  { sed '/^[[:space:]]*hosts:/d' /etc/nsswitch.conf && printf 'hosts: files dns\n'; } >"$stage/egress-nsswitch.conf" || return 1
  cat <<EOF
  chain input {
    type filter hook input priority -10; policy accept;
    $family daddr $address ct direction reply accept
    $family daddr $address ct state related meta l4proto { icmp, ipv6-icmp } accept
${neighbor:+    $family daddr $address $neighbor}
    $family daddr $address counter drop
  }
  chain source {
    type nat hook postrouting priority srcnat - 10; policy accept;
    meta skgid $gid oifname != "lo" ct direction original udp sport $port return
    meta nfproto $proto meta skgid $gid oifname != "lo" ct direction original snat $family to $address
  }
  chain output {
    type filter hook postrouting priority srcnat + 10; policy accept;
    meta skgid $gid oifname != "lo" jump user
${neighbor:+    $family saddr $address $neighbor}
    $family saddr $address counter drop
  }
  chain user {
    # QUIC uses its listening socket for replies, including after conntrack expiry.
    ct direction reply return
    udp sport $port return
    $family saddr $address fib saddr type local counter accept
    counter drop
  }
EOF
}
hytr_egress_load() {
  if [[ $1 == dedicated ]]; then
    [[ -s $ETC/egress.nft ]] || { err "Правила выхода TrustTunnel отсутствуют"; return 1; }
    nft -f "$ETC/egress.nft"
  elif command -v nft >/dev/null && nft list table inet hytr_egress >/dev/null 2>&1; then
    nft delete table inet hytr_egress
  fi
}

# HYTR transport integration, experimental; shared HYT paths are exclusive.
HYTR_LINK=/etc/hytr-link
HYTR_HYSTERIA_BIN=/usr/local/bin/hytr-hysteria
# IPv6 is only the outer transport: no changes to the kernel forwarding,
# network manager, DNS or the protected IPv4 WireGuard/application path.
hytr_ipv6_source() { python3 -c "$(hytr_link_python)" source6 "$@" 2>/dev/null; }
hytr_ipv6_device() { python3 -c "$(hytr_link_python)" local6 "$1" 2>/dev/null; }
hytr_ipv6_assigned() { hytr_ipv6_device "$1" >/dev/null; }
hytr_ipv6_routed() { python3 -c "$(hytr_link_python)" route6-from "$1" >/dev/null 2>&1; }
hytr_ipv6_report() {
  local a
  [[ ${HYTR_IPV6_REPORTED:-0} != 1 ]] || return 0
  HYTR_IPV6_REPORTED=1
  if a=$(hytr_ipv6_source); then
    ok "IPv6: $a — глобальный адрес и маршрут найдены"
    if curl -q -6 --noproxy '*' --connect-timeout 3 --max-time 6 -fsS -o /dev/null https://api64.ipify.org; then
      ok "IPv6: исходящий HTTPS работает"
    else warn "IPv6: внешний HTTPS не подтверждён; проверка адреса и маршрута пройдена"; fi
  else note "IPv6: пригодный глобальный адрес/маршрут не найден; IPv4 остаётся доступен"; fi
  return 0
}
hytr_ipv6_fw_open() {
  local addr=$1 p=$2 dev kind status
  dev=$(hytr_ipv6_device "$addr") || { err "IPv6-адрес не назначен локальному интерфейсу"; return 1; }
  kind=$(fw_kind)
  if [[ $kind == ufw ]]; then
    grep -Eq '^IPV6=yes[[:space:]]*$' /etc/default/ufw || { err "UFW не поддерживает IPv6 в текущих настройках; включите вручную"; return 1; }
    status=$(LC_ALL=C ufw status) || return 1
    if grep -Eq "^$p[[:space:]]+\\(v6\\)[[:space:]]+ALLOW" <<<"$status"; then return 0; fi
    [[ $p =~ ^[0-9]{1,5}/(tcp|udp)$ ]] || return 1
    ufw allow in from ::/0 to any port "${p%/*}" proto "${p#*/}" comment "hytr-${p//\//-}" >>"$LOG" 2>&1 || return 1
    if ! grep -Fxq "ufw - $p" "$FW_LEDGER" 2>/dev/null; then
      printf 'ufw - %s\n' "$p" >>"$FW_LEDGER" || return 1
    fi
    LC_ALL=C ufw status | grep -Eq "^$p[[:space:]]+\\(v6\\)[[:space:]]+ALLOW" || { err "UFW: разрешение IPv6 не подтверждено"; return 1; }
  else
    HYTR_FW_IF="$dev" fw_open "$p" || return 1
  fi
  return 0
}
hytr_open_ingress() {
  local addr
  addr=$(cf HY_LISTEN 0.0.0.0)
  if [[ $addr == :: ]]; then
    local a
    a=$(hytr_ipv6_source) || return 1
    hytr_ipv4_ready || return 1
    hytr_ipv6_fw_open "$a" "$1" && fw_open "$@"
  elif [[ $addr == 0.0.0.0 ]]; then fw_open "$@"; else hytr_ipv6_fw_open "$addr" "$1"; fi
}
hytr_ipv4_ready() { ip -4 route get 1.1.1.1 >/dev/null 2>&1; }
hytr_pick_ingress_address() {
  local selected=$1 family= default=ipv4 a selected6=
  if [[ $selected == :: ]]; then
    hytr_ipv6_source >/dev/null && hytr_ipv4_ready || return 1
    printf '%s\n' ::; return
  fi
  if [[ $selected != 0.0.0.0 ]]; then
    hytr_ipv6_routed "$selected" || { err "Сохранённый IPv6 недоступен; автоматический переход на IPv4 запрещён" >&2; return 1; }
    printf '%s\n' "$selected"; return
  fi
  # The interactive chooser writes to stderr; stdout contains the address only.
  if a=$(hytr_ipv6_source); then
    if ! hytr_ipv4_ready; then printf '%s\n' "$a"; return; fi
    choose family "Семейство IP клиентского входа" "dual" "dual|Dual Stack|IPv4 и IPv6 одновременно" "ipv4|IPv4|Сохранить прежнее поведение" "ipv6|IPv6|Клиенту нужен доступ по IPv6" >&2
    if [[ $family == dual ]]; then
      printf '%s\n' ::; return
    fi
    if [[ $family == ipv6 ]]; then
      ask selected6 "Публичный IPv6 этого VPS" "$a" "" "Глобальный IPv6, назначенный интерфейсу" hytr_ipv6_routed >&2
      hytr_ipv6_routed "$selected6" || return 1
      python3 -c 'import ipaddress,sys; print(ipaddress.IPv6Address(sys.argv[1]))' "$selected6"; return
    fi
  fi
  printf '%s\n' 0.0.0.0
}
# Change only the client-facing listener; never modify the pairing or credentials.
hytr_ingress_apply() {
  hytr_open_ingress "$(cf HY_PORT)/udp" && gw_apply
}
hytr_ingress_cmd() {
  local mode=${1:-status} selected=${2:-} old
  old=$(cf HY_LISTEN 0.0.0.0)
  case $mode in
    status) case $old in 0.0.0.0) echo ipv4;; ::) echo dual;; *) printf 'ipv6 %s\n' "$old";; esac; return ;;
    ipv4) hytr_ipv4_ready || { err "Нет IPv4-маршрута"; return 1; }; selected=0.0.0.0 ;;
    dual) hytr_ipv4_ready && hytr_ipv6_source >/dev/null || { err "Для Dual Stack нужны IPv4 и глобальный IPv6"; return 1; }; selected=:: ;;
    ipv6) [[ -n $selected ]] || selected=$(hytr_ipv6_source) || return 1
      hytr_ipv6_routed "$selected" || { err "IPv6 адрес или маршрут недоступен"; return 1; }
      selected=$(python3 -c 'import ipaddress,sys; print(ipaddress.IPv6Address(sys.argv[1]))' "$selected") || return 1 ;;
    *) err "ingress status|ipv4|ipv6 [ADDRESS]|dual"; return 1 ;;
  esac
  [[ $selected != "$old" ]] || return 0
  HY_TUNNEL_OPTIONAL=1
  settings_transaction hytr_ingress_apply HY_LISTEN "$selected" || return 1
  ok "Семейство входа обновлено; ключи и межсерверная конфигурация сохранены"
  note "Проверьте A/AAAA и UDP у провайдера; обновите клиентские профили: hytr show ИМЯ"
}
hytr_ingress_menu() {
  local mode= current
  current=$(hytr_ingress_cmd status)
  current=${current%% *}
  choose mode "Семейство IP клиентского входа" "$current" "dual|Dual Stack|" "ipv4|IPv4 only|" "ipv6|IPv6 only|"
  "$BIN" ingress "$mode"
}
hytr_is_link() { case ${CFG[LINK_MODE]:-} in direct-hy2|reverse-hy2) return 0;; *) return 1;; esac; }
hytr_link_get() {
  python3 -c 'import json,sys; data=json.load(open(sys.argv[1])); print(*(data[key] for key in sys.argv[2:]))' "$HYTR_LINK/meta.json" "$@"
}
hytr_link_check() { [[ -s $HYTR_LINK/meta.json ]] && systemctl is-active --quiet wg-quick@wg-hytr && systemctl is-active --quiet hytr-transport && nft list table inet hytr_link >/dev/null; }
# Accept only the exact A/B-tested, release-approved transport.
hytr_hysteria_hash() {
  case $(uname -m) in
    x86_64) printf '%s\n' "$HYTR_HY_HASH_AMD64";;
    aarch64) printf '%s\n' "$HYTR_HY_HASH_ARM64";;
    *) return 1;;
  esac
}
hytr_hysteria_matches() {
  local expected actual
  expected=$(hytr_hysteria_hash) || return 1
  [[ $expected =~ ^[a-f0-9]{64}$ && -f $HYTR_HYSTERIA_BIN && ! -L $HYTR_HYSTERIA_BIN && -x $HYTR_HYSTERIA_BIN ]] || return 1
  actual=$(sha256sum "$HYTR_HYSTERIA_BIN") || return 1
  [[ ${actual%% *} == "$expected" ]]
}
# No configuration renderer may silently replace a historical client path.
# Migrate its executable+unit through one durable transaction before rendering
# the current config. For transport-only migration, config apply goes first.
hytr_link_upgrade_apply() {
  if ! hytr_is_link; then role_apply; return; fi
  if [[ $(role) == gateway ]] && ! hytr_client_prepare; then
    hytr_link_check || { err "Для миграции требуется работающий межсерверный транспорт"; return 1; }
    hytr_components_update && role_apply
    return
  fi
  if hytr_hysteria_matches; then role_apply; return; fi
  hytr_link_check || { err "Для обновления требуется работающий межсерверный транспорт"; return 1; }
  role_apply && hytr_components_update
}
hytr_link_pkgs() {
  os_detect
  hy_pkgs && pkg_install wireguard-tools || return 1
  command -v wg >/dev/null && command -v wg-quick >/dev/null || return 1
  getent group hytr-link >/dev/null || groupadd -r hytr-link || return 1
  id hytr-link >/dev/null 2>&1 || useradd -r -M -g hytr-link -s /sbin/nologin hytr-link || return 1
  [[ $(id -u hytr-link) != 0 && $(id -gn hytr-link) == hytr-link ]] || return 1
  # Component files are installed only by the unified manager, after
  # role/mode and the global lock have been established.
  return 0
}
hytr_link_preflight() {
  local p=$1
  [[ ! -e /etc/wireguard/wg-hytr.conf && ! -e /etc/systemd/system/hytr-transport.service ]] || return 1
  local busy q
  for q in 51820 51821 $p; do
    [[ $q != 0 ]] || continue
    busy=$(ss -H -lun "sport = :$q") && [[ -z $busy ]] || return 1
  done
  ip -j -4 route show table main | python3 -c 'import ipaddress as i,json,sys; n=i.ip_network("10.77.0.0/30"); sys.exit(any(r.get("dst") not in (None,"default") and i.ip_network(r["dst"],strict=False).overlaps(n) for r in json.load(sys.stdin)))'
}
hytr_overlay_firewall() {
  local port=$1 zone proto rule
  case $(fw_kind) in
    ufw)
      for proto in tcp udp; do
        ufw allow in on wg-hytr from 10.77.0.1 to 10.77.0.2 port "$port" proto "$proto" comment hytr-overlay >>"$LOG" 2>&1 || return 1
      done ;;
    firewalld)
      zone=$(firewall-cmd --get-zone-of-interface=wg-hytr 2>/dev/null) || zone=
      [[ -n $zone && $zone != "no zone" ]] || zone=$(firewall-cmd --get-default-zone) || return 1
      [[ $zone =~ ^[a-zA-Z0-9_-]+$ ]] || return 1
      for proto in tcp udp; do
        rule="rule family=\"ipv4\" source address=\"10.77.0.1/32\" destination address=\"10.77.0.2/32\" port port=\"$port\" protocol=\"$proto\" accept"
        local scope
        for scope in runtime permanent; do
          local -a opts=(--zone="$zone")
          [[ $scope != permanent ]] || opts+=(--permanent)
          if ! firewall-cmd "${opts[@]}" --query-rich-rule="$rule" >/dev/null 2>&1; then
            firewall-cmd "${opts[@]}" --add-rich-rule="$rule" >>"$LOG" 2>&1 || return 1
            printf '%s|%s|%s\n' "$scope" "$zone" "$rule" >>"$HYTR_LINK/firewall" || return 1
          fi
        done
      done ;;
  esac
}
hytr_link_apply() {
  hytr_hysteria_matches || { err "Транспорт не соответствует утверждённому компоненту; выполните hytr components update"; return 1; }
  local meta schema listener r port tt_port action nftbin outer_ip
  meta=$(hytr_link_get schema listener role port tt_port ip) || return 1
  read -r schema listener r port tt_port outer_ip <<<"$meta"
  [[ $schema == 2 && ( $listener == True || $listener == False ) ]] || return 1
  if [[ $outer_ip == *:* ]]; then
    if [[ $listener == True ]]; then hytr_ipv6_assigned "$outer_ip" || { err "IPv6 слушателя недоступен"; return 1; }
    else hytr_ipv6_source "$outer_ip" >/dev/null || { err "Нет IPv6-маршрута к слушателю"; return 1; }; fi
  fi
  [[ $r == "$(role)" && $tt_port == "$(cf LINK_TT_PORT)" ]] || return 1
  hytr_outer_port "$port" || return 1
  # Refuse to install a guard over an existing unrelated listener.
  if [[ $r == server ]]; then
    local protocol users
    hytr_inner_port_fixed "$tt_port" "$port" || return 1
    for protocol in tcp udp; do
      users=$(ss -H -l"${protocol:0:1}"np "sport = :$tt_port") || return 1
      if [[ -n $users ]] && grep -vE 'users:\(\("trusttunnel' <<<"$users" | grep -q .; then
        err "TCP/UDP $tt_port is used by another service; no link firewall changes"
        return 1
      fi
    done
  fi
  action=client; [[ $listener != True ]] || action=server
  nftbin=$(command -v nft) || return 1
  chmod 751 "$HYTR_LINK" || return 1
  chown root:hytr-link "$HYTR_LINK/hysteria.json" && chmod 640 "$HYTR_LINK/hysteria.json" || return 1
  if [[ $listener == True ]]; then
    chown root:hytr-link "$HYTR_LINK/cert.pem" "$HYTR_LINK/key.pem" && chmod 640 "$HYTR_LINK/cert.pem" "$HYTR_LINK/key.pem" || return 1
  fi
  install -d -m 700 /etc/wireguard
  install -m 600 "$HYTR_LINK/wg.conf" /etc/wireguard/wg-hytr.conf || return 1
  install -d -m 755 /etc/systemd/system/wg-quick@wg-hytr.service.d || return 1
  cat >/etc/systemd/system/hytr-link-guard.service <<EOF
[Unit]
Description=HYTR private link firewall
Before=wg-quick@wg-hytr.service hytr-transport.service
After=firewalld.service ufw.service
[Service]
Type=oneshot
ExecStart=$nftbin -f $HYTR_LINK/guard-active.nft
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF
  cat >/etc/systemd/system/wg-quick@wg-hytr.service.d/10-hytr.conf <<EOF
[Unit]
Requires=hytr-link-guard.service
After=hytr-link-guard.service
EOF
  cat >/etc/systemd/system/hytr-transport.service <<EOF
[Unit]
Description=HYTR Hysteria2 link
Wants=network-online.target
Requires=wg-quick@wg-hytr.service hytr-link-guard.service
After=network-online.target wg-quick@wg-hytr.service hytr-link-guard.service
[Service]
User=hytr-link
Group=hytr-link
$(if [[ $listener == True ]] && (( 10#$port < 1024 )); then echo 'AmbientCapabilities=CAP_NET_BIND_SERVICE'; fi)
Environment=HYSTERIA_DISABLE_UPDATE_CHECK=1
ExecStartPre=+$BIN tune-udp
ExecStart=/usr/local/bin/hytr-hysteria $action -c $HYTR_LINK/hysteria.json
Restart=always
RestartSec=3
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
EOF
  local active_guard
  active_guard=$(mktemp "$HYTR_LINK/guard.XXXXXX") || return 1
  if [[ $r == server && $(cf LINK_PUBLIC_TT 0) == 1 ]]; then
    grep -vF 'iifname != { "lo", "wg-hytr" }' "$HYTR_LINK/guard.nft" >"$active_guard" || { rm -f "$active_guard"; return 1; }
  else cp "$HYTR_LINK/guard.nft" "$active_guard" || { rm -f "$active_guard"; return 1; }; fi
  "$nftbin" -c -f "$active_guard" && mv -f "$active_guard" "$HYTR_LINK/guard-active.nft" || { rm -f "$active_guard"; return 1; }
  systemctl daemon-reload && systemctl enable hytr-link-guard.service || return 1
  if systemctl is-active --quiet hytr-link-guard.service; then
    "$nftbin" -f "$HYTR_LINK/guard-active.nft" || return 1
  else
    systemctl start hytr-link-guard.service || return 1
  fi
  systemctl enable --now wg-quick@wg-hytr.service || return 1
  if [[ $listener == True ]]; then
    if [[ $outer_ip == *:* ]]; then hytr_ipv6_fw_open "$outer_ip" "$port/udp" || return 1
    else fw_open "$port/udp" || return 1; fi
  fi
  if [[ $r == server ]]; then
    hytr_overlay_firewall "$tt_port" || return 1
    if [[ $(cf LINK_PUBLIC_TT 0) == 1 ]]; then fw_open "$tt_port/tcp" "$tt_port/udp" || return 1
    else fw_close "$tt_port/tcp" "$tt_port/udp" || return 1; fi
  fi
  systemctl enable --now hytr-transport.service || return 1
  unit_up hytr-transport 10 && hytr_link_check
}
hytr_code() {
  [[ -s $HYTR_LINK/code && -t 1 ]] || { warn "Код доступен только на узле-слушателе в терминале."; return 1; }
  note "Секретный код для второго VPS (не публикуйте):"
  cat "$HYTR_LINK/code"
}
hytr_link_status() {
  section "Межсерверный транспорт" "$(cf LINK_MODE direct-tt) · $(role)"
  if ! hytr_is_link; then kv "TrustTunnel" "$(if [[ $(role) == server ]]; then dot_state trusttunnel; else dot_state trusttunnel-client; fi)"; return; fi
  local meta outer_ip port obfs
  meta=$(hytr_link_get obfs ip port) || return 1
  read -r obfs outer_ip port <<<"$meta"
  kv "Обфускация" "$obfs"
  kv "MTU" "$(cat /sys/class/net/wg-hytr/mtu 2>/dev/null || echo недоступен)"
  if [[ $outer_ip == *:* ]]; then kv "Внешний UDP / IPv6" "[$outer_ip]:$port"
  else kv "Внешний UDP / IPv4" "$outer_ip:$port"; fi
  kv "TrustTunnel" "10.77.0.2:$(cf LINK_TT_PORT)"
  if [[ $(role) == server ]]; then kv "Публичный TrustTunnel" "$(onoff "$(cf LINK_PUBLIC_TT 0)")"; fi
  local u
  for u in hytr-link-guard wg-quick@wg-hytr hytr-transport; do kv "$u" "$(dot_state "$u")"; done
  if nft list table inet hytr_link >/dev/null 2>&1; then ok "Link guard"; else err "Link guard missing"; fi
  wg show wg-hytr latest-handshakes || true
  wg show wg-hytr transfer || true
  if [[ $(role) == gateway && -s $HY_CONFIG ]]; then kv "Выход через туннель" "$(gw_exit_ip || echo недоступен)"; fi
}
hytr_public_tt() {
  need_role server
  local current new=
  current=$(cf LINK_PUBLIC_TT 0)
  choose new "Публичный порт TrustTunnel" "$current" "0|Private overlay only|" "1|Private overlay + native public clients|"
  [[ $new == 0 || $new == 1 ]] || return 1
  if [[ $new == 1 ]]; then yesno "Разрешить публичные TCP и UDP подключения TrustTunnel?" n || return 0; fi
  [[ $current != "$new" ]] || return 0
  if conf_set LINK_PUBLIC_TT "$new" && hytr_link_apply; then ok "Public native TT: $new"; return 0; fi
  conf_set LINK_PUBLIC_TT "$current" && hytr_link_apply || warn "Rollback incomplete; use transport repair"
  return 1
}

hytr_link_mtu() {
  local n=${1:-} live src="$HYTR_LINK/wg.conf" dst=/etc/wireguard/wg-hytr.conf tmp
  [[ $n =~ ^[0-9]{4}$ ]] && (( 10#$n >= 1000 && 10#$n <= 1280 )) || { warn "MTU: целое число 1000–1280 (IPv4); измените на обоих VPS"; return 1; }
  [[ -f $src && -f $dst && ! -L $src && ! -L $dst ]] || return 1
  [[ $(grep -c '^MTU = [0-9]\+$' "$src") == 1 && $(grep -c '^MTU = [0-9]\+$' "$dst") == 1 ]] || return 1
  live=$(cat /sys/class/net/wg-hytr/mtu) || return 1
  tmp=$(mktemp -d "$HYTR_LINK/mtu.XXXXXX") || return 1
  chmod 700 "$tmp"
  if ! cp -p "$src" "$tmp/source" || ! cp -p "$dst" "$tmp/installed"; then rm -rf -- "$tmp"; return 1; fi
  if ! sed "s/^MTU = [0-9]\+$/MTU = $n/" "$tmp/source" >"$tmp/source-new" ||
     ! sed "s/^MTU = [0-9]\+$/MTU = $n/" "$tmp/installed" >"$tmp/installed-new"; then rm -rf -- "$tmp"; return 1; fi
  if install -m 600 "$tmp/source-new" "$src" && install -m 600 "$tmp/installed-new" "$dst" && ip link set dev wg-hytr mtu "$n"; then
    rm -rf -- "$tmp"
    ok "MTU $n применён и сохранён. Установите такое же значение на втором VPS."
  else
    if install -m 600 "$tmp/source" "$src" && install -m 600 "$tmp/installed" "$dst" && ip link set dev wg-hytr mtu "$live"; then
      rm -rf -- "$tmp"
    else warn "Откат MTU не подтверждён; резервная копия: $tmp"; fi
    return 1
  fi
}

hytr_transport_cmd() {
  local c=${1:-status}
  case $c in status|doctor) hytr_link_status; return;; esac
  hytr_is_link || { note "Direct TrustTunnel: используйте основные пункты HYTR."; return 1; }
  case $c in
    code) hytr_code;;
    restart) hytr_hysteria_matches && systemctl restart hytr-transport;;
    enable|repair) hytr_link_pkgs || return 1
      if ! hytr_hysteria_matches; then hytr_components_bootstrap || return 1; fi
      hytr_link_apply;;
    stop) systemctl disable --now hytr-transport;;
    logs) journalctl -u hytr-transport -u wg-quick@wg-hytr -u hytr-link-guard -n 60 --no-pager;;
    components) hytr_components_inspect status hysteria2 && wg --version;;
    public) hytr_public_tt;;
    *) err "transport status|doctor|code|restart|enable|stop|repair|logs|components"; return 1;;
  esac
}
hytr_transport_menu() {
  local c
  while :; do
    conf_load; banner "Межсерверный транспорт" "$(cf LINK_MODE direct-tt)"
    mi 1 "Состояние и диагностика"
    if hytr_is_link; then
      mi 2 "Код подключения (слушатель)"
      mi 3 "Перезапустить транспорт"
      mi 4 "Запустить / восстановить"
      mi 5 "Остановить транспорт"
      mi 6 "Журнал транспорта"
      mi 7 "Версии компонентов"
      mi 9 "MTU приватного канала" "$(cat /sys/class/net/wg-hytr/mtu 2>/dev/null || echo недоступен)"
      if [[ $(role) == server ]]; then mi 8 "Публичный доступ TrustTunnel" "$(cf LINK_PUBLIC_TT 0)"; fi
    fi
    mi 0 "Назад"; mpick c
    case $c in
      0|q|Q|"") return 0;;
      1) "$BIN" transport status;;
      2) "$BIN" transport code;;
      3) "$BIN" transport restart;;
      4) "$BIN" transport repair;;
      5) yesno "Остановить межсерверный транспорт?" n && "$BIN" transport stop;;
      6) "$BIN" transport logs;;
      7) "$BIN" transport components;;
      8) "$BIN" transport public;;
      9)
        local mtu=
        note "Укажите одинаковый MTU на обоих VPS."
        ask mtu "MTU (1000–1280)" 1120 "^[0-9]{4}$" "Допустимый диапазон 1000–1280"
        "$BIN" transport mtu "$mtu";;
      *) warn "Неизвестный пункт";;
    esac
    pause
  done
}
hytr_outer_port() { v_port "$1" && (( (10#$1 == 443 || 10#$1 >= 1024) && 10#$1 != 1080 && 10#$1 != 1987 && 10#$1 != 4433 && 10#$1 != 8008 && 10#$1 != 18080 && 10#$1 != 19080 && 10#$1 != 51820 && 10#$1 != 51821 )); }
hytr_inner_port() { srv_valid_port "$1" && (( 10#$1 != 22 && 10#$1 != 443 && 10#$1 != 51820 && 10#$1 != 51821 && 10#$1 != outer_port )); }
hytr_inner_port_fixed() { local outer_port=$2; hytr_inner_port "$1"; }

# Separate immutable executable; never overwrite the GPG-verified upstream client.
hytr_client_path() {
  if hytr_is_link; then printf '%s\n' "$TTC_DIR/trusttunnel_client-hytr-1.3.0-r2"
  else printf '%s\n' "$TTC_DIR/trusttunnel_client"; fi
}
# Configuration rendering must never download or replace a component.
# The installation/migration transaction owns the exact approved client.
hytr_client_prepare() {
  hytr_is_link || return 0
  local a expected target actual
  a=$(arch) || return 1
  case $a in
    x86_64) expected=$HYTR_TTC_HASH_X86_64;;
    aarch64) expected=$HYTR_TTC_HASH_AARCH64;;
    *) return 1;;
  esac
  target=$(hytr_client_path) || return 1
  [[ $expected =~ ^[a-f0-9]{64}$ && -f $target && ! -L $target && -x $target ]] || return 1
  actual=$(sha256sum "$target") || return 1
  [[ ${actual%% *} == "$expected" ]] || { err "Клиент HYTR не соответствует утверждённому компоненту"; return 1; }
  local loaded command
  # A genuinely absent unit can return not-found with a nonzero status.
  loaded=$(systemctl show trusttunnel-client.service -p LoadState --value 2>/dev/null) || [[ $loaded == not-found ]] || return 1
  case $loaded in
    loaded)
      command=$(systemctl show trusttunnel-client.service -p ExecStart --value) || return 1
      python3 -c 'import re,sys; sys.exit(re.findall(r"(?:\{|;)\s*path=([^;]+?)\s*;",sys.stdin.read()) != [sys.argv[1]])' "$target" <<<"$command" ||
        { err "Требуется миграция клиента через hytr components"; return 1; } ;;
    not-found) [[ ! -e /etc/systemd/system/trusttunnel-client.service && ! -L /etc/systemd/system/trusttunnel-client.service ]] || return 1 ;;
    *) return 1 ;;
  esac
}

hytr_link_prepare() {
  local action=$1 mode= obfs= ip= outer_port= tt_port= code= r family= a meta HYTR_LINK_PREPARED=0
  [[ $EUID == 0 ]] || die "Нужны права root"
  hytr_install_start
  [[ ! -e $CONF && ! -e $HYTR_LINK && ! -e /etc/rp && ! -e /usr/local/sbin/rp && ! -e /usr/local/sbin/hytr && ! -e /usr/local/sbin/hyt && ! -e /usr/local/sbin/tt && ! -e /usr/local/sbin/tt-hy2 && ! -e /usr/local/sbin/tt-ovpn && ! -e /etc/sing-box/config.json && ! -e $TT_DIR && ! -e $TTC_DIR ]] || die "Требуется чистый VPS (Teleport допускается)"
  [[ -d /run/systemd/system ]] || die "Требуется systemd"
  exec 8>/run/hytr-link-setup.lock
  flock -n 8 || die "Настройка уже выполняется"
  exec 9>/run/hytr.lock
  flock -w 120 9 || die "HYTR занят"
  [[ ! -e $CONF && ! -e $HYTR_LINK ]] || die "Установка уже существует"
  os_detect
  [[ -n $PM ]] || die "Нужен apt или dnf"
  install -d -m 700 "$ETC" && install -d -m 755 "$STATE" && touch "$LOG" && chmod 600 "$LOG" || die "Каталоги"
  section "Подготовка системы" "Проверка базовых зависимостей."
  pkg_install python3 ca-certificates curl util-linux || die "Базовые зависимости"
  hytr_ipv6_report
  if [[ $action == join ]]; then
    section "Сопряжение серверов" "Введите код H2-... (IPv4) или H6-... (IPv6), полученный на первом VPS. Это не ключ TrustTunnel."
    hytr_read_masked code "Код сопряжения (H2-/H6-...): " 65536 || return 1
    ip=$(printf '%s' "$code" | python3 -c "$(hytr_link_python)" inspect-ip) || die "Неверный код"
    if [[ $ip == *:* ]]; then
      hytr_ipv6_source "$ip" >/dev/null || die "Нет пригодного IPv6-маршрута к первому VPS; код не применён"
      ok "IPv6-маршрут к первому VPS найден (UDP-связность ещё не проверена)"
    fi
    ok "Код сопряжения принят"
    outer_port=0
  else
    mode=$action
    hytr_install_intro "$mode" "$(if [[ $mode == reverse-hy2 ]]; then echo "VPS-1 — подготовка транспорта"; else echo "VPS-2 — подготовка транспорта"; fi)"
    HYTR_INTRO_SHOWN=1
    section "Параметры межсерверного транспорта"
    choose obfs "Межсерверная обфускация" none "salamander|Salamander|" "none|Без обфускации|" "gecko|Gecko (экспериментальный)|Требуется совместимый Hysteria2 на обоих VPS"
    if a=$(hytr_ipv6_source); then
      choose family "Семейство IP межсерверного транспорта" ipv4 "ipv4|IPv4|Совместимый режим" "ipv6|IPv6|Оба VPS должны поддерживать IPv6"
    else family=ipv4; note "IPv6 недоступен: межсерверный транспорт IPv4"; fi
    if [[ $family == ipv6 ]]; then
      ask ip "Публичный IPv6 этого VPS" "$a" "" "Глобальный IPv6, назначенный интерфейсу" hytr_ipv6_routed
      hytr_ipv6_routed "$ip" || die "IPv6-адрес или маршрут недоступен"
    else ask ip "Публичный IPv4 этого VPS" "$(public_ip)" '^[0-9.]+$' "IPv4"; fi
    ask outer_port "UDP-порт межсерверного транспорта" "$(hytr_default_outer_port "$mode")" "" "Порт занят или недопустим; выберите свободный UDP/443 либо 1024–65535, кроме внутренних портов HYTR" hytr_outer_port_available
    outer_port=$((10#$outer_port))
    if [[ $outer_port == 443 && -f /var/lib/tp-gateway/managed ]]; then
      note "Traefik: TCP/443; межсерверный транспорт: UDP/443. Пользовательский вход использует другой свободный UDP-порт."
    fi
    ask tt_port "Порт TrustTunnel на VPS-2 (TCP + UDP)" 8443 "" "Свободный порт, кроме 22/80/443/8008/1987/51820/51821 и порта транспорта" hytr_inner_port
    tt_port=$((10#$tt_port))
  fi
  section "Подготовка компонентов транспорта"
  note "Проверка и установка компонентов транспорта..."
  HYTR_PKG_QUIET=1 hytr_link_pkgs || die "Системные пакеты HYTR не установлены"
  ok "Системные пакеты транспорта готовы"
  hytr_link_preflight "$outer_port" || die "Конфликт портов, сети 10.77.0.0/30 или существующего WG"
  if [[ $action == join ]]; then
    printf '%s' "$code" | python3 -c "$(hytr_link_python)" join || die "Не удалось создать конфигурацию"
    unset code
  else
    python3 -c "$(hytr_link_python)" listen "$mode" "$obfs" "$ip" "$outer_port" "$tt_port" || die "Не удалось создать конфигурацию"
  fi
  meta=$(hytr_link_get role mode tt_port) || die "Метаданные"
  read -r r mode tt_port <<<"$meta"
  if [[ $action == join ]]; then
    hytr_install_intro "$mode" "$(if [[ $r == server ]]; then echo "VPS-2 — второй сервер"; else echo "VPS-1 — второй сервер"; fi)"
    HYTR_INTRO_SHOWN=1
  fi
  if [[ ! ${BASH_SOURCE[0]} -ef $BIN ]]; then install -m 755 "${BASH_SOURCE[0]}" "$BIN.new" && mv -f "$BIN.new" "$BIN" || die "Установка команды"; fi
  conf_set EDITION hytr ROLE "$r" LINK_SCHEMA 2 LINK_MODE "$mode" LINK_TT_PORT "$tt_port" || die "Сохранение параметров"
  hytr_components_bootstrap || die "Утверждённые компоненты не установлены; повторите hytr install"
  section "Запуск межсерверного транспорта"
  hytr_link_apply >>"$LOG" 2>&1 || die "Транспорт не запущен. Для повторной попытки: hytr install"
  HYTR_LINK_PREPARED=1
  hytr_event OK "Службы транспорта запущены"
  ok "Службы транспорта запущены; сквозная связь ещё не подтверждена."
  if [[ $action != join ]]; then hytr_code; note "На втором VPS выберите пункт 4 или выполните bash hytr.sh join"; fi
  exec 9>&-
  exec 8>&-
  if [[ $r == server || $action == join ]]; then
    hytr_manage install "$r"
  else
    hytr_install_memo pairing
  fi
}
main() {
  local c cmd=${1:-}
  case $cmd in version|--version|help|--help|-h) hytr_manage "$@"; return;; esac
  conf_load
  if [[ $(cf EDITION) == hytr ]]; then
    if [[ $cmd == egress-load ]]; then
      [[ $EUID == 0 && $(role) == server ]] || return 1
      hytr_egress_load "${2:-}"; return
    fi
    if hytr_is_link && [[ $(cf LINK_SCHEMA) != 2 ]]; then die "Старая alpha.1 несовместима с новой схемой; требуется чистая установка обоих VPS."; fi
    if [[ $cmd == ingress ]]; then
      [[ $EUID == 0 && $(role) == gateway ]] || die "Нужны root и роль шлюза"
      exec 9>/run/hytr.lock; flock -w 120 9 || die "HYTR занят"
      conf_load
      if [[ ${2:-status} != status ]]; then
        hytr_components_recover || return 1
        systemctl is-active --quiet sing-box || die "Сначала hytr enable"
        py_install || return 1
      fi
      hytr_ingress_cmd "${2:-status}" "${3:-}"; return
    fi
    if [[ $cmd == perf ]]; then
      [[ $EUID == 0 ]] || die "Нужны права root"
      hytr_perf; return
    fi
    if [[ $cmd == ru && ${2:-} == explain ]]; then
      [[ $EUID == 0 && $(role) == gateway ]] || die "Нужны root и роль шлюза"
      exec 9>/run/hytr.lock; flock -w 120 9 || die "HYTR занят"
      conf_load
      hytr_ru_explain "${3:-}"; return
    fi
    if [[ $cmd == tune-tcp ]]; then
      [[ $EUID == 0 && $(role) == server ]] || return 1
      hytr_tcp_tune; return
    fi
    if [[ $cmd == transport && ${2:-} == mtu ]]; then
      [[ $EUID == 0 ]] && hytr_is_link || die "Нужны root и межсерверный режим"
      exec 9>/run/hytr.lock; flock -w 120 9 || die "HYTR занят"
      conf_load
      hytr_components_recover || return 1
      hytr_link_mtu "${3:-}"; return
    fi
    if [[ $cmd == ping || $cmd == tcp ]]; then
      [[ $EUID == 0 ]] || die "Нужны права root"
      if [[ $cmd == ping && ${2:-status} == status ]]; then hytr_ping_status; return; fi
      exec 9>/run/hytr.lock
      flock -w 120 9 || die "HYTR занят"
      conf_load
      if [[ $cmd == ping ]]; then hytr_ping_set "${2:-}" "${3:-}"; else hytr_tcp_mode "${2:-}"; fi
      return
    fi
    if [[ $cmd == tune-udp ]]; then
      [[ $EUID == 0 ]] || die "Нужны права root"
      hytr_is_link || die "Настройка UDP-буферов предназначена для межсерверного Hysteria2"
      if [[ $(cf HYTR_UDP_TUNE 1) == 0 ]]; then note "Автоматическая настройка UDP отключена"; return 0; fi
      hytr_udp_buffers; return
    fi
    hytr_manage "$@"; return
  fi
  if [[ -e $CONF || -e /usr/local/sbin/hyt || -e /etc/rp || -e /usr/local/sbin/rp || -e $HYTR_LINK ]]; then die "Обнаружена существующая установка. HYTR требует отдельный VPS."; fi
  if [[ $cmd == join ]]; then
    [[ -t 0 ]] || die "Pairing requires a terminal"
    hytr_link_prepare join; return
  fi
  if [[ $cmd == install || ( -z $cmd && -t 0 && -t 1 ) ]]; then
    [[ $EUID == 0 ]] || die "Нужны права root"
    if [[ -t 0 && -z ${2:-} ]]; then
      hytr_initial_menu
      mpick c
      case $c in
        1|"") hytr_manage install;;
        2) hytr_link_prepare reverse-hy2;;
        3) hytr_link_prepare direct-hy2;;
        4) hytr_link_prepare join;;
        0|q|Q) return 0;;
        *) err "Invalid choice"; return 1;;
      esac
    else hytr_manage "$@"; fi
  else hytr_manage "$@"; fi
}

hytr_link_python() {
  cat <<'HYTR_LINK_PY_EOF'
#!/usr/bin/env python3
"""HYTR v2 pairing and private transport, no application-proxy replacement."""
import base64, hashlib, hmac, ipaddress, json, os, pathlib, re, secrets, socket, struct, subprocess, sys, uuid
D = pathlib.Path("/etc/hytr-link")
NET = ipaddress.IPv4Network("10.77.0.0/30")
GW, EXIT = "10.77.0.1", "10.77.0.2"
PORT, WG, FWD = 19080, 51821, 51820
PRIVATE = ["0.0.0.0/8","10.0.0.0/8","100.64.0.0/10","127.0.0.0/8","169.254.0.0/16","172.16.0.0/12","192.0.0.0/24","192.168.0.0/16","198.18.0.0/15","224.0.0.0/4","240.0.0.0/4"]

def address(s):
    a=ipaddress.ip_address(s)
    if not a.is_global or a.is_multicast or (a.version==6 and (a.scope_id is not None or a not in ipaddress.IPv6Network("2000::/3"))):
        raise ValueError("A public unicast IP address is required")
    return a

def socket_address(ip,port):
    a=address(ip)
    return f"[{a}]:{port}" if a.version==6 else f"{a}:{port}"

# Read-only checks; never turn IPv6 on, change interfaces or install routes.
PROBE6="2606:4700:4700::1111"
def ip_json(*args):
    return json.loads(subprocess.check_output(["ip","-j",*args],stderr=subprocess.DEVNULL,text=True,timeout=4))

def local6(value):
    a=address(value)
    if a.version!=6: raise ValueError("Expected IPv6")
    if pathlib.Path("/proc/sys/net/ipv6/conf/all/disable_ipv6").read_text().strip()!="0":
        raise ValueError("IPv6 disabled")
    for iface in ip_json("-6","address","show","scope","global"):
        if "UP" not in iface.get("flags",[]): continue
        for item in iface.get("addr_info",[]):
            if item.get("family")!="inet6" or item.get("scope")!="global": continue
            if any(item.get(k) or k in item.get("flags",[]) for k in ("tentative","dadfailed","deprecated")): continue
            if item.get("preferred_life_time")==0: continue
            if ipaddress.IPv6Address(item["local"])==a:
                dev=iface["ifname"]
                if pathlib.Path("/proc/sys/net/ipv6/conf",dev,"disable_ipv6").read_text().strip()=="0":
                    return dev
    raise ValueError("IPv6 address is not usable on a local interface")

def source6(target=PROBE6):
    a=address(target)
    if a.version!=6: raise ValueError("Expected IPv6 destination")
    routes=ip_json("route","get",str(a))
    if len(routes)!=1: raise ValueError("No unique IPv6 route")
    r=routes[0]
    src=address(r.get("prefsrc") or r.get("src") or "")
    if src.version!=6 or local6(src)!=r.get("dev"): raise ValueError("No usable IPv6 source")
    return str(src)

def route6_from(value):
    a=address(value)
    dev=local6(a)
    routes=ip_json("route","get",PROBE6,"from",str(a))
    if len(routes)!=1 or routes[0].get("dev")!=dev: raise ValueError("No IPv6 route from selected address")
    return dev

def dns_addresses(host):
    """Query DNS directly, bypassing /etc/hosts; errors are not empty answers."""
    host = host.rstrip(".")
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host):
        raise ValueError("Invalid DNS name")
    result = set()
    for kind in ("A", "AAAA"):
        response = subprocess.check_output(
            ["dig", "+time=2", "+tries=1", "+nosearch", "+noall", "+comments",
             "+answer", host + ".", kind], text=True, timeout=5)
        status = re.search(r"\bstatus: ([A-Z]+),", response)
        if not status or status[1] not in ("NOERROR", "NXDOMAIN"):
            raise ValueError("DNS query failed: " + host)
        for line in response.splitlines():
            if line.startswith(";"):
                continue
            fields = line.split()
            if len(fields) == 5 and fields[2:4] == ["IN", kind]:
                addr = ipaddress.ip_address(fields[4])
                if addr.version == (4 if kind == "A" else 6):
                    result.add(str(addr))
    return result


def nss_addresses(host):
    result = set()
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            records = socket.getaddrinfo(host, None, family, socket.SOCK_STREAM)
        except socket.gaierror as e:
            if e.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -5)):
                continue
            raise ValueError(f"NSS query failed: {host}") from e
        for record in records:
            addr = ipaddress.ip_address(record[4][0])
            result.add(str(getattr(addr, "ipv4_mapped", None) or addr))
    return result


def print_dns_records(host, source):
    for addr in sorted((dns_addresses if source == "dns" else nss_addresses)(host)):
        print("AAAA" if ":" in addr else "A", addr)


def corrected_hosts(text, host, bad_addresses, short_alias):
    """Remove only conflicting tokens, never unrelated aliases or comments."""
    output = []
    for line in text.splitlines(keepends=True):
        body, sep, comment = line.partition("#")
        fields = body.split()
        if len(fields) < 2 or fields[0] not in bad_addresses:
            output.append(line)
            continue
        names = {name.lower().rstrip(".") for name in fields[1:]}
        if host not in names:
            output.append(line)
            continue
        aliases = {host}
        if short_alias:
            aliases.add(short_alias)
        remaining = [name for name in fields[1:] if name.lower().rstrip(".") not in aliases]
        if remaining:
            output.append(fields[0] + "\t" + " ".join(remaining) +
                          (" #" + comment if sep else "\n" if line.endswith("\n") else ""))
        elif sep:
            output.append("#" + comment)
    return "".join(output)


def repair_hosts(host, path=pathlib.Path("/etc/hosts")):
    """Only repair a proven wrong secondary local IPv4 on this node's own FQDN."""
    import tempfile
    host = host.lower().rstrip(".")
    hostname = socket.gethostname().lower().rstrip(".")
    if hostname != host and hostname != host.split(".")[0]:
        return
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Unsupported /etc/hosts file type; no changes made")
    original = path.read_bytes()
    text = original.decode("utf-8")
    # Avoid DNS calls when there is no relevant local IPv4 override.
    entries = set()
    for line in text.splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) >= 2 and host in {x.lower().rstrip(".") for x in fields[1:]}:
            try:
                addr = ipaddress.ip_address(fields[0])
            except ValueError:
                continue
            if addr.version == 4:
                entries.add(str(addr))
    if not entries:
        return
    routes = ip_json("-4", "route", "get", "1.1.1.1")
    if len(routes) != 1:
        return
    primary = routes[0].get("prefsrc") or routes[0].get("src")
    if not primary:
        return
    locals_ = {str(ipaddress.ip_address(a["local"]))
               for iface in ip_json("address", "show", "up")
               for a in iface.get("addr_info", []) if a.get("scope") == "global"}
    bad = (entries & locals_) - {primary}
    if not bad:
        return
    if "cloud-init" in text.lower():
        raise ValueError("/etc/hosts managed by cloud-init; no changes made")
    if path == pathlib.Path("/etc/hosts"):
        cloud = pathlib.Path("/etc/cloud")
        for cfg in [cloud / "cloud.cfg", *sorted((cloud / "cloud.cfg.d").glob("*.cfg"))]:
            if cfg.is_file() and re.search(r"(?mi)^\s*manage_etc_hosts\s*:\s*['\"]?(?:true|yes|on|localhost)\b", cfg.read_text(errors="replace")):
                raise ValueError("cloud-init manages hosts; no changes made")
    dns = dns_addresses(host)
    nss = nss_addresses(host)
    if {a for a in dns if ":" not in a} != {primary} or not dns <= locals_:
        raise ValueError("DNS does not unambiguously identify the primary local IP; hosts unchanged")
    if not (nss & bad):
        return
    if not nss - dns <= bad:
        raise ValueError("Additional NSS overrides; hosts unchanged")
    revised = corrected_hosts(text, host, bad, host.split(".")[0]).encode("utf-8")
    if revised == original:
        return
    # Copy metadata (including ACL/xattrs/SELinux) before modifying a temporary
    # file in the same directory. The old file is retained as a unique backup.
    backup_fd, backup_name = tempfile.mkstemp(prefix="hosts.hytr-backup-", dir=path.parent)
    os.close(backup_fd)
    stage_fd, stage_name = tempfile.mkstemp(prefix=".hosts.hytr-", dir=path.parent)
    os.close(stage_fd)
    backup, stage = pathlib.Path(backup_name), pathlib.Path(stage_name)
    applied = False
    try:
        for target in (backup, stage):
            subprocess.run(["cp", "--preserve=all", "--", str(path), str(target)], check=True)
        if path.read_bytes() != original or backup.read_bytes() != original:
            raise ValueError("/etc/hosts changed during inspection")
        with stage.open("wb") as stream:
            stream.write(revised)
            stream.flush()
            os.fsync(stream.fileno())
        if path.read_bytes() != original:
            raise ValueError("/etc/hosts changed during preparation")
        os.replace(stage, path)
        applied = True
        if nss_addresses(host) != dns:
            raise ValueError("NSS still differs from DNS after repair")
        print("Исправлен /etc/hosts: " + host + "; резервная копия: " + str(backup))
    except BaseException:
        if applied:
            if path.read_bytes() == revised:
                os.replace(backup, path)
            else:
                print("Concurrent hosts change; backup: " + str(backup), file=sys.stderr)
        raise
    finally:
        stage.unlink(missing_ok=True)
        if not applied:
            backup.unlink(missing_ok=True)


def infrastructure_addresses(domains, managed=pathlib.Path("/var/lib/tp-gateway/managed"),
                             consumers=pathlib.Path("/etc/traefik/consumers.d")):
    # All currently selected and saved service names, including TP's registered
    # certificate consumers, are infrastructure, not dedicated user egress.
    names = set(domains)
    if managed.is_file():
        host, site, _ = managed.read_text().split()
        names.update((host, site))
        for path in consumers.glob("*.json"):
            cfg = json.loads(path.read_text())
            names.add(cfg["domain"])
            names.update(cfg.get("sans", []))
    reserved = set()
    for host in sorted(name for name in names if name and name != "-"):
        found = dns_addresses(host) | nss_addresses(host)
        if not found:
            raise ValueError(f"No A/AAAA for infrastructure domain: {host}")
        reserved.update(found)
    return reserved

def egress_addresses(admin, domains=()):
    probes = {4: "1.1.1.1", 6: PROBE6}

    def route(target, *args):
        try:
            return ip_json("route", "get", target, *args)[0]
        except (IndexError, subprocess.CalledProcessError):
            return {}

    defaults = {family: route(probe) for family, probe in probes.items()}
    reserved = {admin, *(r.get("prefsrc") or r.get("src") for r in defaults.values())}
    reserved.update(infrastructure_addresses(domains))
    if (D / "meta.json").is_file():
        link = json.loads((D / "meta.json").read_text())
        if link["listener"]:
            reserved.add(link["ip"])
        else:
            peer_route = route(link["ip"])
            reserved.add(peer_route.get("prefsrc") or peer_route.get("src"))

    for iface in ip_json("address", "show", "up"):
        if iface["ifname"] in ("lo", "wg-hytr"):
            continue
        for item in iface.get("addr_info", []):
            if item.get("scope") != "global":
                continue
            addr = ipaddress.ip_address(item["local"])
            if str(addr) in reserved or addr.is_multicast or addr.is_unspecified:
                continue
            if item.get("preferred_life_time") == 0 or any(
                item.get(flag) or flag in item.get("flags", [])
                for flag in ("tentative", "dadfailed", "deprecated", "temporary")
            ):
                continue
            # SNAT occurs after routing. A source-specific uplink needs its own
            # policy and cannot be selected by this rule.
            default = defaults[addr.version]
            specific = route(probes[addr.version], "from", str(addr))
            if default.get("dev") and all(
                default.get(key) == specific.get(key) for key in ("dev", "gateway")
            ):
                print(addr)

def encode(mode, obfs, ip, port, seed, pin, tt_port=8443):
    if mode not in ("direct-hy2","reverse-hy2") or obfs not in ("none","salamander","gecko"):
        raise ValueError("Invalid mode")
    if type(port) is not int or not (port == 443 or 1024<=port<=65535) or port in (1080,1987,4433,8008,18080,PORT,WG,FWD):
        raise ValueError("Invalid transport port")
    if type(tt_port) is not int or not 1<=tt_port<=65535 or tt_port in (22,80,443,8008,1987,WG,FWD,port): raise ValueError("Invalid TrustTunnel port")
    if len(seed)!=16 or len(pin)!=32: raise ValueError("Invalid key size")
    # Preserve byte-for-byte legacy none/Salamander tokens. Reserve 8/9 for Gecko;
    # old decoders reject these rather than silently downgrading the transport.
    flags=(8 if obfs=="gecko" else 4+2*(obfs=="salamander"))+(mode=="reverse-hy2")
    a=address(ip)
    raw=struct.pack(f"!B{4 if a.version==4 else 16}sH16s32sH",flags,a.packed,port,seed,pin,tt_port)
    # Detect accidental transcription errors; this is not authentication.
    raw+=hashlib.sha256(raw).digest()[:2]
    return ("H2-" if a.version==4 else "H6-")+base64.urlsafe_b64encode(raw).decode().rstrip("=")

def decode(token):
    if re.fullmatch(r"H2-[A-Za-z0-9_-]{79}",token): size=4
    elif re.fullmatch(r"H6-[A-Za-z0-9_-]{95}",token): size=16
    else: raise ValueError("Invalid pairing code")
    raw=base64.b64decode(token[3:]+"=",altchars=b"-_",validate=True)
    if len(raw)!=55+size or hashlib.sha256(raw[:-2]).digest()[:2]!=raw[-2:]:
        raise ValueError("Pairing code checksum mismatch")
    f,ip,p,seed,pin,tt_port=struct.unpack(f"!B{size}sH16s32sH",raw[:-2])
    if f not in range(4,10): raise ValueError("Unsupported code version")
    result=("reverse-hy2" if f&1 else "direct-hy2","gecko" if f&8 else ("salamander" if f&2 else "none"),str(ipaddress.ip_address(ip)),p,seed,pin,tt_port)
    if encode(*result)!=token: raise ValueError("Invalid pairing code")
    return result

def material(seed,label):
    return hmac.digest(seed,("hytr-v2/"+label).encode(),"sha256")

def key(seed,label):
    return base64.b64encode(material(seed,label)).decode()

def pub(k):
    return subprocess.check_output(["wg","pubkey"],input=k+"\n",text=True).strip()

def render(token,listener):
    mode,obfs,ip,port,seed,pin,tt_port=decode(token)
    role=("gateway" if mode=="reverse-hy2" else "server") if listener else ("server" if mode=="reverse-hy2" else "gateway")
    local,peer=(GW,EXIT) if role=="gateway" else (EXIT,GW)
    other="server" if role=="gateway" else "gateway"
    mykey,peerkey=key(seed,"wg/"+role),key(seed,"wg/"+other)
    wg=f"[Interface]\nAddress = {local}/30\nListenPort = {WG}\nPrivateKey = {mykey}\nMTU = 1120\nTable = off\n\n[Peer]\nPublicKey = {pub(peerkey)}\nPresharedKey = {key(seed,'wg/psk')}\nAllowedIPs = {peer}/32\n"
    auth=material(seed,"hy2/auth").hex()
    if listener:
        hy={"listen":socket_address(ip,port) if address(ip).version==6 else f"0.0.0.0:{port}","tls":{"cert":str(D/"cert.pem"),"key":str(D/"key.pem")},
            "auth":{"type":"password","password":auth},"disableUDP":False,"udpIdleTimeout":"120s",
            "acl":{"inline":[f"direct(127.0.0.1, udp/{WG})","reject(all)"]}}
    else:
        wg+=f"Endpoint = 127.0.0.1:{FWD}\nPersistentKeepalive = 25\n"
        hy={"server":socket_address(ip,port),"auth":auth,"tls":{"sni":"hytr.local","insecure":True,
            "pinSHA256":":".join(f"{b:02X}" for b in pin)},"transport":{"type":"udp"},
            "udpForwarding":[{"listen":f"127.0.0.1:{FWD}","remote":f"127.0.0.1:{WG}","timeout":"120s"}]}
    if obfs in ("salamander","gecko"): hy["obfs"]={"type":obfs,obfs:{"password":material(seed,"hy2/obfs").hex()}}
    guard=f"""table inet hytr_link
delete table inet hytr_link
table inet hytr_link {{
 chain input {{
  type filter hook input priority -10; policy accept;
  iifname != "lo" udp dport {{ {WG}, {FWD} }} drop
"""
    if role=="server":
        # Public TT traffic is not required in link mode. Preserve loopback health checks.
        guard+=f'''  iifname != {{ "lo", "wg-hytr" }} tcp dport {tt_port} drop
  iifname != {{ "lo", "wg-hytr" }} udp dport {tt_port} drop
  iifname "wg-hytr" ip saddr {peer} ip daddr {local} tcp dport {tt_port} accept
  iifname "wg-hytr" ip saddr {peer} ip daddr {local} udp dport {tt_port} accept
'''
    guard+=f'  iifname "wg-hytr" ip saddr {peer} ip daddr {local} ct state established,related accept\n'
    guard+='  iifname "wg-hytr" drop\n }\n chain forward {\n  type filter hook forward priority -10; policy accept;\n  iifname "wg-hytr" drop\n  oifname "wg-hytr" drop\n }\n}\n'
    return dict(schema=2,mode=mode,obfs=obfs,role=role,listener=listener,ip=ip,family=address(ip).version,port=port,tt_port=tt_port,local=local,peer=peer),wg,hy,guard

def write(p,s):
    p.write_text(s,encoding="utf-8")
    p.chmod(0o600)

def main():
    os.umask(0o077)
    action=sys.argv[1]
    if action=="source6": print(source6(sys.argv[2] if len(sys.argv)>2 else PROBE6));return
    if action=="local6": print(local6(sys.argv[2]));return
    if action=="route6-from": print(route6_from(sys.argv[2]));return
    if action=="dns-records": print_dns_records(sys.argv[3], sys.argv[2]);return
    if action=="repair-hosts": repair_hosts(sys.argv[2]);return
    if action=="egress-addresses": egress_addresses(sys.argv[2], sys.argv[3:]);return
    if action=="inspect-ip": print(decode(sys.stdin.read().strip())[2]);return
    if action=="inspect":
        v=decode(sys.stdin.read().strip())
        print(json.dumps({"mode":v[0],"obfs":v[1],"ip":v[2],"port":v[3],"tt_port":v[6]}));return
    if D.exists(): raise ValueError("Existing HYTR link state; refusing to overwrite")
    stage=pathlib.Path(str(D)+".new")
    stage.mkdir(mode=0o700)
    try:
        if action=="listen":
            mode,obfs,ip,port,tt_port=sys.argv[2:7]
            subprocess.run(["openssl","req","-new","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
              "-nodes","-days","1825","-subj","/CN=hytr.local","-addext","subjectAltName=DNS:hytr.local",
              "-keyout",str(stage/"key.pem"),"-out",str(stage/"cert.pem")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            der=subprocess.check_output(["openssl","x509","-in",str(stage/"cert.pem"),"-outform","DER"])
            token=encode(mode,obfs,ip,int(port),secrets.token_bytes(16),hashlib.sha256(der).digest(),int(tt_port))
            listener=True
        elif action=="join":
            token=sys.stdin.read().strip();decode(token);listener=False
        else: raise ValueError("Invalid operation")
        meta,wg,hy,guard=render(token,listener)
        write(stage/"meta.json",json.dumps(meta))
        write(stage/"wg.conf",wg)
        write(stage/"hysteria.json",json.dumps(hy,indent=2))
        write(stage/"guard.nft",guard)
        if listener: write(stage/"code",token+"\n")
        stage.rename(D)
    except BaseException:
        import shutil
        shutil.rmtree(stage,ignore_errors=True)
        raise

if __name__=="__main__":
    try: main()
    except (ValueError,OSError,subprocess.CalledProcessError,subprocess.TimeoutExpired,KeyError) as e:
        print("HYTR link error:",type(e).__name__,file=sys.stderr);sys.exit(1)
HYTR_LINK_PY_EOF
}

# shellcheck shell=bash
# D1 read-only entry point: use embedded code, never install a helper or touch
# current service/configuration state. Caller holds the existing global lock.
hytr_components_inspect() {
  local action=$1 component=${2:-}
  local -a args=("$action" "$(role)" "$(cf LINK_MODE direct-tt)")
  [[ -z $component ]] || args+=("$component")
  python3 -I - "${args[@]}" <<<"$(hytr_component_python)"
}

# Common public and internal mutation bridge. Caller holds the global lock.
hytr_components_update() {
  local name=${1:-}
  local -a args=("_transaction-update" "$(role)" "$(cf LINK_MODE direct-tt)")
  [[ -z $name ]] || args+=("$name")
  python3 -I - "${args[@]}" <<<"$(hytr_component_python)"
}

hytr_components_rollback() {
  python3 -I - _transaction-rollback "$(role)" "$(cf LINK_MODE direct-tt)" <<<"$(hytr_component_python)"
}
hytr_components_usage() {
  printf '%s\n' 'hytr components [update [NAME]|rollback|status [NAME]|check [NAME]|verify [NAME]]' \
    'Без параметров — обновление полного совместимого набора из утверждённого реестра.' \
    'rollback — только разрешённое предыдущее поколение; аварийное восстановление выполняется автоматически при следующей операции.'
}

# Initial install/resume only, after the protected HYTR role is established.
# The same durable manager owns all bytes; it never creates/starts units.
hytr_components_bootstrap() {
  python3 -I - _transaction-bootstrap "$(role)" "$(cf LINK_MODE direct-tt)" <<<"$(hytr_component_python)"
}

# A failed apply must not make an older installer overwrite pending component
# recovery evidence. Nonzero (pending or unreadable) is always fail-closed.
hytr_components_pending() {
  python3 -I - _transaction-pending "$(role)" "$(cf LINK_MODE direct-tt)" <<<"$(hytr_component_python)"
}

# Called under the same global lock before service/config mutation. Ordinary
# read-only commands and service guards must not acquire/recover recursively.
hytr_components_recover() {
  [[ -e $STATE/component-transactions || -L $STATE/component-transactions ]] || return 0
  python3 -I - _transaction-recover "$(role)" "$(cf LINK_MODE direct-tt)" <<<"$(hytr_component_python)"
}

hytr_component_python() {
  cat <<'HYTR_COMPONENT_PY_EOF'
#!/usr/bin/env python3
"""Common component authentication and preparation, compatible with Python 3.9.

No installation into system paths or service management.
"""
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
PLATFORMS = ("linux-x86_64", "linux-aarch64")
ALIASES = {"x86_64": PLATFORMS[0], "amd64": PLATFORMS[0], PLATFORMS[0]: PLATFORMS[0],
           "aarch64": PLATFORMS[1], "arm64": PLATFORMS[1], PLATFORMS[1]: PLATFORMS[1]}
MODES = ["direct-tt", "direct-hy2", "reverse-hy2"]
LINK = MODES[1:]
ROLE_MODES = {"sing-box": {"gateway": MODES}, "trusttunnel-server": {"server": MODES},
              "trusttunnel-client": {"gateway": ["direct-tt"]},
              "hytr-client": {"gateway": LINK}, "hysteria2": {"gateway": LINK, "server": LINK}}
FIELDS = {"kind", "version", "source_repo", "source_commit", "release_repo", "tag",
          "format", "binary", "runtime_version", "version_arg", "verification",
          "role_modes", "evidence", "assets"}
PATCH_FIELDS = {"release_commit", "recipe", "source_inputs", "toolchain", "rebuild_status", "support_assets"}
GPG_FIELDS = {"gpg_fingerprint", "gpg_key"}
ADGUARD_FPR = "28645AC9776EC4C00BCE2AFC0FE641E7235E2EC6"
ADGUARD_KEY = "src/keys/adguard-trusttunnel.asc"
MAX_ASSET = 512 * 1024 * 1024
MAX_ARCHIVE_TOTAL = 1024 * 1024 * 1024


class RegistryError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise RegistryError(message)


def pattern(value, regex):
    return isinstance(value, str) and re.fullmatch(regex, value) is not None


def fields(obj, expected, label):
    require(isinstance(obj, dict) and set(obj) == expected, f"{label}: missing or unknown fields")


def token(value):
    return pattern(value, r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,199}") and value not in (".", "..")


def sha(value):
    return pattern(value, r"[0-9a-f]{64}")


def commit(value):
    return pattern(value, r"[0-9a-f]{40}")


def github_url(value):
    return pattern(value, r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_./%+-]+")


def asset_url(component, name):
    return ("https://github.com/" + component["release_repo"] + "/releases/download/"
            + quote(component["tag"], safe="") + "/" + quote(name, safe=""))


def validate(data):
    fields(data, {"schema", "baseline", "platforms", "components"}, "registry")
    require(type(data["schema"]) is int and data["schema"] == 1, "unsupported schema")
    require(pattern(data["baseline"], r"[0-9]+\.[0-9]+\.[0-9]+"), "invalid baseline")
    require(data["platforms"] == list(PLATFORMS), "unsupported platform set")
    fields(data["components"], set(ROLE_MODES), "components")
    for name, c in data["components"].items():
        require(isinstance(c, dict), f"{name}: not a table")
        kind = c.get("kind")
        require(kind in ("official", "patched"), f"{name}: unknown kind")
        if name == "hytr-client":
            require(kind == "patched", "HYTR client must not silently become official")
        elif name != "hysteria2":
            require(kind == "official", f"{name}: expected official")
        signed = name in ("trusttunnel-server", "trusttunnel-client")
        expected = FIELDS | (PATCH_FIELDS if kind == "patched" else set()) | (GPG_FIELDS if signed else set())
        fields(c, expected, name)
        require(c["verification"] == ("sha256+gpg" if signed else "sha256"), f"{name}: verification policy")
        if signed:
            require(c["gpg_fingerprint"] == ADGUARD_FPR and c["gpg_key"] == ADGUARD_KEY,
                    f"{name}: unexpected signing key")
        require(c["role_modes"] == ROLE_MODES[name], f"{name}: incompatible roles or modes")
        for key in ("source_repo", "release_repo"):
            require(pattern(c[key], r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"), f"{name}: invalid {key}")
        require(commit(c["source_commit"]), f"{name}: unpinned source")
        require(pattern(c["version"], r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?"), f"{name}: version")
        require(pattern(c["runtime_version"], r"[0-9]+\.[0-9]+\.[0-9]+"), f"{name}: runtime version")
        require(pattern(c["tag"], r"[A-Za-z0-9_.+-]+(?:/[A-Za-z0-9_.+-]+)?"), f"{name}: tag")
        require(all(p not in (".", "..") for p in c["tag"].split("/")), f"{name}: unsafe tag")
        require(token(c["binary"]) and c["version_arg"] in ("--version", "version"), f"{name}: binary/command")
        require(c["format"] in ("binary", "tar.gz"), f"{name}: format")
        require(not signed or c["format"] == "tar.gz", f"{name}: signature archive required")
        require(github_url(c["evidence"]), f"{name}: missing evidence")
        if kind == "official":
            require(c["source_repo"] == c["release_repo"], f"{name}: official release source mismatch")
        else:
            require(c["release_repo"] == "fLex0id/HyTr" and commit(c["release_commit"]), f"{name}: release provenance")
            require(github_url(c["recipe"]), f"{name}: missing recipe")
            for key in ("source_inputs", "toolchain"):
                require(isinstance(c[key], list) and c[key] and all(isinstance(v, str) and v for v in c[key]),
                        f"{name}: incomplete {key}")
            require(c["rebuild_status"] in ("blocked-unlocked-toolchain", "verified"), f"{name}: rebuild status")
            require(isinstance(c["support_assets"], dict) and "LICENSE" in c["support_assets"]
                    and all(token(k) and sha(v) for k, v in c["support_assets"].items()), f"{name}: support assets")
        fields(c["assets"], set(PLATFORMS), f"{name} assets")
        for platform, a in c["assets"].items():
            fields(a, {"name", "sha256"}, f"{name} {platform}")
            require(token(a["name"]) and sha(a["sha256"]), f"{name} {platform}: asset or digest")
            require(a["name"].endswith(".tar.gz") == (c["format"] == "tar.gz"), f"{name}: archive mismatch")
    return data


def derive(data):
    """Derive exact URL for each artifact; no API discovery, no latest."""
    data = copy.deepcopy(validate(data))
    for c in data["components"].values():
        for a in c["assets"].values():
            a["url"] = asset_url(c, a["name"])
    return data


def canonical(data):
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def parse_lock(raw):
    obj = json.loads(raw)
    plain = copy.deepcopy(obj)
    require(isinstance(plain, dict) and isinstance(plain.get("components"), dict), "invalid lock object")
    for c in plain["components"].values():
        require(isinstance(c, dict) and isinstance(c.get("assets"), dict), "invalid lock component")
        for a in c["assets"].values():
            require(isinstance(a, dict), "invalid lock asset")
            a.pop("url", None)
    expected = derive(plain)
    require(raw == canonical(expected), "lock is not canonical or contains an unapproved URL")
    return expected


def read_lock(path):
    return parse_lock(path.read_text(encoding="utf-8"))


def platform_of(arch):
    require(arch in ALIASES, f"unsupported architecture: {arch}")
    return ALIASES[arch]


def resolve(lock, name, arch):
    require(name in lock["components"], f"unknown component: {name}")
    c = lock["components"][name]
    return c, c["assets"][platform_of(arch)]


def identity(lock, name, arch):
    """Approved asset reuse identity, NOT a claim of a reproducible historical build."""
    c, a = resolve(lock, name, arch)
    common = {k: v for k, v in c.items() if k != "assets"}
    payload = {"schema": lock["schema"], "name": name, "platform": platform_of(arch),
               "component": common, "asset": a}
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def changed(old, new):
    return [{"component": name, "platform": arch}
            for name in sorted(ROLE_MODES) for arch in PLATFORMS
            if identity(old, name, arch) != identity(new, name, arch)]


def digest(path):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size <= MAX_ASSET, f"unsafe or oversized file: {path}")
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify(path, expected):
    require(sha(expected) and digest(path) == expected, f"SHA256 mismatch: {path}")


def download(url, output):
    subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                    "--retry", "3", "--retry-all-errors", "--connect-timeout", "15",
                    "--max-time", "180", "--max-filesize", str(MAX_ASSET), "-o", str(output), url],
                   check=True, timeout=220)


def acquire(url, expected, destination, cache=None, downloader=download):
    """Always verify cache and download before exposing an artifact; fail on bad cache."""
    require(not destination.exists() and not destination.is_symlink(), "destination exists")
    cached = None
    if cache is not None:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(not cache.is_symlink() and cache.is_dir(), "unsafe cache directory")
        cached = cache / expected
        if cached.exists() or cached.is_symlink():
            verify(cached, expected)
            with tempfile.TemporaryDirectory(prefix=".component-", dir=destination.parent) as work:
                candidate = Path(work) / "cached"
                shutil.copyfile(cached, candidate)
                verify(candidate, expected)
                os.replace(candidate, destination)
            return
    with tempfile.TemporaryDirectory(prefix=".component-", dir=destination.parent) as work:
        candidate = Path(work) / "download"
        downloader(url, candidate)
        verify(candidate, expected)
        if cached is not None:
            # Write a complete verified regular file, never follow an existing destination.
            with tempfile.NamedTemporaryFile(prefix=".cache-", dir=cache, delete=False) as tmp:
                temporary = Path(tmp.name)
            try:
                shutil.copyfile(candidate, temporary)
                verify(temporary, expected)
                try:
                    os.link(temporary, cached)
                except FileExistsError:
                    verify(cached, expected)
            finally:
                temporary.unlink(missing_ok=True)
        os.replace(candidate, destination)


def extract_selected(archive, directory, names):
    """Extract only the selected regular files; never use tar.extract/extractall."""
    require(len(names) == len(set(names)) and all(token(n) for n in names), "bad extraction selection")
    seen, extracted = set(), set()
    total = 0
    with tarfile.open(archive, "r:gz") as tar:
        for index, member in enumerate(tar):
            require(index < 4096, "too many archive members")
            p = PurePosixPath(member.name)
            require(not p.is_absolute() and ".." not in p.parts and "\\" not in member.name,
                    f"unsafe archive member: {member.name}")
            normalized = str(p)
            require(normalized not in seen, f"duplicate archive path: {normalized}")
            seen.add(normalized)
            require(member.isfile() or member.isdir(), f"unsupported archive member: {member.name}")
            if member.isdir():
                continue
            total += member.size
            require(0 <= member.size <= MAX_ASSET and total <= MAX_ARCHIVE_TOTAL, "archive size limit")
            if p.name not in names:
                continue
            require(p.name not in extracted, f"ambiguous selected member: {p.name}")
            src = tar.extractfile(member)
            require(src is not None, f"missing member bytes: {p.name}")
            with src, (directory / p.name).open("xb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            require((directory / p.name).stat().st_size == member.size, "truncated archive member")
            extracted.add(p.name)
    require(extracted == set(names), "missing required archive members")


def verify_signature(binary, key, fingerprint):
    with tempfile.TemporaryDirectory(prefix="hytr-gpg-") as work:
        gpg = ["gpg", "--homedir", work, "--batch", "--no-tty", "--no-auto-key-retrieve"]
        subprocess.run(gpg + ["--import", str(key)], check=True, capture_output=True, timeout=30)
        listing = subprocess.check_output(gpg + ["--with-colons", "--fingerprint", "--list-keys"], text=True, timeout=30)
        primary, waiting = [], False
        for line in listing.splitlines():
            parts = line.split(":")
            if parts[0] == "pub":
                waiting = True
            elif parts[0] == "fpr" and waiting:
                primary.append(parts[9])
                waiting = False
        require(primary == [fingerprint], "unexpected GPG primary key")
        result = subprocess.run(gpg + ["--status-fd", "1", "--verify", str(binary) + ".sig", str(binary)],
                                check=True, capture_output=True, text=True, timeout=30)
        valid = [line.split()[2:] for line in result.stdout.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
        require(len(valid) == 1 and fingerprint in (valid[0][0], valid[0][-1]), "unexpected GPG signer")


def smoke(binary, c):
    result = subprocess.run([str(binary.resolve()), c["version_arg"]], check=True,
                            capture_output=True, text=True, errors="replace", timeout=20)
    output = result.stdout + result.stderr
    require(re.search(r"(?<![0-9.])" + re.escape(c["runtime_version"]) + r"(?![0-9.])", output),
            f"unexpected runtime version for {c['binary']}")
    return output


def prepare(lock, name, arch, output, cache=None, native=False, support=False, root=ROOT, downloader=download):
    c, a = resolve(lock, name, arch)
    output = output.absolute()
    require(not output.exists() and not output.is_symlink(), f"output exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=output.parent) as work:
        work = Path(work)
        stage = work / "prepared"
        stage.mkdir(mode=0o700)
        asset = work / a["name"]
        # Reuse only within the identity of this approved recipe/platform/asset.
        component_cache = cache / identity(lock, name, arch) if cache is not None else None
        acquire(a["url"], a["sha256"], asset, component_cache, downloader)
        binary = stage / c["binary"]
        if c["format"] == "binary":
            shutil.copyfile(asset, binary)
        else:
            names = [c["binary"]]
            if c["verification"] == "sha256+gpg":
                names.append(c["binary"] + ".sig")
            extract_selected(asset, stage, names)
        if c["verification"] == "sha256+gpg":
            verify_signature(binary, root / c["gpg_key"], c["gpg_fingerprint"])
        binary.chmod(0o755)
        if support:
            for filename, checksum in c.get("support_assets", {}).items():
                acquire(asset_url(c, filename), checksum, stage / filename, component_cache, downloader)
        if native:
            print(smoke(binary, c).strip())
        # No partial directory is exposed on failure.
        os.rename(stage, output)
    return output / c["binary"]



EMBEDDED_LOCK = 'ewogICJiYXNlbGluZSI6ICIwLjMuNiIsCiAgImNvbXBvbmVudHMiOiB7CiAgICAiaHlzdGVyaWEyIjogewogICAgICAiYXNzZXRzIjogewogICAgICAgICJsaW51eC1hYXJjaDY0IjogewogICAgICAgICAgIm5hbWUiOiAiaHlzdGVyaWEtcTIwNDgtYXJtNjQiLAogICAgICAgICAgInNoYTI1NiI6ICJjNDg0YjY4MmYzYjFjYzg4MjQxYjMwMjQ3YWRlNDAyNmE1NDMxY2Y2ZjVkNDY0NGQ3Y2MzMjAwZDZkMzZhMDQ1IiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9yZWxlYXNlcy9kb3dubG9hZC9oeXRyLWh5c3RlcmlhLXYyLjE0LjAtcTIwNDgtcjEvaHlzdGVyaWEtcTIwNDgtYXJtNjQiCiAgICAgICAgfSwKICAgICAgICAibGludXgteDg2XzY0IjogewogICAgICAgICAgIm5hbWUiOiAiaHlzdGVyaWEtcTIwNDgtYW1kNjQiLAogICAgICAgICAgInNoYTI1NiI6ICI4ZTUyNWUyM2VmNmVkYmI5NGEyODI1NzdmOWYwMDAyNWUwYjUyYzFkYWFkYmRiZjlkMjA3YmZhYThhY2IxMjhlIiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9yZWxlYXNlcy9kb3dubG9hZC9oeXRyLWh5c3RlcmlhLXYyLjE0LjAtcTIwNDgtcjEvaHlzdGVyaWEtcTIwNDgtYW1kNjQiCiAgICAgICAgfQogICAgICB9LAogICAgICAiYmluYXJ5IjogImh5dHItaHlzdGVyaWEiLAogICAgICAiZXZpZGVuY2UiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9hY3Rpb25zL3J1bnMvNDg4MTQ0MjU0NDIiLAogICAgICAiZm9ybWF0IjogImJpbmFyeSIsCiAgICAgICJraW5kIjogInBhdGNoZWQiLAogICAgICAicmVidWlsZF9zdGF0dXMiOiAiYmxvY2tlZC11bmxvY2tlZC10b29sY2hhaW4iLAogICAgICAicmVjaXBlIjogImh0dHBzOi8vZ2l0aHViLmNvbS9mTGV4MGlkL0h5VHIvYWN0aW9ucy9ydW5zLzQ4ODE0NDI1NDQyIiwKICAgICAgInJlbGVhc2VfY29tbWl0IjogIjYyOTAxZWU3NTc1NzEyOTYyY2NiY2NjNzZjYTIyNDAzMzAzOGRiOWMiLAogICAgICAicmVsZWFzZV9yZXBvIjogImZMZXgwaWQvSHlUciIsCiAgICAgICJyb2xlX21vZGVzIjogewogICAgICAgICJnYXRld2F5IjogWwogICAgICAgICAgImRpcmVjdC1oeTIiLAogICAgICAgICAgInJldmVyc2UtaHkyIgogICAgICAgIF0sCiAgICAgICAgInNlcnZlciI6IFsKICAgICAgICAgICJkaXJlY3QtaHkyIiwKICAgICAgICAgICJyZXZlcnNlLWh5MiIKICAgICAgICBdCiAgICAgIH0sCiAgICAgICJydW50aW1lX3ZlcnNpb24iOiAiMi4xNC4wIiwKICAgICAgInNvdXJjZV9jb21taXQiOiAiYzJiMTgxZTBiMGU3MmIwNzdlNGIwYjcyOTc3MzVhZjE0ZDFmOTkyOSIsCiAgICAgICJzb3VyY2VfaW5wdXRzIjogWwogICAgICAgICJhcGVybmV0L3F1aWMtZ29AMjg5NWYwMzkxMzdhNDA1YTM0Y2ZmYmNiMjc1MTBhZDMxNzE3ZDg5YSIsCiAgICAgICAgInYwLjY1LjEtMC4yMDI2MTEwOTAwNTAwMi0yODk1ZjAzOTEzN2EiLAogICAgICAgICJoMTp1Q0lsT0NiWFV0QmtGazQ3SHhJa1FpZUNrVit6S3Y1VkNEYXdMdGozUGtjPSIsCiAgICAgICAgImgxOko3VVpWT01GMk0xTGlFM2lpVVpXUHV5OFlDUEFjTEpPd1ZVUnJmSkN2YzA9IgogICAgICBdLAogICAgICAic291cmNlX3JlcG8iOiAiYXBlcm5ldC9oeXN0ZXJpYSIsCiAgICAgICJzdXBwb3J0X2Fzc2V0cyI6IHsKICAgICAgICAiTElDRU5TRSI6ICJiMjc5Y2ZkYWM0ZGI0YjA3N2YwNjYwYjVkODE1NmQ1MGE4YmM3YmQ0MTAwMzZkYzM1NjQ5OWFmNDNjNGU4NGY1IiwKICAgICAgICAiUVVJQy1MSUNFTlNFIjogIjc3ZDBiN2I1M2U4YWJiODRjZjRkZDNmOTk0NWE3ZmRmMjcwNDQyNDBkMmU4MDIzOTY2YTcyMWE5YTQ2ZmU5NmUiLAogICAgICAgICJxdWV1ZS5wYXRjaCI6ICJiMTY5YjVjNjVlZGEwYTZhZTJhOGYzZDhmYTQ4YmZiMjc4ZTQ3N2EyY2IxZTJmZmIwOTI5OWIwMGU0MjZhN2ExIiwKICAgICAgICAicXVpYy1tb2R1bGUuanNvbiI6ICI3ODQ2MmNlMTQ4YTZhOTU1MmY3ZTYwZGIwZGM0M2IwNjJlY2IxNzg4NzE2M2NjY2I5MDdmNjQyN2QxNzFlYjAxIiwKICAgICAgICAidXBzdHJlYW0tY29tbWl0LnR4dCI6ICJkNjIxYTMyZDM3MzczZTE3Y2JkNTAxZGE1MWI1Y2RlOWI1YTJjZTNhYTkxODk0OWNmNTA4YWE3ZGJkODIyOTJiIgogICAgICB9LAogICAgICAidGFnIjogImh5dHItaHlzdGVyaWEtdjIuMTQuMC1xMjA0OC1yMSIsCiAgICAgICJ0b29sY2hhaW4iOiBbCiAgICAgICAgIkdvIDEuMjYuMCAoYW1kNjQgYnVpbGQgbWV0YWRhdGEpIgogICAgICBdLAogICAgICAidmVyaWZpY2F0aW9uIjogInNoYTI1NiIsCiAgICAgICJ2ZXJzaW9uIjogIjIuMTQuMC1xMjA0OC1yMSIsCiAgICAgICJ2ZXJzaW9uX2FyZyI6ICJ2ZXJzaW9uIgogICAgfSwKICAgICJoeXRyLWNsaWVudCI6IHsKICAgICAgImFzc2V0cyI6IHsKICAgICAgICAibGludXgtYWFyY2g2NCI6IHsKICAgICAgICAgICJuYW1lIjogInRydXN0dHVubmVsX2NsaWVudC1oeXRyLTEuMy4wLXIyLWFhcmNoNjQiLAogICAgICAgICAgInNoYTI1NiI6ICIwNDI3NThkMjhlMTBhMTk0MzZlMTYxMzJjMTVjZDM1Nzk1ZWNmZjAwMTBhMDhkNDQ5ZDJhZDRjMGMyNDJmNWEwIiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9yZWxlYXNlcy9kb3dubG9hZC9oeXRyLWNsaWVudC12MS4zLjAtcjIvdHJ1c3R0dW5uZWxfY2xpZW50LWh5dHItMS4zLjAtcjItYWFyY2g2NCIKICAgICAgICB9LAogICAgICAgICJsaW51eC14ODZfNjQiOiB7CiAgICAgICAgICAibmFtZSI6ICJ0cnVzdHR1bm5lbF9jbGllbnQtaHl0ci0xLjMuMC1yMi14ODZfNjQiLAogICAgICAgICAgInNoYTI1NiI6ICI0OTBiOTIwOGRiZWUzZjE5M2NhN2Y2YjIwNDYzZWEwNzFhNTU1YzFkNWNkZmM2ODE4OWFkOGVhZTQwMzNhODI2IiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9yZWxlYXNlcy9kb3dubG9hZC9oeXRyLWNsaWVudC12MS4zLjAtcjIvdHJ1c3R0dW5uZWxfY2xpZW50LWh5dHItMS4zLjAtcjIteDg2XzY0IgogICAgICAgIH0KICAgICAgfSwKICAgICAgImJpbmFyeSI6ICJ0cnVzdHR1bm5lbF9jbGllbnQtaHl0ci0xLjMuMC1yMiIsCiAgICAgICJldmlkZW5jZSI6ICJodHRwczovL2dpdGh1Yi5jb20vZkxleDBpZC9IeVRyL2FjdGlvbnMvcnVucy80ODg0NDM4NzUyNSIsCiAgICAgICJmb3JtYXQiOiAiYmluYXJ5IiwKICAgICAgImtpbmQiOiAicGF0Y2hlZCIsCiAgICAgICJyZWJ1aWxkX3N0YXR1cyI6ICJibG9ja2VkLXVubG9ja2VkLXRvb2xjaGFpbiIsCiAgICAgICJyZWNpcGUiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9ibG9iLzhhZjlhZTI4YjAyYmI3NzJhOWE0MTE4ZDM4MWRjZjE0MjQwNWFmNzIvLmdpdGh1Yi93b3JrZmxvd3MvaHl0ci1hbHBoYS55bWwiLAogICAgICAicmVsZWFzZV9jb21taXQiOiAiOGFmOWFlMjhiMDJiYjc3MmE5YTQxMThkMzgxZGNmMTQyNDA1YWY3MiIsCiAgICAgICJyZWxlYXNlX3JlcG8iOiAiZkxleDBpZC9IeVRyIiwKICAgICAgInJvbGVfbW9kZXMiOiB7CiAgICAgICAgImdhdGV3YXkiOiBbCiAgICAgICAgICAiZGlyZWN0LWh5MiIsCiAgICAgICAgICAicmV2ZXJzZS1oeTIiCiAgICAgICAgXQogICAgICB9LAogICAgICAicnVudGltZV92ZXJzaW9uIjogIjEuMy4wIiwKICAgICAgInNvdXJjZV9jb21taXQiOiAiMjMyZjE1MWVhOTg2NDg0OWE0MjI2NjZmMWNlNzNkZGMxYmI0ZGUzYSIsCiAgICAgICJzb3VyY2VfaW5wdXRzIjogWwogICAgICAgICJBZGd1YXJkVGVhbS9OYXRpdmVMaWJzQ29tbW9uQDlkMDVhY2NiZTFmMjI3NjQzNTBmZDVkY2Q2NzI2MjQ0YmUwYjJiOTYiCiAgICAgIF0sCiAgICAgICJzb3VyY2VfcmVwbyI6ICJUcnVzdFR1bm5lbC9UcnVzdFR1bm5lbENsaWVudCIsCiAgICAgICJzdXBwb3J0X2Fzc2V0cyI6IHsKICAgICAgICAiTElDRU5TRSI6ICJjZDk5NGYyOWZhYmExMjhmYTk2M2NjYWIzNjRjZGVlMGI1MWNkYjM5OWY5ODQzMmM0YmI2YzdhNmQwMTdkM2RmIiwKICAgICAgICAibmV0d29ya19tb25pdG9yX3BhdGNoLnB5IjogImU2NWNlZjM3ZDdiMTUzMjYwYzE3MmY3MmIwOWJiZTkzNjE3Yjg3ZjdjMjAwNTlhY2FkMDYwYjAzNjNiMjc4NDQiLAogICAgICAgICJ0dGNsaWVudF9wYXRjaC5weSI6ICI1MzE3MTkzNmQ3Yjk5MjkyNTAxZDI1NGFmMmY4YTdhZTFjZWNhYWNkNWM1NGJiNzUyMDU1OTBiYWFmN2QwMjY5IgogICAgICB9LAogICAgICAidGFnIjogImh5dHItY2xpZW50LXYxLjMuMC1yMiIsCiAgICAgICJ0b29sY2hhaW4iOiBbCiAgICAgICAgIlB5dGhvbiAzLjEzIChoaXN0b3JpY2FsIHJlY2lwZSkiLAogICAgICAgICJMTFZNIDIxIChoaXN0b3JpY2FsIHJlY2lwZSkiLAogICAgICAgICJDb25hbiB+PTIuMTIgKGhpc3RvcmljYWwgcmVjaXBlKSIsCiAgICAgICAgIlVidW50dSAyNC4wNCBuYXRpdmUgcnVubmVycyIKICAgICAgXSwKICAgICAgInZlcmlmaWNhdGlvbiI6ICJzaGEyNTYiLAogICAgICAidmVyc2lvbiI6ICIxLjMuMC1yMiIsCiAgICAgICJ2ZXJzaW9uX2FyZyI6ICItLXZlcnNpb24iCiAgICB9LAogICAgInNpbmctYm94IjogewogICAgICAiYXNzZXRzIjogewogICAgICAgICJsaW51eC1hYXJjaDY0IjogewogICAgICAgICAgIm5hbWUiOiAic2luZy1ib3gtMS4xNC44LWxpbnV4LWFybTY0LnRhci5neiIsCiAgICAgICAgICAic2hhMjU2IjogIjI2ZjZjNWIyZDBiNWFhNmQ3Mzk3ZTU1ZGZlNTk0YmRjZDRjZGIyYTQwZTE5NmJiZTAxYzJhY2FjZDExMWZkNzAiLAogICAgICAgICAgInVybCI6ICJodHRwczovL2dpdGh1Yi5jb20vU2FnZXJOZXQvc2luZy1ib3gvcmVsZWFzZXMvZG93bmxvYWQvdjEuMTQuOC9zaW5nLWJveC0xLjE0LjgtbGludXgtYXJtNjQudGFyLmd6IgogICAgICAgIH0sCiAgICAgICAgImxpbnV4LXg4Nl82NCI6IHsKICAgICAgICAgICJuYW1lIjogInNpbmctYm94LTEuMTQuOC1saW51eC1hbWQ2NC50YXIuZ3oiLAogICAgICAgICAgInNoYTI1NiI6ICI2ZThmMWRmNGJlNWE0ODMzNTFlNTVhMmU2YWIyNGUyMWI3YTJjODA0ZDJkNzg3YTc4OTljN2E5NjllZTlmOWI3IiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL1NhZ2VyTmV0L3NpbmctYm94L3JlbGVhc2VzL2Rvd25sb2FkL3YxLjE0Ljgvc2luZy1ib3gtMS4xNC44LWxpbnV4LWFtZDY0LnRhci5neiIKICAgICAgICB9CiAgICAgIH0sCiAgICAgICJiaW5hcnkiOiAic2luZy1ib3giLAogICAgICAiZXZpZGVuY2UiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9hY3Rpb25zL3J1bnMvNDg4NDQzODc1MjUiLAogICAgICAiZm9ybWF0IjogInRhci5neiIsCiAgICAgICJraW5kIjogIm9mZmljaWFsIiwKICAgICAgInJlbGVhc2VfcmVwbyI6ICJTYWdlck5ldC9zaW5nLWJveCIsCiAgICAgICJyb2xlX21vZGVzIjogewogICAgICAgICJnYXRld2F5IjogWwogICAgICAgICAgImRpcmVjdC10dCIsCiAgICAgICAgICAiZGlyZWN0LWh5MiIsCiAgICAgICAgICAicmV2ZXJzZS1oeTIiCiAgICAgICAgXQogICAgICB9LAogICAgICAicnVudGltZV92ZXJzaW9uIjogIjEuMTQuOCIsCiAgICAgICJzb3VyY2VfY29tbWl0IjogImI1NTc2NTYzZGIwZTljZDQ3NWYyMTQwZDQwYzI2OWU5OWRhYjAwODUiLAogICAgICAic291cmNlX3JlcG8iOiAiU2FnZXJOZXQvc2luZy1ib3giLAogICAgICAidGFnIjogInYxLjE0LjgiLAogICAgICAidmVyaWZpY2F0aW9uIjogInNoYTI1NiIsCiAgICAgICJ2ZXJzaW9uIjogIjEuMTQuOCIsCiAgICAgICJ2ZXJzaW9uX2FyZyI6ICJ2ZXJzaW9uIgogICAgfSwKICAgICJ0cnVzdHR1bm5lbC1jbGllbnQiOiB7CiAgICAgICJhc3NldHMiOiB7CiAgICAgICAgImxpbnV4LWFhcmNoNjQiOiB7CiAgICAgICAgICAibmFtZSI6ICJ0cnVzdHR1bm5lbF9jbGllbnQtdjEuMy4wLWxpbnV4LWFhcmNoNjQudGFyLmd6IiwKICAgICAgICAgICJzaGEyNTYiOiAiODM3ZWM2NDUyMGQ1NDZjZGY4ZTdhMzI3NjE0NTg5ZjY0ZGM2YzRmMzBlNDA4ZTM3ODhkZTdiZmFlZjA1YjUyYiIsCiAgICAgICAgICAidXJsIjogImh0dHBzOi8vZ2l0aHViLmNvbS9UcnVzdFR1bm5lbC9UcnVzdFR1bm5lbENsaWVudC9yZWxlYXNlcy9kb3dubG9hZC92MS4zLjAvdHJ1c3R0dW5uZWxfY2xpZW50LXYxLjMuMC1saW51eC1hYXJjaDY0LnRhci5neiIKICAgICAgICB9LAogICAgICAgICJsaW51eC14ODZfNjQiOiB7CiAgICAgICAgICAibmFtZSI6ICJ0cnVzdHR1bm5lbF9jbGllbnQtdjEuMy4wLWxpbnV4LXg4Nl82NC50YXIuZ3oiLAogICAgICAgICAgInNoYTI1NiI6ICI5OWU3NjRiYjJjMDgwZjdhNjBjNDQxYjUxYWQ3NWZhN2VjMDBlNmM4YTgwYWZlMzYwMzBhZjM3MjAxYmEzMmY3IiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL1RydXN0VHVubmVsL1RydXN0VHVubmVsQ2xpZW50L3JlbGVhc2VzL2Rvd25sb2FkL3YxLjMuMC90cnVzdHR1bm5lbF9jbGllbnQtdjEuMy4wLWxpbnV4LXg4Nl82NC50YXIuZ3oiCiAgICAgICAgfQogICAgICB9LAogICAgICAiYmluYXJ5IjogInRydXN0dHVubmVsX2NsaWVudCIsCiAgICAgICJldmlkZW5jZSI6ICJodHRwczovL2dpdGh1Yi5jb20vZkxleDBpZC9IeVRyL2FjdGlvbnMvcnVucy80ODg0NDM4NzUyNSIsCiAgICAgICJmb3JtYXQiOiAidGFyLmd6IiwKICAgICAgImdwZ19maW5nZXJwcmludCI6ICIyODY0NUFDOTc3NkVDNEMwMEJDRTJBRkMwRkU2NDFFNzIzNUUyRUM2IiwKICAgICAgImdwZ19rZXkiOiAic3JjL2tleXMvYWRndWFyZC10cnVzdHR1bm5lbC5hc2MiLAogICAgICAia2luZCI6ICJvZmZpY2lhbCIsCiAgICAgICJyZWxlYXNlX3JlcG8iOiAiVHJ1c3RUdW5uZWwvVHJ1c3RUdW5uZWxDbGllbnQiLAogICAgICAicm9sZV9tb2RlcyI6IHsKICAgICAgICAiZ2F0ZXdheSI6IFsKICAgICAgICAgICJkaXJlY3QtdHQiCiAgICAgICAgXQogICAgICB9LAogICAgICAicnVudGltZV92ZXJzaW9uIjogIjEuMy4wIiwKICAgICAgInNvdXJjZV9jb21taXQiOiAiMjMyZjE1MWVhOTg2NDg0OWE0MjI2NjZmMWNlNzNkZGMxYmI0ZGUzYSIsCiAgICAgICJzb3VyY2VfcmVwbyI6ICJUcnVzdFR1bm5lbC9UcnVzdFR1bm5lbENsaWVudCIsCiAgICAgICJ0YWciOiAidjEuMy4wIiwKICAgICAgInZlcmlmaWNhdGlvbiI6ICJzaGEyNTYrZ3BnIiwKICAgICAgInZlcnNpb24iOiAiMS4zLjAiLAogICAgICAidmVyc2lvbl9hcmciOiAiLS12ZXJzaW9uIgogICAgfSwKICAgICJ0cnVzdHR1bm5lbC1zZXJ2ZXIiOiB7CiAgICAgICJhc3NldHMiOiB7CiAgICAgICAgImxpbnV4LWFhcmNoNjQiOiB7CiAgICAgICAgICAibmFtZSI6ICJ0cnVzdHR1bm5lbC12MS4zLjEtbGludXgtYWFyY2g2NC50YXIuZ3oiLAogICAgICAgICAgInNoYTI1NiI6ICJiODI3OTU4OTNkNTBlYTFmZmU5MmZlNTcxMmQxNDI4MmEwMjRlODdlZTk2OGNjYTI1YWZkYzRjYjBhYWU2MjM4IiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL1RydXN0VHVubmVsL1RydXN0VHVubmVsL3JlbGVhc2VzL2Rvd25sb2FkL3YxLjMuMS90cnVzdHR1bm5lbC12MS4zLjEtbGludXgtYWFyY2g2NC50YXIuZ3oiCiAgICAgICAgfSwKICAgICAgICAibGludXgteDg2XzY0IjogewogICAgICAgICAgIm5hbWUiOiAidHJ1c3R0dW5uZWwtdjEuMy4xLWxpbnV4LXg4Nl82NC50YXIuZ3oiLAogICAgICAgICAgInNoYTI1NiI6ICIyOWZkMzMwZWFmYWIzN2ViOGFiNjY4ZGNiZDU3YWE4Zjk5YjQ2ZTI2YjI2OGU1ZGM5YjQxNmE0ODNmYWRjYTk3IiwKICAgICAgICAgICJ1cmwiOiAiaHR0cHM6Ly9naXRodWIuY29tL1RydXN0VHVubmVsL1RydXN0VHVubmVsL3JlbGVhc2VzL2Rvd25sb2FkL3YxLjMuMS90cnVzdHR1bm5lbC12MS4zLjEtbGludXgteDg2XzY0LnRhci5neiIKICAgICAgICB9CiAgICAgIH0sCiAgICAgICJiaW5hcnkiOiAidHJ1c3R0dW5uZWxfZW5kcG9pbnQiLAogICAgICAiZXZpZGVuY2UiOiAiaHR0cHM6Ly9naXRodWIuY29tL2ZMZXgwaWQvSHlUci9hY3Rpb25zL3J1bnMvNDg4NDQzODc1MjUiLAogICAgICAiZm9ybWF0IjogInRhci5neiIsCiAgICAgICJncGdfZmluZ2VycHJpbnQiOiAiMjg2NDVBQzk3NzZFQzRDMDBCQ0UyQUZDMEZFNjQxRTcyMzVFMkVDNiIsCiAgICAgICJncGdfa2V5IjogInNyYy9rZXlzL2FkZ3VhcmQtdHJ1c3R0dW5uZWwuYXNjIiwKICAgICAgImtpbmQiOiAib2ZmaWNpYWwiLAogICAgICAicmVsZWFzZV9yZXBvIjogIlRydXN0VHVubmVsL1RydXN0VHVubmVsIiwKICAgICAgInJvbGVfbW9kZXMiOiB7CiAgICAgICAgInNlcnZlciI6IFsKICAgICAgICAgICJkaXJlY3QtdHQiLAogICAgICAgICAgImRpcmVjdC1oeTIiLAogICAgICAgICAgInJldmVyc2UtaHkyIgogICAgICAgIF0KICAgICAgfSwKICAgICAgInJ1bnRpbWVfdmVyc2lvbiI6ICIxLjMuMSIsCiAgICAgICJzb3VyY2VfY29tbWl0IjogIjExM2NkYzg5NTU5YjlkMjY5OGUxNDc3YjNkMGFmODllOTVjMGI3Y2YiLAogICAgICAic291cmNlX3JlcG8iOiAiVHJ1c3RUdW5uZWwvVHJ1c3RUdW5uZWwiLAogICAgICAidGFnIjogInYxLjMuMSIsCiAgICAgICJ2ZXJpZmljYXRpb24iOiAic2hhMjU2K2dwZyIsCiAgICAgICJ2ZXJzaW9uIjogIjEuMy4xIiwKICAgICAgInZlcnNpb25fYXJnIjogIi0tdmVyc2lvbiIKICAgIH0KICB9LAogICJwbGF0Zm9ybXMiOiBbCiAgICAibGludXgteDg2XzY0IiwKICAgICJsaW51eC1hYXJjaDY0IgogIF0sCiAgInNjaGVtYSI6IDEKfQo='
EMBEDDED_LOCK_SHA256 = '26a14f6ef7d97d40e046bdd9469f69165f6c4e624a0923b332393482bc659b53'
EMBEDDED_GPG_KEY = 'LS0tLS1CRUdJTiBQR1AgUFVCTElDIEtFWSBCTE9DSy0tLS0tCkNvbW1lbnQ6IDI4NjQgNUFDOSA3NzZFIEM0QzAgMEJDRSAgMkFGQyAwRkU2IDQxRTcgMjM1RSAyRUM2CkNvbW1lbnQ6IEFkR3VhcmQgPGRldnRlYW1AYWRndWFyZC5jb20+Cgp4c0ZOQkdMNlUrc0JFQURpb1M3NVExb3Myb1k4T0N4azhRTHUydmdpdTBWbmZGUDhUL3EzSk43MFdnRythYmRoCmlSZ0V4d2p3ZnM3N3hKQkJVS2RLbXlqdDJtNTlXb1dyazdtQkdnczBLU2lraVF2Sm9hbW9idXRxcnRBcUloOVIKU0U3TEVZMExlOGV2UDUxbUprcFQ5QS9sd2VBRk5TSExYdFgxN3JsanYrNEwvaUY1bkd2S3c3UEVxdXBhcEo2bApocHVOZzJXY3V0eXFHeUx1cGUzK29zTWx2SDY5NGhuL3BxOHUyaGFBV2NpKzBqQzNUeXJ0NEthM203SlBLSTdyCnh6SVF0SDFycjA4d01NUHVlSVNod2hyYSsrSDBhNElKcWl3NHUyZzB4ajZVaURIYmJFUGNuT0V6bDZyYUdNdWkKWXZpUG5QYnhCMUxEN2d2SVBRRHJacHNoaHhkd25zbTdzU1FDdmRtak40OEs4TnUyS2gwdk14WkhWSDZJTDFzSwpCUHNNR3BtVDhLNU91U3R2ZC9tRnArTEpYQXlPWTEvODhrUmV4czdYUDhaYmw1Mkl2ZDl3YmR2V2M2dEpDanQ3CnFSUDRsb3hlUm9JNjdPQ054SS9OWVBtdEh2T2lWQXN1bjVTdktOTGRTQ1p1TkdxVzJ2ZjJ5MzFlNXU5Z2Q2RU4KNm91MWJMeitVNXM3UWQ5NXdyVlZjNHQrZGVJK2llb1YySEZXeFRnRTVZOEc5ak55T2ZWam9RU3FjdmNKa1ZaegorUHZTMWpud2JZczNTQ2YyRDNBWitSdUFHelFINnpybzVBb2g5UmtybmhDak5NaWRvQWxMT2hIWnhTSkRBd1kvCjRlbTU0b3lraXhkNUh1Ri9EOUFjTFBKY1EwUktzS3F1aXZSZzgvZnFWd2FoNTUwdVZqZmwvTGpGMHdBUkFRQUIKelIxQlpFZDFZWEprSUR4a1pYWjBaV0Z0UUdGa1ozVmhjbVF1WTI5dFBzTEJqZ1FUQVFvQU9CWWhCQ2hrV3NsMwpic1RBQzg0cS9BL21RZWNqWGk3R0JRSmkrbFByQWhzREJRc0pDQWNDQmhVS0NRZ0xBZ1FXQWdNQkFoNEJBaGVBCkFBb0pFQS9tUWVjalhpN0dOV01QLzF2dVVCdjNEbjdxUTg1QVBkb0lrNVVDOXQxSC90Q1MwVytsMGlOb0J1dVIKTVYzL1hSNmNSZzdHL2dlclNHSmhndFBZYXRTV0srbktFdUl0UWRLK0dsZjY4bmNLTlVndGZ1VjUvTzlRalhwcQplNThNdkRDNDNvcFpvbVhIQVhsK1E0SXoyRUVQQmtUQitOQ0VraWdySHNxNUtpczgwMWgzNEI5cElTTER6aXNaCnBwNzFFVXM0Ni8wNWJpTUdEbm5yTkczK3ozSVd6NU5kbWY2dFlkT3QyTFF1c3JNTDZ2Yjc5VmVOcE15TnR4YWkKWTU5Mlhya2tkcEdIbnRWR05SUGUzUG9WUXFBQWpjK0lxa1VHWlptVWI4WFpQcFYwNFFpaFdld1lHMVZ4elp6RwpROFZjZkY0dC9sWXcwTGJYQ3UzTGducnYyTFBka2IrcG5aWk1WZkdVTkthZTY0b2pnYnZmV1cxeUllaFppVTRTCnVFeGdOMnBIR01qaWdOU1pkU2RyWnFzcUFVdjY5NlVOZytuSUtsU0sySk95cVFHU3d4UDlseldjTXBNK1hCUTMKVnVSOVhvWC9iOHQzSXk3REtSL2dzQnJheVpWa09tcStDNVVPN3BhREJVeXVRMjZ6K28zVkpZRVpNSVptUmhLZwpaTlhiUUZYancrRFRBRC9qWDRSeWFpR3ZXN1orc2hrWmdZOEkweWxlOWJ0aklHcU8rZEo3VDR0OVhCTm00aXltCnVEdHcxbDBBeWRDSGtjL0ppci83eDZkTUdCNXcwMTRaRWtaRFRJaE5DUGxBb3o1QTg5S1hIOEJwTjc4UGloN2wKem1pUWovL0tNcnhvaGVmRG9GN3dwaFhVSEErK2krYXBIS1BtZCtoeC9zcXVpNzcycU55UHRPbTk3SHVhZ3gxcAp6c0ZOQkdMNlUrc0JFQUM4QWNkcEtZYk9ib0pYdzFRYWxDaWxLMXZaWFkxdGdYV0QyaXZ0M24yZXl4MFFaZ1czCjV4WTZLVm9QR0dJWGRrZlB1OHJkZmRCdDhadnllV0IzenFOWTJUQmFreXZDYS9IbmtSQ2NGMjFVbDNSbkZWazEKZXBqREhFeWJMd0dSTGxSbUZVVUw3clNtMy9jMFpyL3VCZUR3dVlSc2pkM1pkd0FTYXlEVlJlWWpGUHBQMW5ibgpyZXlyYTMwUS9LTHB1NGtwSDR1UTZzN3pvaE1GSDNDQk9MN1NpcmNKdDFzZ0xvZ2ltOUIrc05oU0Z6M3dsbjNxClgzZzNJMFFtMXo4Q3FKV0dzNDYwOWNRajg1VjdaUEp2alIzYk1jZ1FVckRiMEtyakpEVW1KejNWMFdLY25KNFAKZS9MbzZLcmNGbnN3dk11b0tQa0VNNkNPNTdWRDUrckw2M1ZldytIdWhHeEdpdVpXdFN1c0lZcWdtZnEwRjdJegpxVGlOUlRFUm5saGZVMzg0R3hyL0dHbUJySGNlUXZ5aUhHVWNGZUEwc1llbFB1amxFQUdXSDBNWFh1Y3VMTVBFCmdmQm1wSk8rRkJZR3dVRFcxamh3aTdpN25DSmg3RlR1UnZVeUlSYWcxNUlmMWFZdnN4c0JHS3p0Q0FaWmd1cDcKamhMWjFOems4UlJsN3ZhM0c3V2VRMXlldWx5YlV6ZEFScGM0MUsxcDdNVHhrbm1aSW1mdWh1WEtueWJnOFhScAo3a2hNSlE5VzJad3YzNzBMbFFWWHA4OWp5Q1RZbUZlOTJzbGFHRGJXaFAvQ1k2UDI0SFhjQ0EvMTlqcG42amlGCnBSU251NGEyME03R1hWamxIdFdzV1lzM1p0c21jNDFxcTh0dUVDS0NFdE9IRFJwS01SNUxEcVF3WndBUkFRQUIKd3NGMkJCZ0JDZ0FnRmlFRUtHUmF5WGR1eE1BTHppcjhEK1pCNXlOZUxzWUZBbUw2VStzQ0d3d0FDZ2tRRCtaQgo1eU5lTHNiUEJoQUFySjd6SlJzMXhQTWIvb09jVGhrV0pFb0FzeklUTEVxNkVaV2kwNWRRRDBjb2JQOHBnanhvCk9XVDNWTjBxcTdGeCtnWkZ1Qi9DZVl6Rk0xSFV4c05PVmdyMmduSUNZMnJNZlJNaTRvaERvSlg1TGZzaEdOdUwKbHJ5TllSZ1ZFOVE5eFpPdlY2KzlITXNrdDBveVhud1plTUJWay9TNkx0MDJJTEIyMjkwWjAwNHVHZUFJOTllRApQY05Cb3k1TFZtTVQ0VXdENlByOVE2ZXF6Z0tpOEhmcDdVK0RZRUU3QWk2TDJtMVRtek1EcStmaVBLTURYbStMCnpOZ2dDWmIxMDhBWUV2QklLQ3VLcUpITEhFZFQzZHBqcHI1Vmsyd2xML0oxZUxCb29WajNQaGJ0MDhKYlpBS1gKUnJjemJoZWtoZWFsZkY1aTRKWXFxRjhhaEY1c1lVZUdSMncxblM1VHBkMkZTcGZObmhMRDBjNGJ0WjRKaVIxcwpjRVk2MDROQVNLQVc3RHUrY0NqbTBkaHNMSDh6d3Y0QnlQdzVYd3BlakVHKzgzTWdyZURFNGxYbUs4dzhlbitPCm1ucUNwS0lQcjFsMEpkSi9iVHcreUs5RHYweXFiUGNUWUJ4cUZjZDlsMjBpYXA4TzJ4NitpN3labCtnaStTaHEKSkNYUFpxY2h4UlZFMUkxZ2RWVmhYdWJQbHpBL2NXNHlSY0hmbmhsVFoxZU9KcFk5U2x5eitUZ3htdldXN1NIUgo3VUJiZ0NGUDRQL0hEbUxtTHBOUm1LSDNTaVR3TFl4ajhlUEIwOXNHWm1lM0RpSW9UdmltZHdoZUpOUGJGZmJuCnhyRTBvOEQzUnQwclBVVFBXOEhpaFFiWmZlTEtnakdjY0w2ZldVS1NzUStTTi9VMHRXcHpyWEU9Cj1Cc2FkCi0tLS0tRU5EIFBHUCBQVUJMSUMgS0VZIEJMT0NLLS0tLS0K'

"""D2 durable filesystem transaction kernel, Python 3.9 / Linux.

The caller supplies a trusted, fixed role manifest and already authenticated
staged bytes. No CLI, downloads, service definitions, or network policy here.
The existing HYTR global lock must be held for the complete operation.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import tempfile

TX_MAX_FILE = 512 * 1024 * 1024
TX_MAX_JSON = 2 * 1024 * 1024
TX_META = {"sha256", "size", "mode", "uid", "gid", "mtime_ns", "xattrs"}


class ComponentTransactionError(RuntimeError):
    pass


def tx_require(condition, message):
    if not condition:
        raise ComponentTransactionError(message)


def tx_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def tx_generation(value):
    return isinstance(value, str) and re.fullmatch(r"g-[a-f0-9]{32}", value) is not None


def tx_key(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value) is not None


def tx_sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def tx_unique_json(pairs):
    result = {}
    for key, value in pairs:
        tx_require(key not in result, "duplicate journal key")
        result[key] = value
    return result


def tx_mode_attrs(old, mode):
    """Preserve xattrs; reconcile POSIX access ACL only for an intentional mode change.

    Linux derives st_mode's group bits from ACL_MASK (or GROUP_OBJ without a
    mask). Reapplying an old mask after fchmod would silently undo the approved
    mode. Retain all named identities; don't grant them newly effective bits
    just because the mask widens. The original bytes remain in the rollback
    record. Unchanged modes retain the exact original xattrs.
    """
    attrs = dict(old["xattrs"])
    name = "system.posix_acl_access"
    if old["mode"] == mode or name not in attrs:
        return attrs
    raw = base64.b64decode(attrs[name], validate=True)
    tx_require(len(raw) >= 28 and (len(raw) - 4) % 8 == 0
               and struct.unpack_from("<I", raw)[0] == 2, "invalid POSIX access ACL")
    entries = list(struct.iter_unpack("<HHI", raw[4:]))
    tags = [tag for tag, _, _ in entries]
    tx_require(all(tag in (1, 2, 4, 8, 16, 32) and 0 <= perm <= 7
                   for tag, perm, _ in entries)
               and all(tags.count(tag) == 1 for tag in (1, 4, 32))
               and tags.count(16) <= 1
               and (16 in tags or not any(tag in (2, 8) for tag in tags)),
               "invalid POSIX access ACL entries")
    old_mask = (old["mode"] >> 3) & 7
    new_mask = (mode >> 3) & 7
    out = bytearray(raw[:4])
    for tag, perm, ident in entries:
        if tag == 1:
            perm = (mode >> 6) & 7
        elif tag == 32:
            perm = mode & 7
        elif tag == 16 or (tag == 4 and 16 not in tags):
            tx_require(perm == old_mask, "existing ACL mask differs from recorded mode")
            perm = new_mask
        elif tag in (2, 4, 8):
            # Preserve the old effective group-class rights; remove only
            # latent permissions that the new mask would otherwise enable.
            perm &= ~(new_mask & ~old_mask)
        out.extend(struct.pack("<HHI", tag, perm, ident))
    attrs[name] = base64.b64encode(out).decode("ascii")
    return attrs


class DurableComponentTransaction:
    """Atomic index + immutable per-generation snapshot.

    manifest: key -> (absolute destination, mode, uid, gid, affected unit or None)
    replacements: key -> (private prepared file, authenticated executable/file SHA)
    services: capture(units), activate(changed, saved), restore(changed, saved).
    health: callable returning True for a healthy running role.
    root/owner and fault hooks are dependency injection for filesystem tests;
    the production adapter uses /, uid 0 and no fault hook.
    """

    def __init__(self, journal, manifest, units, services, health, scope, lock_sha,
                 root=Path("/"), owner=0, fault=None, state_validator=None, new_attrs=None):
        self.journal = Path(journal)
        self.root = Path(root)
        self.owner = owner
        self.manifest = dict(manifest)
        self.units = tuple(units)
        self.services = services
        self.health = health
        self.scope = scope
        self.lock_sha = lock_sha
        self.fault = fault or (lambda phase, key=None: None)
        self.state_validator = state_validator
        self.new_attrs = new_attrs or (lambda path: None)
        tx_require(self.root.is_absolute() and self.journal.is_absolute(), "invalid journal root")
        tx_require(tx_sha(lock_sha) and isinstance(scope, str) and 0 < len(scope) < 128,
                   "invalid transaction identity")
        tx_require(0 < len(self.manifest) <= 32 and len(set(self.units)) == len(self.units),
                   "invalid role manifest")
        paths = []
        for key, (path, mode, uid, gid, unit) in self.manifest.items():
            path = Path(path)
            tx_require(tx_key(key) and path.is_absolute() and ".." not in path.parts,
                       "invalid manifest destination")
            tx_require(path != self.journal and self.journal not in path.parents
                       and path not in self.journal.parents, "journal overlaps live files")
            tx_require(uid == owner and type(gid) is int and gid >= 0
                       and type(mode) is int and 0 <= mode <= 0o777 and not mode & 0o022
                       and (unit is None or unit in self.units), "invalid manifest metadata")
            self.manifest[key] = (path, mode, uid, gid, unit)
            paths.append(path)
        tx_require(len(set(paths)) == len(paths), "duplicate manifest destination")

    def _dir(self, path, private=False):
        path = Path(path)
        try:
            parts = path.relative_to(self.root).parts
        except ValueError as exc:
            raise ComponentTransactionError("directory outside trusted root") from exc
        tx_require(".." not in parts, "invalid directory traversal")
        current = self.root
        for part in (None,) + parts:
            if part is not None:
                current = current / part
            st = current.lstat()
            tx_require(stat.S_ISDIR(st.st_mode) and st.st_uid == self.owner
                       and not st.st_mode & 0o022,
                       "unsafe directory in transaction path: %s (uid=%d mode=%04o)" %
                       (current, st.st_uid, stat.S_IMODE(st.st_mode)))
        if private:
            tx_require(stat.S_IMODE(st.st_mode) == 0o700, "journal directory must be private")

    def _open(self, path, private=False):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            st = os.fstat(fd)
            tx_require(stat.S_ISREG(st.st_mode) and st.st_uid == self.owner
                       and st.st_nlink == 1 and not st.st_mode & 0o7022
                       and st.st_size <= TX_MAX_FILE,
                       "unsafe transaction file: %r (uid=%d gid=%d mode=%04o type=%#o links=%d bytes=%d)" %
                       (str(path), st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode),
                        stat.S_IFMT(st.st_mode), st.st_nlink, st.st_size))
            if private:
                tx_require(stat.S_IMODE(st.st_mode) == 0o600,
                           "journal file must be private: %r (mode=%04o)" %
                           (str(path), stat.S_IMODE(st.st_mode)))
            return fd
        except BaseException:
            os.close(fd)
            raise

    @staticmethod
    def _attrs(fd):
        names = os.listxattr(fd)
        tx_require(len(names) <= 64, "too many file attributes")
        result = {}
        for name in sorted(names):
            value = os.getxattr(fd, name)
            tx_require(len(value) <= 65536, "oversized file attribute")
            result[name] = base64.b64encode(value).decode("ascii")
        return result

    @staticmethod
    def _stable(st):
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns,
                st.st_mode, st.st_uid, st.st_gid, st.st_nlink)

    def _metadata(self, path, private=False, missing=False):
        try:
            fd = self._open(path, private)
        except FileNotFoundError:
            if missing:
                return None
            raise
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            attrs = self._attrs(fd)
            checksum = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
            tx_require(self._stable(st) == self._stable(os.fstat(fd))
                       == self._stable(Path(path).lstat()), "file changed during snapshot")
            return {"sha256": checksum.hexdigest(), "size": st.st_size,
                    "mode": stat.S_IMODE(st.st_mode), "uid": st.st_uid,
                    "gid": st.st_gid, "mtime_ns": st.st_mtime_ns, "xattrs": attrs}

    def _copy(self, source, output, expected, private=False):
        with os.fdopen(self._open(source, private), "rb") as stream:
            start = os.fstat(stream.fileno())
            checksum = hashlib.sha256()
            count = 0
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
                count += len(block)
                tx_require(count <= TX_MAX_FILE, "transaction file exceeds size limit")
                output.write(block)
            tx_require(self._stable(start) == self._stable(os.fstat(stream.fileno()))
                       == self._stable(Path(source).lstat()), "source changed during copy")
            tx_require(count == expected["size"] and checksum.hexdigest() == expected["sha256"],
                       "transaction source checksum mismatch")

    def _read_json(self, path):
        with os.fdopen(self._open(path, True), "rb") as stream:
            raw = stream.read(TX_MAX_JSON + 1)
        tx_require(len(raw) <= TX_MAX_JSON, "oversized transaction journal")
        try:
            return json.loads(raw.decode("utf-8"), object_pairs_hook=tx_unique_json)
        except (ValueError, UnicodeError) as exc:
            raise ComponentTransactionError("invalid transaction journal") from exc

    def _write_json(self, path, value):
        raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
        tx_require(len(raw) <= TX_MAX_JSON, "oversized transaction journal")
        fd, tmp = tempfile.mkstemp(prefix=".journal-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
            tx_sync_dir(path.parent)
        finally:
            if os.path.lexists(tmp):
                os.unlink(tmp)

    @staticmethod
    def _empty():
        return {"schema": 1, "pending": None, "accepted": None}

    def _index(self):
        try:
            self._dir(self.journal, private=True)
        except FileNotFoundError:
            # Missing parent is not an implicit authorization to create a
            # different live layout. A mutation requires an existing parent.
            self._dir(self.journal.parent)
            return self._empty()
        try:
            index = self._read_json(self.journal / "index.json")
        except FileNotFoundError:
            tx_require(not any(p.name.startswith("g-") for p in self.journal.iterdir()),
                       "journal index missing with retained generations")
            return self._empty()
        tx_require(isinstance(index, dict) and set(index) == set(self._empty())
                   and type(index["schema"]) is int and index["schema"] == 1,
                   "invalid transaction index")
        for key in ("pending", "accepted"):
            tx_require(index[key] is None or tx_generation(index[key]), "invalid generation")
        tx_require(index["pending"] is None or index["pending"] != index["accepted"],
                   "pending generation conflicts with accepted generation")
        return index

    def _ensure_index(self, index):
        self._dir(self.journal.parent)
        try:
            self.journal.mkdir(mode=0o700)
            tx_sync_dir(self.journal.parent)
        except FileExistsError:
            pass
        self._dir(self.journal, private=True)
        if not (self.journal / "index.json").exists():
            tx_require(index == self._empty(), "missing nonempty transaction index")
            self._write_json(self.journal / "index.json", index)

    def _validate_metadata(self, meta, new=False):
        tx_require(isinstance(meta, dict) and set(meta) == TX_META
                   and tx_sha(meta["sha256"]), "invalid file metadata")
        for field in ("size", "mode", "uid", "gid", "mtime_ns"):
            tx_require(type(meta[field]) is int and meta[field] >= 0, "invalid file metadata integer")
        tx_require(meta["size"] <= TX_MAX_FILE and meta["mode"] <= 0o777
                   and not meta["mode"] & 0o022 and meta["uid"] == self.owner,
                   "invalid file ownership or mode")
        attrs = meta["xattrs"]
        if new and attrs is None:
            return
        tx_require(isinstance(attrs, dict) and len(attrs) <= 64, "invalid file attributes")
        for name, value in attrs.items():
            tx_require(isinstance(name, str) and 0 < len(name) <= 255 and "\x00" not in name
                       and isinstance(value, str) and len(value) <= 87384, "invalid file attribute")
            try:
                base64.b64decode(value, validate=True)
            except ValueError as exc:
                raise ComponentTransactionError("invalid file attribute encoding") from exc

    def _validate_units(self, units):
        tx_require(isinstance(units, dict) and set(units) == set(self.units), "invalid saved units")
        for state in units.values():
            tx_require(isinstance(state, dict) and set(state) == {"active", "enabled"}
                       and all(type(v) is bool for v in state.values()), "ambiguous service state")
        if self.state_validator is not None:
            self.state_validator(units)
        else:
            tx_require(len({state["active"] for state in units.values()}) <= 1,
                       "partial role service state; refusing component mutation")

    @staticmethod
    def _matches(actual, expected, timestamp=True):
        if actual is None or expected is None:
            return actual is expected
        fields = ["sha256", "size", "mode", "uid", "gid"]
        if timestamp:
            fields.append("mtime_ns")
        if expected["xattrs"] is not None:
            fields.append("xattrs")
        return all(actual[field] == expected[field] for field in fields)

    def _require_matches(self, actual, expected, operation, key):
        if self._matches(actual, expected):
            return
        fields = [field for field in ("sha256", "size", "mode", "uid", "gid", "mtime_ns")
                  if actual[field] != expected[field]]
        if expected["xattrs"] is not None and actual["xattrs"] != expected["xattrs"]:
            left, right = actual["xattrs"], expected["xattrs"]
            fields.extend("xattr:" + name for name in sorted(set(left) | set(right))
                          if left.get(name) != right.get(name))
        raise ComponentTransactionError("%s metadata mismatch: %s (%s; mode=%04o expected=%04o)" %
                                        (operation, key, ", ".join(fields),
                                         actual["mode"], expected["mode"]))

    def _record(self, generation):
        tx_require(tx_generation(generation), "invalid generation")
        directory = self.journal / generation
        self._dir(directory, private=True)
        record = self._read_json(directory / "manifest.json")
        tx_require(isinstance(record, dict)
                   and set(record) == {"schema", "generation", "scope", "lock_sha256", "entries", "units"}
                   and type(record["schema"]) is int and record["schema"] == 1
                   and record["generation"] == generation and record["scope"] == self.scope
                   and record["lock_sha256"] == self.lock_sha, "incompatible transaction journal/lock")
        self._validate_units(record["units"])
        entries = record["entries"]
        tx_require(isinstance(entries, list) and 0 < len(entries) <= len(self.manifest),
                   "invalid journal entry count")
        seen = set()
        for entry in entries:
            tx_require(isinstance(entry, dict) and set(entry) == {"key", "old", "new"}
                       and tx_key(entry["key"]) and entry["key"] in self.manifest
                       and entry["key"] not in seen, "untrusted journal destination")
            key = entry["key"]
            seen.add(key)
            self._validate_metadata(entry["new"], new=True)
            _, mode, uid, gid, _ = self.manifest[key]
            tx_require((entry["new"]["mode"], entry["new"]["uid"], entry["new"]["gid"])
                       == (mode, uid, gid), "journal conflicts with trusted manifest")
            old = entry["old"]
            if old is not None:
                self._validate_metadata(old)
                snapshot = self._metadata(directory / ("old-" + key), private=True)
                tx_require(snapshot["sha256"] == old["sha256"] and snapshot["size"] == old["size"],
                           "rollback snapshot checksum mismatch")
            else:
                tx_require(not os.path.lexists(directory / ("old-" + key)),
                           "unexpected snapshot for absent file")
        return directory, record

    def _capacity(self, entries):
        demands = {}
        def add(path, amount):
            device = path.stat().st_dev
            if device not in demands:
                demands[device] = [path, 1024 * 1024]
            demands[device][1] += amount
        for entry in entries:
            old_size = entry["old"]["size"] if entry["old"] else 0
            add(self.journal.parent, old_size)
            add(self.manifest[entry["key"]][0].parent, max(old_size, entry["new"]["size"]))
        for path, required in demands.values():
            tx_require(shutil.disk_usage(path).free >= required, "insufficient transaction disk space")

    def _temp(self, path, generation, key):
        return path.parent / (".hytr-component-" + generation + "-" + key)

    def _clear_temp(self, path):
        if os.path.lexists(path):
            fd = self._open(path)
            os.close(fd)
            path.unlink()
            tx_sync_dir(path.parent)

    def _replace(self, generation, key, source, meta, private=False):
        path = self.manifest[key][0]
        self._dir(path.parent)
        tmp = self._temp(path, generation, key)
        self._clear_temp(tmp)
        if meta is None:
            if os.path.lexists(path):
                fd = self._open(path)
                os.close(fd)
                path.unlink()
                tx_sync_dir(path.parent)
            return
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                self._copy(source, stream, meta, private)
                stream.flush()
                st = os.fstat(stream.fileno())
                if (st.st_uid, st.st_gid) != (meta["uid"], meta["gid"]):
                    os.fchown(stream.fileno(), meta["uid"], meta["gid"])
                os.fchmod(stream.fileno(), meta["mode"])
                if meta["xattrs"] is not None:
                    # Includes security.selinux where present. Never silently
                    # ignore failure to restore an existing label or ACL.
                    current = self._attrs(stream.fileno())
                    for attr in set(current) - set(meta["xattrs"]):
                        os.removexattr(stream.fileno(), attr)
                    for attr, value in meta["xattrs"].items():
                        if current.get(attr) != value:
                            os.setxattr(stream.fileno(), attr, base64.b64decode(value, validate=True))
                os.utime(stream.fileno(), ns=(meta["mtime_ns"], meta["mtime_ns"]))
                os.fsync(stream.fileno())
            actual = self._metadata(tmp)
            self._require_matches(actual, meta, "staged replacement", key)
            os.replace(tmp, path)
            tx_sync_dir(path.parent)
            self._require_matches(self._metadata(path), meta, "installed replacement", key)
        finally:
            if os.path.lexists(tmp):
                self._clear_temp(tmp)

    def _changed_units(self, record):
        changed = {self.manifest[entry["key"]][4] for entry in record["entries"]}
        return tuple(unit for unit in self.units if unit in changed)

    def _check_health(self, states):
        if any(state["active"] for state in states.values()):
            tx_require(self.health(), "role health verification failed")

    def recover(self):
        """Recover only a pending generation, never silently roll back accepted bytes."""
        index = self._index()
        generation = index["pending"]
        if generation is None:
            return False
        directory, record = self._record(generation)
        # Validate all snapshots and live paths before the first restoration.
        for entry in record["entries"]:
            key = entry["key"]
            path = self.manifest[key][0]
            self._dir(path.parent)
            current = self._metadata(path, missing=True)
            tx_require(self._matches(current, entry["old"]) or self._matches(current, entry["new"]),
                       "live file changed outside pending transaction")
            tmp = self._temp(path, generation, key)
            if os.path.lexists(tmp):
                fd = self._open(tmp)
                os.close(fd)
        for entry in reversed(record["entries"]):
            key = entry["key"]
            path = self.manifest[key][0]
            if self._matches(self._metadata(path, missing=True), entry["old"]):
                # Before the first replacement, or after a prior interrupted
                # restoration, the live inode/metadata may already be exact.
                self._clear_temp(self._temp(path, generation, key))
            else:
                self._replace(generation, key, directory / ("old-" + key), entry["old"], private=True)
            self.fault("after-restore", key)
        for entry in record["entries"]:
            path = self.manifest[entry["key"]][0]
            tx_require(self._matches(self._metadata(path, missing=True), entry["old"]),
                       "rollback file verification failed")
        self.services.restore(self._changed_units(record), record["units"])
        tx_require(self.services.capture(self.units) == record["units"], "rollback service state mismatch")
        self._check_health(record["units"])
        self._write_json(self.journal / "index.json", {**index, "pending": None})
        return True

    def rollback(self, authorize):
        """Explicit historical operation, never an emergency restoration.

        Authorize the complete retained previous generation against independently
        authenticated artifacts and compatibility policy before executing the
        same durable update path. The current lock does not authorize arbitrary
        legacy snapshots; missing old files cannot become a downgrade/removal.
        """
        self.recover()
        index = self._index()
        tx_require(index["accepted"] is not None, "no retained accepted generation")
        directory, record = self._record(index["accepted"])
        replacements = {}
        for entry in record["entries"]:
            key, old = entry["key"], entry["old"]
            tx_require(old is not None, "historical generation contains absent component file")
            path = self.manifest[key][0]
            self._dir(path.parent)
            tx_require(self._matches(self._metadata(path, missing=True), entry["new"]),
                       "live component no longer matches accepted generation")
            replacements[key] = (directory / ("old-" + key), old["sha256"])
        tx_require(authorize(record, replacements), "historical generation is not authorized")
        return self.execute(replacements)

    def execute(self, replacements):
        """Commit prepared bytes or restore the exact old generation on failure."""
        self.recover()
        index = self._index()
        if index["accepted"] is not None:
            # Do not silently discard damaged retained evidence.
            self._record(index["accepted"])
        tx_require(isinstance(replacements, dict) and replacements
                   and set(replacements) <= set(self.manifest), "untrusted replacement selection")
        entries, sources = [], {}
        for key in sorted(replacements):
            source, expected = replacements[key]
            tx_require(tx_sha(expected), "missing authenticated replacement digest")
            source = Path(source)
            prepared = self._metadata(source)
            tx_require(prepared["sha256"] == expected, "prepared component checksum mismatch")
            path, mode, uid, gid, _ = self.manifest[key]
            self._dir(path.parent)
            old = self._metadata(path, missing=True)
            new = {**prepared, "mode": mode, "uid": uid, "gid": gid,
                   "xattrs": tx_mode_attrs(old, mode) if old is not None else self.new_attrs(path)}
            if self._matches(old, new, timestamp=False):
                continue
            entries.append({"key": key, "old": old, "new": new})
            sources[key] = source
        states = self.services.capture(self.units)
        self._validate_units(states)
        self._check_health(states)
        if not entries:
            return False
        self._capacity(entries)
        self._ensure_index(index)
        # Never discard unclassified or failed recovery evidence to make space.
        tx_require(sum(p.name.startswith("g-") for p in self.journal.iterdir()) < 8,
                   "retained generation limit reached; inspect journal before mutation")
        generation = "g-" + secrets.token_hex(16)
        directory = self.journal / generation
        directory.mkdir(mode=0o700)
        tx_sync_dir(self.journal)
        for entry in entries:
            key, old = entry["key"], entry["old"]
            path = self.manifest[key][0]
            if old is not None:
                snapshot = directory / ("old-" + key)
                fd = os.open(snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    self._copy(path, stream, old)
                    stream.flush()
                    os.fsync(stream.fileno())
            tx_require(self._matches(self._metadata(path, missing=True), old),
                       "live file changed during preparation")
        record = {"schema": 1, "generation": generation, "scope": self.scope,
                  "lock_sha256": self.lock_sha, "entries": entries, "units": states}
        self._write_json(directory / "manifest.json", record)
        self._record(generation)
        tx_require(self.services.capture(self.units) == states, "service state changed during preparation")
        # This is the write-ahead point. No live file or service changes earlier.
        self._write_json(self.journal / "index.json", {**index, "pending": generation})
        try:
            self.fault("prepared")
            for entry in entries:
                key = entry["key"]
                path = self.manifest[key][0]
                tx_require(self._matches(self._metadata(path, missing=True), entry["old"]),
                           "live file changed before replacement")
                self._replace(generation, key, sources[key], entry["new"])
                self.fault("after-replace", key)
            self.services.activate(self._changed_units(record), states)
            tx_require(self.services.capture(self.units) == states, "activation changed service lifecycle")
            self._check_health(states)
        except Exception as exc:
            try:
                self.recover()
            except Exception as rollback_exc:
                raise ComponentTransactionError("rollback incomplete; pending journal retained") from rollback_exc
            raise ComponentTransactionError("component transaction failed; previous state restored") from exc
        # A single durable pointer switch accepts the new generation and keeps
        # its prior snapshot. If the final fsync itself fails, do not claim
        # success or guess which index will survive a subsequent power loss.
        self._write_json(self.journal / "index.json",
                         {"schema": 1, "pending": None, "accepted": generation})
        # The previous accepted transaction is no longer the rollback source.
        # Remove only this known superseded, already validated generation.
        # Interrupted/failed/unclassified generations are never pruned here.
        previous = index["accepted"]
        if previous is not None:
            try:
                directory, old_record = self._record(previous)
                allowed = {"manifest.json"} | {
                    "old-" + entry["key"] for entry in old_record["entries"] if entry["old"] is not None}
                tx_require({p.name for p in directory.iterdir()} == allowed,
                           "unexpected superseded generation contents")
                tx_require(shutil.rmtree.avoids_symlink_attacks, "unsafe generation pruning implementation")
                shutil.rmtree(directory)
                tx_sync_dir(self.journal)
            except (OSError, ComponentTransactionError):
                print("HYTR: superseded generation not pruned; evidence retained", file=__import__("sys").stderr)
        return True


"""Approved live component adapter. The canonical shell holds /run/hytr.lock.

D2 transaction semantics remain unchanged. D3 exposes the existing manager
and narrowly normalizes historical derived VERSION metadata before snapshot.
Production paths are fixed; Python-only fixture injection is not a CLI option.
"""
import contextlib
import fcntl
import platform
import signal
import sys
import time

COMPONENT_JOURNAL = Path("/var/lib/tt/component-transactions")
COMPONENT_INSTALLER = Path("/usr/local/sbin/hytr")
COMPONENT_CONF = Path("/etc/tt/tt.conf")
COMPONENT_LOCK = Path("/run/hytr.lock")
# Existing link UDP session timeout 120s plus WireGuard keepalive 25s
# and a small scheduling margin. Actual CI reconnect was observed at ~60s.
# This is a synchronous acceptance deadline after an actual restart only.
COMPONENT_LINK_CONVERGENCE = 150
# Historical upstream 2.14.0, already exercised in both upgrade orders by CI.
# This is a prior-state authorization, NEVER an install source or rollback target.
LEGACY_HY_MANIFEST_URL = "https://github.com/HyNetworks/hysteria/releases/download/app%2Fv2.14.0/hashes.txt"
LEGACY_HY_MANIFEST_SHA = "ab844879a3323b948c2fcd338c4d06a888255e44963b985ac98cd4b32e8a5627"
# Frozen historical v0.3.0 source 4a225ddecfd5f21aa130388a6be6dda6c5dfc6ee:
# hytr/client-checksums.txt and src/lib/gateway.sh. Prior state only.
LEGACY_CLIENT_PATH = Path("/opt/trusttunnel_client/trusttunnel_client-hytr-1.3.0-r1")
LEGACY_CLIENT_SHA = {
    "linux-x86_64": "8a1c256d70264d64e6cc37b56db0a3fba21c197f5bc6cf4916da775c582001c7",
    "linux-aarch64": "f420e49865be094bec3b8a1effa3c4f697d6512f8e73a9e6a9e8fcd44c5d8b33",
}
LEGACY_SB_SHA = {
    "linux-x86_64": "273e16c1c7881bee94d71e2e38f5bbb5e14971995fd8dd4e145394bf6d23311b",
    "linux-aarch64": "7c38264607307de3d2d715f231833b329d84720da4cfd820400ff7ec7ca0d5ea",
}
CLIENT_UNIT = "trusttunnel-client.service"
CLIENT_UNIT_PATH = Path("/etc/systemd/system") / CLIENT_UNIT
CLIENT_CONFIG_PATH = "/opt/trusttunnel_client/trusttunnel_client.toml"


def component_role_manifest(lock, role, mode, arch):
    names = selected_components(lock, role, mode, arch)
    files, executables = {}, {}
    for name in names:
        component, _ = resolve(lock, name, arch)
        path, unit = component_path(name, component), service_for(name)
        files[name] = (path, 0o755, 0, 0, unit)
        executables[unit] = path
        if component["verification"] == "sha256+gpg":
            files[name + "-sig"] = (path.with_name(path.name + ".sig"), 0o644, 0, 0, None)
            files[name + "-version"] = (path.parent / "VERSION", 0o644, 0, 0, None)
    # The versioned r1 -> r2 ExecStart transition is a managed journal
    # member, not an independent configuration rewrite. Keep this key in
    # subsequent manifests so retained generations remain recoverable.
    if "hytr-client" in names:
        files["hytr-client-unit"] = (CLIENT_UNIT_PATH, 0o644, 0, 0, CLIENT_UNIT)
    order = ("hytr-transport.service", "trusttunnel.service", "trusttunnel-client.service", "sing-box.service")
    return files, {unit: executables[unit] for unit in order if unit in executables}


def component_lifecycle(states):
    active = {unit: state["active"] for unit, state in states.items()}
    primary = [value for unit, value in active.items() if unit != "hytr-transport.service"]
    tx_require(len(set(primary)) <= 1, "partial primary role service state")
    tx_require(not any(primary) or active.get("hytr-transport.service", True),
               "active primary role requires active interserver transport")


def component_systemctl(*args, capture=False, timeout=90):
    return subprocess.run(["systemctl", *args], check=True, timeout=timeout,
                          text=True, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                          stderr=subprocess.PIPE).stdout


def component_wait_health(probe, seconds, clock=time.monotonic, pause=time.sleep):
    """Bounded synchronous convergence; no service or network repair actions.

    probe receives remaining seconds and must perform a real health check,
    not merely a status/version check. It may return False for a transient
    failure. The deadline is never extended by successive failures.
    """
    deadline = clock() + seconds
    while True:
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        if probe(remaining):
            return clock() <= deadline
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        pause(min(2.0, remaining))


class SystemdComponentServices:
    """Managed units; installation may explicitly admit not-yet-created units.

    Never creates a unit, changes its command, or starts an absent service.
    """
    def __init__(self, executables, bootstrap=False):
        self.executables = dict(executables)
        self.bootstrap = bootstrap
        self.legacy_client = None
        self._loaded_exec = {}
        self._health_states = None
        self._transport_restarted = False

    def restart(self, unit):
        if unit == "hytr-transport.service":
            self._transport_restarted = True
        component_systemctl("restart", unit)

    def take_transport_restart(self):
        value = self._transport_restarted
        self._transport_restarted = False
        return value

    def state(self, unit, recovery=False, deadline=None):
        tx_require(unit in self.executables, "unmanaged unit")
        properties = ("LoadState", "ActiveState", "UnitFileState", "MainPID", "FragmentPath", "ExecStart")
        try:
            raw = component_systemctl("show", unit, *("--property=" + p for p in properties),
                                      capture=True, timeout=component_remaining(deadline, 15))
        except subprocess.CalledProcessError as exc:
            if not self.bootstrap or not exc.stdout:
                raise
            raw = exc.stdout
            tx_require("LoadState=not-found" in raw.splitlines(), "unit query failed: " + unit)
        value = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
        # Actual systemd omits ExecStart entirely for LoadState=not-found.
        # Only that explicit clean bootstrap state may omit the property.
        tx_require(set(properties) - {"ExecStart"} <= set(value), "incomplete unit state: " + unit)
        if self.bootstrap and value["LoadState"] == "not-found":
            tx_require(value["ActiveState"] == "inactive" and value["MainPID"] == "0"
                       and value["UnitFileState"] in ("", "not-found")
                       and not value["FragmentPath"] and not value.get("ExecStart", "")
                       and not os.path.lexists("/etc/systemd/system/" + unit),
                       "not a clean absent managed unit: " + unit)
            self._loaded_exec.pop(unit, None)
            return {"active": False, "enabled": False}, "not-found"
        tx_require(set(properties) <= set(value) and value["LoadState"] == "loaded",
                   "unit not loaded or incomplete: " + unit)
        tx_require(value["FragmentPath"] == "/etc/systemd/system/" + unit,
                   "unit outside managed systemd directory: " + unit)
        paths = re.findall(r"(?:\{|;)\s*path=([^;]+?)\s*;", value["ExecStart"])
        allowed = [str(self.executables[unit])]
        if unit == CLIENT_UNIT and self.legacy_client is not None:
            allowed.append(str(self.legacy_client[0]))
        tx_require(len(paths) == 1 and paths[0] in allowed, "unexpected ExecStart: " + unit)
        self._loaded_exec[unit] = Path(paths[0])
        tx_require(value["UnitFileState"] in ("enabled", "disabled"), "ambiguous unit enable state: " + unit)
        active = value["ActiveState"]
        pid = int(value["MainPID"])
        tx_require(active in (("active", "inactive", "failed", "activating", "deactivating")
                              if recovery else ("active", "inactive")), "ambiguous unit activity: " + unit)
        tx_require(pid >= 0 and ((active == "active" and pid > 0)
                   or (active in ("inactive", "failed") and pid == 0)
                   or (recovery and active in ("activating", "deactivating"))), "inconsistent unit PID: " + unit)
        return {"active": active == "active", "enabled": value["UnitFileState"] == "enabled"}, active

    def capture(self, units):
        states = {unit: self.state(unit)[0] for unit in units}
        # The kernel checks this exact lifecycle against the saved generation
        # before invoking health. Do not silently accept a formerly active
        # client which exited successfully during the health window.
        self._health_states = states
        return states

    def legacy_client_loaded(self):
        if self.legacy_client is None or CLIENT_UNIT not in self.executables:
            return False
        self.state(CLIENT_UNIT)
        return self._loaded_exec.get(CLIENT_UNIT) == self.legacy_client[0]

    def _sync_legacy_client_unit(self, changed):
        # The kernel has already atomically committed/restored the unit file.
        # Reload PID1 only for the actual versioned path transition, never
        # merely because another service was updated or recovery was requested.
        if self.legacy_client is None or CLIENT_UNIT not in changed:
            return
        if not os.path.lexists(CLIENT_UNIT_PATH) and self.bootstrap:
            tx_require(self.state(CLIENT_UNIT, recovery=True)[1] == "not-found",
                       "missing existing managed client unit")
            return
        with os.fdopen(os.open(CLIENT_UNIT_PATH, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            st = os.fstat(stream.fileno())
            tx_require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1
                       and not st.st_mode & 0o7022 and st.st_size <= 65536,
                       "unsafe managed client unit")
            raw = stream.read(65537)
            tx_require(DurableComponentTransaction._stable(st)
                       == DurableComponentTransaction._stable(os.fstat(stream.fileno()))
                       == DurableComponentTransaction._stable(CLIENT_UNIT_PATH.lstat()),
                       "managed unit changed during read")
        paths = re.findall(rb"(?m)^ExecStart=([^\s]+)(?:[ \t]|$)", raw)
        tx_require(len(paths) == 1, "ambiguous managed client unit command")
        desired = Path(os.fsdecode(paths[0]))
        tx_require(desired in (self.legacy_client[0], self.executables[CLIENT_UNIT]),
                   "unexpected managed client unit destination")
        self.state(CLIENT_UNIT, recovery=True)
        if self._loaded_exec.get(CLIENT_UNIT) != desired:
            component_systemctl("daemon-reload")
            self.state(CLIENT_UNIT, recovery=True)
            tx_require(self._loaded_exec.get(CLIENT_UNIT) == desired,
                       "managed client unit reload did not apply")

    def activate(self, changed, saved):
        self._sync_legacy_client_unit(changed)
        for unit in changed:
            if saved[unit]["active"]:
                self.restart(unit)

    def restore(self, changed, saved):
        # Validate all units before changing any lifecycle state. A failed
        # component restart may leave a failed unit; this is recoverable.
        self._sync_legacy_client_unit(changed)
        current = {unit: self.state(unit, recovery=True) for unit in saved}
        for unit in reversed(tuple(saved)):
            state, activity = current[unit]
            if not saved[unit]["active"] and activity not in ("inactive", "not-found"):
                component_systemctl("stop", unit)
                if self.state(unit, recovery=True)[1] == "failed":
                    component_systemctl("reset-failed", unit)
        for unit in saved:
            state, _ = current[unit]
            if state["enabled"] != saved[unit]["enabled"]:
                component_systemctl("enable" if saved[unit]["enabled"] else "disable", unit)
        for unit in saved:
            if not saved[unit]["active"]:
                continue
            active, activity = current[unit][0]["active"], current[unit][1]
            if active and unit not in changed:
                continue
            # A crash before activation leaves the original executable running.
            # Restoring its original bytes on disk does not require restarting
            # that process (especially an otherwise healthy paired transport).
            if active and self.running_matches_disk(unit):
                continue
            if activity in ("failed", "activating", "deactivating"):
                component_systemctl("stop", unit)
                component_systemctl("reset-failed", unit)
            self.restart(unit)

    def running_matches_disk(self, unit, disk=None, deadline=None):
        path = self._loaded_exec.get(unit, self.executables[unit])
        disk = disk if disk is not None else disk_identity(path, deadline=deadline)
        if disk["state"] != "present":
            return False
        if unit == CLIENT_UNIT and self.legacy_client is not None and path == self.legacy_client[0]:
            if disk["sha256"] != self.legacy_client[1]:
                return False
        running = running_identity(unit, deadline=deadline)
        return (running["state"] == "running" and running.get("service_state") == "active"
                and running["sha256"] == disk["sha256"])

    def verify_running(self, deadline=None):
        try:
            for unit, path in self.executables.items():
                # During the already-bounded health check, systemd's existing
                # Restart=always policy may put TT into auto-restart. That is
                # a negative observation, not an accepted stopped service or
                # an unsafe identity exception. Strict capture remains intact.
                state, activity = self.state(unit, recovery=True, deadline=deadline)
                if activity not in ("active", "inactive", "not-found"):
                    return False
                if self._health_states is not None and state != self._health_states.get(unit):
                    return False
                path = self._loaded_exec.get(unit, path)
                disk = disk_identity(path, deadline=deadline)
                if self.bootstrap and activity == "not-found" and disk["state"] == "missing":
                    continue
                if disk["state"] != "present":
                    return False
                if unit == CLIENT_UNIT and self.legacy_client is not None and path == self.legacy_client[0]:
                    if disk["sha256"] != self.legacy_client[1]:
                        return False
                if state["active"] and not self.running_matches_disk(unit, disk, deadline):
                    return False
            component_remaining(deadline)
            return True
        except (TimeoutError, subprocess.TimeoutExpired):
            return False


def component_new_attrs(path):
    # Existing labels are preserved exactly by the kernel. A missing sidecar
    # requires the target pathname's policy, not the staging directory label.
    if not Path("/sys/fs/selinux/enforce").exists():
        return None
    context = subprocess.check_output(["matchpathcon", "-n", str(path)], text=True, timeout=10).strip()
    tx_require(context.count(":") >= 2 and "\n" not in context, "no SELinux context for new file")
    # Retain historical initial bin_t label for TT executables in Enforcing.
    # Existing labels are always retained byte-for-byte by the kernel.
    if (Path("/sys/fs/selinux/enforce").read_text().strip() == "1"
            and path.parent in (Path("/opt/trusttunnel"), Path("/opt/trusttunnel_client"))
            and (path.name in ("trusttunnel_endpoint", "trusttunnel_client")
                 or path.name.startswith("trusttunnel_client-hytr-")) and not path.name.endswith(".sig")):
        fields = context.split(":", 3)
        fields[2] = "bin_t"
        context = ":".join(fields)
    return {"security.selinux": base64.b64encode(context.encode() + b"\0").decode()}


def component_require_lock():
    tx_require(os.geteuid() == 0, "root required")
    fd = os.fstat(9)
    path = COMPONENT_LOCK.lstat()
    tx_require(stat.S_ISREG(path.st_mode) and path.st_uid == 0 and path.st_nlink == 1
               and not path.st_mode & 0o022 and (fd.st_dev, fd.st_ino) == (path.st_dev, path.st_ino),
               "expected existing global HYTR lock on fd 9")
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)


def component_installed_scope(role, mode):
    tx_require(disk_identity(COMPONENT_INSTALLER)["state"] == "present", "unsafe installed HYTR manager")
    fd = os.open(COMPONENT_CONF, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        tx_require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1
                   and not st.st_mode & 0o022 and st.st_size <= 1024 * 1024, "unsafe HYTR config")
        text = stream.read(1024 * 1024 + 1).decode("utf-8")
    values = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("EDITION", "ROLE", "LINK_MODE"):
            tx_require(key not in values, "duplicate HYTR role config")
            values[key] = value.strip('"')
    tx_require(values.get("EDITION") == "hytr" and values.get("ROLE") == role
               and values.get("LINK_MODE", "direct-tt") == mode, "installed role/mode mismatch")


def component_role_health(role, mode, services):
    # Use the existing role/link checks, never substitute a version smoke for
    # network health. An intentionally disabled primary with an active link
    # gets the link check only, not a forced startup or a gateway exit probe.
    code = r'''
set -uo pipefail
source <(sed '$d' /usr/local/sbin/hytr)
conf_load
[[ $(role) == "$1" && $(cf LINK_MODE direct-tt) == "$2" ]] || exit 1
if hytr_is_link && systemctl is-active --quiet hytr-transport; then
  hytr_link_check || exit 1
fi
if [[ $1 == server ]]; then
  if systemctl is-active --quiet trusttunnel; then srv_health || exit 1; fi
else
  HY_TUNNEL_OPTIONAL=0
  if systemctl is-active --quiet sing-box; then gw_health || exit 1; fi
fi
exit 0
'''
    def probe(remaining):
        deadline = time.monotonic() + remaining
        # The shell and its descendants (curl, systemctl, sleeps) share the
        # same deadline with subsequent executable identity verification.
        # Kill only this private check process group on timeout, not services.
        with subprocess.Popen(["bash", "-c", code, "hytr-component-health", role, mode],
                              start_new_session=True, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as child:
            try:
                status = child.wait(timeout=component_remaining(deadline, 125))
            except (TimeoutError, subprocess.TimeoutExpired):
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
                return False
        return status == 0 and services.verify_running(deadline=deadline)

    if services.take_transport_restart():
        # A listener restart may leave its remote UDP client reconnecting for
        # tens of seconds. Do not start a premature rollback while the original
        # role/link health checks can still converge. No retries of mutations.
        return component_wait_health(probe, COMPONENT_LINK_CONVERGENCE)
    return probe(125)


def component_legacy_hysteria(arch, work, checksum):
    asset = work / "legacy-hysteria-hashes.txt"
    acquire(LEGACY_HY_MANIFEST_URL, LEGACY_HY_MANIFEST_SHA, asset)
    filename = "hysteria-linux-" + ("amd64" if platform_of(arch) == "linux-x86_64" else "arm64")
    hashes = []
    for line in asset.read_text(encoding="utf-8").splitlines():
        pieces = line.split()
        if len(pieces) == 2 and pieces[1].lstrip("*").rsplit("/", 1)[-1] == filename:
            hashes.append(pieces[0].lower())
    return len(hashes) == 1 and tx_sha(hashes[0]) and checksum == hashes[0]


def component_legacy_singbox(arch, work, checksum):
    """Pinned historical archive, not a selectable install or rollback target."""
    platform_name = platform_of(arch)
    suffix = "amd64" if platform_name == "linux-x86_64" else "arm64"
    filename = "sing-box-1.14.6-linux-" + suffix + ".tar.gz"
    archive = work / filename
    acquire("https://github.com/SagerNet/sing-box/releases/download/v1.14.6/" + filename,
            LEGACY_SB_SHA[platform_name], archive)
    extracted = work / "legacy-sing-box"
    extracted.mkdir(mode=0o700)
    extract_selected(archive, extracted, ["sing-box"])
    return digest(extracted / "sing-box") == checksum


def component_legacy_client(manager, arch):
    """Authorize only the immutable r1 prior path, without executing it."""
    try:
        manager._dir(LEGACY_CLIENT_PATH.parent)
        old = manager._metadata(LEGACY_CLIENT_PATH, missing=True)
    except (OSError, ComponentTransactionError):
        return None
    expected = LEGACY_CLIENT_SHA[platform_of(arch)]
    if (old is not None and old["sha256"] == expected
            and (old["mode"], old["uid"], old["gid"]) == (0o755, 0, 0)):
        return LEGACY_CLIENT_PATH, expected
    return None


def component_stage_client_unit(manager, binary, work):
    """Stage only the approved r1 -> r2 ExecStart token, preserving all else."""
    path = manager.manifest["hytr-client-unit"][0]
    manager._dir(path.parent)
    old = manager._metadata(path)
    tx_require(old["size"] <= 65536, "oversized managed client unit")
    with os.fdopen(manager._open(path), "rb") as stream:
        raw = stream.read(65537)
    tx_require(hashlib.sha256(raw).hexdigest() == old["sha256"]
               and manager._matches(manager._metadata(path), old),
               "managed client unit changed during preparation")
    legacy = ("ExecStart=" + str(LEGACY_CLIENT_PATH) + " --config " + CLIENT_CONFIG_PATH).encode()
    desired = ("ExecStart=" + str(binary) + " --config " + CLIENT_CONFIG_PATH).encode()
    lines = raw.splitlines(keepends=True)
    tx_require(sum(line.startswith(b"ExecStart=") for line in lines) == 1
               and lines.count(legacy + b"\n") == 1,
               "unrecognized historical client unit command")
    staged = work / CLIENT_UNIT
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(b"".join(desired + b"\n" if line == legacy + b"\n" else line for line in lines))
    return staged, digest(staged)


def component_prepare_update(lock, role, mode, arch, name, work, manager, bootstrap=False):
    """Authenticate all dependencies, but mutate only the explicit selection.

    No arbitrary installed executable is run. Unsupported legacy identities
    are refused; D3 extends authorized migration using exact historical evidence.
    """
    names = selected_components(lock, role, mode, arch)
    requested = set(selected_components(lock, role, mode, arch, name))
    replacements = {}
    # The operation entry has already recovered pending state under the lock.
    # Preparation itself never mutates live paths.
    key = work / ADGUARD_KEY
    key.parent.mkdir(parents=True)
    key.write_bytes(base64.b64decode(EMBEDDED_GPG_KEY, validate=True))
    key.chmod(0o600)
    for item in names:
        component, asset = resolve(lock, item, arch)
        binary = prepare(lock, item, arch, work / item, native=True, root=work)
        expected = digest(binary)
        path = manager.manifest[item][0]
        manager._dir(path.parent)
        old = manager._metadata(path, missing=True)
        legacy_transition = (item == "hytr-client"
                             and isinstance(manager.services, SystemdComponentServices)
                             and manager.services.legacy_client_loaded())
        if legacy_transition:
            tx_require(item in requested, "historical client dependency; update complete compatible set")
            tx_require(old is None or old["sha256"] == expected,
                       "unapproved executable at new client path")
        elif old is None:
            tx_require(bootstrap and item in requested
                       and manager.services.state(service_for(item))[1] == "not-found",
                       "missing installed component; use installation/migration: " + item)
        elif old["sha256"] != expected:
            tx_require(item in requested, "unapproved dependency; update complete compatible set: " + item)
            authorized = ((item == "hysteria2" and component_legacy_hysteria(arch, work, old["sha256"]))
                          or (item == "sing-box" and component_legacy_singbox(arch, work, old["sha256"])))
            tx_require(authorized, "unknown installed identity; authorized migration required: " + item)
        if item == "sing-box":
            config = "/etc/sing-box/config.json"
            if not (bootstrap and not os.path.lexists(config)
                    and manager.services.state(service_for(item))[1] == "not-found"):
                subprocess.run([str(binary), "-D", "/var/lib/sing-box", "check", "-c", config],
                               check=True, capture_output=True, timeout=60)
        staged = {item: (binary, expected)}
        if legacy_transition:
            staged["hytr-client-unit"] = component_stage_client_unit(manager, path, work)
        if component["verification"] == "sha256+gpg":
            signature = binary.with_name(binary.name + ".sig")
            # The verified extractor owns this private staged sidecar. Do not
            # depend on inherited umask/default ACL for its effective mode.
            # Never normalize an unsafe existing live file in this operation.
            sigfd = os.open(signature, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                sigstat = os.fstat(sigfd)
                tx_require(stat.S_ISREG(sigstat.st_mode) and sigstat.st_uid == os.geteuid()
                           and sigstat.st_nlink == 1, "unsafe prepared signature")
                os.fchmod(sigfd, 0o600)
            finally:
                os.close(sigfd)
            version = binary.parent / "VERSION"
            vfd = os.open(version, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(vfd, "w", encoding="utf-8") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(component["tag"] + "\n")
            staged[item + "-sig"] = (signature, digest(signature))
            staged[item + "-version"] = (version, digest(version))
        if item not in requested:
            for field, (_, checksum) in staged.items():
                target, filemode, uid, gid, _ = manager.manifest[field]
                current = manager._metadata(target, missing=True)
                tx_require(current is not None and current["sha256"] == checksum
                           and (current["mode"], current["uid"], current["gid"]) == (filemode, uid, gid),
                           "unapproved unselected dependency metadata: " + field)
            continue
        replacements.update(staged)
    return replacements


def component_manager(lock, role, mode, arch, *, services=None, health=None, fault=None, bootstrap=False):
    files, executables = component_role_manifest(lock, role, mode, arch)
    services = services or SystemdComponentServices(executables, bootstrap=bootstrap)
    manager = DurableComponentTransaction(
        COMPONENT_JOURNAL, files, tuple(executables), services,
        health or (lambda: component_role_health(role, mode, services)),
        role + ":" + mode + ":" + platform_of(arch), EMBEDDED_LOCK_SHA256,
        state_validator=component_lifecycle, new_attrs=component_new_attrs, fault=fault)
    if "hytr-client-unit" in files and isinstance(services, SystemdComponentServices):
        services.legacy_client = component_legacy_client(manager, arch)
    return manager


@contextlib.contextmanager
def component_work(manager):
    """Private, bounded staging namespace; caller owns global mutation lock.

    No staged download is authoritative for rollback. A process killed during
    preparation or commit leaves only this known private workspace, removable
    after pending recovery has succeeded.
    """
    base = manager.journal.parent / "component-staging"
    manager._dir(base.parent)
    try:
        base.mkdir(mode=0o700)
        tx_sync_dir(base.parent)
    except FileExistsError:
        pass
    manager._dir(base, private=True)
    tx_require(shutil.rmtree.avoids_symlink_attacks, "unsafe staging cleanup implementation")
    children = list(base.iterdir())
    for child in children:
        tx_require(re.fullmatch(r"stage-[a-f0-9]{32}", child.name) is not None,
                   "unrecognized retained staging path")
        manager._dir(child, private=True)
    for child in children:
        shutil.rmtree(child)
    tx_sync_dir(base)
    work = base / ("stage-" + secrets.token_hex(16))
    work.mkdir(mode=0o700)
    try:
        yield work
    finally:
        try:
            manager._dir(work, private=True)
            shutil.rmtree(work)
            tx_sync_dir(base)
        except (OSError, ComponentTransactionError):
            print("HYTR: private staging cleanup incomplete", file=sys.stderr)


def component_version_migration(manager, replacements):
    """Regenerate only recognized unsafe historical VERSION sidecars.

    The caller has authenticated every selected artifact/dependency and
    recovered pending state. Never trust/read old VERSION contents, chmod an
    old inode or relax the generic transaction file guard. This establishes
    a safe monotonic baseline before durable executable snapshot/commit.
    """
    plans = []
    for key, (source, expected) in replacements.items():
        path, mode, uid, gid, unit = manager.manifest[key]
        manager._dir(path.parent)
        try:
            st = path.lstat()
        except FileNotFoundError:
            continue
        if key not in ("trusttunnel-server-version", "trusttunnel-client-version") or not st.st_mode & 0o022:
            manager._metadata(path)
            continue
        tx_require(path.name == "VERSION" and mode == 0o644 and unit is None
                   and uid == manager.owner and gid == manager.owner,
                   "invalid historical VERSION destination")
        # No symlink, hardlink, FIFO, foreign ownership or executable/special
        # mode. Old contents may be arbitrary because the file was writable.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            actual = os.fstat(fd)
            bits = stat.S_IMODE(actual.st_mode)
            tx_require(stat.S_ISREG(actual.st_mode) and actual.st_nlink == 1
                       and (actual.st_uid, actual.st_gid) == (uid, gid)
                       and bits & 0o600 == 0o600 and not bits & ~0o666
                       and bits & 0o022 and actual.st_size <= 256,
                       "unsafe historical VERSION metadata")
            attrs = manager._attrs(fd)
            tx_require(manager._stable(st) == manager._stable(actual)
                       == manager._stable(os.fstat(fd))
                       == manager._stable(path.lstat()), "historical VERSION changed during validation")
        finally:
            os.close(fd)
        component = key.removesuffix("-version")
        tx_require(component in replacements and component + "-sig" in replacements,
                   "VERSION migration requires authenticated executable and signature")
        live_binary = manager.manifest[component][0]
        live = manager._metadata(live_binary)
        tx_require(live["sha256"] == replacements[component][1],
                   "historical VERSION cannot authorize unknown executable")
        prepared = manager._metadata(source)
        tx_require(prepared["sha256"] == expected and prepared["size"] <= 32,
                   "invalid authenticated VERSION preparation")
        old = {"mode": bits, "xattrs": attrs}
        new = {**prepared, "mode": mode, "uid": uid, "gid": gid,
               "xattrs": tx_mode_attrs(old, mode)}
        plans.append((key, path, source, new, manager._stable(st)))
    if not plans:
        return
    index = manager._index()
    tx_require(index["pending"] is None, "recover pending transaction before VERSION migration")
    if index["accepted"] is not None:
        _, record = manager._record(index["accepted"])
        tx_require(not {key for key, *_ in plans} & {e["key"] for e in record["entries"]},
                   "unsafe VERSION conflicts with retained accepted generation")
    states = manager.services.capture(manager.units)
    manager._validate_units(states)
    manager._check_health(states)
    for key, path, source, new, identity in plans:
        manager._dir(path.parent)
        tx_require(manager._stable(path.lstat()) == identity,
                   "historical VERSION changed before regeneration")
        # Reuse the same fsync/atomic replacement/metadata verification.
        # A fixed private temp identity permits cleanup on an explicit retry
        # after interruption. Never snapshot or restore the unsafe old bytes.
        manager._replace("version-migration", key, source, new)
        print("HYTR: regenerated authenticated historical VERSION: " + key)


def component_update(lock, role, mode, arch, name=None, *, services=None, health=None, fault=None, migrate=False,
                     bootstrap=False):
    # Reject invalid explicit selection before any pending recovery or network I/O.
    selected_components(lock, role, mode, arch, name)
    tx_require(not bootstrap or name is None, "installation requires the complete compatible set")
    manager = component_manager(lock, role, mode, arch, services=services, health=health, fault=fault,
                                bootstrap=bootstrap)
    manager.recover()
    if bootstrap:
        # Fixed destinations only; never chmod or adopt an unsafe ancestor.
        # Missing directories are permitted only for not-yet-created managed units.
        manager.services.capture(manager.units)
        for key, (path, _, _, _, unit) in manager.manifest.items():
            parent = path.parent
            try:
                manager._dir(parent)
            except FileNotFoundError:
                item = key.removesuffix("-sig").removesuffix("-version")
                tx_require(manager.services.state(service_for(item))[1] == "not-found",
                           "missing directory for existing unit")
                manager._dir(parent.parent)
                parent.mkdir(mode=0o755)
                tx_sync_dir(parent.parent)
                manager._dir(parent)
    with component_work(manager) as work:
        replacements = component_prepare_update(lock, role, mode, arch, name, work, manager, bootstrap=bootstrap)
        if migrate:
            component_version_migration(manager, replacements)
        changed = manager.execute(replacements)
    return changed


def component_explicit_rollback(lock, role, mode, arch, *, services=None, health=None):
    """Authorize previous bytes against the current immutable approved set.

    Historical alternate locks/versions require separate approval and migration
    policy (D3/E). The retained emergency snapshot alone never authorizes them.
    """
    manager = component_manager(lock, role, mode, arch, services=services, health=health)
    manager.recover()
    tx_require(manager._index()["accepted"] is not None, "no retained accepted generation")
    with component_work(manager) as work:
        approved = component_prepare_update(lock, role, mode, arch, None, work, manager)
        def authorize(record, replacements):
            for entry in record["entries"]:
                key, old = entry["key"], entry["old"]
                _, mode_bits, uid, gid, _ = manager.manifest[key]
                if (key not in approved or old["sha256"] != approved[key][1]
                        or (old["mode"], old["uid"], old["gid"]) != (mode_bits, uid, gid)):
                    return False
            return True
        return manager.rollback(authorize)


def component_transaction_main(argv, action="update"):
    import argparse
    parser = argparse.ArgumentParser(description="HYTR approved component transaction")
    parser.add_argument("role", choices=("server", "gateway"))
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args(argv)
    try:
        component_require_lock()
        component_installed_scope(args.role, args.mode)
        lock = approved_lock(base64.b64decode(EMBEDDED_LOCK, validate=True), EMBEDDED_LOCK_SHA256)
        if action == "recover":
            tx_require(args.name is None, "invalid recovery request")
            manager = component_manager(lock, args.role, args.mode, platform.machine(), bootstrap=True)
            if manager.recover():
                print("HYTR: interrupted component transaction recovered")
            return 0
        if action == "pending":
            tx_require(args.name is None, "invalid pending-state request")
            manager = component_manager(lock, args.role, args.mode, platform.machine())
            return 2 if manager._index()["pending"] is not None else 0
        if action == "rollback":
            tx_require(args.name is None, "rollback applies to a retained complete generation")
            changed = component_explicit_rollback(lock, args.role, args.mode, platform.machine())
        else:
            tx_require(action in ("update", "bootstrap"), "unknown component transaction")
            changed = component_update(lock, args.role, args.mode, platform.machine(), args.name, migrate=True,
                                       bootstrap=action == "bootstrap")
        print("HYTR: component transaction accepted" if changed else "HYTR: approved components unchanged")
        return 0
    except ComponentTransactionError as exc:
        print("HYTR: " + str(exc), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, tarfile.TarError):
        print("HYTR: component preparation or transaction unavailable; inspect protected journal", file=sys.stderr)
    return 1


"""Read-only VPS component inspection; assembled with component_common.py.

The installer supplies exact approved lock bytes and the pinned signing key.
Neither installed binaries nor system configuration are executed or modified.
"""
import base64
import platform
import time

# Component names are resolved from the approved role/mode matrix, never from
# arbitrary user-supplied paths. Patched client path is versioned as before.
def component_path(name, component):
    if name == "hytr-client":
        return Path("/opt/trusttunnel_client") / component["binary"]
    return {
        "trusttunnel-server": Path("/opt/trusttunnel/trusttunnel_endpoint"),
        "trusttunnel-client": Path("/opt/trusttunnel_client/trusttunnel_client"),
        "sing-box": Path("/usr/local/bin/sing-box"),
        "hysteria2": Path("/usr/local/bin/hytr-hysteria"),
    }[name]


def approved_lock(raw, checksum):
    require(sha(checksum) and hashlib.sha256(raw).hexdigest() == checksum,
            "embedded lock SHA256 mismatch")
    return parse_lock(raw.decode("utf-8"))


def selected_components(lock, role, mode, arch, name=None):
    require(role in ("server", "gateway") and mode in MODES, "invalid HYTR role or mode")
    platform_of(arch)
    names = sorted(n for n, c in lock["components"].items()
                   if mode in c["role_modes"].get(role, []))
    require(bool(names), "no compatible approved components")
    if name is not None:
        require(name in names, "component not approved for this role/mode")
        return [name]
    return names


def component_remaining(deadline, ceiling=None):
    if deadline is None:
        return ceiling
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("component health deadline exceeded")
    return min(remaining, ceiling) if ceiling is not None else remaining


def stream_digest(fd, deadline=None):
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_size <= MAX_ASSET,
                "unsafe executable")
        h = hashlib.sha256()
        while True:
            component_remaining(deadline)
            block = stream.read(1024 * 1024)
            if not block:
                break
            h.update(block)
        component_remaining(deadline)
        end = os.fstat(stream.fileno())
        require((st.st_size, st.st_mtime_ns, st.st_ctime_ns) ==
                (end.st_size, end.st_mtime_ns, end.st_ctime_ns), "executable changed during read")
        return h.hexdigest(), st


def disk_identity(path, deadline=None):
    try:
        # O_NONBLOCK prevents waiting on a malicious FIFO. O_NOFOLLOW rejects
        # symlinks at the executable path; only read a regular, root-owned file.
        checksum, st = stream_digest(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), deadline)
        require(st.st_uid == 0 and not st.st_mode & 0o6022 and st.st_mode & 0o111,
                "unsafe executable owner or mode")
        now = path.lstat()
        require((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns) ==
                (now.st_dev, now.st_ino, now.st_mtime_ns, now.st_ctime_ns),
                "installed executable changed during read")
        return {"sha256": checksum, "state": "present"}
    except FileNotFoundError:
        return {"state": "missing", "sha256": None}
    except (OSError, ValueError):
        return {"state": "unreadable-or-unsafe", "sha256": None}


def service_for(name):
    return {
        "trusttunnel-server": "trusttunnel.service",
        "trusttunnel-client": "trusttunnel-client.service",
        "hytr-client": "trusttunnel-client.service",
        "sing-box": "sing-box.service",
        "hysteria2": "hytr-transport.service",
    }[name]


def service_snapshot(service, deadline=None):
    raw = subprocess.check_output(
        ["systemctl", "show", service, "--property=MainPID", "--property=ActiveState"],
        text=True, timeout=component_remaining(deadline, 8), stderr=subprocess.DEVNULL)
    values = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)
    return values["ActiveState"], int(values["MainPID"])


def running_identity(service, deadline=None):
    try:
        state, pid = service_snapshot(service, deadline=deadline)
        if pid == 0:
            return {"state": "stopped" if state in ("inactive", "failed") else "unknown",
                    "service_state": state, "sha256": None}
        require(pid > 0, "invalid service PID")
        checksum, st = stream_digest(os.open("/proc/%d/exe" % pid, os.O_RDONLY | os.O_NONBLOCK), deadline)
        require(service_snapshot(service, deadline=deadline) == (state, pid), "service changed during read")
        now = os.stat("/proc/%d/exe" % pid)
        require((st.st_dev, st.st_ino) == (now.st_dev, now.st_ino), "process executable changed")
        return {"state": "running", "service_state": state, "pid": pid, "sha256": checksum}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return {"state": "unknown", "sha256": None}


def inspect_component(lock, name, arch, action, work):
    component, asset = resolve(lock, name, arch)
    path = component_path(name, component)
    result = {"name": name, "approved_version": component["version"],
              "approved_asset_sha256": asset["sha256"],
              "verification": component["verification"], "path": str(path)}
    expected = asset["sha256"] if component["format"] == "binary" else None
    if action in ("check", "verify") and (action == "check" or expected is None):
        # Official archive SHA is NOT an installed binary SHA. Derive the
        # expected executable from a fresh authenticated approved archive.
        prepared = prepare(lock, name, arch, work / name, native=action == "check", root=work)
        expected = digest(prepared)
    result["approved_executable_sha256"] = expected
    if action == "check":
        result["availability"] = "verified"
        return result, True
    disk = disk_identity(path)
    running = running_identity(service_for(name))
    for item in (disk, running):
        if item["sha256"] is not None and expected is not None:
            item["approval"] = "approved" if item["sha256"] == expected else "mismatch"
        else:
            item["approval"] = "unknown"
        item["version"] = component["runtime_version"] if item["approval"] == "approved" else None
    result.update(installed=disk, running=running)
    # A stopped service is not a binary-integrity failure. A running service
    # must match the verified bytes, and unknown runtime state cannot pass.
    good = disk["approval"] == "approved" and (
        running["state"] == "stopped" or running["approval"] == "approved")
    return result, good


def inspect_main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="HYTR approved component inspection")
    parser.add_argument("action", choices=("status", "check", "verify"))
    parser.add_argument("role", choices=("server", "gateway"))
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("name", nargs="?")
    args = parser.parse_args(argv)
    try:
        lock = approved_lock(base64.b64decode(EMBEDDED_LOCK, validate=True), EMBEDDED_LOCK_SHA256)
        arch = platform.machine()
        names = selected_components(lock, args.role, args.mode, arch, args.name)
        # Temporary files only; no persistent cache or live configuration
        # writes during read-only inspection. Signatures use the existing key.
        with tempfile.TemporaryDirectory(prefix="hytr-inspect-") as directory:
            work = Path(directory)
            key = work / ADGUARD_KEY
            key.parent.mkdir(parents=True)
            key.write_bytes(base64.b64decode(EMBEDDED_GPG_KEY, validate=True))
            ok = True
            records = []
            for name in names:
                try:
                    record, good = inspect_component(lock, name, arch, args.action, work)
                except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, tarfile.TarError):
                    # No credentials or raw subprocess output in inspection logs.
                    record, good = {"name": name, "state": "verification-unavailable"}, False
                records.append(record)
                ok = ok and good
            print(json.dumps({"role": args.role, "mode": args.mode, "architecture": platform_of(arch),
                              "lock_sha256": EMBEDDED_LOCK_SHA256, "components": records},
                             ensure_ascii=False, indent=2, sort_keys=True))
            return 0 if args.action == "status" or ok else 1
    except (OSError, ValueError, KeyError, TypeError):
        print("HYTR: invalid approved lock or component selection", file=__import__("sys").stderr)
        return 1


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["_transaction-update"]:
        raise SystemExit(component_transaction_main(sys.argv[2:]))
    if sys.argv[1:2] == ["_transaction-rollback"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "rollback"))
    if sys.argv[1:2] == ["_transaction-bootstrap"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "bootstrap"))
    if sys.argv[1:2] == ["_transaction-recover"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "recover"))
    if sys.argv[1:2] == ["_transaction-pending"]:
        raise SystemExit(component_transaction_main(sys.argv[2:], "pending"))
    raise SystemExit(inspect_main())
HYTR_COMPONENT_PY_EOF
}
main "$@"
