#!/bin/bash
# ДЕРЖАТЕЛЬ ЭКРАНА ДЛЯ ИДУЩЕГО ПРОГОНА lab/g5gov.sh (09.12.2026). Прав root не нужно, sudo не спрашивает.
# Зачем. К тестовой машине никто не подходит, мышь и клавиатура молчат часами. Сценарий включает экран, снимая щит
# рабочего стола; на это служба питания рабочего стола (gsd-power) включает экран «на время» — на 15 с — и, если за
# эти 15 с никто не тронул мышь или клавиатуру, возвращает то состояние, которое было до включения: «погашен»
# (в её исходнике: handle_wake_up_screen -> set_temporary_unidle_on_ac -> temporary_unidle_done_cb). Запрет гашения по
# простою (gnome-session-inhibit) от этого не защищает: это не гашение по простою, а возврат после временного
# включения. В прогоне 09.12 с 22:29 экран поэтому горел только первые 15 с каждого цикла: подъёмы шли с картинкой,
# спуски — почти все без неё.
# Что делает. Пока идёт прогон (в его каталоге есть файл .run), раз в 5 с смотрит: щит рабочего стола снят (значит,
# сценарий хочет картинку), а выход на экран выключен — и так два раза подряд с промежутком 2 с. Тогда включает экран
# тем же свойством Mutter (PowerSaveMode = 0), каким его включает сам сценарий, — напрямую, щит не трогает, поэтому
# нового «временного включения» служба питания не начинает, и экран остаётся включённым. Когда сценарий сам гасит экран
# на время покоя, он поднимает щит — тогда держатель экран не трогает. Каждое включение — строка в
# КАТАЛОГ/screen-keeper.txt. Кончается сам вместе с прогоном.
#   bash lab/g5keep.sh [КАТАЛОГ_ПРОГОНА]     — без каталога берётся последний results/g5gov-*
#   По ssh, чтобы жил без терминала:  ssh МАШИНА 'screen -dmS g5keep bash ~/Home/nouveau-fix/lab/g5keep.sh'
#   KEEP_STEP=5 — период, секунд; G5_DRM — только для проверки без карты.
# Страховка: сам экран гаснет не чаще раза за круг прогона (после покоя с погашенным экраном). Если включать его
# пришлось KEEP_MAXON (5) раз за KEEP_WIN (600) секунд — что-то гасит его снова и снова; дёргать выход всю ночь нельзя,
# и держатель кончает работу (строка в журнале, код 2).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; KIT="$(dirname "$HERE")"
DRM="${G5_DRM:-/sys/class/drm}"; STEP="${KEEP_STEP:-5}"; MAXON="${KEEP_MAXON:-5}"; WIN="${KEEP_WIN:-600}"
for v in "$STEP" "$MAXON" "$WIN"; do [[ "$v" =~ ^[1-9][0-9]*$ ]] || { echo "KEEP_STEP, KEEP_MAXON, KEEP_WIN: нужны целые числа"; exit 1; }; done
D="${1:-$(ls -d "$KIT"/results/g5gov-* 2>/dev/null | tail -n 1)}"
[ -n "$D" ] && [ -d "$D" ] || { echo "Каталог прогона не найден"; exit 1; }
[ -e "$D/.run" ] || { echo "Прогон в $D сейчас не идёт (нет файла .run) — держать нечего"; exit 1; }
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
exec 8>"$D/.keeper.lock"
flock -n 8 || { echo "Держатель экрана для этого прогона уже работает"; exit 1; }
LOG="$D/screen-keeper.txt"
say() { echo "$(date +%T) $*" | tee -a "$LOG"; }
dpms_on() {	# включён ли хоть один подключённый выход на экран (как это видит ядро) — как в lab/g5gov.sh
    local c
    for c in "$DRM"/card*-*; do
        [ -e "$c/status" ] && [ "$(cat "$c/status")" = connected ] && [ "$(cat "$c/dpms" 2>/dev/null)" = On ] && return 0
    done
    return 1
}
shield() { gdbus call --session --dest org.gnome.ScreenSaver --object-path /org/gnome/ScreenSaver --method org.gnome.ScreenSaver.GetActive 2>/dev/null | tr -d '(,)'; }
mutter_power() { gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
                   --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 $1>" >/dev/null 2>&1; }
# экран надо включить: выход выключен, а щит рабочего стола снят (ответ именно «false»: нет ответа — не трогаем)
want() { ! dpms_on && [ "$(shield)" = false ]; }
say "держатель экрана: прогон $(basename "$D"), период $STEP с; сейчас экран $(dpms_on && echo включён || echo выключен), щит рабочего стола: $(shield)"
n=0; bad=0; TS=()
while [ -e "$D/.run" ]; do
    if want; then
        sleep 2
        if [ -e "$D/.run" ] && want; then
            mutter_power 0
            for i in 1 2 3 4 5 6 7 8; do sleep 1; dpms_on && break; done	# выход включается не мгновенно
            if dpms_on; then
                n=$((n + 1)); bad=0; TS+=("$(date +%s)"); say "экран был выключен при снятом щите — включён (свойство Mutter, через $i с), всего раз: $n"
                k=0; now=$(date +%s); for t in "${TS[@]}"; do [ $((now - t)) -le "$WIN" ] && k=$((k + 1)); done
                if [ $k -ge "$MAXON" ]; then say "экран включён $k раз за $WIN с — он не держится; держатель кончает работу, чтобы не дёргать выход"; exit 2; fi
            else bad=$((bad + 1)); [ $bad -le 3 ] && say "экран выключен при снятом щите, свойство Mutter за 8 с его не включило (попытка $bad$( [ $bad = 3 ] && echo '; дальше пробую молча' ))"; fi
        fi
    fi
    sleep "$STEP"
done
say "прогон кончился — держатель экрана кончает работу; включал экран $n раз"
