#!/bin/bash
# DKMS may archive an existing module. Never let it pick among several copies.
set -euo pipefail
tree=${1:?missing kernel module tree}
modules=$(find "$tree/" \( -type f -o -type l \) -name 'nouveau.ko*' -print)
stock="$tree/kernel/drivers/gpu/drm/nouveau/nouveau.ko"
case "$modules" in
    "$stock"|"$stock.gz"|"$stock.xz"|"$stock.zst") [[ -f $modules && ! -L $modules ]] && exit 0 ;;
esac
echo "Expected one stock nouveau.ko under $tree. Remove any manual or other DKMS build first." >&2
echo "$modules" >&2
exit 1
