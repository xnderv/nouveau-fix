#!/usr/bin/env python3
# Соотношение HUB2CLK / память по уровням таблицы производительности VBIOS (Fermi, таблица 0x40) по каталогу образов.
import sys, os, struct, re, collections
def levels(b):
    bit = b.find(b'\xff\xb8BIT')
    if bit < 0: return None
    n, esz = b[bit+10], b[bit+9]; P = None
    for i in range(n):
        e = bit + 12 + i*esz
        if chr(b[e]) == 'P': P = struct.unpack_from('<H', b, e+4)[0]
    if P is None: return None
    perf = struct.unpack_from('<I', b, P)[0]
    if perf + 6 > len(b) or b[perf] != 0x40: return None
    hdr, ln, ssz, snr, cnt = b[perf+1], b[perf+2], b[perf+3], b[perf+4], b[perf+5]
    if snr < 12: return None
    out = []
    for i in range(cnt):
        e = perf + hdr + i*(ln + snr*ssz)
        f = lambda s: struct.unpack_from('<H', b, e + ln + s*ssz)[0] & 0x3fff
        if b[e] == 0xff: continue
        out.append(dict(id=b[e], sys=f(0), hub=f(1), gpc=f(3), mem=f(5), xbar=f(11)))
    return out
rows = []
for root in sys.argv[1:]:
    for d, _, fs in os.walk(root):
        for fn in fs:
            if not fn.lower().endswith('.rom'): continue
            b = open(os.path.join(d, fn), 'rb').read()
            try: lv = levels(b)
            except Exception: lv = None
            if not lv: continue
            k = b.find(b'PCIR'); dev = '%04x' % struct.unpack_from('<H', b, k+6)[0] if k >= 0 else '?'
            model = re.sub(r'^(\d+-)?[^.]+\.([^.]+)\..*', r'\2', fn)
            rows.append((model, dev, fn, lv))
print('образов с таблицей 0x40:', len(rows))
by = collections.defaultdict(list)
for m, dev, fn, lv in rows: by[m].append((fn, lv))
print(f'{"модель":14s} {"обр":>4s} | память нижн. | хаб верх | в таблице макс хаб/пам | хаб верх / пам нижн (мин…макс) | XBAR верх/хаб верх | плат ≥8 | плат ≥12')
for m in sorted(by, key=lambda x: -len(by[x])):
    L = by[m]; memlo = collections.Counter(); hubtop = collections.Counter(); intab = []; stuck = []; xb = []
    for fn, lv in L:
        lo = min(lv, key=lambda x: x['id']); hi = max(lv, key=lambda x: x['id'])
        if not lo['mem'] or not hi['hub']: continue
        memlo[lo['mem']] += 1; hubtop[hi['hub']] += 1
        intab.append(max(x['hub']/x['mem'] for x in lv if x['mem']))
        stuck.append(max(x['hub'] for x in lv)/lo['mem']); xb.append(hi['xbar']/hi['hub'] if hi['hub'] else 0)
    if not stuck: continue
    print(f'{m:14s} {len(stuck):4d} | {",".join(f"{k}×{v}" for k,v in memlo.most_common(2)):12s} | {min(hubtop)}…{max(hubtop):5d} | {min(intab):4.1f}…{max(intab):4.1f}             | {min(stuck):4.1f}…{max(stuck):4.1f}                    | {min(xb):.2f}…{max(xb):.2f}        | {sum(s>=8 for s in stuck):4d}   | {sum(s>=12 for s in stuck):4d}')
