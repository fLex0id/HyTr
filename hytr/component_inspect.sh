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
