#!/usr/bin/env python3
# КОРПУС ВАРИАНТОВ GDDR5 ПО ОБРАЗАМ VBIOS FERMI (08.12.2026): по всем образам, что у нас есть (корпус TechPowerUp, база
# записей, тестировщики), собирает таблицы каждого варианта «образ + набор памяти типа GDDR5»: уровни (частота, флаг
# источника такта, байты тайминга T, ramcfg R, rammap M), таблицу PLL, линии GPIO памяти, запись таблицы типов памяти.
# Нужен, чтобы каждое правило генератора (lab/memgen-gddr5.py), выведенное на платах с записями, проверить на ВСЕХ
# вариантах VBIOS: встречается ли там случай, которого в записях не было. Кеш — JSON без путей и имён (только начало
# хеша образа, чип, версия VBIOS). Только чтение файлов.
#   python3 -I lab/vbios-gddr5-corpus.py build КАТАЛОГ [...]     — собрать кеш
#   python3 -I lab/vbios-gddr5-corpus.py ask 'ВЫРАЖЕНИЕ'          — посчитать по уровням: выражение Python над
#        T, R, M (байты), f (МГц), pll (уровень на PLL), top (верхний уровень), chip, v (вариант); печатает счётчик значений
#   python3 -I lab/vbios-gddr5-corpus.py askv 'ВЫРАЖЕНИЕ'         — то же по вариантам: v, chip, dev(адрес) — значение
#        регистра после инициализации VBIOS (−1 — не задано), lv{МГц: уровень с T, R, M}, top, bot — верхний и нижний уровни
import sys, os, json, hashlib, collections, importlib.util, struct
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('MEMSURVEY') or os.path.expanduser('~/Home/nouveau-archive/mem-survey')
CACHE = os.path.join(OUT, 'gddr5gen', 'corpus.json')
def load(name):
    sp = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py')); m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m); return m
VER = {'70.00': 'GF100', '70.04': 'GF104', '70.06': 'GF106', '70.08': 'GF108', '70.10': 'GF110', '70.24': 'GF114', '70.26': 'GF116'}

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
    """таблица типов памяти (BIT M, версия 2): номер ремешка -> (тип, набор, сырые байты записи)"""
    r8, r16 = rom.r8, rom.r16; ver, ln, off = rom.ent['M']; off = rom.A(off); types = {}
    if ver == 2 and ln >= 5:
        t = r16(off + 3)
        if t:
            t = rom.A(t)
            if r8(t) == 0x10:
                hdr, el, cnt = r8(t + 1), r8(t + 2), r8(t + 3)
                for i in range(cnt):
                    e = bytes(r8(t + hdr + i * el + k) for k in range(el))
                    types.setdefault(e[0] >> 4, (e[0] & 0x0f, e[1] & 0x0f, e.hex()))
    return types

def mem_tables(rom):
    """таблица типов памяти целиком и таблица сведений о разделах памяти (BIT M версии 2, указатель по смещению 13):
    заголовки и записи как есть (hex)"""
    r8, r16, r32 = rom.r8, rom.r16, rom.r32; ver, ln, off = rom.ent['M']; off = rom.A(off); out = dict(mver=ver, mlen=ln)
    if ver == 2 and ln >= 5 and r16(off + 3):
        t = rom.A(r16(off + 3)); th, tl, tc = r8(t + 1), r8(t + 2), r8(t + 3)
        out['m0203_hdr'] = bytes(r8(t + k) for k in range(th)).hex()
        out['m0203'] = [bytes(r8(t + th + i * tl + k) for k in range(tl)).hex() for i in range(tc)]
    if ver == 2 and ln >= 17 and r32(off + 13):
        p = rom.A(r32(off + 13)); ph, pl, pc = r8(p + 1), r8(p + 2), r8(p + 3)
        if r8(p) == 0x10 and ph >= 4 and pl and pc <= 16:
            out['part_hdr'] = bytes(r8(p + k) for k in range(ph)).hex()
            out['part'] = [bytes(r8(p + ph + i * pl + k) for k in range(pl)).hex() for i in range(pc)]
    return out

DEVREGS = (0x10f300, 0x10f330, 0x10f334, 0x10f338, 0x10f33c, 0x10f340, 0x10f344, 0x10f348, 0x10f34c, 0x10f350, 0x10f354,
           0x10f290, 0x10f294, 0x10f298, 0x10f29c, 0x10f2a0, 0x10f604, 0x10f610, 0x10f614, 0x10f200, 0x10f800, 0x10f808,
           0x10f824, 0x10f830, 0x10f9b0, 0x10f9b4, 0x137310, 0x137320, 0x137330, 0x1373ec, 0x1373f0, 0x1373f8, 0x100c00,
           0x61c140, 0x100760, 0x100764, 0x100768, 0x10f050, 0x10fe20, 0x10fe24, 0x132000, 0x132004)

def gpio_lines(b):
    """линии GPIO из DCB: функция -> (линия, log0, log1, сырое слово)"""
    r8 = lambda o: b[o]; r16 = lambda o: struct.unpack_from('<H', b, o)[0]; r32 = lambda o: struct.unpack_from('<I', b, o)[0]
    try:
        dcb = r16(0x36); hdr = r8(dcb + 1); gpio = r16(dcb + 0x0a) if hdr >= 0x0c else 0
        if not gpio: return {}
        gver, ghdr, gcnt, glen = r8(gpio), r8(gpio + 1), r8(gpio + 2), r8(gpio + 3); out = {}
        for e in range(gcnt):
            d = gpio + ghdr + e * glen
            if gver < 0x41:
                info = r32(d); line, func, l0, l1 = info & 0x1f, (info >> 8) & 0xff, (info >> 27) & 3, (info >> 29) & 3
            else:
                info, i1 = r32(d), r8(d + 4); line, func, l0, l1 = info & 0x3f, (info >> 8) & 0xff, (i1 >> 4) & 3, (i1 >> 6) & 3
            if func != 0xff: out.setdefault(f'{func:02x}', [line, l0, l1, f'{info:08x}'])
        return out
    except (IndexError, struct.error):
        return {}

def build(dirs):
    gen = load('memgen-gddr5'); mg = gen.mg
    seen = set(); out = []; stat = collections.Counter()
    for a in dirs:
        for d, _, fs in os.walk(a):
            for f in sorted(fs):
                if f.endswith('.eml') or not (f.lower().endswith(('.rom', '.bin')) or 'vbios' in f.lower()): continue
                p = os.path.join(d, f)
                try: b = open(p, 'rb').read()
                except OSError: continue
                h = hashlib.sha256(b).hexdigest()
                if h in seen or len(b) < 0x4000: continue
                seen.add(h); v = version(b); chip = VER.get((v or '')[:5])
                if not chip: continue
                stat['образов Fermi'] += 1
                try: vb0 = mg.Vbios(p, 0); types = mtypes(vb0.rom); mt = mem_tables(vb0.rom)
                except Exception: stat['не разобран'] += 1; continue
                byidx = {}
                for raw, (t, idx, rawhex) in types.items():
                    if t == 3: byidx.setdefault(idx, []).append((raw, rawhex))
                for idx, straps in sorted(byidx.items()):
                    try: B = gen.Board(p, idx=idx, chip=chip)
                    except Exception: stat['набор не разобран'] += 1; continue
                    lv = [dict(f=fq, flag=B.flags.get(fq, 0), pll=B.want_pll(fq), T=L['T'].hex(), R=L['R'].hex(), M=L['M'].hex()) for fq, L in sorted(B.lv.items())]
                    if not lv or any(not int(l['R'], 16) for l in lv): stat['набор пустой'] += 1; continue
                    stat['вариантов'] += 1
                    out.append(dict(h=h[:8], chip=chip, ver=v, idx=idx, straps=[r for r, _ in straps], mtype=[x for _, x in straps], lv=lv,
                                    pll={f'{k:02x}': dict(reg=f"{q['reg']:06x}", ref=q['ref'], vco=[q['min_vco'], q['max_vco']], inp=[q['min_in'], q['max_in']],
                                                         m=[q['min_m'], q['max_m']], n=[q['min_n'], q['max_n']], p=[q['min_p'], q['max_p']]) for k, q in B.pll.items()},
                                    gpio={k: g for k, g in gpio_lines(b).items() if k in ('18', '2e')}, unk1c=len(B.vb.unk1c),
                                    big=B.big, mt=mt, dev={f'{r:06x}': B.vb.devinit[r] for r in DEVREGS if r in B.vb.devinit},
                                    devq=[f'{r:06x}' for r in DEVREGS if r in B.vb.devinit_unsure]))
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(out, open(CACHE, 'w'))
    print(dict(stat)); print('вариантов по чипам:', dict(collections.Counter(v['chip'] for v in out)))

def ask(expr):
    C = json.load(open(CACHE)); cnt = collections.Counter(); ex = {}
    for v in C:
        top = max(l['f'] for l in v['lv'])
        for l in v['lv']:
            T, R, M = bytes.fromhex(l['T']), bytes.fromhex(l['R']), bytes.fromhex(l['M'])
            try: r = eval(expr, dict(T=T, R=R, M=M, f=l['f'], pll=l['pll'], top=l['f'] == top, chip=v['chip'], v=v, flag=l['flag'],
                                     dev=lambda a: int(v['dev'].get('%06x' % a, -1)), lv={x['f']: x for x in v['lv']}))
            except Exception as e: r = f'ошибка {type(e).__name__}'
            cnt[r] += 1; ex.setdefault(r, (v['chip'], v['h'][:4], v['idx'], l['f']))
    for r, n in sorted(cnt.items(), key=lambda kv: -kv[1]): print(f'{n:6d}  {r!r:60}  пример: {ex[r]}')

def askv(expr):
    """то же, но выражение считается один раз на вариант (переменные v, chip, dev(адрес), lv{МГц: уровень})"""
    C = json.load(open(CACHE)); cnt = collections.Counter(); ex = {}
    for v in C:
        lv = {x['f']: dict(x, T=bytes.fromhex(x['T']), R=bytes.fromhex(x['R']), M=bytes.fromhex(x['M'])) for x in v['lv']}
        try: r = eval(expr, dict(v=v, chip=v['chip'], dev=lambda a: int(v['dev'].get('%06x' % a, -1)), lv=lv, top=lv[max(lv)], bot=lv[min(lv)]))
        except Exception as e: r = f'ошибка {type(e).__name__}'
        cnt[r] += 1; ex.setdefault(r, (v['chip'], v['h'][:4], v['idx']))
    for r, n in sorted(cnt.items(), key=lambda kv: -kv[1]): print(f'{n:6d}  {r!r:70}  пример: {ex[r]}')

if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'build': build(sys.argv[2:])
    elif len(sys.argv) > 2 and sys.argv[1] == 'askv': askv(sys.argv[2])
    elif len(sys.argv) > 2 and sys.argv[1] == 'ask': ask(sys.argv[2])
    else: print(__doc__ or 'см. шапку файла')
