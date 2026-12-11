#!/bin/bash
# ПРЯМОЙ ЗАПУСК ГЕНЕРАТОРА СКРИПТОВ ПАМЯТИ GDDR5 НА КАРТЕ: «ПО НАШИМ ПРАВИЛАМ», ключ lab_mem_g5 = 3 (09.12.2026).
# Модуль с генератором (docs/2026-12-08/gddr5-generator.md, §16) при ключе lab_mem_g5=3 каждое переключение памяти
# вычисляет и исполняет сам: вместо записанных записей хоста вокруг скрипта делает свои, вместо записанного скрипта
# отдаёт PMU скрипт, собранный из образа VBIOS и регистров карты. Исключение одно: первое переключение после включения
# (на нём драйвер NVIDIA загружает в карту шаблоны обучения) остаётся записанным. Порядок шагов и то, что читается из
# записанного шага как задание (цель, уровень напряжения, ожидание кадра), — по-прежнему из записи.
# Что модуль делает сам на каждом шаге: сначала всё считает в уме и печатает в журнал строку «going by our rules» —
# это последняя строка перед первой записью в регистр; затем пишет, проверяет чтением, собирает скрипт ещё раз из
# регистров, как они встали, и только если он совпал с посчитанным в уме — запускает. При любой неожиданности до
# скрипта свои записи берёт назад и делает шаг записанным («RECORDED step, not ours»). После скрипта проверяет, что
# частота памяти встала на цель; если нет — ошибка, шаги остаются записанными.
# Сценарий: сохраняет журнал с загрузки, выключает регулятор, ставит lab_mem_g5=3, делает ROUNDS кругов «подъём на
# верхний уровень -> спуск на нижний» (на GTX 560 Ti подъём — шаги памяти A, B; спуск — C, D, D, E), возвращает ключ,
# сохраняет журнал и печатает сводку. Первый ход — всегда подъём. Идёт около полуминуты.
#   bash lab/g5full.sh [ROUNDS=3] [HOLD=3]      — в терминале или по ssh -t; спросит пароль sudo
# Стоп — на первой ошибке в журнале ядра, на ошибке шага по нашим правилам после скрипта, на записи, которую регистр
# не удержал, и на возврате записей, после которого регистры встали не как были. Шаг, от которого модуль отказался
# чисто (свои записи взял назад, шаг сделал записанным), остановкой не считается — он попадает в сводку.
# Перед каждым ходом в summary.txt пишется строка «начинаю» и сбрасывается на диск, а журнал ядра во время прогона
# сбрасывается на диск каждые 0,3 с: если машина встанет намертво, по файлам видно, на каком ходу. Строки последнего
# шага при этом могут не успеть на диск.
# Ключ lab_mem_g5 возвращается к прежнему значению всегда. Регулятор возвращается, если ошибок не было; после ошибки он
# оставлен выключенным, чтобы карта стояла на месте, а журнал был сохранён до любых новых переключений (команда возврата
# печатается).
# Результат: results/g5full-ДАТА-ВРЕМЯ/ — journal.txt (строки nouveau с загрузки, имя машины убрано), journal-ktime.txt
# (те же строки с меткой времени ЯДРА — только по ней считаются интервалы), journal-run.txt (строки за прогон), g5.txt
# (строки генератора), summary.txt.
# Разбор и сверка с репетицией: python3 -I lab/g5full-read.py КАТАЛОГ (на машине с архивом).
set -uo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
PRM="${G5_PRM:-/sys/module/nouveau/parameters}"	# G5_PRM, G5_PSTATE — только для проверки сценария без карты
ROUNDS="${1:-3}"; HOLD="${2:-3}"
[ -e $PRM/lab_mem_g5 ] || { echo "В модуле нет ключа lab_mem_g5 — нужен модуль с генератором GDDR5"; exit 1; }
D="$KIT/results/g5full-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$D"; OUT="$D/summary.txt"
say() { echo "$(date +%T) $*" | tee -a "$OUT"; sync; }
w() { sudo sh -c "echo $2 > $PRM/$1"; }
sudo -v || exit 1
( while sleep 50; do sudo -n -v 2>/dev/null || exit; done ) & KEEP=$!
SYNC=""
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
ERRPAT='Xid|FAULT|TRAP|DATA_ERROR|ТАЙМ-АУТ|не переключилась|отклон|failed to idle|SCHED_ERROR|ОСТАЛСЯ НА PLL|fifo: fault|killed|нет пути|не годится|сбой разбора|неизвестная операция|LAB ram (calc|prog) ret -[0-9]'
# не ошибки прогона: строка Mesa 26.2.4 при старте Xwayland (есть и на обычном nouveau) и ошибка ЧТЕНИЯ регистра по шине
OKERR="${OKERR:-Xwayland.*class 9097 mthd 0804|MMIO read of [0-9a-f]+ FAULT}"
# строки шага по нашим правилам
OURS='LAB g5 full [^:]*: memory now [0-9]+ kHz'			# шаг по нашим правилам доведён до конца
GOING='LAB g5 full [^:]*: going by our rules'			# шаг по нашим правилам начат (последняя строка перед записями)
EARLY='LAB g5 full [^:]*: RECORDED step: '			# записанный: до загрузки шаблонов обучения
REFUSED='LAB g5 full [^:]*: RECORDED step, not ours'		# записанный: модуль отказался от своего шага
# после этих строк прогон останавливается: сбой после скрипта; шаг брошен до скрипта; возврат записей не вернул
# регистры; запись после скрипта регистр не удержал
G5BAD='LAB g5 full [^:]*: (the PMU call failed|after the built script the memory clock is NOT at the target|our host writes after the script not built)|LAB g5 full: the step by our rules was dropped|do not hold again what they held: [1-9]|registers do not hold what was written'
EXEC='LAB replay [^:]*: выполнен за [0-9]+ мкс'
G0="$(cat $PRM/lab_gov)"; M0="$(cat $PRM/lab_mem_g5)"
# любой выход до штатного конца (Ctrl+C, обрыв связи, ошибка самого сценария): ключ и регулятор — как были
DONE=0
cleanup() {
    [ "$DONE" = 1 ] && return
    DONE=1; w lab_mem_g5 "$M0"; w lab_gov "$G0"; kill $KEEP $SYNC 2>/dev/null
    say "выход до конца прогона — lab_mem_g5 ($M0) и lab_gov ($G0) возвращены"
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP

jget > "$D/journal-boot.txt"
say "прямой запуск «по нашим правилам» (lab_mem_g5=3): ядро $(uname -r), модуль $(cat "$PRM/../srcversion" 2>/dev/null), загрузка $(uptime -s); уровни ${LEVELS[*]}; кругов $ROUNDS, держать $HOLD с"
say "ключи до прогона: lab_mem_g5=$M0 lab_mem_g5_dump=$(cat $PRM/lab_mem_g5_dump) lab_gov=$G0 lab_mem=$(cat $PRM/lab_mem) lab_mem_replay=$(cat $PRM/lab_mem_replay) lab_nv_xbarmem=$(cat $PRM/lab_nv_xbarmem 2>/dev/null || echo '-'); режим: $(ac)"
grep -m1 -oE 'LAB g5: (GDDR5 memory scripts can be built|the GDDR5 memory script generator does not apply).*' "$D/journal-boot.txt" | cut -c1-260 | tee -a "$OUT"
grep -q 'LAB g5: GDDR5 memory scripts can be built' "$D/journal-boot.txt" || { say "СТОП: строки генератора при загрузке модуля нет или генератор к карте не применён. Ничего не менял."; DONE=1; kill $KEEP; exit 1; }
grep -q 'LAB g5: GDDR5 memory scripts can be built.*3: the run by our rules' "$D/journal-boot.txt" \
    || { say "СТОП: этот модуль не знает lab_mem_g5=3 (нужен модуль прямого запуска; у модуля опыта 1 значений только 2, 1 и 0). Ничего не менял."; DONE=1; kill $KEEP; exit 1; }
# те же условия, что в опыте 1 (он шёл через 3 минуты после загрузки): сначала регулятор сам ставит нижний уровень
# (через минуту после загрузки модуля) и сеанс рабочего стола успевает подняться
UPMIN="${G5_UPMIN:-120}"; UP="$(cut -d. -f1 /proc/uptime)"
if [ "$UP" -lt "$UPMIN" ]; then
    say "с загрузки прошло $UP с — жду до $UPMIN с, чтобы условия были как в опыте 1"
    sleep $((UPMIN - UP))
    jget > "$D/journal-boot.txt"
fi
NB="$(grep -cE "$EXEC" "$D/journal-boot.txt")"
say "с загрузки до прогона: скриптов памяти выполнено $NB, строк генератора $(grep -c 'LAB g5' "$D/journal-boot.txt")"
# До прогона память уже переключалась (регулятор успел): записанный шаг, загружающий шаблоны обучения, уже выполнен,
# поэтому по нашим правилам пойдут ВСЕ шаги прогона, включая первый шаг подъёма; в прогоне сразу после загрузки первый
# шаг A — записанный. Не ошибка и не стоп — отметка для разбора: lab/g5full-read.py повторяет в репетиции тот же
# порядок шагов с загрузки. Такое начало в репетиции проверено (до прогона A, D, E записанными: все шесть шагов круга —
# собственные скрипты NVIDIA на этой плате).
if [ "$NB" -gt 0 ]; then
    say "ЗАМЕТКА: до прогона память уже переключалась (скриптов: $NB; сейчас: $(ac)) — прогон начнётся не из состояния после включения: все его шаги, включая первый, пойдут по нашим правилам"
fi
w lab_gov 0
w lab_mem_g5 3
[ "$(cat $PRM/lab_mem_g5)" = 3 ] || { say "СТОП: ключ lab_mem_g5 не встал в 3"; exit 1; }
( while sleep 0.3; do sudo -n journalctl --sync >/dev/null 2>&1 || exit; done ) & SYNC=$!
say "lab_gov=0, lab_mem_g5=3 — пошли"
fail=0
step() {	# step УРОВЕНЬ ЧТО
    local t e b n j rc
    say "  $2 -> $1: начинаю (сейчас: $(ac))"
    t="$(date '+%F %T')"; pstate "$1"; rc=$?; sleep "$HOLD"
    j="$(jget --since "$t")"
    n="$(echo "$j" | grep -cE "$EXEC")"
    e="$(echo "$j" | grep -E "$ERRPAT" | grep -vE "$OKERR" | head -n 3)"
    b="$(echo "$j" | grep -E "$G5BAD" | head -n 3)"
    say "  $2 -> $1: скриптов памяти $n; по нашим правилам $(echo "$j" | grep -cE "$OURS"), записанных до загрузки шаблонов $(echo "$j" | grep -cE "$EARLY"), записанных из-за отказа $(echo "$j" | grep -cE "$REFUSED"); теперь: $(ac)"
    [ "$rc" = 0 ] || { say "  ОШИБКА: запись уровня в pstate вернула $rc"; fail=1; }
    [ -z "$e" ] || { say "  ОШИБКА в журнале ядра:"; echo "$e" | cut -c1-220 | tee -a "$OUT"; fail=1; }
    [ -z "$b" ] || { say "  СТОП по строке шага по нашим правилам:"; echo "$b" | sed -E 's/^.*(LAB g5 full)/\1/' | cut -c1-420 | tee -a "$OUT"; fail=1; }
    echo "$j" | grep -E "$REFUSED" | sed -E 's/^.*(LAB g5 full)/    \1/' | cut -c1-420 | tee -a "$OUT"
}
T0="$(date '+%F %T')"
for i in $(seq 1 "$ROUNDS"); do
    [ $fail = 0 ] || break
    step "$TOP" "круг $i, подъём"
    [ $fail = 0 ] || break
    step "$BOT" "круг $i, спуск"
done
# сначала ключ на место и журнал на диск, и только потом регулятор: после ошибки он остаётся выключенным
w lab_mem_g5 "$M0"; DONE=1; trap - EXIT INT TERM HUP
kill $SYNC 2>/dev/null
jget > "$D/journal.txt"
jk > "$D/journal-ktime.txt" 2>/dev/null || true
jget --since "$T0" > "$D/journal-run.txt"
grep 'LAB g5' "$D/journal.txt" > "$D/g5.txt"; sync
if [ $fail = 0 ]; then w lab_gov "$G0"; GOV="lab_gov возвращён: $G0"; else GOV="lab_gov ОСТАВЛЕН 0 (после ошибки); вернуть: sudo sh -c 'echo $G0 > $PRM/lab_gov'"; fi
kill $KEEP 2>/dev/null
r() { grep -cE "$1" "$D/journal-run.txt"; }
say "=== итог: $( [ $fail = 0 ] && echo 'круги пройдены, ошибок в журнале нет' || echo 'ОСТАНОВЛЕНО НА ОШИБКЕ')"
say "за прогон: скриптов памяти выполнено $(r "$EXEC"); шагов по нашим правилам начато $(r "$GOING"), доведено до конца $(r "$OURS"); записанных до загрузки шаблонов $(r "$EARLY"); записанных из-за отказа $(r "$REFUSED")"
say "по шагам (Н — по нашим правилам, з — записанный до загрузки шаблонов, О — отказ и записанный шаг, ! — ошибка): $(grep -oE 'LAB g5 full [^:]*: (memory now|RECORDED step: |RECORDED step, not ours|the PMU call failed|after the built script the memory clock is NOT|our host writes after the script not built)' "$D/journal-run.txt" | sed -E 's/^LAB g5 full (.*): memory now$/\1=Н/; s/^LAB g5 full (.*): RECORDED step: $/\1=з/; s/^LAB g5 full (.*): RECORDED step, not ours$/\1=О/; s/^LAB g5 full (.*): (the PMU call failed|after the built script the memory clock is NOT|our host writes after the script not built)$/\1=!/' | sed -E 's/ ?[0-9]+->[0-9]+//; s/ 324 retrain//' | tr '\n' ' ')"
say "исполненный скрипт против записанного: тот же слово в слово $(r 'LAB g5 full [^:]*: the executed script.*the same as the recorded script word for word'), только показания железа $(r 'LAB g5 full [^:]*: the executed script.*differ only in what the hardware sets itself'), другие значения $(r 'LAB g5 full [^:]*: the executed script.*OTHER VALUES'), другие шаги $(r 'LAB g5 full [^:]*: the executed script.*DIFFERENT STEPS'), расходятся $(r 'LAB g5 full [^:]*: the executed script.*PART WAYS')"
say "скрипт, собранный после наших записей, против посчитанного до них: тот же $(r 'predicted before our host writes: the same token for token'), с точностью до показаний железа $(r 'predicted before our host writes: the same but for what the hardware sets itself')"
say "скриптов выполнено за прогон: $(r "$EXEC"), из них с ошибкой (ret не 0): $(grep -E "$EXEC" "$D/journal-run.txt" | grep -cvE 'ret 0;'); исполненных скриптов напечатано целиком: $(r 'LAB g5 full [^:]*: built 000:')"
say "записи после скрипта, которые регистр не удержал: строк $(r 'registers do not hold what was written'); возвратов записей, после которых регистры встали не как были: $(r 'do not hold again what they held: [1-9]'); шагов, брошенных до скрипта: $(r 'LAB g5 full: the step by our rules was dropped')"
say "ошибок чтения регистра по шине с загрузки: $(grep -cE 'MMIO read of [0-9a-f]+ FAULT' "$D/journal.txt"); прочих строк ошибок за прогон: $(grep -E "$ERRPAT" "$D/journal-run.txt" | grep -cvE "$OKERR")"
say "lab_mem_g5 возвращён: $(cat $PRM/lab_mem_g5); $GOV; режим: $(ac). Каталог: $D"
exit $fail
