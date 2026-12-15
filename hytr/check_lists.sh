#!/usr/bin/env bash
set -euo pipefail
source <(sed '$d' dist/hytr.sh)
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
ETC=$fixture/etc; CONF=$ETC/tt.conf; EXC_D=$ETC/ru-direct.list; EXC_P=$ETC/ru-proxy.list
RULES_DIR=$fixture/rules; LOG=$fixture/log; mkdir -p "$ETC" "$RULES_DIR"; touch "$LOG"
py_source >"$fixture/embedded.py"
export TT_ETC=$ETC
py() { python3 -I "$fixture/embedded.py" "$@"; }
CFG=([ROLE]=gateway [RU_DIRECT]=1)
gw_apply() { echo apply >>"$fixture/applies"; [[ ! -e $fixture/fail-apply ]]; }
printf '# Раздел\nExample.COM\n// Комментарий\n\nпример.рф\nhttps://api.example.net/path\n*.child.example.net # inline\nexample.com\n' >"$fixture/input"
ru_exc_commit direct "$fixture/input" missing
cmp "$fixture/input" "$EXC_D"
[[ $(wc -l <"$fixture/applies") == 1 ]]
# Editor candidate invalid: no list modification, no application.
printf 'valid.test\ninvalid..test\n192.0.2.1\n' >"$fixture/bad"
hash=$(ru_exc_fingerprint "$EXC_D")
if ru_exc_commit direct "$fixture/bad" "$hash" 2>"$fixture/errors"; then exit 1; fi
grep -F ':2:' "$fixture/errors"; grep -F ':3:' "$fixture/errors"
cmp "$fixture/input" "$EXC_D"
[[ $(wc -l <"$fixture/applies") == 1 ]]
if ru_exc_commit direct "$fixture/bad" missing; then exit 1; fi
# CLI additions preserve comments and duplicates; overlap does not remove another list.
ru_exc_change proxy example.com
grep -Fx example.com "$EXC_P"; cmp "$fixture/input" "$EXC_D"
ru_exc_change direct another.test
grep -Fx '# Раздел' "$EXC_D"; grep -Fx '// Комментарий' "$EXC_D"
grep -Fx example.com "$EXC_P"
ru_exc_change del another.test
cmp "$fixture/input" "$EXC_D"
# Failed apply restores exact prior bytes. The simulated first apply fails, rollback succeeds.
gw_apply() { echo apply >>"$fixture/applies"; if [[ -e $fixture/fail-once ]]; then rm "$fixture/fail-once"; return 1; fi; }
touch "$fixture/fail-once"
printf 'replacement.test\n' >"$fixture/new"
if ru_exc_commit direct "$fixture/new" "$(ru_exc_fingerprint "$EXC_D")"; then exit 1; fi
cmp "$fixture/input" "$EXC_D"
# Empty and comment-only lists are valid; no-op does not reapply.
printf '# пусто\n// раздел\n\n' >"$fixture/empty"
ru_exc_commit direct "$fixture/empty" "$(ru_exc_fingerprint "$EXC_D")"
cmp "$fixture/empty" "$EXC_D"
before=$(wc -l <"$fixture/applies")
ru_exc_commit direct "$fixture/empty" "$(ru_exc_fingerprint "$EXC_D")"
[[ $(wc -l <"$fixture/applies") == "$before" ]]
# A genuinely zero-byte file is valid as well as a comment-only file.
: >"$fixture/zero"
ru_exc_commit proxy "$fixture/zero" "$(ru_exc_fingerprint "$EXC_P")"
[[ -f $EXC_P && ! -s $EXC_P ]]
python3 - "$fixture/embedded.py" "$fixture" <<'PY'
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
  gw_set() { [[ $* == "RU_DIRECT 1 RU_GENERATION $older" && $HY_TUNNEL_OPTIONAL == 1 ]] || return 1; echo "$*" >"$fixture/restore"; }
  ru_download() { echo 'unexpected network fetch' >&2; return 99; }
  systemctl() { return 0; }
  ru_enable
  grep -Fx "RU_DIRECT 1 RU_GENERATION $older" "$fixture/restore"
  ru_local_valid() { [[ $1 == "$newer" ]]; }
  gw_set() { echo 'unexpected reconfiguration' >&2; exit 99; }
  ru_download() { return 1; }
  if ru_update; then exit 1; fi
  # Failed service can recover a generation; intentionally stopped service must not start.
  ru_local_valid() { [[ $1 == "$older" ]]; }
  gw_set() { [[ $* == "RU_DIRECT 1 RU_GENERATION $older" && $HY_TUNNEL_OPTIONAL == 1 ]] || return 1; echo "$*" >"$fixture/restore-failed"; }
  systemctl() { [[ $1 == is-failed ]]; }
  ru_enable
  grep -Fx "RU_DIRECT 1 RU_GENERATION $older" "$fixture/restore-failed"
  systemctl() { return 1; }
  if (ru_enable); then exit 1; fi
  ru_local_valid() { return 1; }
  if ru_local_restore; then exit 1; fi
)
echo 'PASS R11 editor validation, rollback, comments, empty lists, overlap, offline generation selection'
