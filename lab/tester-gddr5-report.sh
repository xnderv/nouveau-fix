#!/bin/bash
# Collect GDDR5 evidence for this boot, or the previous boot after a hang.
set -euo pipefail
boot=0
case "${1:-}" in
    "") ;;
    after-hang) boot=-1 ;;
    *) echo "Usage: bash lab/tester-gddr5-report.sh [after-hang]" >&2; exit 2 ;;
esac
umask 077
dir=$(mktemp -d "$HOME/nouveau-gddr5-$(date +%Y%m%d-%H%M%S)-XXXXXX")
sudo journalctl -k -b "$boot" --no-pager -o short-monotonic |
    awk 'tolower($0) ~ /nouveau/ && tolower($0) !~ /command line:/' > "$dir/kernel-nouveau.txt"
log="$dir/kernel-nouveau.txt"
if ! grep -q 'nouveau' "$log"; then
    echo "No nouveau kernel messages for boot $boot. Check journal availability." >&2
    exit 1
fi
{
    echo "Journal boot index: $boot"
    echo "Kernel release at collection: $(uname -r)"
    lspci -nn | grep -Ei 'VGA|3D controller|Display controller' || true
    if [[ $boot = 0 ]]; then
        for key in lab_mem_g5 lab_mem_new lab_gov; do
            path="/sys/module/nouveau/parameters/$key"
            if [[ -r $path ]]; then echo "$key=$(cat "$path")"; fi
        done
    fi
    grep -E 'LAB build|LAB g5: (GDDR5 memory scripts can be built|the GDDR5 memory script generator does not apply)|LAB: memory reclocking is not tested' "$log" | tail -10 || true
    awk '/LAB g5 dry .*: the recorded script read as/ {dry++}
         /LAB g5 auto .*: memory now [0-9]+ kHz/ {done++}
         /LAB g5 auto .*: REFUSED/ {refused++}
         END {printf "Recorded steps compared: %d\nGenerated steps completed: %d\nGenerated steps refused: %d\n", dry, done, refused}' "$log"
} | tee "$dir/report.txt"
tar -czf "$dir.tar.gz" -C "$dir" report.txt kernel-nouveau.txt
echo "Report: $dir.tar.gz"
