#!/usr/bin/env bash
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
ETC=$d/etc; CONF=$ETC/tt.conf; EXC_D=$ETC/ru-direct.list; EXC_P=$ETC/ru-proxy.list
RULES_DIR=$d/rules; LOG=$d/log; mkdir -p "$ETC" "$RULES_DIR"; touch "$LOG"
py_source >"$d/embedded.py"
export TT_ETC=$ETC
py() { python3 -I "$d/embedded.py" "$@"; }
CFG=([ROLE]=gateway [RU_DIRECT]=1)
gw_apply() { echo apply >>"$d/applies"; [[ ! -e $d/fail-apply ]]; }
printf '# Раздел\nExample.COM\n// Комментарий\n\nпример.рф\nhttps://api.example.net/path\n*.child.example.net # inline\nexample.com\n' >"$d/input"
ru_exc_commit direct "$d/input" missing
cmp "$d/input" "$EXC_D"
[[ $(wc -l <"$d/applies") == 1 ]]
# Editor candidate invalid: no list modification, no application.
printf 'valid.test\ninvalid..test\n192.0.2.1\n' >"$d/bad"
hash=$(ru_exc_fingerprint "$EXC_D")
if ru_exc_commit direct "$d/bad" "$hash" 2>"$d/errors"; then exit 1; fi
grep -F ':2:' "$d/errors"; grep -F ':3:' "$d/errors"
cmp "$d/input" "$EXC_D"
[[ $(wc -l <"$d/applies") == 1 ]]
if ru_exc_commit direct "$d/bad" missing; then exit 1; fi
# CLI additions preserve comments and duplicates; overlap does not remove another list.
ru_exc_change proxy example.com
grep -Fx example.com "$EXC_P"; cmp "$d/input" "$EXC_D"
ru_exc_change direct another.test
grep -Fx '# Раздел' "$EXC_D"; grep -Fx '// Комментарий' "$EXC_D"
grep -Fx example.com "$EXC_P"
ru_exc_change del another.test
cmp "$d/input" "$EXC_D"
# Failed apply restores exact prior bytes. The simulated first apply fails, rollback succeeds.
gw_apply() { echo apply >>"$d/applies"; if [[ -e $d/fail-once ]]; then rm "$d/fail-once"; return 1; fi; }
touch "$d/fail-once"
printf 'replacement.test\n' >"$d/new"
if ru_exc_commit direct "$d/new" "$(ru_exc_fingerprint "$EXC_D")"; then exit 1; fi
cmp "$d/input" "$EXC_D"
# Empty and comment-only lists are valid; no-op does not reapply.
printf '# пусто\n// раздел\n\n' >"$d/empty"
ru_exc_commit direct "$d/empty" "$(ru_exc_fingerprint "$EXC_D")"
cmp "$d/empty" "$EXC_D"
before=$(wc -l <"$d/applies")
ru_exc_commit direct "$d/empty" "$(ru_exc_fingerprint "$EXC_D")"
[[ $(wc -l <"$d/applies") == "$before" ]]
python3 - "$d/embedded.py" "$d" <<'PY'
import importlib.util, pathlib, sys
s=importlib.util.spec_from_file_location("embedded",sys.argv[1])
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
d=pathlib.Path(sys.argv[2])
assert m.read_domains(str(d/"input")) == ["example.com","xn--e1afmkfd.xn--p1ai","api.example.net","child.example.net"]
assert m.read_domains(m.EXC_DIRECT)==[]
assert m.read_domains(str(d/"missing"))==[]
assert m.domain_overlaps(["example.com","api.other.test"],["child.example.com","other.test","example.com"]) == [("api.other.test","other.test"),("example.com","child.example.com"),("example.com","example.com")]
PY
# Offline activation selection: keep current if valid, otherwise choose older valid generation.
(
  older=gen-20261201000000-AbCd12
  newer=gen-20261208000000-EfGh34
  mkdir "$RULES_DIR/$older" "$RULES_DIR/$newer"
  CFG[RU_GENERATION]=$newer
  ru_local_valid() { [[ $1 == "$older" ]]; }
  gw_set() { [[ $* == "RU_DIRECT 1 RU_GENERATION $older" && $HY_TUNNEL_OPTIONAL == 1 ]]; echo "$*" >"$d/restore"; }
  ru_download() { echo 'unexpected network fetch' >&2; return 99; }
  systemctl() { return 0; }
  ru_enable
  grep -Fx "RU_DIRECT 1 RU_GENERATION $older" "$d/restore"
  ru_local_valid() { return 1; }
  if ru_local_restore; then exit 1; fi
)
echo 'PASS R11 editor validation, rollback, comments, empty lists, overlap, offline generation selection'
