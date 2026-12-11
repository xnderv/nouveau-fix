#!/bin/bash
# ОПЫТ 1 «СЛОВО В СЛОВО»: ПЕРВОЕ ИСПОЛНЕНИЕ СОБРАННОГО СКРИПТА ПАМЯТИ GDDR5 НА КАРТЕ (09.12.2026).
# Модуль с генератором (docs/2026-12-08/gddr5-generator.md, §15) при ключе lab_mem_g5=1 на каждом записанном шаге памяти
# сначала собирает скрипт по своим правилам из живых регистров. Если собранное равно записанному скрипту СЛОВО В СЛОВО,
# скрипт для PMU собирается из собранных слов, иначе — из записанного массива, как всегда. Записи хоста вокруг скрипта —
# записанные, сухой прогон (сравнения в журнале) идёт как при lab_mem_g5=2. В PMU в обоих случаях уходят одни и те же
# слова: опыт проверяет путь от генератора до PMU, а не содержание скрипта.
# Сценарий: сохраняет журнал с загрузки, выключает регулятор, ставит lab_mem_g5=1, делает ROUNDS кругов «нижний уровень ->
# верхний -> нижний» (на GTX 560 Ti это шаги памяти A, B и C, D, D, E), возвращает ключ, сохраняет журнал и печатает
# сводку: на скольких шагах в PMU ушли собранные слова. Идёт около полуминуты.
#   bash lab/g5run.sh [ROUNDS=3] [HOLD=3]      — в терминале или по ssh -t; спросит пароль sudo
# Стоп — на первой ошибке в журнале ядра (ошибка чтения несуществующего регистра остановкой не считается).
# Ключ lab_mem_g5 возвращается к прежнему значению всегда. Регулятор возвращается, если ошибок не было; после ошибки он
# оставлен выключенным, чтобы карта стояла на месте, а журнал был сохранён до любых новых переключений (команда возврата
# печатается).
# Результат: results/g5run-ДАТА-ВРЕМЯ/ — journal.txt (строки nouveau с загрузки, имя машины убрано), journal-ktime.txt
# (те же строки с меткой времени ЯДРА — только по ней считаются интервалы), g5.txt (строки генератора), summary.txt.
# Разбор и сверка с репетицией: python3 -I lab/g5dry-read.py КАТАЛОГ (на машине с архивом).
set -uo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
PRM="${G5_PRM:-/sys/module/nouveau/parameters}"	# G5_PRM, G5_PSTATE — только для проверки сценария без карты
ROUNDS="${1:-3}"; HOLD="${2:-3}"
[ -e $PRM/lab_mem_g5 ] || { echo "В модуле нет ключа lab_mem_g5 — нужен модуль с генератором GDDR5"; exit 1; }
D="$KIT/results/g5run-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$D"; OUT="$D/summary.txt"
say() { echo "$(date +%T) $*" | tee -a "$OUT"; sync; }
w() { sudo sh -c "echo $2 > $PRM/$1"; }
sudo -v || exit 1
( while sleep 50; do sudo -n -v 2>/dev/null || exit; done ) & KEEP=$!
PS="${G5_PSTATE:-$(sudo sh -c 'ls /sys/kernel/debug/dri/*/pstate 2>/dev/null | head -n 1')}"
[ -n "$PS" ] || { echo "Нет debugfs pstate (sudo mount -t debugfs none /sys/kernel/debug)"; kill $KEEP; exit 1; }
pstate() { sudo sh -c "echo $1 > $PS"; }
ac()     { sudo cat "$PS" | grep -m1 '^AC:' | sed 's/^AC: *//'; }
# строки nouveau из журнала ядра этой загрузки; имя машины убрано; строка параметров ядра не берётся
jget()   { sudo journalctl -k -b 0 --no-pager -o short-iso-precise "$@" | grep nouveau | grep -v 'ommand line' | sed -E 's/^([^ ]+) [^ ]+ kernel: /\1 /'; }
# Строки nouveau с меткой времени ЯДРА (секунды с загрузки, поле _SOURCE_MONOTONIC_TIMESTAMP): метки -o short-iso-precise —
# время, когда строку ПРИНЯЛ журнал, интервалы по ним неверны.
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
ERRPAT='Xid|FAULT|TRAP|DATA_ERROR|ТАЙМ-АУТ|не переключилась|отклон|failed to idle|SCHED_ERROR|ОСТАЛСЯ НА PLL|fifo: fault|killed|нет пути|не годится|сбой разбора|неизвестная операция'
# не ошибки прогона: строка Mesa 26.2.4 при старте Xwayland (есть и на обычном nouveau) и ошибка ЧТЕНИЯ регистра по шине
OKERR="${OKERR:-Xwayland.*class 9097 mthd 0804|MMIO read of [0-9a-f]+ FAULT}"
BUILT='LAB g5 run .*: the PMU script is put together from the BUILT words'
RECD='LAB g5 run .*: the PMU script is put together from the RECORDED array'
G0="$(cat $PRM/lab_gov)"; M0="$(cat $PRM/lab_mem_g5)"
# любой выход до штатного конца (Ctrl+C, обрыв связи, ошибка самого сценария): ключ и регулятор — как были
DONE=0
cleanup() {
    [ "$DONE" = 1 ] && return
    DONE=1; w lab_mem_g5 "$M0"; w lab_gov "$G0"; kill $KEEP 2>/dev/null
    say "выход до конца прогона — lab_mem_g5 ($M0) и lab_gov ($G0) возвращены"
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP

jget > "$D/journal-boot.txt"
say "опыт 1 «слово в слово»: ядро $(uname -r), модуль $(cat "$PRM/../srcversion" 2>/dev/null), загрузка $(uptime -s); уровни ${LEVELS[*]}; кругов $ROUNDS, держать $HOLD с"
say "ключи до прогона: lab_mem_g5=$M0 lab_mem_g5_dump=$(cat $PRM/lab_mem_g5_dump) lab_gov=$G0 lab_mem=$(cat $PRM/lab_mem) lab_mem_replay=$(cat $PRM/lab_mem_replay) lab_nv_xbarmem=$(cat $PRM/lab_nv_xbarmem 2>/dev/null || echo '-'); режим: $(ac)"
say "с загрузки до прогона: шагов памяти с генератором $(grep -c 'LAB g5 dry .*: the recorded script read as' "$D/journal-boot.txt"), строк генератора $(grep -c 'LAB g5' "$D/journal-boot.txt")"
grep -m1 -oE 'LAB g5: (GDDR5 memory scripts can be built|the GDDR5 memory script generator does not apply).*' "$D/journal-boot.txt" | cut -c1-260 | tee -a "$OUT"
grep -q 'LAB g5: GDDR5 memory scripts can be built' "$D/journal-boot.txt" || { say "СТОП: строки генератора при загрузке модуля нет или генератор к карте не применён"; DONE=1; kill $KEEP; exit 1; }
grep -q 'LAB g5: GDDR5 memory scripts can be built.*1: the same, and where the built script is the recorded one word for word' "$D/journal-boot.txt" \
    || { say "СТОП: этот модуль не знает lab_mem_g5=1 (нужен модуль опыта 1; у сухого прогона значений только 2 и 0). Ничего не менял."; DONE=1; kill $KEEP; exit 1; }

w lab_gov 0
w lab_mem_g5 1
[ "$(cat $PRM/lab_mem_g5)" = 1 ] || { say "СТОП: ключ lab_mem_g5 не встал в 1"; exit 1; }
say "lab_gov=0, lab_mem_g5=1 — пошли"
fail=0
step() {	# step УРОВЕНЬ ЧТО
    local t e n j
    t="$(date '+%F %T')"; pstate "$1"; sleep "$HOLD"
    j="$(jget --since "$t")"
    n="$(echo "$j" | grep -c 'LAB g5 dry .*: the recorded script read as')"
    e="$(echo "$j" | grep -E "$ERRPAT" | grep -vE "$OKERR" | head -n 3)"
    say "  $2 -> $1: шагов памяти $n; скрипт для PMU из собранных слов: $(echo "$j" | grep -cE "$BUILT"), из записанного массива: $(echo "$j" | grep -cE "$RECD"); теперь: $(ac)"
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
# сначала ключ на место и журнал на диск, и только потом регулятор: после ошибки он остаётся выключенным
w lab_mem_g5 "$M0"; DONE=1; trap - EXIT INT TERM HUP
jget > "$D/journal.txt"
jk > "$D/journal-ktime.txt" 2>/dev/null || true
jget --since "$T0" > "$D/journal-run.txt"
grep 'LAB g5' "$D/journal.txt" > "$D/g5.txt"; sync
if [ $fail = 0 ]; then w lab_gov "$G0"; GOV="lab_gov возвращён: $G0"; else GOV="lab_gov ОСТАВЛЕН 0 (после ошибки); вернуть: sudo sh -c 'echo $G0 > $PRM/lab_gov'"; fi
kill $KEEP 2>/dev/null
c() { grep -cE "$1" "$D/g5.txt"; }
r() { grep -cE "$1" "$D/journal-run.txt"; }
say "=== итог: $( [ $fail = 0 ] && echo 'круги пройдены, ошибок в журнале нет' || echo 'ОСТАНОВЛЕНО НА ОШИБКЕ')"
say "за прогон: шагов памяти $(r 'LAB g5 dry .*: the recorded script read as'); скрипт для PMU из СОБРАННЫХ слов: $(r "$BUILT"), из записанного массива: $(r "$RECD")"
say "по шагам (С — собранные слова, з — записанный массив): $(grep -oE 'LAB g5 run .*: the PMU script is put together from the (BUILT|RECORDED)' "$D/journal-run.txt" | sed -E 's/^LAB g5 run (.*): the PMU script is put together from the BUILT$/\1=С/; s/^LAB g5 run (.*): the PMU script is put together from the RECORDED$/\1=з/' | sed -E 's/ ?[0-9]+->[0-9]+//; s/ 324 retrain//' | tr '\n' ' ')"
say "скриптов выполнено за прогон: $(r 'LAB replay .*: выполнен за [0-9]+ мкс'), из них с ошибкой (ret не 0): $(grep -E 'LAB replay .*: выполнен за [0-9]+ мкс' "$D/journal-run.txt" | grep -cvE 'ret 0;')"
say "с загрузки: шагов памяти с генератором $(c 'the recorded script read as'); строк генератора: $(wc -l < "$D/g5.txt")"
say "скрипт, собранный прямо перед запуском записанного: тот же $(c 'built from the registers right before.*the same as the recorded script'), только показания железа $(c 'built from the registers right before.*differ only in what the hardware sets itself'), другие значения $(c 'built from the registers right before.*OTHER VALUES'), другие шаги $(c 'built from the registers right before.*DIFFERENT STEPS'), расходятся $(c 'built from the registers right before.*PART WAYS')"
say "скрипт прогона по нашим правилам: тот же $(c 'what a run by our rules.*the same as the recorded script'), только показания железа $(c 'what a run by our rules.*differ only in what the hardware sets itself'), другие значения $(c 'what a run by our rules.*OTHER VALUES'), другие шаги $(c 'what a run by our rules.*DIFFERENT STEPS'), расходятся $(c 'what a run by our rules.*PART WAYS')"
say "копии разделов читаются иначе, чем общий адрес: строк $(c 'differently from the common address: [1-9]'); не собрано / не прочитано: $(c 'not built|could not be read'); скриптов напечатано целиком: $(c 'built 000:')"
say "ошибок чтения регистра по шине с загрузки: $(grep -cE 'MMIO read of [0-9a-f]+ FAULT' "$D/journal.txt"); прочих строк ошибок за прогон: $(grep -E "$ERRPAT" "$D/journal-run.txt" | grep -cvE "$OKERR")"
say "lab_mem_g5 возвращён: $(cat $PRM/lab_mem_g5); $GOV; режим: $(ac). Каталог: $D"
exit $fail
