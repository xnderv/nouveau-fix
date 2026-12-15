#!/bin/bash
# Regenerate the three lab patches from the full lab source tree and test
# them with the same upstream submissions and patch selection as tester-build.
set -euo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$(realpath "${SRC:-$HOME/Home/nouveau-build/lab-vbios-src/nouveau}")"
W="${W:-$HOME/Home/nouveau-build/regen}"
KHDR="${KHDR:-/lib/modules/$(uname -r)/build}"
mkdir -p "$W"
W=$(cd "$W" && pwd)
stage=$(mktemp -d "$W/series-XXXXXX")
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/lab" "$stage/patches"

versions=(v7.0.14 v7.2.11 v7.3 v6.12.115)
for tag in "${versions[@]}"; do
    if [[ ! -d "$W/up-$tag" ]]; then
        git clone -q --filter=blob:none --no-checkout --depth 1 --branch "$tag" https://github.com/gregkh/linux.git "$stage/linux"
        git -C "$stage/linux" sparse-checkout set drivers/gpu/drm/nouveau
        git -C "$stage/linux" checkout -q
        cp -r "$stage/linux/drivers/gpu/drm/nouveau" "$W/up-$tag"
        rm -rf "$stage/linux"
    fi
done

# Generate lab diffs against the same upstream fixes as the tester build.
# Otherwise the next regeneration silently folds MEMX fixes back into 0007.
base="$stage/upstream"
cp -rH "$W/up-v7.0.14" "$base"
bash "$KIT/lab/apply-tester-series.sh" "$base" "$stage/log-upstream" --upstream-only
clock=0002-LAB-fermi-reclock-instrumented
perf=0004-LAB-pmu-perf-load.patch
memory=0007-LAB-fermi-memory-reclock.patch
clock_files=(include/nvkm/subdev/clk.h include/nvkm/subdev/gpio.h nvkm/engine/device/ctrl.c
             nvkm/subdev/clk/base.c nvkm/subdev/clk/gf100.c nvkm/subdev/gpio/base.c
             nvkm/subdev/gpio/gf119.c nvkm/subdev/volt/base.c nvkm/subdev/volt/gpio.c)
perf_files=(nvkm/subdev/pmu/fuc/gf100.fuc3.h nvkm/subdev/pmu/fuc/gf119.fuc4.h
            nvkm/subdev/pmu/fuc/perf.fuc nvkm/subdev/pmu/gf100.c nvkm/subdev/pmu/gf119.c
            nvkm/subdev/pmu/priv.h)
file_diff() {
    # diff returns 1 for a difference. All other errors must stop regeneration.
    diff -u --label "a/$1" --label "b/$1" "$2" "$3" || [[ $? == 1 ]]
}

for tag in v7.0.14 v7.2.11 v7.3; do
    case "$tag" in
        v7.0.14) name="$clock.patch" ;;
        v7.2.11) name="$clock-v7.2.patch" ;;
        v7.3)    name="$clock-v7.3.patch" ;;
    esac
    for f in "${clock_files[@]}"; do
        original="$base/$f"
        # The lab clock core incorporates upstream clock fixes. Use each
        # kernel's baseline for this file. For the other files, carry only the
        # lab changes so unrelated upstream changes survive (e.g. ctrl.c).
        if [[ $f == nvkm/subdev/clk/base.c ]]; then original="$W/up-$tag/$f"; fi
        file_diff "$f" "$original" "$SRC/$f"
    done > "$stage/lab/$name"
done

sed '/^--- a\//,$d' "$KIT/patches/$perf" > "$stage/patches/$perf"
for f in "${perf_files[@]}"; do
    file_diff "$f" "$base/$f" "$SRC/$f"
done >> "$stage/patches/$perf"

ram=nvkm/subdev/fb/ramgf100.c
memx=nvkm/subdev/pmu/memx.c
python3 -I "$KIT/lab/memgen-gddr5-driver.py" "$stage/ramgf100.c" "$SRC/$ram"
{
    file_diff "$ram" "$base/$ram" "$stage/ramgf100.c"
    file_diff "$memx" "$base/$memx" "$SRC/$memx"
} > "$stage/lab/$memory"

for tag in "${versions[@]}"; do
    tree="$stage/$tag"
    cp -rH "$W/up-$tag" "$tree"
    bash "$KIT/lab/apply-tester-series.sh" "$tree" "$stage/log-$tag" "$stage"
    echo "Tester series applied on $tag"
done

# Compare the full lab tree (including the HDMI SCDC fix) with
# the working sources. ramgf100.c also includes the generated GDDR5 block.
tree="$stage/v7.0.14"
full="$stage/full"
cp -r "$tree" "$full"
patch --batch --forward --no-backup-if-mismatch -s -d "$full" -p1 < "$KIT/patches/0003-nouveau-disp-hdmi-without-scdc-below-340mhz.patch"
python3 - "$full" "$SRC" "$ram" "$stage/ramgf100.c" <<'PY'
from pathlib import Path
import filecmp
import sys
full, src, ram, generated = map(Path, sys.argv[1:])
for p in full.rglob('*'):
    # Cached source trees can contain backup files left by patch.
    if p.is_file() and p.suffix != '.orig':
        f = p.relative_to(full)
        expected = generated if f == ram else src / f
        if not expected.is_file() or not filecmp.cmp(p, expected, shallow=False):
            sys.exit(f"Full lab tree differs from the working source at {f}")
PY

if ! make -C "$KHDR" M="$tree" -j"$(nproc)" modules > "$W/build.log" 2>&1; then
    tail -25 "$W/build.log"; exit 1
fi
echo "Tester build passed: $(modinfo -F srcversion "$tree/nouveau.ko")"
if grep -liE "/home/[a-z]|$(hostname)|$USER@" "$stage"/lab/*.patch "$stage/patches/$perf"; then
    echo "Local user or host details in generated patches" >&2; exit 1
fi
cp "$stage"/lab/*.patch "$KIT/lab/"
cp "$stage/patches/$perf" "$KIT/patches/"
