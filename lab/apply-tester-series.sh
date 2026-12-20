#!/bin/bash
# Apply the tester series to a Nouveau source directory. The third argument
# can point to fresh lab patches being checked before regeneration installs them,
# or be --upstream-only to prepare the baseline for those patches.
# --check-upstream reports what the kernel needs without changing its sources.
set -euo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
upstream="$KIT/docs/upstream"
fixes=(
    "$upstream/v2-0001-drm-nouveau-idle-channel-before-engobj-dtor.patch"
    "$upstream/v3-0001-drm-nouveau-therm-nv50-mask-pwm-update-bit.patch"
    "$upstream/v3-0002-drm-nouveau-therm-gf119-mask-pwm-update-bit.patch"
    "$upstream/v1-0001-drm-nouveau-pmu-propagate-memx-send-errors.patch"
    "$upstream/v1-0002-drm-nouveau-fb-propagate-gf100-ram-exec-errors.patch"
)
# Use this same file list for the DKMS snapshot.
clock_path=lab/0002-LAB-fermi-reclock-instrumented.patch
load_path=patches/0004-LAB-pmu-perf-load.patch
memory_path=lab/0007-LAB-fermi-memory-reclock.patch
if [[ ${1:-} == --list ]]; then
    cd "$KIT"
    printf '%s\n' "${fixes[@]#"$KIT"/}" "$clock_path" "${clock_path%.patch}"-v*.patch "$load_path" "$memory_path"
    exit 0
fi
src=$1
logs=$2
series=$3
shift 3
mkdir -p "$logs"
# Each mail patch has Linux-root paths. Match all hunks without fuzz.
# A failed forward application alone is not evidence of a backport.
# In a subdirectory of another checkout git apply can silently skip all
# paths, even with --no-index. Always resolve the diff from the source dir.
apply=(env -u GIT_DIR -u GIT_WORK_TREE GIT_CEILING_DIRECTORIES="$(realpath "$src/..")"
       git -C "$src" apply --no-index -p5)
action=applied
forward=(--verbose)
result=0
if [[ $series == --check-upstream ]]; then
    forward+=(--check)
    action="would apply"
fi
for p in "${fixes[@]}"; do
    name=${p##*/}
    log="$logs/patch-$name.txt"
    if [[ ! -r $p ]]; then echo "Missing patch: $p" >&2; exit 1; fi
    if "${apply[@]}" --check --reverse "$p" > /dev/null 2>&1; then
        echo "  already present $name" | tee "$log"
    elif "${apply[@]}" "${forward[@]}" "$p" > "$log" 2>&1; then
        echo "  $action $name" | tee -a "$log"
    else
        cat "$log" >&2
        echo "$name does not match in either direction. Check for a partial or modified backport." | tee -a "$log" >&2
        if [[ $series != --check-upstream ]]; then exit 1; fi
        result=1
    fi
done
if [[ $series == --upstream-only || $series == --check-upstream ]]; then exit "$result"; fi

clock="$series/$clock_path"
patches=(
    "$clock"
    "$series/$load_path"
    "$series/$memory_path"
    "$@"
)
for p in "${patches[@]}"; do
    args=(--batch --forward --no-backup-if-mismatch -d "$src" -p1)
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
