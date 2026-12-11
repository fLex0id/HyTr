#!/usr/bin/env bash
# Isolated historical q2048 rebuild. It never publishes or updates approved assets.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/../.." && pwd)
source_tree=$(realpath -- "$1")
out=$(realpath -m -- "$2")
[[ ! -e $out && ! -L $out ]] || { echo "Output already exists" >&2; exit 1; }
python3 "$root/build/component_registry.py" check
# Resolve the exact source/patch inputs from the approved historical registry.
readarray -t inputs < <(python3 - "$root" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]) / "build"))
import component_registry as reg
c = reg.load()["components"]["hysteria2"]
if c["kind"] != "patched" or c["version"] != "2.14.0-q2048-r1":
    raise SystemExit("This historical recipe is not approved for a different version")
if len(c["source_inputs"]) != 4:
    raise SystemExit("Unknown Go module input layout")
print(c["source_commit"])
print(c["runtime_version"])
print(*c["source_inputs"], sep="\n")
PY
)
[[ ${#inputs[@]} == 6 ]] || { echo "Incomplete component inputs" >&2; exit 1; }
commit=${inputs[0]}
version=${inputs[1]}
fork_ref=${inputs[2]}
module_version=${inputs[3]}
module_sum=${inputs[4]}
mod_sum=${inputs[5]}
[[ $fork_ref =~ ^apernet/quic-go@[0-9a-f]{40}$ ]] || exit 1
[[ $(git -C "$source_tree" rev-parse HEAD) == "$commit" ]] || { echo "Unexpected upstream revision" >&2; exit 1; }
[[ -z $(git -C "$source_tree" status --porcelain) ]] || { echo "Dirty upstream" >&2; exit 1; }
export GOTOOLCHAIN=local GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
export CGO_ENABLED=0 GOOS=linux GOAMD64=v1 GOARM64=v8.0
unset GOFLAGS GOWORK
[[ $(go env GOVERSION) == go1.26.0 ]] || { echo "Expected Go 1.26.0" >&2; exit 1; }
mkdir -p "$(dirname "$out")"
mkdir -m 700 "$out"
tmp=$(mktemp -d)
# The original Go binary embeds this local replacement path even with -trimpath.
# Reproducing the historical bytes therefore requires exactly the historical path.
quic_path=/home/runner/work/_temp/quic-q2048
[[ ${RUNNER_TEMP:-} == /home/runner/work/_temp && ! -e $quic_path && ! -L $quic_path ]] ||
  { echo "Historical rebuild requires the isolated original runner path" >&2; exit 1; }
mkdir -m 700 "$quic_path"
cleanup() {
  rm -rf -- "$tmp" "$quic_path"
}
trap cleanup EXIT
# Use a true clone, not a worktree: Go VCS stamping must see a real .git directory.
git clone --no-hardlinks --no-checkout "$source_tree" "$tmp/upstream"
git -C "$tmp/upstream" checkout --detach "$commit"
cd "$tmp/upstream"
[[ -d .git && $(git rev-parse HEAD) == "$commit" && -z $(git status --porcelain) ]] || exit 1
# Exact workspace checksum delta observed in the first audit. The dependency
# versions in the approved and reconstructed buildinfo matched, but the
# upstream workspace had missing/stale go.mod checksums for those versions.
sum_patch="$root/components/hysteria2/patches/workspace-sums.patch"
git apply --check "$sum_patch"
git apply "$sum_patch"
expected_sum=$(git hash-object go.work.sum)
[[ $expected_sum == 85f6069* ]] || exit 1
cp go.work.sum "$out/go.work.sum"
git diff -- go.work.sum > "$out/observed-sums.diff"
grep -F "github.com/apernet/quic-go $module_version" core/go.mod
(cd app; GOWORK=off go mod download -json "github.com/apernet/quic-go@$module_version") > "$out/module.json"
module=$(python3 - "$out/module.json" "$module_sum" "$mod_sum" "${fork_ref#*@}" <<'PY'
import json, sys
from pathlib import Path
data = json.loads(Path(sys.argv[1]).read_text())
if data["Sum"] != sys.argv[2] or data["GoModSum"] != sys.argv[3]:
    raise SystemExit("Go module checksum mismatch")
if "Origin" in data and data["Origin"]["Hash"] != sys.argv[4]:
    raise SystemExit("Go module origin mismatch")
print(data["Dir"])
PY
)
cp -a "$module"/. "$quic_path/"
chmod -R u+w "$quic_path"
patch="$root/components/hysteria2/patches/quic-queues.patch"
git -C "$quic_path" apply --check "$patch"
git -C "$quic_path" apply "$patch"
go work edit -replace "github.com/apernet/quic-go=$quic_path"
# The pinned Go sum files are the trust inputs for all other modules.
# Do not silently accept new dependency versions/checksums.
for arch in amd64 arm64; do
  name=$(python3 "$root/build/component_registry.py" asset-name hysteria2 "$arch")
  GOARCH="$arch" go build -buildvcs=true -trimpath -ldflags "-s -w -X github.com/apernet/hysteria/app/v2/cmd.appVersion=v$version -X github.com/apernet/hysteria/app/v2/cmd.appType=experiment" -o "$out/$name" ./app
  go version -m "$out/$name" > "$out/$name.buildinfo"
done
# Verify only the exact, pre-pinned workspace sum changed.
test "$(git diff --name-only -- '*.mod' '*.sum')" = go.work.sum
test "$(git hash-object go.work.sum)" = "$expected_sum"
for arch in amd64 arm64; do
  name=$(python3 "$root/build/component_registry.py" asset-name hysteria2 "$arch")
  grep -F "vcs.revision=$commit" "$out/$name.buildinfo"
  grep -F "vcs.modified=true" "$out/$name.buildinfo"
done
git diff -- go.work > "$out/workspace.diff"
cp "$patch" "$out/queue.patch"
cp LICENSE.md "$out/LICENSE"
cp "$module/LICENSE" "$out/QUIC-LICENSE"
printf '%s\n' "$commit" > "$out/upstream-commit.txt"
(cd "$out"; sha256sum hysteria-q2048-amd64 hysteria-q2048-arm64 > SHA256SUMS)
# Preserve diagnostic candidate artifacts even if historical bytes do not match.
status=0
for arch in amd64 arm64; do
  name=$(python3 "$root/build/component_registry.py" asset-name hysteria2 "$arch")
  if python3 "$root/build/component_registry.py" verify-file hysteria2 "$arch" "$out/$name"; then
    printf '%s PASS\n' "$arch" >> "$out/comparison.txt"
  else
    printf '%s FAIL (not an approved binary)\n' "$arch" >> "$out/comparison.txt"
    status=1
  fi
done
cat "$out/comparison.txt"
exit "$status"
