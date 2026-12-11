#!/usr/bin/env python3
# КОНТЕКСТ СКРИПТОВ ПАМЯТИ GDDR5 ИЗ ЗАПИСЕЙ (08.12.2026). Для генератора по правилам нужно знать не только сам скрипт
# NVIDIA, но и состояние регистров в момент его пуска («писать, только если значение меняется» — правило, найденное на
# DDR3) и записи хоста вокруг скрипта. Один проход по записи mmiotrace:
#   - каждая загрузка скрипта памяти в PMU (порт 0x10a1c0/0x10a1c4) — операции по порядку;
#   - состояние наблюдаемых регистров в момент пуска (последнее чтение или запись хоста; записи предыдущих скриптов
#     накладываются после их пуска; запись по общему адресу 0x10fXXX переносится на виденные регистры разделов). Пуск — запись хоста в 0x10a4a0 после загрузки, иначе — следующая загрузка;
#   - обращения хоста к наблюдаемым регистрам: «до» — от конца окна предыдущего скрипта до пуска, «после» — от пуска до
#     окна следующего (не дальше 0,5 с).
# Итог кладётся в кеш ОПИСЬ/gddr5gen/МЕТКА.json (частный каталог, вне репозитория). Только чтение записей; письма (.eml)
# не читаются; пути базы и имена её участников не печатаются.
#   python3 -I lab/db-gddr5-ctx.py [МЕТКА ...] [--force] [--max N]
#       без меток — все записи Fermi GDDR5 со скриптами памяти, где скриптов не больше N (по умолчанию 120)
import sys, os, json, subprocess, collections
OUT = os.environ.get('MEMSURVEY') or os.path.expanduser('~/Home/nouveau-archive/mem-survey')
DB = os.environ.get('TRACEDB') or os.path.expanduser('~/Home/nouveau-archive/nouveau_vbios_trace')
W = os.path.join(OUT, 'gddr5gen')
RANGES = [(0x100000, 0x101000), (0x10f000, 0x130000), (0x132000, 0x133000), (0x137000, 0x138000), (0x13d000, 0x13e000),
          (0x00e100, 0x00e300), (0x022400, 0x022600), (0x611200, 0x611204), (0x61c140, 0x61c144), (0x17e8dc, 0x17e8e0),
          (0x001540, 0x001550), (0x10a000, 0x10a020), (0x610300, 0x610304), (0x101000, 0x101004), (0x020000, 0x020200),
          (0x00e800, 0x00e830)]        # 0x00e800/0x00e820 — два опорных генератора (от них делители такта памяти)
def watched(a): return any(lo <= a < hi for lo, hi in RANGES)

def opener(rel):
    f, _, mem = rel.partition(':'); p = os.path.join(DB, f) if not os.path.isabs(f) else f
    with open(p, 'rb') as h: m = h.read(6)
    if not mem: return ['xz', '-dc', p] if m.startswith(b'\xfd7zXZ') else ['cat', p]
    if m.startswith(b'\xfd7zXZ'): return ['tar', '-xOJf', p, mem]
    if m.startswith(b'BZh'): return ['tar', '-xOjf', p, mem]
    return ['sh', '-c', 'tar -xOzf "$0" "$1" | (xz -dc 2>/dev/null || cat)', p, mem]

def parse(w):
    i, ops, nw = 0, [], 0
    while i < len(w):
        ln, op = w[i] >> 16, w[i] & 0xffff
        if ln == 0 or i + ln > len(w) + 1 or op > 0xff: return None
        a = w[i + 1:i + ln]
        if op == 0x21 and len(a) % 2: return None
        ops.append([op, a]); nw += len(a) // 2 if op == 0x21 else 0
        if op == 0x16: return ops if nw >= 5 else None
        i += ln
    return None
def is_mem(ops):
    for op, a in ops:
        if op == 0x21:
            for k in range(0, len(a), 2):
                r = a[k]
                if 0x100000 <= r < 0x101000 or 0x10f000 <= r < 0x130000 or 0x132000 <= r < 0x133000: return True
    return False

def extract(rel, bar0):
    pr = subprocess.Popen(opener(rel), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    last = {}; scripts = []; cur = None; tcur = 0.0; t0 = None
    pending = None            # загруженный, но ещё не пущенный скрипт
    log = collections.deque() # обращения хоста к наблюдаемым регистрам после конца окна предыдущего скрипта
    running = None            # последний пущенный скрипт (собирает «после»)
    def put(a, v):
        # запись по общему адресу контроллеров памяти 0x10fXXX расходится по всем разделам 0x11pXXX: уже виденные
        # регистры разделов получают то же значение (иначе их состояние в описи устаревает)
        last[a] = v
        if 0x10f000 <= a < 0x110000:
            for p in range(8):
                k = 0x110000 + p * 0x1000 + (a & 0xfff)
                if k in last: last[k] = v
    def launch(t):
        nonlocal pending, running
        s = pending; pending = None
        s['t_run'] = round(t - t0, 6); s['st'] = {f'{a:06x}': v for a, v in last.items()}
        s['pre'] = list(log); log.clear(); s['post'] = []
        for op, a in s['ops']:
            if op == 0x21:
                for k in range(0, len(a), 2): put(a[k], a[k + 1])
        scripts.append(s); running = s
    for raw in pr.stdout:
        c = raw[:1]
        if c != b'R' and c != b'W': continue
        p = raw.split()
        if len(p) < 6 or p[1] != b'4': continue
        try: t = float(p[2]); a = int(p[4], 16) - bar0; v = int(p[5], 16)
        except ValueError: continue
        if t0 is None: t0 = t
        wr = c == b'W'
        if wr and a == 0x10a1c4 and cur is not None: cur.append(v); continue
        if cur is not None:
            ops = parse(cur); cur = None
            if ops and is_mem(ops):
                if pending is not None: launch(tcur)       # прежний так и не пущен явно
                pending = dict(t=round(tcur - t0, 6), ops=ops)
        if wr and a == 0x10a1c0: cur = []; tcur = t; continue
        if wr and a == 0x10a4a0 and pending is not None: launch(t); continue
        if a < 0 or not watched(a): continue
        if wr: put(a, v)
        else: last[a] = v
        if running is not None and pending is None and t - t0 - running['t_run'] <= 0.5 and len(running['post']) < 4000:
            running['post'].append([int(wr), a, v, round(t - t0, 6)])
        else:
            log.append([int(wr), a, v, round(t - t0, 6)])
            if len(log) > 6000: log.popleft()
    if pending is not None: launch(tcur)
    pr.stdout.close(); pr.wait()
    return scripts

def main():
    argv = [a for a in sys.argv[1:] if not a.startswith('--')]; force = '--force' in sys.argv
    mx = next((int(sys.argv[i + 1]) for i, a in enumerate(sys.argv) if a == '--max'), 120)
    if '--max' in sys.argv: argv = [a for a in argv if a != str(mx)]
    os.makedirs(W, exist_ok=True)
    S = json.load(open(OUT + '/scripts.json')); inv = json.load(open(OUT + '/inventory.json')); key = json.load(open(OUT + '/inventory-key.json'))
    labs = argv or [l for l, d in sorted(S.items()) if d.get('gen') == 'Fermi' and d.get('type') == 'GDDR5' and d.get('scripts') and len(d['scripts']) <= mx]
    for lab in labs:
        out = os.path.join(W, lab.replace('#', '_') + '.json')
        if os.path.exists(out) and not force: print(f'{lab}: есть в кеше'); continue
        sc = extract(key[lab], int(inv[lab]['bar0'], 16))
        json.dump(sc, open(out, 'w'))
        print(f'{lab}: скриптов памяти {len(sc)} (в описи {len(S[lab]["scripts"])}), регистров в состоянии {len(sc[-1]["st"]) if sc else 0}')
main()
