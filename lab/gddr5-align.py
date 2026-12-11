#!/usr/bin/env python3
# СКРИПТЫ ПАМЯТИ GDDR5 РЯДОМ (08.12.2026): несколько скриптов из кеша контекста (lab/db-gddr5-ctx.py) выравниваются по
# шагам и печатаются столбцами — строка на шаг, столбец на скрипт. В ячейке значение записи; «=» после значения — запись
# не меняет регистр (по состоянию на момент пуска и предыдущим записям скрипта), «?» — состояние неизвестно, «·» — шага
# в этом скрипте нет. Для операций — аргументы. Только чтение кеша.
#   python3 -I lab/gddr5-align.py МЕТКА:N [МЕТКА:N ...] [--fold]     (--fold — свернуть номера разделов и адрес строба)
import sys, os, json, difflib
OUT = os.environ.get('MEMSURVEY') or os.path.expanduser('~/Home/nouveau-archive/mem-survey')
def ctx(lab): return json.load(open(os.path.join(OUT, 'gddr5gen', lab.replace('#', '_') + '.json')))
FOLD = '--fold' in sys.argv
def freg(r):
    if FOLD and 0x110000 <= r < 0x130000: return f'P{(r >> 12) & 0x1f}+{r & 0xfff:03x}'
    if FOLD and 0x13d800 <= r < 0x13da00 and (r & 0x3f) == 0x34: return 'строб'
    return f'{r:06x}'
def tokens(s):
    """-> [(ключ выравнивания, текст ячейки)]"""
    st = {int(a, 16): v for a, v in s['st'].items()}; out = []
    for op, a in s['ops']:
        if op == 0x21:
            for i in range(0, len(a), 2):
                r, v = a[i], a[i + 1]; b = st.get(r); st[r] = v
                out.append((('W', freg(r)), f'{v:08x}' + ('=' if b == v else ('?' if b is None else ' '))))
        elif op == 0x01: out.append((('оп01', freg(a[0])), ''))
        else: out.append(((f'оп{op:02x}',), ' '.join(f'{x:x}' for x in a)))
    return out
def merge(rows, seq, col, ncol):
    keys = [r[0] for r in rows]; sk = [k for k, _ in seq]
    sm = difflib.SequenceMatcher(None, keys, sk, autojunk=False); out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for i, j in zip(range(i1, i2), range(j1, j2)): rows[i][1][col] = seq[j][1]; out.append(rows[i])
        else:
            out += rows[i1:i2]
            for j in range(j1, j2):
                cells = ['·'] * ncol; cells[col] = seq[j][1]; out.append([seq[j][0], cells])
    return out
if __name__ == '__main__':
    specs = [a for a in sys.argv[1:] if not a.startswith('--')]; seqs = []
    for sp in specs:
        lab, n = sp.rsplit(':', 1); seqs.append(tokens(ctx(lab)[int(n)]))
    order = sorted(range(len(seqs)), key=lambda i: -len(seqs[i])); rows = []
    for i in order: rows = merge(rows, seqs[i], i, len(seqs)) if rows else [[k, ['·'] * len(seqs)] for k, _ in seqs[i]]
    if order:
        first = order[0]
        for r, (k, c) in zip(rows[:len(seqs[first])], seqs[first]): r[1][first] = r[1][first] if r[1][first] != '·' else c
        rows = []
        for i in order:
            rows = merge(rows, seqs[i], i, len(seqs)) if rows else [[k, ['·'] * i + [c] + ['·'] * (len(seqs) - i - 1)] for k, c in seqs[i]]
    print(f"{'шаг':14s} " + ' '.join(f'{sp[-11:]:>11s}' for sp in specs))
    for k, cells in rows:
        nm = k[1] if k[0] == 'W' else (k[0] + (' ' + k[1] if len(k) > 1 else ''))
        print(f'{nm:14s} ' + ' '.join(f'{c:>11s}' for c in cells))
