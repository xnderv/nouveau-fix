#!/bin/bash
# СУХОЙ ПРОГОН ГЕНЕРАТОРА СКРИПТОВ ПАМЯТИ GDDR5 НА КАРТЕ: СБОР ЖУРНАЛА (09.12.2026).
# Модуль с генератором (ключ lab_mem_g5=2, docs/2026-12-08/gddr5-generator.md) на каждом записанном шаге памяти сам
# собирает тот же переход по живым регистрам и пишет сравнение с записанным скриптом в журнал ядра. Память переключает
# по-прежнему записанный скрипт; собранное не выполняется, генератор в регистры не пишет.
# Сценарий сам в карте ничего не трогает, кроме обычной смены уровней: сохраняет журнал с загрузки (в нём уже есть все
# шаги, которые сделал регулятор), делает ROUNDS кругов «нижний уровень -> верхний -> нижний» (на GTX 560 Ti это шаги
# памяти A, B и C, D, D, E), сохраняет журнал после и печатает сводку. Идёт около полуминуты.
#   bash lab/g5dry.sh [ROUNDS=3] [HOLD=3]      — в терминале или по ssh -t; спросит пароль sudo
# Регулятор на время кругов выключается и в конце возвращается, как был. Стоп — на первой ошибке в журнале ядра
# (ошибка чтения несуществующего регистра остановкой не считается: это находка сухого прогона, она попадает в сводку).
# Результат: results/g5dry-ДАТА-ВРЕМЯ/ — journal.txt (строки nouveau с загрузки, имя машины убрано), journal-ktime.txt
# (те же строки с меткой времени ЯДРА — только по ней считаются интервалы), g5.txt (строки генератора), summary.txt. Разбор и сверка с репетицией: python3 lab/g5dry-read.py КАТАЛОГ (на машине с архивом).
set -uo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
PRM=/sys/module/nouveau/parameters
ROUNDS="${1:-3}"; HOLD="${2:-3}"
[ -e $PRM/lab_mem_g5 ] || { echo "В модуле нет ключа lab_mem_g5 — нужен модуль с генератором GDDR5 (сухой прогон)"; exit 1; }
[ "$(cat $PRM/lab_mem_g5)" = 2 ] || { echo "lab_mem_g5=$(cat $PRM/lab_mem_g5): сухой прогон выключен (нужно 2)"; exit 1; }
D="$KIT/results/g5dry-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$D"; OUT="$D/summary.txt"
say() { echo "$(date +%T) $*" | tee -a "$OUT"; sync; }
w() { sudo sh -c "echo $2 > $PRM/$1"; }
sudo -v || exit 1
( while sleep 50; do sudo -n -v 2>/dev/null || exit; done ) & KEEP=$!
PS="$(sudo sh -c 'ls /sys/kernel/debug/dri/*/pstate 2>/dev/null | head -n 1')"
[ -n "$PS" ] || { echo "Нет debugfs pstate (sudo mount -t debugfs none /sys/kernel/debug)"; kill $KEEP; exit 1; }
pstate() { sudo sh -c "echo $1 > $PS"; }
ac()     { sudo cat "$PS" | grep -m1 '^AC:' | sed 's/^AC: *//'; }
# строки nouveau из журнала ядра этой загрузки; время с микросекундами; имя машины убрано
jget()   { sudo journalctl -k -b 0 --no-pager -o short-iso-precise "$@" | grep nouveau | grep -v 'ommand line' | sed -E 's/^([^ ]+) [^ ]+ kernel: /\1 /'; }
# Строки nouveau с меткой времени ЯДРА (секунды с загрузки, поле _SOURCE_MONOTONIC_TIMESTAMP). Метки -o short-iso-precise и
# -o short-monotonic у строк ядра — время, когда строку ПРИНЯЛ журнал (09.12 на этой машине: на полсекунды позже и по
# 0,5 мс на строку), интервалы по ним неверны. Строка параметров ядра (в ней идентификатор диска) не берётся.
jk()     { sudo journalctl -k -b 0 --no-pager -o json --output-fields=MESSAGE,_SOURCE_MONOTONIC_TIMESTAMP | python3 -c '
import sys, json
for l in sys.stdin:
    try: j = json.loads(l)
    except ValueError: continue
    m = j.get("MESSAGE"); t = j.get("_SOURCE_MONOTONIC_TIMESTAMP")
    if isinstance(m, list): m = bytes(m).decode("utf-8", "replace")
    if not m or t is None or "nouveau" not in m or "ommand line" in m: continue
    t = int(t); print("[%5d.%06d] %s" % (t // 1000000, t % 1000000, m.replace("\n", " ")))
'; }
LEVELS=($(sudo cat "$PS" | grep -oE '^[0-9a-f]{2}:' | tr -d ':')); BOT="${LEVELS[0]}"; TOP="${LEVELS[-1]}"
ERRPAT='Xid|FAULT|TRAP|DATA_ERROR|ТАЙМ-АУТ|не переключилась|отклон|failed to idle|SCHED_ERROR|ОСТАЛСЯ НА PLL|fifo: fault|killed|нет пути|не годится'
# не ошибки прогона: строка Mesa 26.2.4 при старте Xwayland (есть и на обычном nouveau) и ошибка ЧТЕНИЯ регистра по шине
OKERR="${OKERR:-Xwayland.*class 9097 mthd 0804|MMIO read of [0-9a-f]+ FAULT}"
G0="$(cat $PRM/lab_gov)"
restore() { w lab_gov "$G0"; kill $KEEP 2>/dev/null; }
trap 'say "прервано — lab_gov возвращён ($G0)"; restore; exit 1' INT TERM

jget > "$D/journal-boot.txt"
say "сухой прогон генератора GDDR5: ядро $(uname -r), модуль $(cat /sys/module/nouveau/srcversion), загрузка $(uptime -s); уровни ${LEVELS[*]}; кругов $ROUNDS, держать $HOLD с"
say "ключи: lab_mem_g5=$(cat $PRM/lab_mem_g5) lab_mem_g5_dump=$(cat $PRM/lab_mem_g5_dump) lab_gov=$G0 lab_mem=$(cat $PRM/lab_mem) lab_mem_replay=$(cat $PRM/lab_mem_replay) lab_nv_xbarmem=$(cat $PRM/lab_nv_xbarmem 2>/dev/null || echo -); режим: $(ac)"
say "с загрузки до прогона: шагов памяти с генератором $(grep -c 'LAB g5 dry .*: the recorded script read as' "$D/journal-boot.txt"), строк генератора $(grep -c 'LAB g5' "$D/journal-boot.txt")"
grep -m1 -oE 'LAB g5: (GDDR5 memory scripts can be built|the GDDR5 memory script generator does not apply).*' "$D/journal-boot.txt" | cut -c1-260 | tee -a "$OUT"
grep -q 'LAB g5: GDDR5 memory scripts can be built' "$D/journal-boot.txt" || { say "СТОП: строки генератора при загрузке модуля нет или генератор к карте не применён"; restore; exit 1; }

w lab_gov 0
fail=0
step() {	# step УРОВЕНЬ ЧТО
    local t e n
    t="$(date '+%F %T')"; pstate "$1"; sleep "$HOLD"
    n="$(jget --since "$t" | grep -c 'LAB g5 dry .*: the recorded script read as')"
    e="$(jget --since "$t" | grep -E "$ERRPAT" | grep -vE "$OKERR" | head -n 3)"
    say "  $2 -> $1: шагов памяти $n; теперь: $(ac)"
    [ -z "$e" ] || { say "  ОШИБКА в журнале ядра:"; echo "$e" | cut -c1-220 | tee -a "$OUT"; fail=1; }
}
T0="$(date '+%F %T')"
step "$BOT" "исходное положение"
for i in $(seq 1 "$ROUNDS"); do
    [ $fail = 0 ] || break
    step "$TOP" "круг $i, подъём"
    [ $fail = 0 ] || break
    step "$BOT" "круг $i, спуск"
done
restore; trap - INT TERM

jget > "$D/journal.txt"
jk > "$D/journal-ktime.txt" 2>/dev/null || true
grep 'LAB g5' "$D/journal.txt" > "$D/g5.txt"
c() { grep -cE "$1" "$D/g5.txt"; }
say "=== итог: $( [ $fail = 0 ] && echo 'круги пройдены, ошибок в журнале нет' || echo 'ОСТАНОВЛЕНО НА ОШИБКЕ')"
say "шагов памяти с генератором с загрузки: $(c 'the recorded script read as'); строк генератора: $(wc -l < "$D/g5.txt")"
say "скрипт, собранный прямо перед запуском записанного: тот же $(c 'built from the registers right before.*the same as the recorded script'), только показания железа $(c 'built from the registers right before.*differ only in what the hardware sets itself'), другие значения $(c 'built from the registers right before.*OTHER VALUES'), другие шаги $(c 'built from the registers right before.*DIFFERENT STEPS'), расходятся $(c 'built from the registers right before.*PART WAYS')"
say "скрипт прогона по нашим правилам: тот же $(c 'what a run by our rules.*the same as the recorded script'), только показания железа $(c 'what a run by our rules.*differ only in what the hardware sets itself'), другие значения $(c 'what a run by our rules.*OTHER VALUES'), другие шаги $(c 'what a run by our rules.*DIFFERENT STEPS'), расходятся $(c 'what a run by our rules.*PART WAYS')"
say "копии разделов читаются иначе, чем общий адрес: строк $(c 'differently from the common address: [1-9]'); не собрано / не прочитано: $(c 'not built|could not be read'); скриптов напечатано целиком: $(c 'built 000:')"
say "ошибок чтения регистра по шине с загрузки: $(grep -cE 'MMIO read of [0-9a-f]+ FAULT' "$D/journal.txt"); прочих строк ошибок за прогон: $(jget --since "$T0" | grep -E "$ERRPAT" | grep -cvE "$OKERR")"
say "lab_gov возвращён: $G0; режим: $(ac). Каталог: $D"
