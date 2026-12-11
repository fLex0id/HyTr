# shellcheck shell=bash
# D1 read-only entry point: use embedded code, never install a helper or touch
# current service/configuration state. Caller holds the existing global lock.
hytr_components_inspect() {
  local action=$1 component=${2:-}
  local -a args=("$action" "$(role)" "$(cf LINK_MODE direct-tt)")
  [[ -z $component ]] || args+=("$component")
  python3 -I - "${args[@]}" <<<"$(hytr_component_python)"
}

# D2b internal bridge. D3 will route the existing public lifecycle commands
# through this adapter. Caller must hold the inherited global lock.
hytr_components_update() {
  local name=${1:-}
  local -a args=("_transaction-update" "$(role)" "$(cf LINK_MODE direct-tt)")
  [[ -z $name ]] || args+=("$name")
  python3 -I - "${args[@]}" <<<"$(hytr_component_python)"
}
