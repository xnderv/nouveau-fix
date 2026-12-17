#!/bin/bash
# One-shot check of the lab build on any Fermi card (21.11.2026): as much as one run can tell us, so testers don't have to come
# back many times. Works with any set of performance levels (03/07/0f, or 07/0f on GF119/GF117) and on laptops with two GPUs.
# Every stage is written to the result file as soon as it finishes, so if the machine hangs, what came before is kept.
#
#   bash lab/tester-check.sh              — all stages, about 6–8 minutes; one monitor, other programs closed
#   bash lab/tester-check.sh sleep        — the same plus stage 6: the whole computer sleeps 20 s and wakes up by itself,
#                                           twice (at the lowest and at the top level); you'll be asked whether the picture
#                                           on the screen was normal. Only if suspend works on this computer at all.
#   bash lab/tester-check.sh after-hang   — after a hang and a reboot: collects the kernel log of the previous boot
#
# Stages: 1 system and card; 2 clocks at every level, measured by the card's own clock counters; 3 fifty manual switches
# between the lowest and the top level; 4 the automatic governor under load (glxgears on the NVIDIA GPU) and at rest;
# 5 on laptops: the NVIDIA GPU goes to sleep and wakes up — load counting and the governor must start again; 6 (only with "sleep") the whole
# computer sleeps and wakes up; 7 the log.
# At the end it prints the path of one archive — please attach that to your issue or e-mail.
set -uo pipefail
umask 077
PRM=/sys/module/nouveau/parameters
STAMP="$(date +%Y%m%d-%H%M%S)"
KIT="$(cd "$(dirname "$0")/.." && pwd)"
# результат — в домашнюю папку тестировщика; на нашей тестовой машине (метка .lab-machine) — в results/check
BASE="$HOME"; [ -e "$KIT/.lab-machine" ] && BASE="$KIT/results/check" && mkdir -p "$BASE"
DIR="$BASE/nouveau-check-$STAMP"; mkdir "$DIR" || exit 2; OUT="$DIR/check.txt"
say() { echo "$(date +%T) $*" | tee -a "$OUT"; sync; }
# kernel log lines of nouveau / the lab build, without the host name and the root UUID (the archive may be posted publicly)
klog() { sudo -n journalctl -k "$@" --no-pager --no-hostname -o short-monotonic 2>/dev/null | grep -E "nouveau|LAB[ :]" \
         | sed -E 's/^([A-Z][a-z]{2} +[0-9]+ [0-9:]{8}) [^ ]+ kernel: /\1 /; s/nouveau [0-9a-f:.]+: //; s/(root|resume)=[^ ]+/\1=…/g'; }

if [ "${1:-}" = after-hang ]; then
    sudo -v || exit 1
    klog -b -1 > "$DIR/previous-boot-nouveau.txt"
    LAST="$(ls -dt "$BASE"/nouveau-check-*/ 2>/dev/null | sed -n 2p)"
    [ -n "$LAST" ] && cp "$LAST/check.txt" "$DIR/check-before-hang.txt" 2>/dev/null
    tar -czf "$DIR.tar.gz" -C "$(dirname "$DIR")" "$(basename "$DIR")"
    echo "Collected. Please attach: $DIR.tar.gz"; exit 0
fi

[ -e "$PRM/lab_cntr_sys" ] || { echo "The lab build is not loaded — install it first (docs/TESTING-core.md)"; exit 1; }
MODE="${1:-}"
[ -z "$MODE" ] || [ "$MODE" = sleep ] || { echo "Use sleep, after-hang or no argument."; exit 2; }
[ "$MODE" != sleep ] || command -v rtcwake >/dev/null || { echo "rtcwake is missing"; exit 2; }
command -v python3 >/dev/null && [ -r "$KIT/lab/tester-validate.py" ] || { echo "Need python3 and lab/tester-validate.py"; exit 2; }
# Use the same NVIDIA device for PRIME, power management and clock readback.
shopt -s nullglob
cards=(/sys/bus/pci/drivers/nouveau/????:??:??.?/drm/card[0-9]*)
[ "${#cards[@]}" -eq 1 ] || { echo "Expected one GPU bound to Nouveau."; exit 2; }
card=${cards[0]}
BDF=$(basename "${card%/drm/*}")
PWR="/sys/bus/pci/devices/$BDF/power"
minor=$(cut -d: -f2 "$card/dev") || exit 2
PS="/sys/kernel/debug/dri/$minor/pstate"
sudo -v && sudo -n test -r "$PS" || { echo "Cannot access $PS"; exit 2; }
PC0=$(cat "$PWR/control") && G0=$(cat "$PRM/lab_gov") && C0=$(cat "$PRM/lab_cntr_sys") || exit 2
params() {
    local key val
    for key in lab_core lab_mem lab_mem_only lab_mem_gen lab_mem_g5 lab_mem_new lab_mem_replay lab_gov_nv lab_gov_two; do
        val=$(cat "$PRM/$key") || return 1
        echo "$key=$val"
    done
}
params > "$DIR/params.txt" || { echo "Cannot read lab settings"; exit 2; }
FULL=0
if grep -qx lab_core=Y "$DIR/params.txt" && grep -qx lab_mem=Y "$DIR/params.txt" && grep -qx lab_mem_only=N "$DIR/params.txt"; then
    FULL=1
fi

write() { printf '%s\n' "$2" | sudo -n tee "$1" >/dev/null; }
w() { write "$PRM/$1" "$2" && [ "$(cat "$PRM/$1")" = "$2" ]; }
now() { date '+%F %T.%6N'; }
TIMEOUTS=$(cat "$PRM/lab_perf_timeouts") || exit 2
T0=$(now)
GP=
RESULT=INCOMPLETE
BOOT=
partial() { say "Incomplete: $*"; exit 2; }
fail() { RESULT=FAIL; say "Test failure: $*"; exit 1; }
finish() {
    local rc=$? want="$G0"
    trap - EXIT
    trap '' INT TERM HUP
    if [ -n "$GP" ]; then
        kill "$GP" 2>/dev/null
        wait "$GP" 2>/dev/null
    fi
    w lab_cntr_sys "$C0" || { say "Could not restore clock counters."; RESULT=FAIL; }
    write "$PWR/control" "$PC0" || { say "Could not restore power control."; RESULT=FAIL; }
    if [ "$rc" -ne 0 ] && [ "$RESULT" = PASS ]; then RESULT=INCOMPLETE; fi
    if [ "$FULL" = 1 ]; then
        case "$RESULT" in
            PASS) want=2 ;;
            FAIL) want=0 ;;
        esac
    fi
    if ! w lab_gov "$want"; then
        RESULT=FAIL
        say "Could not confirm lab_gov=$want. Check the module settings before continuing."
        if [ "$FULL" = 1 ]; then w lab_gov 0 || say "Unable to stop the governor. Reboot to the stock image."; fi
    fi
    say "$RESULT. Final lab_gov=$(cat "$PRM/lab_gov")."
    case "$RESULT" in
        PASS) say "Automatic core and memory reclocking remains enabled for this boot."
              say "Boot options for everyday testing (boot configuration unchanged):"
              printf '%s\n' "$BOOT" | tee -a "$OUT" ;;
        FAIL) rc=1 ;;
        *) [ "$rc" -ne 0 ] || rc=2 ;;
    esac
    klog -b 0 > "$DIR/kernel-nouveau.txt" || say "Full boot journal unavailable."
    kill "$KEEP" 2>/dev/null
    if tar -czf "$DIR.tar.gz" -C "$BASE" "$(basename "$DIR")"; then
        echo "Please attach: $DIR.tar.gz"
    else
        echo "Archive failed. Logs are in $DIR"
        rc=1
    fi
    exit "$rc"
}
( while sleep 50; do sudo -n -v 2>/dev/null || exit; done ) & KEEP=$!
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

awake() { write "$PWR/control" on || partial "Cannot wake the card"; sleep 1; }
sample() {
    local reading
    reading=$(sudo -n cat "$PS" | grep -E '^(AC|DC):') || partial "Cannot read current clocks"
    echo "$1 $reading" >> "$DIR/clocks.log" || partial "Cannot save clocks"
    if [ "$1" = load ] || [ "$1" = rest ]; then say "  $1 $reading"; fi
}
lvl() {
    write "$PS" "$1" || fail "Could not request $1"
    sleep "${2:-2}"
    sample "$1"
}
# Only this run's GPU messages count. Keep the unabridged boot log for diagnosis.
health() {
    local bad='Xid|\bFAULT\b|DATA_ERROR|ILLEGAL_MTHD|ТАЙМ-АУТ|ОСТАЛСЯ НА PLL|channel .*killed|g84_bar_flush|AER:.*(Uncorrected|Fatal)|DPC: containment|GPU lockup|timed out|job timeout|does not answer|not at the target|outside the designed range|LAB .*ret -[0-9]|error setting pstate|no generated step follows'
    klog -b 0 --since "$T0" > "$DIR/run.log" || partial "Cannot verify the kernel log"
    if [ "$(cat "$PRM/lab_perf_timeouts")" != "$TIMEOUTS" ]; then fail "PMU load query timeout"; fi
    if grep -Ei "$bad" "$DIR/run.log" | tail -n 4 >> "$OUT"; then fail "GPU error in run.log"; fi
    if [ "$FULL" = 1 ]; then
        if grep -Eiq 'memory untouched|память не трогаю' "$DIR/run.log"; then fail "Memory transition rejected"; fi
        if grep -Eiq 'memory SKIPPED|memory stays at|no memory reclock support' "$DIR/run.log"; then
            partial "The driver skipped memory reclocking"
        fi
    fi
}

validate_run() {
    local evidence
    [ "$FULL" = 1 ] || return 0
    evidence=$(python3 -I "$KIT/lab/tester-validate.py" "$DIR" "$@")
    case $? in
        0) if [ "$#" = 0 ]; then
               [ -n "$evidence" ] || partial "No validated boot options"
               BOOT=$evidence
           fi ;;
        1) fail "$evidence" ;;
        *) partial "$evidence" ;;
    esac
}

awake
say "=== 1. system and card"
{
  echo "kernel $(uname -r); module $(cat /sys/module/nouveau/srcversion)"
  L1="$(klog -b 0 | grep -m1 "LAB build" || true)"; echo "${L1:-(no LAB build line)}"
  lspci -nn | grep -iE "vga|3d|display"
  echo "NVIDIA GPU $BDF: power control '$PC0', runtime status '$(cat "$PWR/runtime_status" 2>/dev/null || echo -)'"
  echo "connected displays: $(for c in /sys/class/drm/card*-*/status; do [ "$(cat "$c")" = connected ] && basename "$(dirname "$c")"; done | tr '\n' ' ')"
  sudo -n cat "$PS"
  echo "switches: $(for p in lab_gov lab_mem lab_mem_new lab_therm lab_therm_gf119 lab_vbios_src lab_gpc_pre405; do [ -e $PRM/$p ] && printf '%s=%s ' $p "$(cat $PRM/$p)"; done)"
  echo "--- driver start (this boot):"
  klog -b 0 | grep -E "LAB (build|плата|источник|perf|gov: включён)|LAB: |calc idx|не попадает|мимо VBIOS|bios: version|fb: " | head -n 60
} >> "$OUT" 2>&1; sync
sudo -n cat "$PS" > "$DIR/initial.txt" || partial "Missing pstate table"
mapfile -t LV < <(sed -nE 's/^([0-9a-f]{2}):.*/\1/p' "$DIR/initial.txt" | sort -u)
[ "${#LV[@]}" -ge 2 ] || partial "Need two or more performance levels"
LO="${LV[0]}"; HI="${LV[-1]}"
say "levels: ${LV[*]} (lowest $LO, top $HI)"

say "=== 2. clocks at every level (clock counters)"
w lab_gov 0 || fail "Could not disable the governor"
lvl "$LO"
w lab_cntr_sys 3 || partial "Cannot start clock counters"
for l in "${LV[@]:1}"; do lvl "$l"; done
for ((i=${#LV[@]}-2; i>=0; i--)); do lvl "${LV[$i]}"; done
w lab_cntr_sys 0 || partial "Cannot stop clock counters"
health
validate_run sweep
grep -E "LAB (узлы по расчёту|счётчик)|calc idx|не попадает|мимо VBIOS|hub01-alt" "$DIR/run.log" >> "$OUT"

say "=== 3. fifty cycles between $LO and $HI"
for i in $(seq 1 50); do lvl "$HI" 1; lvl "$LO" 1; done
health
validate_run cycles

say "=== 4. automatic governor: 60 s load on the NVIDIA GPU, then 60 s rest"
for cmd in stdbuf glxgears timeout; do command -v "$cmd" >/dev/null || partial "Missing $cmd"; done
T4=$(now)
w lab_gov 2 || fail "Could not start the governor"
DRI_PRIME="pci-${BDF//[:.]/_}" LC_ALL=C vblank_mode=0 timeout -k 5 60 stdbuf -oL glxgears -info > "$DIR/gears.log" 2>&1 & GP=$!
for s in 15 30 45 60; do sleep 15; sample load; done
wait "$GP"; status=$?; GP=
TREST=$(now)
health
[ "$status" = 124 ] || partial "glxgears did not complete the load window (status $status)"
grep -Eiq 'GL_RENDERER *=.*(NV[C-D][0-9a-f]|GF1[0-9]{2}|nouveau|GeForce|Quadro|NVS)' "$DIR/gears.log" &&
    grep -Eq '[1-9][0-9]* frames in [0-9.]+ seconds' "$DIR/gears.log" || partial "NVIDIA rendering not confirmed"
klog -b 0 --since "$T4" --until "$TREST" > "$DIR/load.log" || partial "Missing load journal"
for s in 15 30 45 60; do sleep 15; sample rest; done
health
klog -b 0 --since "$TREST" > "$DIR/rest.log" || partial "Missing idle journal"
grep -E "LAB (gov|perf)" "$DIR/load.log" "$DIR/rest.log" | tail -n 30 >> "$OUT"
validate_run

say "=== 5. GPU sleep and wake (laptops)"
if [ "$PC0" = auto ] && [ -e "$PWR/runtime_status" ]; then
    T5=$(now)
    write "$PWR/control" auto || partial "Cannot test runtime suspend"
    for s in $(seq 1 30); do [ "$(cat "$PWR/runtime_status")" = suspended ] && break; sleep 2; done
    slept=$(cat "$PWR/runtime_status")
    say "  after up to 60 s idle: runtime status '$slept'"
    awake; sleep 5
    [ "$(cat "$PWR/runtime_status")" = active ] || fail "GPU did not wake up"
    say "  woken: $(sudo -n grep -E '^(AC|DC):' "$PS")"
    klog -b 0 --since "$T5" | grep -E "LAB (perf|gov)|suspend|resume|Xid|FAULT" | tail -n 20 >> "$OUT"
    health
    if [ "$slept" = suspended ]; then
        klog -b 0 --since "$T5" | grep 'начать замеры' >/dev/null || partial "No load sampling after wake-up"
    fi
else
    say "  the GPU does not sleep here (power control '$PC0') — skipped"
fi

if [ "$MODE" = sleep ]; then
    say "=== 6. the whole computer sleeps 20 s and wakes up (lowest and top level)"
    for l in "$LO" "$HI"; do
        T7=$(now); awake; w lab_gov 0 || fail "Cannot stop governor"; lvl "$l"
        say "  level $l: going to sleep for 20 s — the screen will go dark, the computer wakes up by itself"
        sudo -n rtcwake -m mem -s 20 >/dev/null 2>&1 || partial "rtcwake did not complete"
        sleep 5; awake
        say "  woken: $(sudo -n grep -E '^(AC|DC):' "$PS")"
        health
        klog -b 0 --since "$T7" | grep 'начать замеры' >/dev/null || partial "No load sampling after wake-up"
        for x in "${LV[@]}" "$LO"; do lvl "$x"; done
        validate_run
        w lab_gov 2 || fail "Cannot restart governor"
        health
        read -r -t 120 -p "  Was the picture on the screen normal after waking up? (y/n) " ans || partial "No wake-up confirmation"
        say "  picture after waking from $l: $ans"
        case "$ans" in y|Y|yes|YES) ;; n|N|no|NO) fail "Display problem after wake-up" ;; *) partial "No wake-up confirmation" ;; esac
    done
fi

say "=== 7. log"
sudo -n cat "$PS" >> "$OUT" || partial "Cannot read final clocks"
health
[ "$FULL" = 1 ] || partial "Diagnostic run. Keeping the original governor setting"
params | cmp -s - "$DIR/params.txt" || partial "Module settings changed during the test"
[ "$(cat "$PRM/lab_gov")" = 2 ] || fail "Governor no longer active"
RESULT=PASS
