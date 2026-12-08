#!/bin/bash
# One-run capture for a tester whose card misbehaves with the lab build (08.12.2026; first use: GF119 in an Optimus laptop,
# where on some level raises the card stopped answering for seconds and something outside the governor kept asking for
# the top level). It changes ONE thing, for the second half of the run only: the PCIe link speed change at a level switch
# is turned off (lab_pcie=0) and put back at the end. Everything else is reading.
#
#   bash lab/tester-capture.sh            about 7 minutes, from a terminal on your desktop; it loads the card itself for 20 s
#                                         in each phase, the rest of the time use the machine as you did when the problem showed
#   bash lab/tester-capture.sh 120        phase length in seconds (default 180)
#
# Needs the lab build of 08.12.2026 or later (lines "LAB level request", "LAB level decision", "LAB pcie:", "LAB alive").
# Result: one archive in the current directory, without your host name. Asks for sudo once.
set -u
export PATH="$PATH:/usr/sbin:/sbin"
PH="${1:-180}"
PRM=/sys/module/nouveau/parameters
OUT="$(mktemp -d)"; NAME="nouveau-capture-$(date +%Y%m%d-%H%M)"
say() { echo "$(date +%T) $*" | tee -a "$OUT/steps.txt"; }
die() { echo "STOP: $*"; exit 1; }

[ -d "$PRM" ] || die "the nouveau module is not loaded"
[ -e "$PRM/lab_pcie" ] || die "this is not the lab build (no lab_pcie) - install it first: bash lab/tester-build.sh install, then reboot"
sudo -v || die "sudo is needed (to read the PCI link state and to switch one module parameter)"
journalctl -k -b 0 --no-pager 2>/dev/null | grep -q "LAB build" || sudo journalctl -k -b 0 --no-pager | grep -q "LAB build" || die "no 'LAB build' line in the kernel log of this boot"
J() { sudo journalctl -k -b 0 --no-pager -o short-precise "$@" | sed -E 's/^([^ ]+ +[^ ]+ [^ ]+) [^ ]+ /\1 /'; }   # drop the host name

GPU="$(basename "$(readlink -f /sys/module/nouveau/drivers/pci:nouveau/0000:* 2>/dev/null | head -n 1)")"
[ -n "$GPU" ] || GPU="$(lspci -D -d 10de: | awk '$2 ~ /VGA|3D/ {print $1; exit}')"
[ -n "$GPU" ] || die "no NVIDIA device found"
PORT="$(basename "$(dirname "$(readlink -f "/sys/bus/pci/devices/$GPU")")")"

state() {   # $1 = label
    {
        echo "=== $1, $(date '+%F %T')"
        echo "kernel $(uname -r); nouveau srcversion $(cat /sys/module/nouveau/srcversion 2>/dev/null)"
        echo "lab_gov=$(cat $PRM/lab_gov 2>/dev/null) lab_pcie=$(cat $PRM/lab_pcie) lab_nv_xbarmem=$(cat $PRM/lab_nv_xbarmem 2>/dev/null)"
        for s in /sys/class/power_supply/*; do [ -e "$s/type" ] && echo "power supply $(basename "$s"): type $(cat "$s/type") online $(cat "$s/online" 2>/dev/null) status $(cat "$s/status" 2>/dev/null)"; done
        echo "GPU $GPU: runtime PM status $(cat /sys/bus/pci/devices/$GPU/power/runtime_status 2>/dev/null), control $(cat /sys/bus/pci/devices/$GPU/power/control 2>/dev/null)"
        echo "--- link, GPU $GPU:";  sudo lspci -vv -s "$GPU"  2>/dev/null | grep -E "LnkCap:|LnkSta:|LnkCtl2?:" | sed 's/^[ \t]*/  /'
        echo "--- link, port $PORT:"; sudo lspci -vv -s "$PORT" 2>/dev/null | grep -E "LnkCap:|LnkSta:|LnkCtl2?:" | sed 's/^[ \t]*/  /'
        echo "--- pstate file:"; sudo sh -c 'cat /sys/kernel/debug/dri/*/pstate' 2>/dev/null | sed 's/^/  /' 
    } >> "$OUT/state.txt" 2>&1
}
count() {   # $1 = since, $2 = until, $3 = label
    local j; j="$(sudo journalctl -k -b 0 --no-pager --since "$1" --until "$2")"
    say "$3: level changes $(echo "$j" | grep -c 'LAB pstate [0-9]*: done'), raises asked from outside the kernel $(echo "$j" | grep 'LAB level request' | grep -vc 'kworker'), 'card does not answer' $(echo "$j" | grep -c 'LAB alive'), nouveau timeouts $(echo "$j" | grep -c 'nouveau.*timeout')"
}

P0="$(cat $PRM/lab_pcie)"
restore() { echo "$P0" | sudo tee $PRM/lab_pcie >/dev/null; }
trap 'restore; say "interrupted: lab_pcie put back to $P0"; exit 1' INT TERM

# A short load of our own at the start of each phase, so that every run has at least one raise and one descent to look at:
# glxgears on the NVIDIA adapter (DRI_PRIME=1 selects it on a laptop with two adapters; harmless on a desktop card).
load() {
    command -v glxgears >/dev/null || { say "  (no glxgears - no load of our own; package mesa-utils / mesa-demos)"; return; }
    say "  load: glxgears on the NVIDIA adapter for 20 s"
    DRI_PRIME=1 vblank_mode=0 timeout 20 glxgears >/dev/null 2>&1 || true
}
T0="$(date '+%F %T')"
say "capture: GPU $GPU behind port $PORT; two phases of $PH s. Use the machine as you did when the problem showed (the same programs)."
state "before"
say "phase A: as the build is (lab_pcie=$P0)"
load; sleep "$PH"; TA="$(date '+%F %T')"
state "after phase A"
count "$T0" "$TA" "phase A"
echo 0 | sudo tee $PRM/lab_pcie >/dev/null
say "phase B: PCIe link speed change at a level switch turned OFF (lab_pcie=0)"
load; sleep "$PH"; TB="$(date '+%F %T')"
state "after phase B"
count "$TA" "$TB" "phase B"
sudo journalctl -k -b 0 --no-pager --since "$T0" | grep -q "LAB pstate" && ! sudo journalctl -k -b 0 --no-pager --since "$T0" | grep -q "LAB level decision" && say "NOTE: levels changed but there are no 'LAB level decision' lines - this build is older than 08.12.2026; please rebuild (git pull; bash lab/tester-build.sh; bash lab/tester-build.sh install; reboot) and run again"
restore; trap - INT TERM
say "lab_pcie put back to $P0"

J --since "$T0" > "$OUT/journal-capture.txt"
J | grep -E "nouveau|LAB|vga_switcheroo|pcieport|ACPI.*(GFX|PEG|_DSM)|optimus" > "$OUT/journal-boot-nouveau.txt"
# who else may be switching levels: services and processes with nouveau / nvidia / pstate / gpu in the name (names only)
{ systemctl list-units --type=service --state=running --no-legend 2>/dev/null | awk '{print $1}' | grep -iE "nouveau|nvidia|pstate|gpu|optimus|bumblebee|prime|tlp|power" ; echo ---; ps -eo comm= | sort -u | grep -iE "nouveau|nvidia|pstate|gpu|optimus|bumblebee|prime"; } > "$OUT/who-else.txt" 2>/dev/null
tar -czf "$NAME.tar.gz" -C "$OUT" . && rm -rf "$OUT"
echo
echo "Done. Please send this file: $PWD/$NAME.tar.gz"
