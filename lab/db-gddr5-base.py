#!/usr/bin/env python3
# БАЗА ДЛЯ ГЕНЕРАТОРА GDDR5 (08.12.2026): что у нас есть ДО того, как писать генератор. Один проход по всем записям
# Fermi с памятью GDDR5 из карты записей (частная база, тестировщики, наша карта) и по образу VBIOS каждой записи:
#   1) записи: чип, плата (по образу VBIOS и ремешку — одна плата может дать несколько записей), сколько разных скриптов
#      памяти, какой вид ожидания в скрипте (операция 0x3a — новый драйвер, 0x13 — старый), на какие уровни памяти
#      скрипты переводят (уровень находится точно, по слову таймингов 0x10f290, собранному из таблицы VBIOS платы);
#   2) платы: сколько разных плат на чип, какие уровни памяти у каждой в VBIOS и какие из них есть в записях;
#   3) карта покрытия: каждый регистр, который пишут скрипты, — на скольких чипах и платах он есть и к какому классу
#      относится:
#        Ф   — есть формула из таблиц VBIOS (lab/memgen2.py, октябрь); рядом — на скольких скриптах она сошлась;
#        С   — значение лежит в сценарии VBIOS (BIT P + 0x1c), сошлось / не сошлось;
#        PLL — коэффициенты PLL;
#        К1  — одно и то же значение на ВСЕХ платах (постоянная);
#        КП  — у платы всегда одно значение, у разных плат разное (постоянная платы: из железа или VBIOS, не понято откуда);
#        ?   — меняется внутри платы, формулы нет (не понимаем: повторяем и смотрим, повторяется ли у всех).
#      Для Ф с неполной маской биты вне маски считаются отдельно (тот же разбор К1 / КП / ?).
# Только чтение. Письма (.eml) не читаются. Пути базы и имена её участников не печатаются: метки «чип#номер».
#   python3 -I lab/db-gddr5-base.py [--regs] [--boards] [--chip nvce]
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
REC = {r['label']: r for r in json.load(open(os.path.join(OUT, 'recordings.json')))}
TOPO = json.load(open(os.path.join(OUT, 'topo.json'))) if os.path.exists(os.path.join(OUT, 'topo.json')) else {}
only_chip = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == '--chip'), None)
CHIP = {'nvc0': 'GF100', 'nvc1': 'GF108', 'nvc3': 'GF106', 'nvc4': 'GF104', 'nvc8': 'GF110', 'nvce': 'GF114', 'nvcf': 'GF116'}

def roms(lab):
    d = os.path.dirname(os.path.join(DB, key[lab].split(':')[0]))
    return [os.path.join(d, x) for x in sorted(os.listdir(d)) if not x.endswith('.eml') and (x.lower().endswith(('.rom', '.bin')) or 'vbios' in x.lower())]
def fold(r):
    """регистр раздела памяти 0x110000 + 0x1000·i -> ('P', смещение); остальные как есть"""
    return ('P', r & 0xfff) if 0x110000 <= r < 0x130000 else ('', r)
def name(fr): return f'раздел+{fr[1]:03x}' if fr[0] else f'{fr[1]:06x}'

recs = []; boards = collections.OrderedDict(); skipped = collections.Counter()
# наблюдения по регистру: fr -> список (плата, чип, метка, уровень-цель или None, значение последней записи в скрипте, все значения)
obs = collections.defaultdict(list); formula_hit = collections.defaultdict(lambda: [0, 0]); unk_hit = collections.defaultdict(lambda: [0, 0])
ops_seen = collections.Counter()
for lab, d in sorted(S.items(), key=lambda kv: (kv[1]['chip'], int(kv[0].split('#')[1]))):
    if d['gen'] != 'Fermi' or d['type'] != 'GDDR5' or not d['scripts']: continue
    if only_chip and d['chip'] != only_chip: continue
    rs = roms(lab); raw = {(int(s, 16) >> 2) & 0xf for s in inv[lab]['strap']}
    if len(rs) != 1: skipped[f"{d['chip']}: нет однозначного образа VBIOS"] += 1; continue
    if len(raw) != 1: skipped[f"{d['chip']}: неясный ремешок"] += 1; continue
    try:
        vb0 = mg.Vbios(rs[0], 0); idx = mg.ramcfg_index(vb0.rom, raw.pop()); vb = mg.Vbios(rs[0], idx)
    except Exception as e:
        skipped[f"{d['chip']}: VBIOS не разобран ({type(e).__name__})"] += 1; continue
    bid = (hashlib.sha256(open(rs[0], 'rb').read()).hexdigest()[:8], idx)
    b = boards.setdefault(bid, dict(chip=d['chip'], labs=[], mem=dict(vb.mem), seen=collections.Counter(), n=len(boards) + 1, src=set(), bios=set()))
    b['labs'].append(lab); b['src'].add(REC.get(lab, {}).get('src', '?')); b['bios'].add(REC.get(lab, {}).get('bios', '?'))
    lv = {}
    for l, f in vb.mem.items():
        try: T, R, M = vb.tables(f)
        except ValueError: continue
        lv.setdefault(T[9] << 24 | T[7] << 17 | T[5] << 8 | T[3], (l, f, T, R, M))
    seen = set(); waits = collections.Counter(); targets = collections.Counter(); nolevel = 0
    for s in d['scripts']:
        sig = json.dumps(s['ops'])
        if sig in seen: continue
        seen.add(sig)
        w = [(a[i], a[i + 1]) for op, a in s['ops'] if op == 0x21 for i in range(0, len(a), 2)]
        for op, a in s['ops']:
            ops_seen[op] += 1
            if op in (0x3a, 0x13): waits[op] += 1
        t290 = [v for r, v in w if r == 0x10f290]; tgt = lv.get(t290[-1]) if t290 else None
        if tgt: targets[tgt[1]] += 1; b['seen'][tgt[1]] += 1
        elif t290: nolevel += 1
        else: targets['без таймингов'] += 1
        byreg = collections.OrderedDict()
        for r, v in w: byreg.setdefault(r, []).append(v)
        for r, vs in byreg.items(): obs[fold(r)].append((bid, d['chip'], lab, tgt[1] if tgt else None, vs[-1], tuple(vs)))
        if tgt:
            l, f, T, R, M = tgt
            for r, (mask, fn) in mg.formulas(f).items():
                if r in byreg:
                    try: ok = (byreg[r][-1] & mask) == (fn(T, R, M) & mask)
                    except Exception: ok = False
                    formula_hit[fold(r)][0 if ok else 1] += 1
        for r, v in vb.unk1c.items():
            if r in byreg: unk_hit[fold(r)][0 if byreg[r][-1] == v else 1] += 1
    era = 'оп 0x3a' if waits[0x3a] and not waits[0x13] else ('оп 0x13' if waits[0x13] and not waits[0x3a] else ('обе' if waits else 'нет'))
    recs.append(dict(lab=lab, chip=d['chip'], board=b['n'], src=REC.get(lab, {}).get('src', '?'), bios=REC.get(lab, {}).get('bios', '?'),
                     idx=idx, active=TOPO.get(lab, {}).get('active'), n=len(d['scripts']), distinct=len(seen), era=era,
                     targets=targets, nolevel=nolevel))

print(f'## 1. Записи Fermi GDDR5 со скриптами памяти: {len(recs)}; разных плат (образ VBIOS + ремешок): {len(boards)}\n')
if skipped: print('Пропущено:', dict(skipped), '\n')
print('| запись | чип | плата | откуда | версия VBIOS | набор | акт. разделов | скриптов / разных | ожидание | цели скриптов, МГц × число разных | уровень не найден |')
print('|---|---|---|---|---|---|---|---|---|---|---|')
for r in recs:
    tg = ', '.join(f'{k}×{v}' for k, v in sorted(r['targets'].items(), key=lambda kv: (isinstance(kv[0], str), kv[0])))
    print(f"| {r['lab']} | {CHIP.get(r['chip'], r['chip'])} | П{r['board']} | {r['src']} | {r['bios']} | {r['idx']} | {r['active'] or '?'} | {r['n']} / {r['distinct']} | {r['era']} | {tg} | {r['nolevel'] or ''} |")

print(f'\n## 2. Платы\n')
print('| плата | чип | откуда | записей | уровни памяти в VBIOS, МГц | из них есть целью в записях | нет в записях |')
print('|---|---|---|---|---|---|---|')
perchip = collections.Counter()
for bid, b in boards.items():
    perchip[b['chip']] += 1; lvls = sorted(set(b['mem'].values())); got = sorted(f for f in lvls if b['seen'][f])
    print(f"| П{b['n']} | {CHIP.get(b['chip'], b['chip'])} | {', '.join(sorted(b['src']))} | {len(b['labs'])} | {', '.join(map(str, lvls))} | {', '.join(map(str, got)) or '—'} | {', '.join(str(f) for f in lvls if f not in got) or '—'} |")
print('\nПлат на чип:', ', '.join(f'{CHIP.get(c, c)} {n}' for c, n in sorted(perchip.items())))
print('Операции в скриптах (сколько раз):', ', '.join(f'0x{o:02x}×{n}' for o, n in sorted(ops_seen.items())))

print(f'\n## 3. Карта покрытия регистров ({len(obs)} регистров после свёртки разделов)\n')
F0 = mg.formulas(1000)
def klass(rows, mask=0xffffffff):
    """по значениям последней записи: К1 / КП / ? (маска — какие биты смотреть)"""
    allv = {v & mask for _, _, _, _, v, _ in rows}
    if len(allv) == 1: return 'К1'
    perb = collections.defaultdict(set)
    for bid, _, _, _, v, _ in rows: perb[bid].add(v & mask)
    return 'КП' if all(len(x) == 1 for x in perb.values()) else '?'
rows_out = []
for fr, rows in obs.items():
    chips = sorted({c for _, c, *_ in rows}); nb = len({b for b, *_ in rows}); a = fr[1]
    full = None if fr[0] else a
    if full in (0x132004, 0x10fe24): cls, note = 'PLL', ''
    elif fr in unk_hit and (not fr[0] or True) and sum(unk_hit[fr]): cls, note = 'С', f'сошлось {unk_hit[fr][0]} из {sum(unk_hit[fr])}'
    elif fr in formula_hit and sum(formula_hit[fr]):
        mask = F0[a][0] if a in F0 else 0xffffffff
        h = formula_hit[fr]; cls = 'Ф'; note = f'формула: {h[0]} из {sum(h)}'
        if mask != 0xffffffff: note += f'; маска {mask:08x}, вне маски — {klass(rows, ~mask & 0xffffffff)}'
    else: cls, note = klass(rows), ''
    nvals = len({v for *_, v, _ in rows}); multi = sum(1 for *_, vs in rows if len(set(vs)) > 1)
    rows_out.append((cls, -nb, name(fr), len(chips), nb, len(rows), nvals, multi, note, ' '.join(CHIP.get(c, c)[2:] for c in chips)))
order = {'Ф': 0, 'С': 1, 'PLL': 2, 'К1': 3, 'КП': 4, '?': 5}
rows_out.sort(key=lambda r: (order[r[0]], r[1], r[2]))
tot = collections.Counter(r[0] for r in rows_out); wr = collections.Counter()
for r in rows_out: wr[r[0]] += r[5]
print('Итог по классам (регистров / записей «регистр в скрипте»): ' + '; '.join(f'{k} {tot[k]} / {wr[k]}' for k in order))
if '--regs' in sys.argv:
    print('\n| класс | регистр | чипов | плат | скриптов | разных значений | скриптов, где пишется >1 значения | примечание | чипы (GF…) |')
    print('|---|---|---|---|---|---|---|---|---|')
    for cls, _, nm, nc, nb, ns, nv, multi, note, chips in rows_out:
        print(f'| {cls} | {nm} | {nc} | {nb} | {ns} | {nv} | {multi} | {note} | {chips} |')
