#!/usr/bin/env python3
# GDDR5 ПО ОБРАЗАМ VBIOS FERMI (08.12.2026): какие платы с памятью GDDR5 бывают по образам VBIOS, которые у нас есть
# (корпус TechPowerUp, образы базы записей, тестировщики), — чтобы видеть, какие случаи генератор памяти встретит и какие
# из них покрыты записями. Вариант = образ + ремешок памяти типа GDDR5 (таблица M0203, тип 3). Для варианта: уровни памяти
# (таблица уровней VBIOS), число диапазонов частот (rammap), есть ли сценарий BIT P + 0x1c, таблица обучения (M0205).
# Только чтение файлов; пути не печатаются.
#   python3 -I lab/vbios-gddr5-survey.py КАТАЛОГ [...]
import sys, os, hashlib, collections, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
def load(name):
    sp = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py')); m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m); return m
mg = load('memgen2'); sv = load('vbios-ddr3-survey') if False else None
VER = {'70.00': 'GF100', '70.04': 'GF104', '70.06': 'GF106', '70.08': 'GF108', '70.10': 'GF110', '70.24': 'GF114', '70.26': 'GF116'}
import struct
def version(b):
    bit = b.find(b'\xff\xb8BIT')
    if bit < 0: return None
    n, esz = b[bit + 10], b[bit + 9]
    for i in range(n):
        e = bit + 12 + i * esz
        if b[e] == ord('i'):
            off = struct.unpack_from('<H', b, e + 4)[0]
            if off + 5 <= len(b): return '%02x.%02x.%02x.%02x.%02x' % (b[off + 3], b[off + 2], b[off + 1], b[off], b[off + 4])
def mtypes(rom):
    r8, r16 = rom.r8, rom.r16; ver, ln, off = rom.ent['M']; off = rom.A(off); types = {}; train = None
    if ver == 2 and ln >= 5:
        t = r16(off + 3)
        if t:
            t = rom.A(t)
            if r8(t) == 0x10:
                hdr, el, cnt = r8(t + 1), r8(t + 2), r8(t + 3)
                for i in range(cnt):
                    e = r8(t + hdr + i * el); types.setdefault(e >> 4, (e & 0x0f, r8(t + hdr + i * el + 1) & 0x0f))
    if ver == 2 and ln >= 7:
        t = r16(off + 5)
        if t:
            t = rom.A(t)
            if r8(t) == 0x10:
                hdr, el, cnt, snr, ssz = r8(t + 1), r8(t + 2), r8(t + 3), r8(t + 4), r8(t + 5)
                train = (r16(t + 6), tuple(sorted({r8(t + hdr + i * (el + snr * ssz)) & 0x0f for i in range(cnt)})))
    return types, train
seen = set(); st = collections.defaultdict(collections.Counter); bad = collections.Counter()
lvl = collections.defaultdict(collections.Counter); top = collections.defaultdict(list); tabs = collections.defaultdict(set)
for a in sys.argv[1:]:
    for d, _, fs in os.walk(a):
        for f in fs:
            if f.endswith('.eml') or not (f.lower().endswith(('.rom', '.bin')) or 'vbios' in f.lower()): continue
            p = os.path.join(d, f)
            try: b = open(p, 'rb').read()
            except OSError: continue
            h = hashlib.sha256(b).hexdigest()
            if h in seen or len(b) < 0x4000: continue
            seen.add(h); v = version(b); chip = VER.get((v or '')[:5])
            if not chip: continue
            st[chip]['образов'] += 1
            try:
                vb0 = mg.Vbios(p, 0); types, train = mtypes(vb0.rom)
            except Exception as e: bad[f'{chip}: не разобран ({type(e).__name__})'] += 1; continue
            idxs = sorted({idx for raw, (t, idx) in types.items() if t == 3})
            if not idxs: st[chip]['без GDDR5'] += 1; continue
            st[chip]['образов с GDDR5'] += 1
            for idx in idxs:
                try: vb = mg.Vbios(p, idx)
                except Exception: bad[f'{chip}: набор не разобран'] += 1; continue
                fr = tuple(sorted(set(vb.mem.values()))); ok = True; T_ = []
                for fq in fr:
                    try: T, R, M = vb.tables(fq); T_.append((bytes(T), bytes(R)))
                    except ValueError: ok = False
                if not ok or any(r == bytes(len(r)) for _, r in T_): st[chip]['набор пустой или без записи диапазона'] += 1; continue
                st[chip]['вариантов (образ+набор)'] += 1
                lvl[chip][tuple('PLL' if x >= 1000 else x for x in fr)] += 1; top[chip].append(fr[-1])
                tabs[chip].add(tuple(T_))
                st[chip]['со сценарием P+0x1c'] += bool(vb.unk1c); st[chip][f'обучение M0205: {train}'] += 1
print('| чип | образов | с GDDR5 | вариантов | разных наборов таблиц (тайминги+ramcfg по уровням) | верхняя частота, МГц (мин–макс) | состав уровней × вариантов |')
print('|---|---|---|---|---|---|---|')
for c in sorted(st):
    s = st[c]; t = top[c]
    print(f"| {c} | {s['образов']} | {s['образов с GDDR5']} | {s['вариантов (образ+набор)']} | {len(tabs[c])} | {min(t) if t else '—'}–{max(t) if t else '—'} | {'; '.join('/'.join(map(str, k)) + f' ×{n}' for k, n in lvl[c].most_common(6))} |")
print()
for c in sorted(st): print(c, {k: v for k, v in st[c].items() if k.startswith(('обучение', 'со сцен', 'набор', 'без'))})
if bad: print('не разобрано:', dict(bad))
