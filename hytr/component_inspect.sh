# shellcheck shell=bash
# D1 read-only entry point: use embedded code, never install a helper or touch
# current service/configuration state. Caller holds the existing global lock.
hytr_components_inspect() {
  local action=$1 component=${2:-}
  local -a args=("$action" "$(role)" "$(cf LINK_MODE direct-tt)")
  [[ -z $component ]] || args+=("$component")
  python3 -I - "${args[@]}" 3<&0 <<<"$(hytr_component_python)"
}

# Common public and internal mutation bridge. Caller holds the global lock.
hytr_components_update() {
  local name=${1:-}
  local -a args=("_transaction-update" "$(role)" "$(cf LINK_MODE direct-tt)")
  [[ -z $name ]] || args+=("$name")
  python3 -I - "${args[@]}" 3<&0 <<<"$(hytr_component_python)"
}

hytr_components_rollback() {
  python3 -I - _transaction-rollback "$(role)" "$(cf LINK_MODE direct-tt)" 3<&0 <<<"$(hytr_component_python)"
}
hytr_components_usage() {
  printf '%s\n' 'hytr components [update [NAME]|rollback|status [NAME]|check [NAME]|verify [NAME]]' \
    'Без параметров — обновление полного совместимого набора из утверждённого реестра.' \
    'rollback — только разрешённое предыдущее поколение; аварийное восстановление выполняется автоматически при следующей операции.'
}

# Initial install/resume only, after the protected HYTR role is established.
# The same durable manager owns all bytes; it never creates/starts units.
hytr_components_bootstrap() {
  python3 -I - _transaction-bootstrap "$(role)" "$(cf LINK_MODE direct-tt)" 3<&0 <<<"$(hytr_component_python)"
}

# A failed apply must not make an older installer overwrite pending component
# recovery evidence. Nonzero (pending or unreadable) is always fail-closed.
hytr_components_pending() {
  python3 -I - _transaction-pending "$(role)" "$(cf LINK_MODE direct-tt)" 3<&0 <<<"$(hytr_component_python)"
}

# Called under the same global lock before service/config mutation. Ordinary
# read-only commands and service guards must not acquire/recover recursively.
hytr_components_recover() {
  [[ -e $STATE/component-transactions || -L $STATE/component-transactions ]] || return 0
  python3 -I - _transaction-recover "$(role)" "$(cf LINK_MODE direct-tt)" "$@" 3<&0 <<<"$(hytr_component_python)"
}

# Only clean installs enter here. Do not claim a packaged/foreign unit or
# replace a pre-existing binary at a managed destination.
hytr_clean_targets() {
  local target=$1 mode=$2 unit state
  local -a units=()
  if [[ $target != server ]]; then
    units+=(sing-box trusttunnel-client)
    [[ ! -e /etc/sing-box && ! -L /etc/sing-box && ! -e /var/lib/sing-box && ! -L /var/lib/sing-box ]] || return 1
    if [[ -e $SB_BIN || -L $SB_BIN ]]; then
      hytr_singbox_matches && [[ $(stat -c '%u:%g:%a:%h' "$SB_BIN") == 0:0:755:1 ]] || return 1
      CFG[HYTR_KEEP_SB]=1
    fi
  fi
  if [[ $target != gateway ]]; then units+=(trusttunnel); fi
  if [[ $mode != direct-tt ]]; then
    units+=(hytr-transport)
    [[ ! -e $HYTR_HYSTERIA_BIN && ! -L $HYTR_HYSTERIA_BIN ]] || return 1
  fi
  for unit in "${units[@]}"; do
    state=$(systemctl show "$unit.service" -p LoadState --value 2>/dev/null) || :
    [[ $state == not-found && ! -L /etc/systemd/system/$unit.service ]] ||
      { err "Обнаружена независимая служба $unit.service"; return 1; }
  done
}
