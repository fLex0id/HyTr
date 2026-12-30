#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
dest=$(realpath -m "${1:?output directory}")
mkdir -p "$dest"
export GOTOOLCHAIN=local
export CGO_ENABLED=0
[[ $(go version | awk '{print $3}') == go1.27.5 ]]
go mod download
go mod verify
go build -trimpath -o "$dest/hytr-link" ./cmd/hytr-link
go build -trimpath -o "$dest/hytr-load" ./lab/qualification/load
go build -trimpath -o "$dest/hytr-p1" ./lab/qualification/security
go build -trimpath -o "$dest/hytr-fault" ./lab/qualification/fault
# official locked archive and binary, not an arbitrary current build
case $(uname -m) in
 x86_64) arch=amd64; archive=46c37c49897680f296d2af2b142ddc02fce6f9db139ffbf51b61389f6c22be2a; executable=e65b2468a3da341e2e12f0497014d3ce8456d512483f512f4e629721e61ebe0c;;
 aarch64) arch=arm64; archive=7dcf7445d816d8a0069255625a70836bb1ff5750c7422d8a13ce74c0a3a19ff6; executable=25f3bfbd90da712229163f835ad8e786cf530453e6ea63bbeba838fd1a0cd586;;
 *) exit 78;;
esac
pkg="sing-box-1.14.12-linux-$arch"
curl --fail --location --silent --show-error --max-time 180 "https://github.com/SagerNet/sing-box/releases/download/v1.14.12/$pkg.tar.gz" -o "$dest/$pkg.tar.gz"
echo "$archive  $dest/$pkg.tar.gz" | sha256sum -c -
tar -xOf "$dest/$pkg.tar.gz" "$pkg/sing-box" > "$dest/sing-box"
chmod 0755 "$dest/sing-box"
echo "$executable  $dest/sing-box" | sha256sum -c -
"$dest/sing-box" version
"$dest/hytr-link" version
go version -m "$dest/hytr-link"
(cd "$dest"; sha256sum hytr-link hytr-load hytr-p1 hytr-fault sing-box > SHA256SUMS)
