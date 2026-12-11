#!/bin/bash
# ГЕНЕРАТОР СКРИПТОВ ПАМЯТИ GDDR5 ПОД РЕГУЛЯТОРОМ: ключ lab_mem_g5 = 4, уровни переключает сам драйвер (09.12.2026).
# Долгий прогон (на ночь): карта живёт как в обычной работе. Регулятор драйвера (lab_gov = 2) сам решает по загрузке,
# какой уровень нужен, и КАЖДУЮ смену частоты памяти делает генератор — из записи драйвера NVIDIA не берётся ничего.
# В прогоне lab/g5auto.sh (docs/2026-12-08/gddr5-generator.md, §17) уровни по расписанию просил сценарий, регулятор был
# выключен, карта простаивала, а экран посреди прогона погас. Здесь сценарий только включает и выключает нагрузку и
# смотрит в журнал:
#   - ставит lab_mem_g5 = 4 — при ВЫКЛЮЧЕННОМ регуляторе, затем включает его снова: смена ключа не может попасть между
#     двумя шагами одного маршрута;
#   - включает экран и на время прогона запрещает гашение по простою и сон (как lab/gov94.sh и lab/test128.sh);
#   - ходит по кругу по программе циклов (PROG): в каждом цикле — нагрузка своего вида и длины, затем покой своей длины:
#       web        страница lab/hangload.html в браузере (WebGL, загрузка текстур каждый кадр; через Xwayland);
#       gm-СЦЕНА   glmark2-wayland, одна сцена без ограничения частоты кадров (родной клиент Wayland);
#       gears      glxgears, 60 кадров/с — лёгкая нагрузка: на верхнем уровне её мало, и регулятор спускается ПОД НЕЙ;
#       gearsfs    glxgears на весь экран;
#     покой 23 с — регулятор успевает спуститься только на ступень (следующий подъём идёт со среднего уровня), покой
#     60 с и больше — до нижнего уровня; «off» — покой с погашенным экраном (гасится так же, как по простою — щитом
#     рабочего стола), после покоя экран включается снова. Так проходят все виды переходов между уровнями, с картинкой
#     и без, под тяжёлой нагрузкой, под лёгкой и в покое, и долгие стоянки на верхнем и на нижнем уровне;
#   - раз в 5 секунд смотрит журнал ядра; после каждого цикла — строка: что решил регулятор и что сделал генератор;
#   - в конце — короткий заключительный цикл (оставляет карту на среднем уровне), ключ возвращается (опять при
#     выключенном регуляторе), журналы и сводка сохраняются, и ещё TAIL секунд сценарий смотрит, как регулятор спускает
#     карту уже записанными шагами: возврат от шагов генератора к записанным на живой карте. Экран, если он был погашен
#     до прогона, гасится снова.
# Правила регулятора (pmu/gf100.c): на верхний уровень — загрузка от 50 % два замера подряд; с нижнего на средний — от
# 15 % два замера; с верхнего на средний — меньше 15 % в течение 15 с; со среднего на нижний — меньше 5 % в течение
# 30 с после спуска; после любого переключения не меньше 5 с на новом уровне. Замер — раз в секунду.
#   bash lab/g5gov.sh ЧЧ:ММ        — работать до этого часа (если он сегодня уже прошёл — до него же завтра);
#   bash lab/g5gov.sh [ЦИКЛОВ=12]  — заданное число циклов (проба).
#        TAIL=50 — хвост, секунд; PROG="вид:нагрузка_с:покой_с:on|off …" — своя программа циклов (переменные окружения).
#   Спросит пароль sudo. Долгий прогон по ssh — внутри screen (обрыв связи его не трогает):
#        ssh -t МАШИНА 'screen -S g5gov bash ~/Home/nouveau-fix/lab/g5gov.sh 07:30'
#   Остановить раньше срока без потерь: touch ~/Home/nouveau-fix/results/g5gov.stop — сценарий в течение 5 с снимает
#   нагрузку, возвращает ключи и пишет сводку (sudo для этого не нужен).
# СТОП — на первой строке журнала ядра о сбое (сбой адреса, TRAP, снятый канал, тайм-аут, ошибка смены тактов), на
# ошибке шага генератора после скрипта, на шаге, брошенном до скрипта, на записи после скрипта, которую регистр не
# удержал, на возврате записей, после которого регистры встали не как были, и на решении регулятора, которое не
# выполнено. После стопа ключ возвращён, регулятор ОСТАВЛЕН ВЫКЛЮЧЕННЫМ, чтобы карта стояла на месте (команда возврата
# печатается). НЕ остановка:
#   - отказ генератора (свои записи взял назад, уровень сменили записанные шаги) — он в сводке;
#   - строки gr: DATA_ERROR — это жалоба графического блока на команду программы-клиента (известная: Mesa 26.2.4 при
#     каждом открытии окна через Xwayland, docs/2026-12-07/hubmem-control.md). Незнакомые строки этого вида считаются и
#     печатаются в сводку; стоп — только если за один цикл их больше DERR_MAX (30);
#   - нагрузка, которая не запустилась или кончилась сама: цикл идёт дальше, в строке цикла это видно. Если NOLOAD_MAX
#     (10) циклов подряд регулятор не принял ни одного решения, прогон прекращается без ошибки, с кодом 2.
# Страховка: помощник с правами root (один вызов sudo на весь прогон) три раза в секунду просит журнал лечь на диск, а
# если сценарий исчез, не убрав за собой (убит, пропал терминал), — сам возвращает ключи и снимает нагрузку.
# Результат: results/g5gov-ДАТА-ВРЕМЯ/ — summary.txt (строка на цикл и сводка), journal.txt (строки nouveau с загрузки,
# имя машины убрано), journal-ktime.txt (те же строки с меткой времени ЯДРА — только по ней считаются интервалы),
# journal-run.txt (строки за прогон), journal-after.txt (после возврата ключа), g5.txt (строки генератора), gov.txt
# (решения регулятора), load.txt (загрузка, температура и экран раз в 10 с).
# Разбор и сверка с репетицией: python3 -I lab/g5auto-read.py КАТАЛОГ (на машине с архивом).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; KIT="$(dirname "$HERE")"
PRM="${G5_PRM:-/sys/module/nouveau/parameters}"	# G5_PRM, G5_PSTATE, G5_DRM — только для проверки сценария без карты
DRM="${G5_DRM:-/sys/class/drm}"
ARG="${1:-12}"; TAIL="${TAIL:-50}"; NOLOAD_MAX="${NOLOAD_MAX:-10}"; DERR_MAX="${DERR_MAX:-30}"
PROG="${PROG:-web:30:60:on gm-terrain:12:23:on gm-buffer:12:23:on gm-ideas:12:60:on gears:45:60:on gm-desktop:180:60:on web:12:23:on gm-refract:12:23:on gm-jellyfish:30:60:off web:60:23:on gm-shadow:12:60:on gearsfs:45:23:on gm-texture:12:120:on}"
CLOSING="${CLOSING:-web:12:23:on}"	# заключительный цикл: после него карта на среднем уровне
usage() { echo "Вызов: bash lab/g5gov.sh ЧЧ:ММ (работать до этого часа) или bash lab/g5gov.sh [ЦИКЛОВ=12]"; exit 1; }
UNTIL=""; C=0
if [[ "$ARG" =~ ^([01]?[0-9]|2[0-3]):[0-5][0-9]$ ]]; then UNTIL="$ARG"
elif [[ "$ARG" =~ ^[0-9]+$ ]] && [ "$ARG" -gt 0 ]; then C="$ARG"
else usage; fi
for v in "$TAIL" "$NOLOAD_MAX" "$DERR_MAX"; do [[ "$v" =~ ^[0-9]+$ ]] || usage; done
read -r -a PR <<< "$PROG"
[ "${#PR[@]}" -gt 0 ] || usage
for v in "${PR[@]}" "$CLOSING"; do
    [[ "$v" =~ ^(web|gears|gearsfs|gm-[a-z0-9]+):[1-9][0-9]*:[1-9][0-9]*:(on|off)$ ]] || { echo "PROG: не понят цикл «$v» (вид:нагрузка_с:покой_с:on|off; виды: web, gears, gearsfs, gm-СЦЕНА)"; exit 1; }
done
[ -e $PRM/lab_mem_g5 ] || { echo "В модуле нет ключа lab_mem_g5 — нужен модуль с генератором GDDR5"; exit 1; }
[ -e $PRM/lab_mem_g5_const ] || { echo "В модуле нет ключа lab_mem_g5_const — это модуль без режима «всё делает генератор» (lab_mem_g5=4)"; exit 1; }
[ -e $PRM/lab_gov ] || { echo "В модуле нет регулятора (lab_gov)"; exit 1; }
# окружение сеанса рабочего стола: при запуске по ssh его нет
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
export DISPLAY="${DISPLAY:-:0}"; export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"
[ -n "${XAUTHORITY:-}" ] || export XAUTHORITY="$(ls "$XDG_RUNTIME_DIR"/.mutter-Xwaylandauth.* 2>/dev/null | head -n 1)"
scr() { gdbus call --session --dest org.gnome.ScreenSaver --object-path /org/gnome/ScreenSaver --method org.gnome.ScreenSaver."$@" 2>&1; }
# на время прогона — запрет гашения экрана и сна; запрет снимается сам, когда сценарий кончается
if [ -z "${G5GOV_INH:-}" ] && command -v gnome-session-inhibit >/dev/null; then
    exec env G5GOV_INH=1 gnome-session-inhibit --inhibit idle --inhibit suspend --reason "nouveau g5gov" bash "$0" "$@"
fi
mkdir -p "$KIT/results"
# второй запуск рядом и другой прогон на той же карте — нельзя
exec 9>"$KIT/results/.g5gov.lock"
flock -n 9 || { echo "Сценарий g5gov.sh уже идёт на этой машине — дождитесь конца"; exit 1; }
pgrep -f "g5auto\.sh|g5full\.sh|g5run\.sh|g5dry\.sh|gov94\.sh|soak114\.sh|[h]angtest|test12[0-9]\.sh|night12[0-9]\.sh|hold123\.sh|mem121\.sh" >/dev/null \
    && { echo "Идёт другой прогон на этой карте — дождитесь конца"; exit 1; }
# чем грузить: всё, что названо в программе, должно быть на машине
B="$(command -v yandex-browser || command -v chromium || command -v chromium-browser || command -v google-chrome || true)"
for v in "${PR[@]}" "$CLOSING"; do
    case "${v%%:*}" in
        web)   [ -n "$B" ] || { echo "Браузер для нагрузки не найден (yandex-browser, chromium, google-chrome)"; exit 1; }
               [ -f "$HERE/hangload.html" ] || { echo "Нет страницы нагрузки $HERE/hangload.html"; exit 1; } ;;
        gears|gearsfs) command -v glxgears >/dev/null || { echo "Нет glxgears (в программе циклов есть ${v%%:*})"; exit 1; } ;;
        gm-*)  command -v glmark2-wayland >/dev/null || { echo "Нет glmark2-wayland (в программе циклов есть ${v%%:*})"; exit 1; } ;;
    esac
done
STOPF="$KIT/results/g5gov.stop"; rm -f "$STOPF"
D="$KIT/results/g5gov-$(date +%Y%m%d-%H%M%S)"; mkdir -p "$D"; OUT="$D/summary.txt"; RUNF="$D/.run"
say() { echo "$(date +%T) $*" | tee -a "$OUT"; sync; }
w() { sudo sh -c "echo $2 > $PRM/$1"; }
sudo -v || exit 1
# фоновые помощники не держат замок (дескриптор 9) и кончаются сами, если сценария больше нет
( while sleep 50; do kill -0 $$ 2>/dev/null || exit; sudo -n -v 2>/dev/null || exit; done ) 9>&- & KEEP=$!
SAMP=""; LP=""
PS="${G5_PSTATE:-$(sudo sh -c 'ls /sys/kernel/debug/dri/*/pstate 2>/dev/null | head -n 1')}"
[ -n "$PS" ] || { echo "Нет debugfs pstate (sudo mount -t debugfs none /sys/kernel/debug)"; kill $KEEP; exit 1; }
ac()     { sudo cat "$PS" | grep -m1 '^AC:' | sed 's/^AC: *//'; }
# строки nouveau из журнала ядра этой загрузки; имя машины убрано; строка параметров ядра не берётся. Если журнал ядра
# читается и без sudo (и строк в нём столько же), проверки по ходу прогона идут без sudo; сохранение — всегда с sudo
JC="sudo journalctl"
jget()   { $JC -k -b 0 --no-pager -o short-iso-precise "$@" | grep nouveau | grep -v 'ommand line' | sed -E 's/^([^ ]+) [^ ]+ kernel: /\1 /'; }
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
# ---- экран
dpms_on() {	# включён ли хоть один подключённый выход на экран (как это видит ядро)
    local c
    for c in "$DRM"/card*-*; do
        [ -e "$c/status" ] && [ "$(cat "$c/status")" = connected ] && [ "$(cat "$c/dpms" 2>/dev/null)" = On ] && return 0
    done
    return 1
}
screen_now() {	# экран: выходы по словам ядра и щит рабочего стола
    local c s=""
    for c in "$DRM"/card*-*; do
        [ -e "$c/status" ] && [ "$(cat "$c/status")" = connected ] && s="$s$(basename "$c" | sed -E 's/^card[0-9]+-//') $(cat "$c/dpms" 2>/dev/null) "
    done
    echo "${s}(щит рабочего стола: $(scr GetActive | tr -d '(,)'))"
}
mutter_power() { gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
                   --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 $1>" >/dev/null 2>&1; }
WAKEHOW=""
wake() {	# включить экран: сначала снять щит рабочего стола (так экран гаснет по простою); если выход ещё выключен —
		# тем же свойством Mutter, каким экран гасит и включает сам рабочий стол (как lab/itctest.sh)
    local how
    dpms_on && { WAKEHOW="уже включён"; return 0; }
    for how in "снят щит" "свойство Mutter"; do
        if [ "$how" = "снят щит" ]; then scr SetActive false >/dev/null; else mutter_power 0; fi
        sleep 3; dpms_on && { WAKEHOW="$how"; return 0; }
    done
    return 1
}
blank() {	# погасить экран так же, как он гаснет по простою: поднять щит рабочего стола
    scr SetActive true >/dev/null; sleep 4
    dpms_on && { mutter_power 3; sleep 3; }
    ! dpms_on
}
ERRPAT='Xid|FAULT|TRAP|ТАЙМ-АУТ|не переключилась|отклон|failed to idle|SCHED_ERROR|ОСТАЛСЯ НА PLL|fifo: fault|killed|нет пути|не годится|сбой разбора|неизвестная операция|LAB ram (calc|prog) ret -[0-9]'
DERR='gr: DATA_ERROR'		# жалоба графического блока на команду клиента: считается, но не остановка (см. начало файла)
# не ошибки прогона: строка Mesa 26.2.4 при каждом открытии окна через Xwayland (есть и на обычном nouveau,
# docs/2026-12-07/hubmem-control.md) и ошибка ЧТЕНИЯ регистра по шине
OKERR="${OKERR:-Xwayland.*class 9097 mthd 0804|MMIO read of [0-9a-f]+ FAULT}"
# строки шага генератора (те же, что в lab/g5auto.sh)
DONE_G='LAB g5 auto [^:]*: memory now [0-9]+ kHz'		# шаг генератора доведён до конца
GOING='LAB g5 auto [^:]*: going by the generator'		# шаг генератора начат (последняя строка перед записями шага)
REFUSED='LAB g5 auto [^:]*: REFUSED'				# генератор отказался: уровень меняют записанные шаги
THERE='LAB g5 auto: memory runs at [0-9]+ MHz on the [A-Za-z]+ already'	# память уже на запрошенном уровне
ONCE='LAB g5 auto [^:]*: the one-time work is made'		# разовая работа после включения сделана
ONCEBAD='of these registers do NOT hold what was written'	# ... и регистр её записи не удержал (не стоп: решает сверка скрипта)
G5BAD='LAB g5 auto [^:]*: (the PMU call failed|after the built script the memory clock is NOT at the target|our host writes after the script not built|the step was dropped before its script ran)|do not hold again what they held: [1-9]|registers do not hold what was written'
EXEC='LAB replay [^:]*: выполнен за [0-9]+ мкс'
GOV='LAB gov: -> [0-9a-f]{2} \('				# решение регулятора
HEADON='LAB replay auto [^:]*: frame wait on head [0-9]'	# скрипт генератора ждал кадра на включённом выходе
HEADOFF='LAB replay auto [^:]*: frame wait on head -'		# включённого выхода на экран не было
# решения регулятора, которые не выполнены: ret не 0 или уровень после решения не тот
govbad() { sed -nE 's/.*LAB gov: -> ([0-9a-f]{2}) \(.*\), ret (-?[0-9]+), режим теперь ([0-9a-f]{2}).*/\1 \2 \3/p' | awk '$2 != 0 || $1 != $3' ; }
G0="$(cat $PRM/lab_gov)"; M0="$(cat $PRM/lab_mem_g5)"
[ "$G0" = 2 ] || { echo "Регулятор драйвера не включён (lab_gov=$G0). Включить: sudo sh -c 'echo 2 > $PRM/lab_gov' — и запустить сценарий снова"; kill $KEEP; exit 1; }
[ "$(cat $PRM/lab_perf_ms 2>/dev/null || echo 0)" -gt 0 ] || { echo "Опрос загрузки выключен (lab_perf_ms=0) — регулятору не по чему решать"; kill $KEEP; exit 1; }
PROF="$HOME/.cache/nouveau-g5gov-profile"
LOADF="$D/.load"	# номер процесса нагрузки — для помощника: если сценарий убит, нагрузку снимает он
startload() {	# startload ВИД — запустить нагрузку; LP — её процесс
    LP=""
    case "$1" in
        web)     rm -rf "$PROF"; mkdir -p "$PROF"
                 "$B" --user-data-dir="$PROF" --no-first-run --no-default-browser-check --disable-sync --new-window --app="file://$HERE/hangload.html" >/dev/null 2>&1 9>&- & LP=$! ;;
        gears)   glxgears >/dev/null 2>&1 9>&- & LP=$! ;;
        gearsfs) glxgears -fullscreen >/dev/null 2>&1 9>&- & LP=$! ;;
        gm-*)    glmark2-wayland --run-forever -s 1600x900 -b "${1#gm-}" >/dev/null 2>&1 9>&- & LP=$! ;;
    esac
    [ -z "$LP" ] || echo "$LP" > "$LOADF"
}
stopload() {	# снять нагрузку: попросить, до 5 с ждать, затем убить; у браузера — и его оставшиеся процессы
    local i
    if [ -n "$LP" ]; then
        kill "$LP" 2>/dev/null
        for i in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$LP" 2>/dev/null || break; sleep 0.5; done
        kill -9 "$LP" 2>/dev/null; wait "$LP" 2>/dev/null; LP=""
    fi
    pkill -9 -f -- "--user-data-dir=$PROF" 2>/dev/null
    rm -f "$LOADF"
    return 0
}
# ключ меняется только при выключенном регуляторе: 2 с — два его замера, начатая смена уровня успевает кончиться
setkey() { w lab_gov 0; sleep 2; w lab_mem_g5 "$1"; }
SCR0=on; dpms_on || SCR0=off	# экран до прогона: был погашен — в конце гасим снова (сам он не погаснет: к машине никто не подходит)
screen_back() { [ "$SCR0" = off ] || return 0; blank; }
# любой выход до штатного конца (Ctrl+C, обрыв связи, ошибка самого сценария): нагрузка снята, ключ и регулятор — как были
DONE=0
cleanup() {
    [ "$DONE" = 1 ] && return
    DONE=1; stopload; setkey "$M0"; w lab_gov "$G0"; rm -f "$RUNF"; kill $KEEP $SAMP 2>/dev/null; rm -rf "$PROF"
    say "выход до конца прогона — нагрузка снята, lab_mem_g5 ($M0) и lab_gov ($G0) возвращены"
    screen_back
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP

a="$(journalctl -k -b 0 --no-pager 2>/dev/null | grep -c nouveau)"; b="$(sudo journalctl -k -b 0 --no-pager | grep -c nouveau)"
[ "${a:-0}" -gt 0 ] 2>/dev/null && [ "$a" = "$b" ] && JC="journalctl"
jget > "$D/journal-boot.txt"
if [ -n "$UNTIL" ]; then
    END="$(date -d "today $UNTIL" +%s)"; [ "$END" -gt "$(date +%s)" ] || END="$(date -d "tomorrow $UNTIL" +%s)"
    PLAN="до $(date -d "@$END" '+%H:%M %d.%m')"
else END=0; PLAN="циклов $C"; fi
say "генератор под регулятором (lab_mem_g5=4, lab_gov=2): ядро $(uname -r), модуль $(cat "$PRM/../srcversion" 2>/dev/null), загрузка $(uptime -s); работать $PLAN; журнал по ходу читается $( [ "$JC" = journalctl ] && echo 'без sudo' || echo 'через sudo' )"
say "программа циклов (вид:нагрузка_с:покой_с:экран в покое), по кругу: ${PR[*]}; заключительный цикл: $CLOSING; хвост $TAIL с"
say "ключи до прогона: lab_mem_g5=$M0 lab_mem_g5_const=$(cat $PRM/lab_mem_g5_const) lab_gov=$G0 lab_gov_nv=$(cat $PRM/lab_gov_nv 2>/dev/null || echo '-') lab_gov_two=$(cat $PRM/lab_gov_two 2>/dev/null || echo '-') lab_perf_ms=$(cat $PRM/lab_perf_ms) lab_mem=$(cat $PRM/lab_mem) lab_mem_replay=$(cat $PRM/lab_mem_replay) lab_nv_xbarmem=$(cat $PRM/lab_nv_xbarmem 2>/dev/null || echo '-'); режим: $(ac); экран: $(screen_now)"
grep -m1 -oE 'LAB g5: (GDDR5 memory scripts can be built|the GDDR5 memory script generator does not apply).*' "$D/journal-boot.txt" | cut -c1-260 | tee -a "$OUT"
grep -q 'LAB g5: GDDR5 memory scripts can be built' "$D/journal-boot.txt" || { say "СТОП: строки генератора при загрузке модуля нет или генератор к карте не применён. Ничего не менял."; DONE=1; kill $KEEP; exit 1; }
grep -q 'LAB g5: GDDR5 memory scripts can be built.*4: everything by the generator' "$D/journal-boot.txt" \
    || { say "СТОП: этот модуль не знает lab_mem_g5=4 (нужен модуль полного запуска). Ничего не менял."; DONE=1; kill $KEEP; exit 1; }
NB="$(grep -cE "$EXEC" "$D/journal-boot.txt")"; NG="$(grep -cE "$DONE_G" "$D/journal-boot.txt")"; NO="$(grep -cE "$ONCE" "$D/journal-boot.txt")"
say "с загрузки до прогона: скриптов памяти выполнено $NB, из них шагов генератора $NG; разовая работа после включения сделана $NO раз$( [ "$NO" = 0 ] && echo ' — её сделает первый шаг генератора от делителя' )"
# помощник с правами root: журнал на диск три раза в секунду; сценарий исчез, не убрав за собой, — вернуть ключи и
# снять нагрузку (процесс из файла $LOADF — только если это и правда нагрузка — и процессы браузера с нашим профилем)
: > "$RUNF"
sudo sh -c "trap '' HUP INT TERM
while [ -e '$RUNF' ]; do
    if ! kill -0 $$ 2>/dev/null; then
        echo 0 > $PRM/lab_gov; sleep 2; echo $M0 > $PRM/lab_mem_g5; echo $G0 > $PRM/lab_gov
        p=\$(cat '$LOADF' 2>/dev/null); n='не шла'
        case \"\$p\" in ''|*[!0-9]*) ;; *) grep -qaE 'glmark2|glxgears|user-data-dir' /proc/\$p/cmdline 2>/dev/null && kill -9 \$p 2>/dev/null && n='снята' ;; esac
        pkill -9 -f -- '[-]-user-data-dir=$PROF' 2>/dev/null
        echo \"\$(date +%T) сценарий исчез, не убрав за собой: ключи вернул помощник (lab_mem_g5=$M0, lab_gov=$G0); нагрузка: \$n\" >> '$OUT'
        rm -f '$RUNF' '$LOADF'; exit 0
    fi
    journalctl --sync >/dev/null 2>&1; sleep 0.3
done" </dev/null >/dev/null 2>&1 9>&- & HELP=$!
sleep 1; [ -d "/proc/$HELP" ] || say "помощник с правами root не запустился: журнал ложится на диск по расписанию системы, страховки возврата ключей нет"
setkey 4
[ "$(cat $PRM/lab_mem_g5)" = 4 ] || { say "СТОП: ключ lab_mem_g5 не встал в 4"; exit 1; }
T0="$(date '+%F %T')"
w lab_gov 2
say "lab_mem_g5=4 при выключенном регуляторе, регулятор снова включён — включаю экран"
wake || { say "СТОП: экран не включился ($(screen_now)) — прогон с картинкой невозможен"; exit 1; }
say "экран: $(screen_now); способ: $WAKEHOW"
( while sleep 10; do kill -0 $$ 2>/dev/null || exit; echo "$(date +%T) графика $(cat $PRM/lab_perf_gr 2>/dev/null)‰ видео $(cat $PRM/lab_perf_vid 2>/dev/null)‰; $(cat $PRM/lab_gov_temp 2>/dev/null) °C; экран $(screen_now)" >> "$D/load.txt"; done ) 9>&- & SAMP=$!
fail=0; noload=0; stopped=0; GMAX=0; TC="$T0"; DIED=""; OFFOK=1; NDERR=0; NWAKE=0; NOFF=0; NDIED=0
TGOV=0; TEXEC=0; TGEN=0; TREF=0		# с начала прогона: решений регулятора, скриптов памяти, шагов генератора, отказов
declare -A KN KD KG
quick() {	# журнал с начала цикла: при первой ошибке — fail=1
    local j e b g d
    j="$(jget --since "$TC")"
    e="$(echo "$j" | grep -E "$ERRPAT" | grep -vE "$OKERR" | head -n 3)"
    b="$(echo "$j" | grep -E "$G5BAD" | head -n 3)"
    g="$(echo "$j" | govbad | head -n 3)"
    d="$(echo "$j" | grep -E "$DERR" | grep -cvE "$OKERR")"
    [ -z "$e" ] || { say "  ОШИБКА в журнале ядра:"; echo "$e" | cut -c1-220 | tee -a "$OUT"; fail=1; }
    [ -z "$b" ] || { say "  СТОП по строке шага генератора:"; echo "$b" | sed -E 's/^.*(LAB g5 auto)/\1/' | cut -c1-520 | tee -a "$OUT"; fail=1; }
    [ -z "$g" ] || { say "  СТОП: решение регулятора не выполнено (уровень, ret, уровень после): $(echo "$g" | tr '\n' ';')"; fail=1; }
    [ "${d:-0}" -le "$DERR_MAX" ] || { say "  СТОП: незнакомых строк DATA_ERROR за один цикл $d — больше $DERR_MAX"; fail=1; }
    [ $fail = 0 ]
}
phase() {	# phase СЕКУНД load|idle: ждать; раз в секунду — загрузка графики; раз в 5 с — журнал, просьба остановиться и жива ли нагрузка
    local end=$((SECONDS + $1)) g k=0
    while [ $SECONDS -lt $end ]; do
        sleep 1; k=$((k + 1))
        g="$(cat $PRM/lab_perf_gr 2>/dev/null || echo 0)"; [ "${g:-0}" -gt "$GMAX" ] 2>/dev/null && GMAX="$g"
        if [ $((k % 5)) = 0 ]; then
            quick || return 1
            [ -e "$STOPF" ] && { stopped=1; return 2; }
            [ "$2" = load ] && [ -n "$LP" ] && [ -z "$DIED" ] && ! kill -0 "$LP" 2>/dev/null && DIED="$k"
        fi
    done
    return 0
}
cycle() {	# cycle НОМЕР ВИД:НАГРУЗКА_С:ПОКОЙ_С:ЭКРАН
    local c="$1" k l i s j nd ne ng nr dn x note="" soff=0
    IFS=: read -r k l i s <<< "$2"
    TC="$(date '+%F %T')"; GMAX=0; DIED=""
    if ! dpms_on; then	# экран должен быть включён: погас сам — включаем
        if wake; then NWAKE=$((NWAKE + 1)); note="$note; экран был выключен — включён заново ($WAKEHOW)"; else note="$note; ЭКРАН НЕ ВКЛЮЧАЕТСЯ"; fi
    fi
    startload "$k"
    phase "$l" load; stopload
    [ -n "$DIED" ] && { NDIED=$((NDIED + 1)); note="$note; нагрузка кончилась сама (замечено на $DIED-й секунде)"; }
    if [ $fail = 0 ] && [ $stopped = 0 ]; then
        if [ "$s" = off ] && [ "$OFFOK" = 1 ]; then
            if blank; then soff=1; NOFF=$((NOFF + 1)); else note="$note; экран погасить не удалось"; OFFOK=0; fi
        fi
        phase "$i" idle
        if [ $soff = 1 ]; then
            wake && note="$note; покой с погашенным экраном, экран включён снова ($WAKEHOW)" || { OFFOK=0; note="$note; ПОСЛЕ ПОКОЯ ЭКРАН НЕ ВКЛЮЧИЛСЯ — больше не гашу"; }
        fi
    fi
    [ $fail = 0 ] && quick		# после ошибки второй раз её не печатаем
    j="$(jget --since "$TC")"; nd="$(echo "$j" | grep -cE "$GOV")"
    dn="$(echo "$j" | grep -E "$DERR" | grep -vE "$OKERR")"
    if [ -n "$dn" ]; then	# незнакомые строки DATA_ERROR: считаем; каждую новую подпись (класс и метод) печатаем один раз
        NDERR=$((NDERR + $(echo "$dn" | grep -c .)))
        while IFS= read -r x; do
            grep -qxF "$x" "$D/derr-seen.txt" 2>/dev/null && continue
            echo "$x" >> "$D/derr-seen.txt"
            say "  новая строка DATA_ERROR (не остановка): $x"
        done < <(echo "$dn" | grep -oE 'DATA_ERROR [0-9a-f]+ \[[A-Z_]*\].*class [0-9a-f]+ mthd [0-9a-f]+' | sed -E 's/ch [0-9]+ \[[0-9a-f]+ ([^[]+)\[[0-9]+\]\]/[\1]/' | sort -u)
        note="$note; незнакомых строк DATA_ERROR $(echo "$dn" | grep -c .)"
    fi
    KN[$k]=$(( ${KN[$k]:-0} + 1 )); KD[$k]=$(( ${KD[$k]:-0} + nd )); [ "$GMAX" -gt "${KG[$k]:-0}" ] && KG[$k]="$GMAX"
    ne="$(echo "$j" | grep -cE "$EXEC")"; ng="$(echo "$j" | grep -cE "$DONE_G")"; nr="$(echo "$j" | grep -cE "$REFUSED")"
    TGOV=$((TGOV + nd)); TEXEC=$((TEXEC + ne)); TGEN=$((TGEN + ng)); TREF=$((TREF + nr))
    say "цикл $c $k $l/$i с: регулятор $(echo "$j" | grep -oE 'LAB gov: -> [0-9a-f]{2}' | sed 's/LAB gov: //' | tr '\n' ' ')| скриптов $ne, из них генератор $ng, отказов $nr; с выходом на экран $(echo "$j" | grep -cE "$HEADON"), без $(echo "$j" | grep -cE "$HEADOFF"); загрузка до $((GMAX / 10)) %; $(cat $PRM/lab_gov_temp 2>/dev/null || echo '?') °C; $(ac)$note"
    echo "$j" | grep -E "$REFUSED" | sed -E 's/^.*(LAB g5 auto)/    \1/' | cut -c1-520 | tee -a "$OUT"
    [ "$nd" = 0 ] && noload=$((noload + 1)) || noload=0
    return 0
}
c=0
while [ $fail = 0 ] && [ $stopped = 0 ] && [ $noload -lt "$NOLOAD_MAX" ]; do
    [ -e "$STOPF" ] && { stopped=1; break; }
    if [ -n "$UNTIL" ]; then [ "$(date +%s)" -lt "$END" ] || break; else [ $c -lt "$C" ] || break; fi
    c=$((c + 1)); cycle "$c" "${PR[$(( (c - 1) % ${#PR[@]} ))]}"
    [ $((c % ${#PR[@]})) = 0 ] && say "--- круг $((c / ${#PR[@]})) пройден: с начала прогона решений регулятора $TGOV, скриптов памяти $TEXEC (генератор $TGEN, отказов $TREF), незнакомых строк DATA_ERROR $NDERR"
done
if [ $fail = 0 ] && [ $stopped = 0 ] && [ $noload -lt "$NOLOAD_MAX" ]; then
    say "заключительный цикл: после него карта на среднем уровне, и спуск с него после возврата ключа сделают записанные шаги"
    cycle "$((c + 1))" "$CLOSING"
fi
stopload; rm -rf "$PROF"
# сначала регулятор выключен, ключ на место, журнал на диск; регулятор включается обратно, только если ошибок не было
setkey "$M0"; T1="$(date '+%F %T')"; DONE=1; rm -f "$RUNF" "$STOPF"; trap - EXIT INT TERM HUP
JC="sudo journalctl"; sudo journalctl --sync >/dev/null 2>&1
jget > "$D/journal.txt"
jk > "$D/journal-ktime.txt" 2>/dev/null || true
jget --since "$T0" > "$D/journal-run.txt"
grep 'LAB g5' "$D/journal.txt" > "$D/g5.txt"; grep 'LAB gov' "$D/journal-run.txt" > "$D/gov.txt"; sync
if [ $fail = 0 ]; then w lab_gov "$G0"; GOVS="lab_gov возвращён: $G0"; else GOVS="lab_gov ОСТАВЛЕН 0 (после ошибки); вернуть: sudo sh -c 'echo $G0 > $PRM/lab_gov'"; fi
r() { grep -cE "$1" "$D/journal-run.txt"; }
rc=$fail
if [ $fail != 0 ]; then say "=== итог: ОСТАНОВЛЕНО НА ОШИБКЕ (цикл $c)"
elif [ $stopped != 0 ]; then say "=== итог: остановлено по просьбе (файл g5gov.stop) на цикле $c, ошибок в журнале нет"
elif [ $noload -ge "$NOLOAD_MAX" ]; then say "=== итог: ПРЕКРАЩЕНО БЕЗ ОШИБКИ: $NOLOAD_MAX циклов подряд регулятор не принял ни одного решения — нагрузки нет (циклов пройдено $c)"; rc=2
else say "=== итог: прогон доведён до конца (по плану: $PLAN), пройдено циклов $((c + 1)) вместе с заключительным, ошибок в журнале нет"; fi
say "решений регулятора за прогон: $(r "$GOV") ($(grep -oE 'LAB gov: -> [0-9a-f]{2}' "$D/journal-run.txt" | sed 's/LAB gov: //' | sort | uniq -c | awk '{printf "%s %s ×%s; ", $2, $3, $1}')); не выполнено: $(govbad < "$D/journal-run.txt" | wc -l); по причинам: $(grep -oE 'LAB gov: -> [0-9a-f]{2} \([^,]*' "$D/journal-run.txt" | sed -E 's/^LAB gov: -> [0-9a-f]{2} \(//' | sort | uniq -c | awk '{n = $1; $1 = ""; sub(/^ /, ""); printf "%s ×%s; ", $0, n}')"
say "за прогон: скриптов памяти выполнено $(r "$EXEC"); шагов генератора начато $(r "$GOING"), доведено до конца $(r "$DONE_G"); отказов генератора $(r "$REFUSED"); «память уже на месте» $(r "$THERE"); разовая работа после включения сделана $(r "$ONCE") раз"
say "шаги генератора по видам: $(grep -oE 'LAB g5 auto [^:]*: memory now' "$D/journal-run.txt" | sed -E 's/^LAB g5 auto (.*): memory now$/\1/' | sort | uniq -c | awk '{printf "%s ×%s; ", $2, $1}')"
say "скриптов генератора с включённым выходом на экран (ждали кадра): $(r "$HEADON"); без включённого выхода: $(r "$HEADOFF")"
say "скрипт, собранный после наших записей, против посчитанного до них: тот же $(r 'predicted before our writes: the same token for token'), с точностью до показаний железа $(r 'predicted before our writes: the same but for what the hardware sets itself')"
say "скриптов выполнено за прогон: $(r "$EXEC"), из них с ошибкой (ret не 0): $(grep -E "$EXEC" "$D/journal-run.txt" | grep -cvE 'ret 0;'); исполненных скриптов напечатано целиком: $(r 'LAB g5 auto [^:]*: built 000:')"
say "разовая работа: строк «регистр не держит записанное» $(r "$ONCEBAD"); записи после скрипта, которые регистр не удержал: строк $(r 'registers do not hold what was written'); возвратов записей, после которых регистры встали не как были: $(r 'do not hold again what they held: [1-9]'); шагов, брошенных до скрипта: $(r 'the step was dropped before its script ran')"
say "строк о сбое в журнале за прогон: $(grep -E "$ERRPAT" "$D/journal-run.txt" | grep -cvE "$OKERR"); незнакомых строк DATA_ERROR (не остановка): $(grep -E "$DERR" "$D/journal-run.txt" | grep -cvE "$OKERR"); строк Mesa при открытии окна (известная, не ошибка): $(r 'class 9097 mthd 0804'); ошибок чтения регистра по шине с загрузки: $(grep -cE 'MMIO read of [0-9a-f]+ FAULT' "$D/journal.txt"); строк регулятора о температуре: $(r 'LAB gov: температура')"
say "по видам нагрузки (циклов; решений регулятора; загрузка графики доходила до): $(for k in "${!KN[@]}"; do echo "$k"; done | sort | while read -r k; do printf '%s — %s; %s; %s %%. ' "$k" "${KN[$k]}" "${KD[$k]}" "$(( ${KG[$k]:-0} / 10 ))"; done)"
say "экран: гасился на время покоя $NOFF раз; включался заново вне плана $NWAKE раз; нагрузка кончалась сама $NDIED раз; температура по замерам раз в 10 с: $(grep -oE '[0-9]+ °C' "$D/load.txt" 2>/dev/null | sort -n | sed -n '1p;$p' | tr '\n' ' ' | sed -E 's/^([0-9]+) °C ([0-9]+) °C $/от \1 до \2 °C/')"
say "lab_mem_g5 возвращён: $(cat $PRM/lab_mem_g5); $GOVS; режим: $(ac)"
# хвост: карта снова на записанных шагах (ключ как был), регулятор работает; экран ещё включён
if [ $fail = 0 ] && [ $stopped = 0 ] && [ "$M0" != 4 ] && [ "$TAIL" -gt 0 ]; then
    say "хвост $TAIL с: регулятор ведёт карту дальше записанными шагами (сейчас: $(ac))"
    sleep "$TAIL"
    jget --since "$T1" > "$D/journal-after.txt"
    e="$(grep -E "$ERRPAT" "$D/journal-after.txt" | grep -vE "$OKERR" | head -n 3)"
    say "за хвост: решения регулятора: $(grep -oE 'LAB gov: -> [0-9a-f]{2}' "$D/journal-after.txt" | sed 's/LAB gov: //' | tr '\n' ' '); не выполнено: $(govbad < "$D/journal-after.txt" | wc -l); скриптов памяти $(grep -cE "$EXEC" "$D/journal-after.txt"): $(grep -oE 'LAB replay [^:]*: выполнен за' "$D/journal-after.txt" | sed -E 's/^LAB replay (.*): выполнен за$/«\1»/' | tr '\n' ' '); шагов генератора $(grep -cE "$DONE_G" "$D/journal-after.txt") (должно быть 0); строк о сбое $(echo -n "$e" | grep -c .); теперь: $(ac)"
    [ -z "$e" ] || { say "  ОШИБКА в журнале ядра в хвосте:"; echo "$e" | cut -c1-220 | tee -a "$OUT"; rc=1; }
    jget > "$D/journal.txt"; jk > "$D/journal-ktime.txt" 2>/dev/null || true; grep 'LAB g5' "$D/journal.txt" > "$D/g5.txt"
fi
kill $KEEP $SAMP 2>/dev/null
screen_back && SB="как до прогона" || SB="ПОГАСИТЬ НЕ УДАЛОСЬ"
say "экран в конце: $(screen_now) — $SB. Каталог: $D"
exit $rc
