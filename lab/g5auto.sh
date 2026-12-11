#!/bin/bash
# ПОЛНЫЙ ЗАПУСК ГЕНЕРАТОРА СКРИПТОВ ПАМЯТИ GDDR5 НА КАРТЕ: «ВСЁ ДЕЛАЕТ ГЕНЕРАТОР», ключ lab_mem_g5 = 4 (09.12.2026).
# Модуль с генератором (docs/2026-12-08/gddr5-generator.md, §17) при ключе lab_mem_g5=4 из записи не берёт ничего:
#   - разовую работу после включения (загрузка шаблонов обучения из таблиц VBIOS и записи, которые драйвер NVIDIA делает
#     один раз до своего первого скрипта) делает сам, перед первым своим шагом;
#   - сам решает, сколько скриптов нужно до запрошенного уровня и к каким уровням они идут (маршрут);
#   - задание каждого скрипта (поля напряжения, ожидание кадра) выводит из VBIOS, а не читает из записанного шага;
#   - записи хоста вокруг скрипта и сам скрипт собирает из образа VBIOS и регистров карты.
# Что модуль делает на каждом шаге: сначала всё считает в уме и печатает строку «going by the generator» — это последняя
# строка перед первой записью в регистр; затем пишет, проверяет чтением, собирает скрипт ещё раз из регистров, как они
# встали, и только если он совпал с посчитанным в уме — запускает. При любой неожиданности ДО скрипта свои записи берёт
# назад и отдаёт смену уровня записанным шагам платы («REFUSED»); разовая работа после включения назад не берётся.
# После скрипта проверяет, что частота памяти встала на цель; если нет — ошибка, и до перезагрузки модуля генератор
# больше шагов не делает (уровни меняют записанные шаги).
# Сценарий: сохраняет журнал с загрузки, выключает регулятор, ставит lab_mem_g5=4, проходит уровни по плану, возвращает
# ключ, сохраняет журнал и печатает сводку. План по умолчанию (В — верхний уровень, С — средний, Н — нижний):
#   В Н В Н В С Н С В С В Н — тот же обход, что в репетиции (lab/memgen-gddr5-gluetest.sh, G5_MODE=4). На GTX 560 Ti
# это 16 скриптов: первый подъём — двумя (135→324 с подъёмом напряжения питания памяти и 324→2004), дальше подъёмы с
# нижнего уровня — одним скриптом 135→2004, спуски с верхнего на нижний — двумя (2004→324, 324→135). Около минуты.
#   bash lab/g5auto.sh ["ПЛАН"] [HOLD=3]      — в терминале или по ssh -t; спросит пароль sudo.
#        ПЛАН — уровни через пробел, как в файле pstate (например "0f 03 0f 03"); HOLD — секунд между запросами.
# Ключ lab_mem_g5_const (по умолчанию 1) сценарий не трогает: 0 — без двух непонятых постоянных записей разовой работы
# (0x10f440, 0x10f160); его ставят до запуска: sudo sh -c 'echo 0 > /sys/module/nouveau/parameters/lab_mem_g5_const'.
# Стоп — на первой ошибке в журнале ядра, на ошибке шага генератора после скрипта, на шаге, брошенном до скрипта, на
# записи после скрипта, которую регистр не удержал, и на возврате записей, после которого регистры встали не как были.
# Отказ генератора (свои записи взял назад, уровень сменили записанные шаги) остановкой не считается — он в сводке.
# Перед каждым запросом в summary.txt пишется строка «начинаю» и сбрасывается на диск, а журнал ядра во время прогона
# сбрасывается на диск каждые 0,3 с: если машина встанет намертво, по файлам видно, на каком запросе.
# Ключ lab_mem_g5 возвращается к прежнему значению всегда. Регулятор возвращается, если ошибок не было; после ошибки он
# оставлен выключенным, чтобы карта стояла на месте (команда возврата печатается).
# Результат: results/g5auto-ДАТА-ВРЕМЯ/ — journal.txt (строки nouveau с загрузки, имя машины убрано), journal-ktime.txt
# (те же строки с меткой времени ЯДРА — только по ней считаются интервалы), journal-run.txt (строки за прогон), g5.txt
# (строки генератора), summary.txt.
# Разбор и сверка с репетицией: python3 -I lab/g5auto-read.py КАТАЛОГ (на машине с архивом).
set -uo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
PRM="${G5_PRM:-/sys/module/nouveau/parameters}"	# G5_PRM, G5_PSTATE — только для проверки сценария без карты
PLAN="${1:-}"; HOLD="${2:-3}"
[ -e $PRM/lab_mem_g5 ] || { echo "В модуле нет ключа lab_mem_g5 — нужен модуль с генератором GDDR5"; exit 1; }
[ -e $PRM/lab_mem_g5_const ] || { echo "В модуле нет ключа lab_mem_g5_const — это модуль без режима «всё делает генератор» (lab_mem_g5=4)"; exit 1; }
D="$KIT/results/g5auto-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$D"; OUT="$D/summary.txt"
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
[ "${#LEVELS[@]}" -ge 2 ] || { echo "В файле pstate меньше двух уровней — менять нечего"; kill $KEEP; exit 1; }
if [ -z "$PLAN" ]; then
    if [ "${#LEVELS[@]}" -ge 3 ]; then
        MID="${LEVELS[$(( ${#LEVELS[@]} / 2 ))]}"
        PLAN="$TOP $BOT $TOP $BOT $TOP $MID $BOT $MID $TOP $MID $TOP $BOT"
    else
        PLAN="$TOP $BOT $TOP $BOT $TOP $BOT"
    fi
fi
for l in $PLAN; do
    case " ${LEVELS[*]} " in *" $l "*) ;; *) echo "В плане уровень «$l», а у карты есть только: ${LEVELS[*]}"; kill $KEEP; exit 1;; esac
done
ERRPAT='Xid|FAULT|TRAP|DATA_ERROR|ТАЙМ-АУТ|не переключилась|отклон|failed to idle|SCHED_ERROR|ОСТАЛСЯ НА PLL|fifo: fault|killed|нет пути|не годится|сбой разбора|неизвестная операция|LAB ram (calc|prog) ret -[0-9]'
# не ошибки прогона: строка Mesa 26.2.4 при старте Xwayland (есть и на обычном nouveau) и ошибка ЧТЕНИЯ регистра по шине
OKERR="${OKERR:-Xwayland.*class 9097 mthd 0804|MMIO read of [0-9a-f]+ FAULT}"
# строки шага генератора
DONE_G='LAB g5 auto [^:]*: memory now [0-9]+ kHz'		# шаг генератора доведён до конца
GOING='LAB g5 auto [^:]*: going by the generator'		# шаг генератора начат (последняя строка перед записями шага)
REFUSED='LAB g5 auto [^:]*: REFUSED'				# генератор отказался: уровень меняют записанные шаги
THERE='LAB g5 auto: memory runs at [0-9]+ MHz on the [A-Za-z]+ already'	# память уже на запрошенном уровне
ONCE='LAB g5 auto [^:]*: the one-time work is made'		# разовая работа после включения сделана
ONCEBAD='of these registers do NOT hold what was written'	# ... и регистр её записи не удержал (не стоп: решает сверка скрипта)
# после этих строк прогон останавливается: сбой после скрипта; шаг брошен до скрипта; возврат записей не вернул
# регистры; запись после скрипта регистр не удержал
G5BAD='LAB g5 auto [^:]*: (the PMU call failed|after the built script the memory clock is NOT at the target|our host writes after the script not built|the step was dropped before its script ran)|do not hold again what they held: [1-9]|registers do not hold what was written'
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
say "полный запуск «всё делает генератор» (lab_mem_g5=4): ядро $(uname -r), модуль $(cat "$PRM/../srcversion" 2>/dev/null), загрузка $(uptime -s); уровни ${LEVELS[*]}; план: $PLAN; держать $HOLD с"
say "ключи до прогона: lab_mem_g5=$M0 lab_mem_g5_const=$(cat $PRM/lab_mem_g5_const) lab_mem_g5_dump=$(cat $PRM/lab_mem_g5_dump) lab_gov=$G0 lab_mem=$(cat $PRM/lab_mem) lab_mem_replay=$(cat $PRM/lab_mem_replay) lab_nv_xbarmem=$(cat $PRM/lab_nv_xbarmem 2>/dev/null || echo '-'); режим: $(ac)"
grep -m1 -oE 'LAB g5: (GDDR5 memory scripts can be built|the GDDR5 memory script generator does not apply).*' "$D/journal-boot.txt" | cut -c1-260 | tee -a "$OUT"
grep -q 'LAB g5: GDDR5 memory scripts can be built' "$D/journal-boot.txt" || { say "СТОП: строки генератора при загрузке модуля нет или генератор к карте не применён. Ничего не менял."; DONE=1; kill $KEEP; exit 1; }
grep -q 'LAB g5: GDDR5 memory scripts can be built.*4: everything by the generator' "$D/journal-boot.txt" \
    || { say "СТОП: этот модуль не знает lab_mem_g5=4 (нужен модуль полного запуска). Ничего не менял."; DONE=1; kill $KEEP; exit 1; }
# что карта держит после включения в регистрах разовой работы (строки модуля при загрузке)
grep -oE 'LAB g5: one-time (write|upload)[^(]*\([^)]*\)[^;]*' "$D/journal-boot.txt" | sed -E 's/ \([^)]*\)//; s/^LAB g5: /  после включения: /' | cut -c1-200 | tee -a "$OUT"
# те же условия, что в прежних прогонах (шли через 2–3 минуты после загрузки): сеанс рабочего стола успевает подняться
UPMIN="${G5_UPMIN:-120}"; UP="$(cut -d. -f1 /proc/uptime)"
if [ "$UP" -lt "$UPMIN" ]; then
    say "с загрузки прошло $UP с — жду до $UPMIN с, чтобы условия были как в прежних прогонах"
    sleep $((UPMIN - UP))
    jget > "$D/journal-boot.txt"
fi
NB="$(grep -cE "$EXEC" "$D/journal-boot.txt")"
say "с загрузки до прогона: скриптов памяти выполнено $NB, строк генератора $(grep -c 'LAB g5' "$D/journal-boot.txt")"
# До прогона память уже переключалась (регулятор успел): тогда первый шаг генератора идёт не из состояния после
# включения — записанный первый шаг платы уже загрузил шаблоны обучения. Разовую работу генератор всё равно сделает
# сам перед своим первым шагом от делителя. Не ошибка и не стоп — отметка для разбора.
if [ "$NB" -gt 0 ]; then
    say "ЗАМЕТКА: до прогона память уже переключалась (скриптов: $NB; сейчас: $(ac)) — первый шаг генератора пойдёт не из состояния после включения"
fi
w lab_gov 0
w lab_mem_g5 4
[ "$(cat $PRM/lab_mem_g5)" = 4 ] || { say "СТОП: ключ lab_mem_g5 не встал в 4"; exit 1; }
( while sleep 0.3; do sudo -n journalctl --sync >/dev/null 2>&1 || exit; done ) & SYNC=$!
say "lab_gov=0, lab_mem_g5=4 — пошли"
fail=0; N=0
step() {	# step УРОВЕНЬ
    local t e b n j rc o
    N=$((N + 1))
    say "  запрос $N -> $1: начинаю (сейчас: $(ac))"
    t="$(date '+%F %T')"; pstate "$1"; rc=$?; sleep "$HOLD"
    j="$(jget --since "$t")"
    n="$(echo "$j" | grep -cE "$EXEC")"
    e="$(echo "$j" | grep -E "$ERRPAT" | grep -vE "$OKERR" | head -n 3)"
    b="$(echo "$j" | grep -E "$G5BAD" | head -n 3)"
    say "  запрос $N -> $1: скриптов памяти $n; шагов генератора $(echo "$j" | grep -cE "$DONE_G"), отказов генератора $(echo "$j" | grep -cE "$REFUSED"), «память уже на месте» $(echo "$j" | grep -cE "$THERE"), разовая работа сделана $(echo "$j" | grep -cE "$ONCE") раз; теперь: $(ac)"
    echo "$j" | grep -oE 'LAB g5 auto [^:]*: memory now [0-9]+ kHz on the [A-Za-z]+; asked for [0-9]+ MHz: [a-z ]+' | sed -E 's/^LAB g5 auto /      /' | tee -a "$OUT"
    [ "$rc" = 0 ] || { say "  ОШИБКА: запись уровня в pstate вернула $rc"; fail=1; }
    [ -z "$e" ] || { say "  ОШИБКА в журнале ядра:"; echo "$e" | cut -c1-220 | tee -a "$OUT"; fail=1; }
    [ -z "$b" ] || { say "  СТОП по строке шага генератора:"; echo "$b" | sed -E 's/^.*(LAB g5 auto)/\1/' | cut -c1-520 | tee -a "$OUT"; fail=1; }
    echo "$j" | grep -E "$REFUSED" | sed -E 's/^.*(LAB g5 auto)/    \1/' | cut -c1-520 | tee -a "$OUT"
    o="$(echo "$j" | grep -E "$ONCEBAD" | sed -E 's/^.*(LAB g5 auto)/    \1/' | cut -c1-520)"
    [ -z "$o" ] || { say "  ЗАМЕТКА: регистр разовой работы после включения не держит записанное (не стоп):"; echo "$o" | tee -a "$OUT"; }
}
T0="$(date '+%F %T')"
for l in $PLAN; do
    [ $fail = 0 ] || break
    step "$l"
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
say "=== итог: $( [ $fail = 0 ] && echo "план пройден ($N запросов), ошибок в журнале нет" || echo "ОСТАНОВЛЕНО НА ОШИБКЕ (запрос $N из $(echo $PLAN | wc -w))")"
say "за прогон: скриптов памяти выполнено $(r "$EXEC"); шагов генератора начато $(r "$GOING"), доведено до конца $(r "$DONE_G"); отказов генератора $(r "$REFUSED"); «память уже на месте» $(r "$THERE"); разовая работа после включения сделана $(r "$ONCE") раз"
say "по шагам (Г — шаг генератора, О — отказ, ! — ошибка после скрипта): $(grep -oE 'LAB g5 auto [^:]*: (memory now|REFUSED|the PMU call failed|after the built script the memory clock is NOT|our host writes after the script not built)' "$D/journal-run.txt" | sed -E 's/^LAB g5 auto (.*): memory now$/\1=Г/; s/^LAB g5 auto (.*): REFUSED$/\1=О/; s/^LAB g5 auto (.*): (the PMU call failed|after the built script the memory clock is NOT|our host writes after the script not built)$/\1=!/' | tr '\n' ' ')"
say "скрипт, собранный после наших записей, против посчитанного до них: тот же $(r 'predicted before our writes: the same token for token'), с точностью до показаний железа $(r 'predicted before our writes: the same but for what the hardware sets itself')"
say "скриптов выполнено за прогон: $(r "$EXEC"), из них с ошибкой (ret не 0): $(grep -E "$EXEC" "$D/journal-run.txt" | grep -cvE 'ret 0;'); исполненных скриптов напечатано целиком: $(r 'LAB g5 auto [^:]*: built 000:')"
say "разовая работа: строк «регистр не держит записанное» $(r "$ONCEBAD"); записи после скрипта, которые регистр не удержал: строк $(r 'registers do not hold what was written'); возвратов записей, после которых регистры встали не как были: $(r 'do not hold again what they held: [1-9]'); шагов, брошенных до скрипта: $(r 'the step was dropped before its script ran')"
say "ошибок чтения регистра по шине с загрузки: $(grep -cE 'MMIO read of [0-9a-f]+ FAULT' "$D/journal.txt"); прочих строк ошибок за прогон: $(grep -E "$ERRPAT" "$D/journal-run.txt" | grep -cvE "$OKERR")"
say "lab_mem_g5 возвращён: $(cat $PRM/lab_mem_g5); $GOV; режим: $(ac). Каталог: $D"
exit $fail
