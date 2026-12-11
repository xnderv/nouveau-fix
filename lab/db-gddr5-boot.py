#!/usr/bin/env python3
# СОСТОЯНИЕ ПРИХОДА К ПЕРВОМУ СКРИПТУ ПАМЯТИ GDDR5 (08.12.2026). Генератор по правилам повторяет скрипт NVIDIA только
# тогда, когда регистры перед скриптом стоят так же, как у NVIDIA (на DDR3 это была главная причина зависаний: скрипты
# повторялись, а состояние прихода — нет). Этот проход собирает из записей mmiotrace всё, что драйвер NVIDIA делает с
# регистрами памяти ОТ ЗАГРУЗКИ ДО ПЕРВОГО СКРИПТА:
#   - first: первое обращение хоста к каждому наблюдаемому регистру — чтение (значение = то, что оставил VBIOS после
#     включения, POST) или запись (тогда значение до записи не видно);
#   - writes: все записи хоста в наблюдаемые регистры по порядку, со значением «до» (последнее виденное), до первого пуска
#     скрипта памяти; чтение записи после этого прекращается (дальше работает lab/db-gddr5-ctx.py).
# Итог — в кеш ОПИСЬ/gddr5gen/boot/МЕТКА.json (частный каталог, вне репозитория). Только чтение записей; письма (.eml)
# не читаются; пути базы и имена её участников не печатаются.
#   python3 -I lab/db-gddr5-boot.py [МЕТКА ...] [--force]
import sys, os, json, subprocess
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('MEMSURVEY') or os.path.expanduser('~/Home/nouveau-archive/mem-survey')
DB = os.environ.get('TRACEDB') or os.path.expanduser('~/Home/nouveau-archive/nouveau_vbios_trace')
W = os.path.join(OUT, 'gddr5gen', 'boot')
# разбор скриптов и чтение записей — те же, что в lab/db-gddr5-ctx.py (берутся оттуда без запуска его main)
src = open(os.path.join(HERE, 'db-gddr5-ctx.py')).read().rsplit('\nmain()', 1)[0]
ctxmod = {}; exec(compile(src, 'db-gddr5-ctx.py', 'exec'), ctxmod)
opener, parse, is_mem, watched = ctxmod['opener'], ctxmod['parse'], ctxmod['is_mem'], ctxmod['watched']

def extract(rel, bar0):
    pr = subprocess.Popen(opener(rel), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    last = {}; first = {}; writes = []; cur = None; t0 = None; found = False; n = 0; tend = 0.0
    for raw in pr.stdout:
        c = raw[:1]
        if c != b'R' and c != b'W': continue
        p = raw.split()
        if len(p) < 6 or p[1] != b'4': continue
        try: t = float(p[2]); a = int(p[4], 16) - bar0; v = int(p[5], 16)
        except ValueError: continue
        if t0 is None: t0 = t
        wr = c == b'W'; n += 1
        if wr and a == 0x10a1c4 and cur is not None: cur.append(v); continue
        if cur is not None:
            ops = parse(cur); cur = None
            if ops and is_mem(ops): found = True; tend = t - t0; break
        if wr and a == 0x10a1c0: cur = []; continue
        if a < 0 or not watched(a): continue
        k = f'{a:06x}'
        if k not in first: first[k] = ['W' if wr else 'R', v, round(t - t0, 6)]
        if wr: writes.append([a, v, last.get(a), round(t - t0, 6)])
        last[a] = v
        if wr and 0x10f000 <= a < 0x110000:
            for q in range(8):
                kk = 0x110000 + q * 0x1000 + (a & 0xfff)
                if kk in last: last[kk] = v
    pr.stdout.close(); pr.kill(); pr.wait()
    return dict(found=found, accesses=n, t_first=round(tend, 6), first=first, writes=writes, last={f'{a:06x}': v for a, v in last.items()})

def main():
    argv = [a for a in sys.argv[1:] if not a.startswith('--')]; force = '--force' in sys.argv
    os.makedirs(W, exist_ok=True)
    S = json.load(open(OUT + '/scripts.json')); inv = json.load(open(OUT + '/inventory.json')); key = json.load(open(OUT + '/inventory-key.json'))
    labs = argv or [l for l, d in sorted(S.items()) if d.get('gen') == 'Fermi' and d.get('type') == 'GDDR5' and d.get('scripts')
                    and os.path.exists(os.path.join(OUT, 'gddr5gen', l.replace('#', '_') + '.json'))]
    for lab in labs:
        out = os.path.join(W, lab.replace('#', '_') + '.json')
        if os.path.exists(out) and not force: print(f'{lab}: есть в кеше'); continue
        d = extract(key[lab], int(inv[lab]['bar0'], 16))
        json.dump(d, open(out, 'w'))
        print(f'{lab}: до первого скрипта {d["t_first"]:.1f} с, обращений {d["accesses"]}, регистров {len(d["first"])}, записей {len(d["writes"])}'
              + ('' if d['found'] else ' — СКРИПТ НЕ НАЙДЕН'))
main()
