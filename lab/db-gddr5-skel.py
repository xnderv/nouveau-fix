#!/usr/bin/env python3
# СКЕЛЕТЫ СКРИПТОВ GDDR5 ПО ПЛАТАМ (08.12.2026): одинаков ли порядок шагов у разных плат при одинаковом переходе.
# Каждый разный скрипт памяти записи Fermi GDDR5 получает класс «откуда → куда» (135, 324, PLL; уровень-цель — точно, по
# слову таймингов 0x10f290 из VBIOS платы; «откуда» — цель предыдущего скрипта с таймингами в той же записи) и эпоху
# драйвера (ожидание операцией 0x3a — новый, 0x13 — старый). Скелет — последовательность «операция / регистр» без значений
# (регистры разделов свёрнуты, адрес строба 0x13d8x4 свёрнут). Печатается: сколько разных скелетов в классе и на скольких
# платах и чипах каждый. С --values: для регистров без формулы — последовательность значений в скрипте по классам.
# Только чтение; метки «чип#номер», пути не печатаются.
#   python3 -I lab/db-gddr5-skel.py [--values] [--show КЛАСС]
import sys, os, json, hashlib, collections, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
def load(name):
    sp = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py')); m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m); return m
mg = load('memgen2')
OUT = os.environ.get('MEMSURVEY') or os.path.expanduser('~/Home/nouveau-archive/mem-survey')
DB = os.environ.get('TRACEDB') or os.path.expanduser('~/Home/nouveau-archive/nouveau_vbios_trace')
S = json.load(open(os.path.join(OUT, 'scripts.json'))); key = json.load(open(os.path.join(OUT, 'inventory-key.json')))
inv = json.load(open(os.path.join(OUT, 'inventory.json')))
CHIP = {'nvc0': 'GF100', 'nvc1': 'GF108', 'nvc3': 'GF106', 'nvc4': 'GF104', 'nvc8': 'GF110', 'nvce': 'GF114', 'nvcf': 'GF116'}
def roms(lab):
    d = os.path.dirname(os.path.join(DB, key[lab].split(':')[0]))
    return [os.path.join(d, x) for x in sorted(os.listdir(d)) if not x.endswith('.eml') and (x.lower().endswith(('.rom', '.bin')) or 'vbios' in x.lower())]
def freg(r):
    if 0x110000 <= r < 0x130000: return f'P+{r & 0xfff:03x}'
    if 0x13d800 <= r < 0x13da00 and (r & 0x3f) == 0x34: return 'строб'
    return f'{r:06x}'
kind = lambda f: 'PLL' if f >= 1000 else str(f)
def collect():
    """-> список скриптов: dict(lab, chip, board, era, frm, to, ops)"""
    out = []; boards = {}
    for lab, d in sorted(S.items(), key=lambda kv: (kv[1]['chip'], int(kv[0].split('#')[1]))):
        if d['gen'] != 'Fermi' or d['type'] != 'GDDR5' or not d['scripts']: continue
        rs = roms(lab); raw = {(int(s, 16) >> 2) & 0xf for s in inv[lab]['strap']}
        if len(rs) != 1 or len(raw) != 1: continue
        try: vb0 = mg.Vbios(rs[0], 0); idx = mg.ramcfg_index(vb0.rom, raw.pop()); vb = mg.Vbios(rs[0], idx)
        except Exception: continue
        bid = boards.setdefault((hashlib.sha256(open(rs[0], 'rb').read()).hexdigest()[:8], idx), len(boards) + 1)
        lv = {}
        for l, f in vb.mem.items():
            try: T, R, M = vb.tables(f)
            except ValueError: continue
            lv.setdefault(T[9] << 24 | T[7] << 17 | T[5] << 8 | T[3], f)
        prev = '?'; seen = set()
        for s in sorted(d['scripts'], key=lambda s: s['t']):
            w = [(a[i], a[i + 1]) for op, a in s['ops'] if op == 0x21 for i in range(0, len(a), 2)]
            t290 = [v for r, v in w if r == 0x10f290]; to = kind(lv[t290[-1]]) if t290 and t290[-1] in lv else ('част' if not t290 else '??')
            era = 'нов' if any(op == 0x3a for op, a in s['ops']) else ('стар' if any(op == 0x13 for op, a in s['ops']) else 'без')
            sig = json.dumps(s['ops'])
            if (sig, prev) not in seen:
                seen.add((sig, prev)); out.append(dict(lab=lab, chip=d['chip'], board=bid, era=era, frm=prev, to=to, ops=s['ops'], vb=vb))
            if to not in ('част', '??'): prev = to
    return out
def skeleton(ops):
    sk = []
    for op, a in ops:
        if op == 0x21: sk += [freg(a[i]) for i in range(0, len(a), 2)]
        else: sk.append(f'оп{op:02x}')
    return tuple(sk)
if __name__ == '__main__':
    L = collect(); show = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--show'), None)
    cls = collections.defaultdict(list)
    for s in L: cls[(s['frm'], s['to'], s['era'])].append(s)
    print(f'Разных скриптов (с учётом «откуда»): {len(L)}\n')
    print('| откуда → куда | драйвер | скриптов | плат | чипов | разных скелетов | самый частый скелет: плат / чипов | длины (записей и операций) |')
    print('|---|---|---|---|---|---|---|---|')
    for k in sorted(cls):
        ss = cls[k]; sk = collections.defaultdict(list)
        for s in ss: sk[skeleton(s['ops'])].append(s)
        best = max(sk.values(), key=lambda v: len({x['board'] for x in v}))
        print(f"| {k[0]} → {k[1]} | {k[2]} | {len(ss)} | {len({s['board'] for s in ss})} | {len({s['chip'] for s in ss})} | {len(sk)} | {len({x['board'] for x in best})} / {len({x['chip'] for x in best})} | {sorted({len(x) for x in sk})} |")
        if show and show == f'{k[0]}>{k[1]}>{k[2]}':
            for skel, v in sorted(sk.items(), key=lambda kv: -len(kv[1])):
                print('\n   ', sorted({f"{CHIP[x['chip']]}:П{x['board']}" for x in v})); print('   ', ' '.join(skel))
