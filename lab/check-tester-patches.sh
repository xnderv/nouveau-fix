#!/bin/bash
# Exercise the packaged tester series on a disposable Nouveau tree.
set -euo pipefail
export LC_ALL=C
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
pkg=$(bash "$here/dkms-install.sh" --stage "$tmp")
ref=${1:?pass a Linux ref, stable, or a local Linux source directory}
if [[ -d $ref/drivers/gpu/drm/nouveau ]]; then
    cp -R "$ref/drivers/gpu/drm/nouveau" "$tmp/nouveau"
else
    if [[ $ref == stable ]]; then
        version=$(curl -fsSL --retry 3 --max-time 60 https://www.kernel.org/releases.json |
            jq -er '.latest_stable.version')
        ref=v$version
    fi
    bash "$pkg/lab/fetch-nouveau.sh" "$ref" "$tmp/linux"
    mv "$tmp/linux/drivers/gpu/drm/nouveau" "$tmp/nouveau"
fi
bash "$pkg/lab/apply-tester-series.sh" "$tmp/nouveau" "$tmp/logs" "$pkg"
if grep -H 'with fuzz' "$tmp"/logs/patch-*.txt; then
    echo "Patch context changed. Review before accepting fuzz." >&2
    exit 1
fi
