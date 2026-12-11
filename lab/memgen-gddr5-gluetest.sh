#!/bin/bash
# РЕПЕТИЦИЯ ГЕНЕРАТОРА GDDR5 В ДРАЙВЕРЕ БЕЗ ЖЕЛЕЗА (08.12.2026; 09.12 — на настоящем тексте функций драйвера).
# Собирает в пространстве пользователя тот же текст, что lab/memgen-gddr5-driver.py вставляет в лабораторный драйвер
# (ключи + ядро + связка), вместе с функциями драйвера, в которых стоят вызовы генератора (подготовка шага, исполнение
# шага, толкователь скрипта — вырезаются из файла драйвера после вставки), и прогоняет записанные шаги платы на «карте
# из записи»: регистры — из состояния записи драйвера NVIDIA на этой плате перед первым шагом, образ VBIOS — её же,
# шаги — из файла драйвера. Печатает строки журнала, какие драйвер напечатал бы на карте. Что это проверяет: связку
# (разбор образа, чтение записанного шага, стадии сравнения, исполнение по нашим правилам, печать) — до запуска на
# железе. Чего не проверяет: то, что видно только на карте (регистры, которые меняет само железо; регистры разделов,
# которых в записи нет; сама работа памяти на собранном скрипте).
#   bash lab/memgen-gddr5-gluetest.sh [gf114|gf106|e6430|gf116] [-q]
#        плата из таблицы драйвера (по умолчанию gf114 — наша); -q — только итог и строки с отличиями.
#   STEPS="0 1 2 3 0 1" bash lab/memgen-gddr5-gluetest.sh gf114    — свой порядок шагов (номера в таблице шагов платы):
#        так репетиция повторяет порядок, в каком шаги шли на настоящей карте (lab/g5dry-read.py печатает его из журнала);
#   G5_NO_RECORDING=1 G5_MODE=4 … — убрать запись платы из драйвера, запрашивать уровни по VBIOS.
#   G5_READS=файл …   — записать в файл адреса всех регистров, которые сухой прогон прочитал (по одному в строке).
#   G5_MODE=1 …       — ключ lab_mem_g5 = 1 (09.12): где собранный скрипт равен записанному слово в слово, скрипт PMU
#        собирается из собранных слов. Репетиция проверяет сама: команды PMU те же, остальное в шаге не тронуто
#        («ОШИБКА СВЯЗКИ» и код возврата 3, если нет), и печатает «ИТОГ исполнения».
#   G5_MODE=3 …       — ключ lab_mem_g5 = 3 (09.12): исполнение по нашим правилам — наши записи хоста и собранный
#        скрипт вместо записанных. Каждый шаг по нашим правилам затем НЕЗАВИСИМО пересчитывается эталоном на Python
#        (lab/memgen-gddr5-fullcheck.py) от того же состояния регистров: записи до скрипта, скрипт, записи после него
#        должны совпасть (иначе код возврата 4). В списке шагов слово mN меняет ключ на ходу: STEPS="0 m3 1 2 m2 3".
#   G5_MODE=4 …       — ключ lab_mem_g5 = 4 (09.12): всё делает генератор. Шаг задаётся запросом уровня, как его даёт
#        драйвер: слово LЧАСТОТА («L2004»); сколько скриптов и к каким уровням — решает сам генератор. По умолчанию —
#        обход уровней платы: верх, низ, верх, низ, верх, середина, низ, середина, верх, середина, верх, низ. Слово I —
#        «драйвер заново прошёл своё начало» (разовая работа после включения снова не сделана), cN — ключ
#        lab_mem_g5_const на ходу (G5_CONST=0 — с самого начала). Каждый шаг генератора НЕЗАВИСИМО пересчитывается
#        эталоном на Python: нужна ли разовая работа и её записи, цель шага (маршрут), записи до скрипта, скрипт,
#        записи после него. Отказ генератора отдаёт смену уровня записанным шагам: у gf114 — настоящий план платы из
#        драйвера, у остальных плат записанного плана в репетиции нет (память остаётся на месте).
#   G5_FAULT=…        — нарочные отказы «железа» (см. начало lab/memgen-gddr5-gluetest.c): как связка на них отвечает.
#   G5_SEED=АДРЕС=ЗНАЧЕНИЕ,…  — задать регистры, которых в записи до первого шага нет (иначе «карта из записи» отдаёт
#        по ним 0). Наша плата: 10fe20=20010002 — управление опорной PLL после включения; значение видно в самой записи
#        NVIDIA: перед первым подъёмом на PLL её драйвер пишет этот регистр «как есть», затем со снятым битом 1.
#   G5_KEEP=каталог   — оставить там след прогона (trace.txt) и полный вывод (out.txt).
# Нужны: файл случаев в хранилище и корпус образов (один раз выполнить lab/memgen-gddr5-ctest.sh --full).
# Ничего не меняет ни в драйвере, ни в архиве; железо не трогает.
set -euo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${SRC:-$HOME/Home/nouveau-build/lab-vbios-src/nouveau}"
ARCH="${ARCH:-$HOME/Home/nouveau-archive}"
WORK="${WORK:-$ARCH/gddr5-bench}"
BOARD=gf114; QUIET=0
for a in "$@"; do
  case "$a" in
    -q) QUIET=1 ;;
    gf114|gf106|e6430|gf116) BOARD="$a" ;;
    *) echo "неизвестный ключ: $a"; exit 2 ;;
  esac
done
# плата: её номер в файле случаев, скрипт первого шага (с его состояния начинается репетиция), таблица шагов драйвера и
# порядок шагов — как их ставят планы драйвера (номера в таблице шагов)
case "$BOARD" in
  gf114) BID=a50d; START=lab_nv_scrA;        TABLE=lab_steps_gf114; PLAN="0 1 2 3 4 5 0 1 2 3 4 5 0 1" ;;   # A, B, C, D(C), D, E, A, B …
  gf106) BID=a598; START=lab_gf106_scrBboot; TABLE=lab_steps_gf106; PLAN="0 2 4 5 1 3 4 5 1" ;;
  e6430) BID=8eca; START=lab_e6430_scrA;     TABLE=lab_steps_e6430; PLAN="0 3 5 2 4 1 3" ;;
  gf116) BID=c13c; START=lab_gf116_scrBboot; TABLE=lab_steps_gf116; PLAN="0 2 1 2 1" ;;
esac
LEVELS=0
[ "${G5_MODE:-2}" = 4 ] && [ -z "${STEPS:-}" ] && LEVELS=1
PLAN="${STEPS:-$PLAN}"
CLEAN() { grep -vE "/home|vbios_trace|@[a-z]" || true; }
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
F="$SRC/nvkm/subdev/fb/ramgf100.c"
[ -f "$F" ] || { echo "СТОП: нет файла драйвера"; exit 1; }
[ -f "$WORK/corpus/boards.lst" ] || { echo "СТОП: нет списка образов корпуса — сначала lab/memgen-gddr5-ctest.sh --full"; exit 1; }
python3 -I "$KIT/lab/memgen-gddr5-driver.py" "$W/ramgf100.c" "$F" > "$W/driver.log" || { cat "$W/driver.log"; exit 1; }
python3 -I - "$W" "$F" "$KIT/lab/memgen-gddr5-cases.txt.gz" "$WORK/corpus/boards.lst" "$BID" "$START" "$TABLE" <<'EOF' || exit 1
import sys, re, gzip
W, drv, casefile, lst, bid, start, table = sys.argv[1:8]
new = open(W + '/ramgf100.c', encoding='utf-8').read()
B0 = '/* =================== LAB 08.12: GDDR5 memory scripts built from the VBIOS and the register state'
B1 = '/* =================== end of LAB: GDDR5 memory scripts built from the VBIOS =================== */\n'
i = new.index(B0); j = new.index(B1, i) + len(B1)
open(W + '/g5-block.inc', 'w', encoding='utf-8').write(new[i:j])
# функции и переменные драйвера, в которых стоят вызовы генератора, — из файла ПОСЛЕ вставки, как они пойдут в сборку
def one(pat, what):
    m = re.search(pat, new, re.S | re.M)
    if not m: sys.exit('СТОП: в файле драйвера не найдено: ' + what)
    return m.group(0).rstrip('\n') + '\n'
def func(name): return one(r'^static [^\n;{]*\n' + re.escape(name) + r'\([^{;]*\)\n\{\n.*?^\}\n', 'функция ' + name)
def var(decl): return one(r'^' + decl + r'[^;\n]*;', 'переменная ' + decl)
drv1 = [var(r'static int lab_mem_board'), var(r'static uint lab_mem_new'), var(r'static uint lab_mem_replay\b'), var(r'static uint lab_mem_op13\b'), var(r'static uint lab_mem_op34\b'),
        var(r'static uint lab_mem_syncwait\b'), var(r'static uint lab_mem_unit_ns\b'), var(r'static uint lab_mem_line750\b'),
        one(r'^#define LAB_LINE750_MAX \d+', 'LAB_LINE750_MAX'), var(r'static int lab_plan\['), var(r'static bool lab_armed\b'),
        var(r'static u32 lab_rp611\b'), one(r'^struct lab_board \{.*?^\};\n', 'struct lab_board'),
        var(r'static const struct lab_board \*lab_board\b'), func('lab_cur_mhz'), func('lab_611200_val'),
        one(r'^struct lab_est \{[^\n]*\};\n', 'struct lab_est'), func('lab_est_cmd'), func('lab_interp')]
open(W + '/g5-drv1.inc', 'w', encoding='utf-8').write('\n'.join(drv1))
drv2 = [one(r'^enum lab_ram_path \{.*?^\};\n', 'enum lab_ram_path'), func('lab_ram_select_path'), func('lab_replay_calc'), func('lab_replay_prog')]
for need in ('lab_g5_run_pick(subdev, st)', 'lab_g5_full_cancel(subdev)', 'lab_g5_dry_begin(subdev, st)', 'if (!lab_g5_full)',
             'lab_g5_dry_script(subdev, st)', 'lab_g5_dry_post(subdev, st)', 'lab_g5_full_post(subdev, st, ret)', 'lab_g5_dry_end(subdev, st)',
             'st = lab_g5_auto_calc(ram, freq, &ret)', 'goto lab_g5_arm', 'lab_g5_arm:', 'st = lab_g5_auto_on ? &lab_g5_astep :',
             'return lab_g5_auto_post(subdev, ret)'):
    if need not in ''.join(drv2): sys.exit('СТОП: в функциях шага нет вызова генератора: ' + need)
open(W + '/g5-drv2.inc', 'w', encoding='utf-8').write('\n'.join(drv2))
src = open(drv, encoding='utf-8').read()
pat = re.compile(r'^static const u32 lab_\w+\[\] = \{.*?^\};\n|^enum \{ LAB_\w+[^\n]*\};\n|^#define LAB_\w+_STEP\([^\n]*\\\n[^\n]*\n'
                 r'|^static const struct lab_step lab_steps_\w+\[\] = \{.*?^\};\n', re.S | re.M)
steps = ''.join(m.group(0) for m in pat.finditer(src))
if table not in steps or start not in steps: sys.exit('СТОП: в файле драйвера нет таблицы шагов или скрипта первого шага')
# настоящий план нашей платы — для проверок записанного пути
# планы остальных плат держат своё состояние в переменных драйвера и в репетицию не берутся
plan = ''
if table == 'lab_steps_gf114':
    m = re.search(r'^static int\nlab_plan_gf114\([^{;]*\)\n\{\n.*?^\}\n', src, re.S | re.M)
    if not m: sys.exit('СТОП: в файле драйвера нет плана платы lab_plan_gf114')
    plan = m.group(0) + '#define G5_PLAN lab_plan_gf114\n'
open(W + '/g5-steps.inc', 'w', encoding='utf-8').write(steps + f'#define G5_STEPS {table}\n' + plan)
m = re.search(r'static const u32 ' + start + r'\[\] = \{(.*?)\};', src, re.S)
want = [int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]+', re.sub(r'/\*.*?\*/', '', m.group(1), flags=re.S))]
boards = {}; btext = {}; states = {}; cur = None; sid = None; left = 0; hit = None; inb = None; own = []
for line in gzip.open(casefile, 'rt'):
    if left:
        a, v = line.split(); states[sid][int(a, 16)] = int(v, 16); left -= 1; continue
    if line.startswith('board '): p = line.split(); inb = int(p[1]); boards[inb] = p[3]; btext[inb] = []; continue
    if line.startswith(('state ', 'case ', 'boot ')): inb = None
    if inb is not None: btext[inb].append(line); continue
    if line.startswith('state '): p = line.split(); sid = int(p[1]); left = int(p[2]); states[sid] = {}
    elif line.startswith('case '): p = line.split(); cur = (int(p[2]), int(p[3]), int(p[1]), p[4])
    elif line.startswith('nv ') and cur:
        w = line.split()[2:]
        if boards[cur[0]] == bid:
            own.append((cur, w))
            if hit is None and [int(x, 16) for x in w] == want: hit = cur
        cur = None
if hit is None: sys.exit('СТОП: в файле случаев нет записи первого шага этой платы')
# собственные скрипты драйвера NVIDIA на плате с тем же образом VBIOS, что у первого шага: номер случая, метка, слова
open(W + '/nv.txt', 'w').write(''.join(f'{c[2]} {c[3]} {len(w)} {" ".join(w)}\n{len(states[c[1]])} '
                                       + ' '.join(f'{a:x} {v:x}' for a, v in sorted(states[c[1]].items())) + '\n'
                                       for c, w in own if c[0] == hit[0]))
st = states[hit[1]]
open(W + '/state.txt', 'w').write(''.join(f'{a:x} {v:x}\n' for a, v in sorted(st.items())))
# образ VBIOS платы: в списке корпуса — тот, чей разбор (плата глазами генератора) совпадает с платой файла случаев
# построчно; первых знаков номера мало — они у двух разных образов бывают одни и те же
raw = (st.get(0x101000, 0) >> 2) & 0xf; seen = {}; tag = None
for line in open(lst.replace('boards.lst', 'boards-py.txt'), encoding='utf-8'):
    if line.startswith('board '): tag = line.split()[1]; seen[tag] = []
    elif tag: seen[tag].append(line)
cand = {}
for line in open(lst, encoding='utf-8', errors='replace'):
    p = line.rstrip('\n').split('\t')
    if len(p) == 3 and p[2].startswith(bid) and p[1] == str(raw) and seen.get(p[2]) == btext[hit[0]]: cand.setdefault(p[2], p[0])
if len(cand) != 1: sys.exit(f'СТОП: образ VBIOS платы в корпусе не найден однозначно (кандидатов {len(cand)})')
open(W + '/rom.path', 'w').write(list(cand.values())[0])
open(W + '/strap.txt', 'w').write(str(raw))
EOF
# уровни платы, МГц (низ, середина, верх) — как в таблице плат драйвера: по ним подготовка шага выбирает цель; репетиция
# шаг задаёт номером, уровни нужны только чтобы подготовка не отказала
LV="$(python3 -I - "$F" "$TABLE" <<'EOF'
import sys, re
src = open(sys.argv[1], encoding='utf-8').read()
m = re.search(r'\{ "[^"]*",\s*0x[0-9a-f]+,\s*0x[0-9a-f]+,\s*0x[0-9a-f]+,\s*(\d+),\s*(\d+),\s*(\d+),\s*' + sys.argv[2] + r'\b', src)
print(' '.join(m.groups()) if m else '')
EOF
)"
[ -n "$LV" ] || { echo "СТОП: в таблице плат драйвера нет платы с таблицей шагов $TABLE"; exit 1; }
if [ "$LEVELS" = 1 ]; then      # обход уровней платы запросами, как их даёт драйвер
  set -- $LV
  PLAN="L$3 L$1 L$3 L$1 L$3 L$2 L$1 L$2 L$3 L$2 L$3 L$1"
fi
# SAN=1 — собрать с контролем выхода за границы массивов и неопределённого поведения (медленнее в несколько раз)
gcc -O1 -Wall -Wextra -Wno-unused-function -Wno-unused-parameter -Wno-sign-compare ${SAN:+-g -fsanitize=address,undefined -fno-sanitize-recover=all} -I"$W" -o "$W/gluetest" "$KIT/lab/memgen-gddr5-gluetest.c"
echo "репетиция: плата $BOARD ($BID), ключ lab_mem_g5=${G5_MODE:-2}, шаги по таблице $TABLE: $PLAN"
RC=0
G5_TRACE="$W/trace.txt" ASAN_OPTIONS=detect_leaks=0 "$W/gluetest" "$(cat "$W/rom.path")" "$W/state.txt" "$W/nv.txt" $LV $PLAN > "$W/out.txt" || RC=$?
if [ "$QUIET" = 1 ]; then
  grep -E "^---|ИТОГ|репетиция|ОШИБКА СВЯЗКИ|LAB g5 run|LAB g5 full|LAB g5 auto|^        |words against|token [0-9]|NOT|[1-9][0-9]* of these registers (hold|would change)|differently from the common address: [1-9]|could not|not built|remark" "$W/out.txt" \
    | grep -vE "LAB g5 (full|auto) [^:]*: (built|read) [0-9]+:" | CLEAN
else
  CLEAN < "$W/out.txt"
fi
# шаги, исполненные по нашим правилам, — независимый пересчёт эталоном на Python от тех же состояний регистров
if grep -qE "^ran [12]|^auto " "$W/trace.txt" 2>/dev/null; then
  python3 -I "$KIT/lab/memgen-gddr5-fullcheck.py" "$W/trace.txt" "$(cat "$W/rom.path")" "$(cat "$W/strap.txt")" ${G5_CHECK_DETAIL:+--detail} | CLEAN || { [ "$RC" = 0 ] && RC=4; }
fi
if [ -n "${G5_KEEP:-}" ]; then mkdir -p "$G5_KEEP"; cp "$W/trace.txt" "$W/out.txt" "$G5_KEEP/"; fi
exit $RC
