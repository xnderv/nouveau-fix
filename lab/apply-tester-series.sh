#!/bin/bash
# Apply the tester series to a Nouveau source directory. The third argument
# can point to fresh lab patches being checked before regeneration installs them.
set -euo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
src=$1
logs=$2
series=$3
shift 3
upstream="$KIT/docs/upstream"
clock="$series/lab/0002-LAB-fermi-reclock-instrumented.patch"
patches=(
    "$upstream/v2-0001-drm-nouveau-idle-channel-before-engobj-dtor.patch"
    "$upstream/v3-0001-drm-nouveau-therm-nv50-mask-pwm-update-bit.patch"
    "$upstream/v3-0002-drm-nouveau-therm-gf119-mask-pwm-update-bit.patch"
    "$clock"
    "$series/patches/0004-LAB-pmu-perf-load.patch"
    "$series/lab/0007-LAB-fermi-memory-reclock.patch"
    "$@"
)
mkdir -p "$logs"
for p in "${patches[@]}"; do
    strip=1
    # The upstream mail diffs use paths from the Linux root.
    if [[ $p == "$upstream/"* ]]; then strip=5; fi
    args=(--batch --forward --no-backup-if-mismatch -d "$src" "-p$strip")
    if [[ $p == "$clock" ]]; then
        for variant in "$clock" "${clock%.patch}"-v*.patch; do
            if [[ -r $variant ]] && patch "${args[@]}" --dry-run -s < "$variant" > /dev/null 2>&1; then
                p=$variant
                break
            fi
        done
    fi
    name=$(basename "$p")
    if [[ ! -r $p ]]; then echo "Missing patch: $p" >&2; exit 1; fi
    if ! patch "${args[@]}" --dry-run -s < "$p" > "$logs/dry.txt" 2>&1; then
        cat "$logs/dry.txt" >&2
        echo "$name does not apply to these sources." >&2
        exit 1
    fi
    patch "${args[@]}" < "$p" > "$logs/patch-$name.txt"
    note=""
    if grep -q fuzz "$logs/patch-$name.txt"; then note=" (with fuzz — please mention it)"; fi
    echo "  applied $name$note"
done
