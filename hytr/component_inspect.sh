# shellcheck shell=bash
# D1 read-only entry point: use embedded code, never install a helper or touch
# current service/configuration state. Caller holds the existing global lock.
hytr_components_inspect() {
  local action=$1 component=${2:-}
  local -a args=("$action" "$(role)" "$(cf LINK_MODE direct-tt)")
  [[ -z $component ]] || args+=("$component")
  python3 -I - "${args[@]}" <<<"$(hytr_component_python)"
}
