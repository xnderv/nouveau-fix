#!/bin/bash
# СВЕРКА ЯДРА ГЕНЕРАТОРА СКРИПТОВ ПАМЯТИ GDDR5 НА C С ЭТАЛОНОМ НА PYTHON И С ЗАПИСЯМИ NVIDIA (08.12.2026).
# Ядро — текст между метками LAB_G5_CORE_BEGIN и LAB_G5_CORE_END: из лабораторного драйвера (fb/ramgf100.c рабочего
# дерева), если оно туда уже вставлено, иначе из lab/memgen-gddr5-core.c. Собирается обычным gcc вместе со стендом
# lab/memgen-gddr5-ctest.c. Ничего не меняет в драйвере, железо не трогает.
#
#   bash lab/memgen-gddr5-ctest.sh [-v]
#        быстрая сверка по файлу случаев из хранилища (lab/memgen-gddr5-cases.txt.gz: по одному случаю на каждый разный
#        скрипт каждой записи NVIDIA с памятью GDDR5 на Fermi и часть «до первого скрипта»): записи хоста «до», слова
#        скрипта, записи хоста «после», замечания — C против эталона; слова скрипта — C против записи NVIDIA.
#   bash lab/memgen-gddr5-ctest.sh --full [-v]
#        всё заново из архива (нужны записи и образы VBIOS в ~/Home/nouveau-archive, идёт около минуты):
#        1) случаи из записей — и сверка, что файл в хранилище не устарел;
#        2) искусственные случаи: от состояний записей все уровни, источники напряжения, состояния экрана;
#        3) разбор VBIOS на C против эталона по всем образам корпуса;
#        4) «трясучка»: образы VBIOS с испорченными наугад байтами таблиц — разбор и переходы (STRESS_SEEDS — зёрна через
#           пробел, STRESS_N — образов на плату).
#   bash lab/memgen-gddr5-ctest.sh --update     — пересобрать файл случаев в хранилище из архива
# SRC — каталог nouveau рабочего дерева драйвера, ARCH — архив, WORK — рабочий каталог стенда (вне хранилища).
set -euo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="${SRC:-$HOME/Home/nouveau-build/lab-vbios-src/nouveau}"
ARCH="${ARCH:-$HOME/Home/nouveau-archive}"
WORK="${WORK:-$ARCH/gddr5-bench}"
MODE=quick; V=()
for a in "$@"; do
  case "$a" in
    --full) MODE=full ;;
    --update) MODE=update ;;
    -v) V+=(-v) ;;
    *) echo "неизвестный ключ: $a"; exit 2 ;;
  esac
done
PY="python3 -I $KIT/lab/memgen-gddr5.py"
CLEAN() { grep -vE "/home|vbios_trace|@[a-z]" || true; }      # пути и адреса из архива на экран не идут
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
F="$SRC/nvkm/subdev/fb/ramgf100.c"
if [ -f "$F" ] && grep -q LAB_G5_CORE_BEGIN "$F"; then
  sed -n '/LAB_G5_CORE_BEGIN/,/LAB_G5_CORE_END/p' "$F" > "$W/g5-core.inc"; echo "ядро генератора: из рабочего дерева драйвера"
  if ! sed -n '/LAB_G5_CORE_BEGIN/,/LAB_G5_CORE_END/p' "$KIT/lab/memgen-gddr5-core.c" | cmp -s - "$W/g5-core.inc"; then
    echo "ВНИМАНИЕ: ядро в драйвере отличается от lab/memgen-gddr5-core.c — сверяется то, что в драйвере"
  fi
else
  sed -n '/LAB_G5_CORE_BEGIN/,/LAB_G5_CORE_END/p' "$KIT/lab/memgen-gddr5-core.c" > "$W/g5-core.inc"; echo "ядро генератора: из lab/memgen-gddr5-core.c"
fi
[ -s "$W/g5-core.inc" ] || { echo "СТОП: ядро генератора не найдено"; exit 1; }
echo "строк ядра: $(wc -l < "$W/g5-core.inc"), sha256 $(sha256sum "$W/g5-core.inc" | cut -c1-16)"
# SAN=1 — собрать с контролем выхода за границы массивов и неопределённого поведения (медленнее в несколько раз)
gcc -O1 -Wall -Wextra -Wno-unused-function ${SAN:+-g -fsanitize=address,undefined -fno-sanitize-recover=all} -I"$W" -o "$W/ctest" "$KIT/lab/memgen-gddr5-ctest.c"
# стенд не освобождает свои таблицы перед выходом; проверяются границы массивов и неопределённое поведение, а не утечки
[ -z "${SAN:-}" ] || export ASAN_OPTIONS="${ASAN_OPTIONS:-detect_leaks=0}"
REPO_CASES="$KIT/lab/memgen-gddr5-cases.txt.gz"
RC=0

if [ "$MODE" = update ]; then
  mkdir -p "$WORK"
  $PY cases "$WORK/cases.txt" 2>&1 | CLEAN | tail -1
  "$W/ctest" cases "$WORK/cases.txt" "${V[@]}"
  gzip -9 -n -c "$WORK/cases.txt" > "$REPO_CASES"
  echo "файл случаев в хранилище пересобран: $(stat -c %s "$REPO_CASES") байт"
  exit 0
fi

echo "== случаи из хранилища =="
if [ -f "$REPO_CASES" ]; then
  gzip -dc "$REPO_CASES" > "$W/cases.txt"
  "$W/ctest" cases "$W/cases.txt" "${V[@]}" || RC=1
else
  echo "файла случаев в хранилище нет (lab/memgen-gddr5-cases.txt.gz) — пересобрать: --update"; RC=1
fi
[ "$MODE" = full ] || exit $RC

mkdir -p "$WORK"
echo "== 1) случаи из записей, заново =="
$PY cases "$WORK/cases.txt" 2>&1 | CLEAN | tail -1
"$W/ctest" cases "$WORK/cases.txt" "${V[@]}" || RC=1
if [ -f "$REPO_CASES" ] && cmp -s "$W/cases.txt" "$WORK/cases.txt"; then echo "файл случаев в хранилище совпадает со свежим"
else echo "ВНИМАНИЕ: файл случаев в хранилище устарел или отсутствует (обновить: --update)"; RC=1; fi

echo "== 2) искусственные случаи =="
$PY cases "$WORK/cases-synth.txt" --synth 2>&1 | CLEAN | tail -1
"$W/ctest" cases "$WORK/cases-synth.txt" "${V[@]}" || RC=1

echo "== 3) разбор VBIOS по корпусу образов =="
DIRS=(); for d in tpu-vbios nouveau_vbios_trace trace-vbios mem-survey; do [ -d "$ARCH/$d" ] && DIRS+=("$ARCH/$d"); done
$PY boards "$WORK/corpus" "${DIRS[@]}" 2>&1 | CLEAN | tail -1
"$W/ctest" boards "$WORK/corpus/boards.lst" "$WORK/corpus/boards-c.txt" | CLEAN
if cmp -s "$WORK/corpus/boards-py.txt" "$WORK/corpus/boards-c.txt"; then echo "платы глазами C и эталона: одинаково"
else echo "платы глазами C и эталона: РАЗЛИЧИЕ (сравнить $WORK/corpus/boards-py.txt и boards-c.txt)" | sed "s#$HOME#~#g"; RC=1; fi

echo "== 4) «трясучка» =="
for seed in ${STRESS_SEEDS:-20261208 4}; do
  rm -rf "$WORK/stress"
  STRESS_SEED=$seed STRESS_N=${STRESS_N:-60} $PY stress "$WORK/stress" 2>&1 | CLEAN | tail -2
  "$W/ctest" boards "$WORK/stress/boards.lst" "$WORK/stress/boards-c.txt" | CLEAN
  if cmp -s "$WORK/stress/boards-py.txt" "$WORK/stress/boards-c.txt"; then echo "зерно $seed: платы одинаково"
  else echo "зерно $seed: платы РАЗЛИЧИЕ"; RC=1; fi
  "$W/ctest" cases "$WORK/stress/cases.txt" "${V[@]}" | grep -E "C = эталон|РАЗЛИЧИЕ|отказ ядра" || RC=1
  "$W/ctest" cases "$WORK/stress/cases.txt" > /dev/null || RC=1
done
rm -rf "$WORK/stress"
[ $RC = 0 ] && echo "ИТОГ: всё сошлось" || echo "ИТОГ: ЕСТЬ РАЗЛИЧИЯ"
exit $RC
