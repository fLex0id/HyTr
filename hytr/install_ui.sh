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
      note "2. VPS-1: bash hytr.sh install → пункт 3 → роль шлюза; введите ключ TrustTunnel." ;;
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
  mhead "Основной режим"
  mi 1 "Reverse Link (рекомендуется)"
  note "     VPS-2 инициирует соединение с VPS-1."
  note "     Начните с VPS-1; TrustTunnel в приватном канале."
  note "     VPS-1 (п. 1) → VPS-2 (п. 4) → VPS-1 (hytr install)"
  mhead "Альтернативные режимы"
  mi 2 "Direct Link"
  note "     VPS-1 инициирует соединение с VPS-2."
  note "     Начните с VPS-2; TrustTunnel в приватном канале."
  note "     VPS-2 (п. 2) → VPS-1 (п. 4)"
  mi 3 "Direct TrustTunnel"
  note "     Прямое соединение без дополнительного транспорта"
  note "     Начните с VPS-2"
  note "     VPS-2 (п. 3, сервер) → VPS-1 (п. 3, шлюз)"
  mhead "Сопряжение и выход"
  mi 4 "Подключить второй VPS"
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
          note "ПЕРЕЙДИТЕ НА VPS-1: bash hytr.sh install → пункт 3 → роль шлюза."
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
HYTR_PACKAGES_APPROVED= HYTR_OPTIONAL_PACKAGES= HYTR_DEPS_READY=0
# Local package database first. Aliases cover split Debian packages and
# the minimal curl provider shipped by EL. Never consult a remote index here.
hytr_package_present() {
  case $PM in
    apt) [[ $(dpkg-query -W -f='${Status}' -- "$1" 2>/dev/null) == *' ok installed' ]] ;;
    dnf) rpm -q -- "$1" >/dev/null 2>&1 ;;
    *) return 1 ;;
  esac
}
hytr_package_ready() {
  local package=$1 commands=$1 cmd
  case $package in
    ca-certificates) commands=; [[ -s /etc/ssl/certs/ca-certificates.crt || -s /etc/pki/tls/certs/ca-bundle.crt ]] || return 1 ;;
    python3-venv) commands=; python3 -c 'import venv,ensurepip' >/dev/null 2>&1 || return 1 ;;
    dnsutils) commands=dig ;;
    bind-utils) commands=dig ;;
    gnupg|gnupg2) commands=gpg ;;
    nftables) commands=nft ;;
    iproute|iproute2) commands='ip ss' ;;
    util-linux) commands=flock ;;
    wireguard-tools) commands='wg wg-quick' ;;
    policycoreutils) commands=restorecon ;;
    policycoreutils-python-utils) commands=semanage ;;
    epel-release) commands= ;;
  esac
  for cmd in $commands; do command -v "$cmd" >/dev/null || return 1; done
  hytr_package_present "$package" && return 0
  case $PM:$package in
    apt:dnsutils) hytr_package_present bind9-dnsutils ;;
    apt:gnupg) hytr_package_present gpg ;;
    dnf:curl) hytr_package_present curl-minimal ;;
    dnf:gnupg2) hytr_package_present gnupg2-minimal ;;
    *) return 1 ;;
  esac
}
pkg_install() {
  local package extra= need_epel=0
  local -a missing=() repair=()
  for package in "$@"; do
    hytr_package_ready "$package" && continue
    if hytr_package_present "$package"; then repair+=("$package")
    else
      missing+=("$package")
      case $PM:$package in dnf:qrencode|dnf:certbot) need_epel=1 ;; esac
    fi
  done
  if (( need_epel )) && ! hytr_package_present epel-release; then extra=epel-release; fi
  (( ${#missing[@]} + ${#repair[@]} )) || return 0
  local ask=0
  for package in $extra "${missing[@]}" "${repair[@]}"; do
    [[ $HYTR_PACKAGES_APPROVED == *" $package "* ]] || ask=1
  done
  if [[ ${HYTR_ACCEPT_DOWNLOADS:-0} != 1 && $ask == 1 ]]; then
    [[ -t 0 ]] || { err "Требуется HYTR_ACCEPT_DOWNLOADS=1 для пакетов: $extra ${missing[*]} ${repair[*]}"; return 1; }
    printf 'Отсутствуют: %s\nТребуют восстановления: %s\n' "$extra ${missing[*]}" "${repair[*]}" >/dev/tty
    [[ -z ${HYTR_OPTIONAL_PACKAGES:-} ]] || printf 'Только при выборе соответствующего режима: %s\n' "$HYTR_OPTIONAL_PACKAGES" >/dev/tty
    yesno "Разрешить загрузку и установку этих пакетов с зависимостями?" n >/dev/tty 2>&1 || { err "Установка отменена"; return 1; }
    HYTR_PACKAGES_APPROVED=" $HYTR_OPTIONAL_PACKAGES "
  fi
  if [[ -n $extra ]]; then hytr_package_run "$extra" || return 1; fi
  if (( ${#missing[@]} )); then hytr_package_run "${missing[@]}" || return 1; fi
  if (( ${#repair[@]} )); then HYTR_REPAIR=1 hytr_package_run "${repair[@]}" || return 1; fi
  for package in "${missing[@]}" "${repair[@]}"; do
    hytr_package_ready "$package" || { err "Пакет не готов: $package"; return 1; }
  done
}
hytr_dependencies() {
  local target=$1 mode=$2
  local -a packages=(python3 ca-certificates curl tar openssl qrencode util-linux nftables)
  HYTR_OPTIONAL_PACKAGES=
  case $PM in
    apt) packages+=(gnupg iproute2 dnsutils)
      [[ $target == server && $mode == direct-tt ]] || packages+=(python3-venv) ;;
    dnf) packages+=(gnupg2 iproute bind-utils policycoreutils) ;;
    *) return 1 ;;
  esac
  if [[ $target == server ]]; then
    packages+=(nginx)
    [[ $PM != dnf ]] || packages+=(policycoreutils-python-utils)
  elif [[ $target == join ]]; then
    HYTR_OPTIONAL_PACKAGES="nginx (VPS-2)"
    [[ $PM != dnf ]] || HYTR_OPTIONAL_PACKAGES+=" policycoreutils-python-utils"
  fi
  if [[ $mode != direct-tt ]]; then packages+=(wireguard-tools); fi
  if ! command -v certbot >/dev/null && [[ ! -x /opt/certbot/bin/certbot ]]; then
    case $target:${HYTR_SERVER_CERT_MODE:-${ACME_CLIENT:-}}:${HY_CERT_MODE:-} in
      server:certbot:*) packages+=(certbot) ;;
      *) HYTR_OPTIONAL_PACKAGES+=" certbot (при необходимости выпуска)"
         [[ $PM != dnf ]] || HYTR_OPTIONAL_PACKAGES+=" epel-release" ;;
    esac
  fi
  pkg_install "${packages[@]}" || return 1
  HYTR_DEPS_READY=1
}

hytr_package_run() {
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
