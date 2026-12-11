#!/usr/bin/env python3
# ПОКАЗ СКРИПТОВ ПАМЯТИ GDDR5 ИЗ КЕША КОНТЕКСТА (lab/db-gddr5-ctx.py): список скриптов записи с целями, либо один скрипт
# построчно — операция или запись, значение, значение «до» (по состоянию на момент пуска и предыдущим записям скрипта),
# изменившиеся биты. Только чтение кеша.
#   python3 -I lab/gddr5-show.py МЕТКА            — список скриптов
#   python3 -I lab/gddr5-show.py МЕТКА N [--host] — скрипт N построчно (с --host — и записи хоста до и после)
import sys, os, json, importlib.util
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('MEMSURVEY') or os.path.expanduser('~/Home/nouveau-archive/mem-survey')
def load(name):
    sp = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py')); m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m); return m
def ctx(lab): return json.load(open(os.path.join(OUT, 'gddr5gen', lab.replace('#', '_') + '.json')))
def writes(s): return [(a[i], a[i + 1]) for op, a in s['ops'] if op == 0x21 for i in range(0, len(a), 2)]
def summary(s):
    w = writes(s); d = dict(w)
    c = [v for r, v in w if r == 0x132004]; dv = [v for r, v in w if r == 0x137310]
    return dict(n=len(w), nops=len(s['ops']), pll=f'{c[-1]:08x}' if c else '', div=' '.join(f'{x:08x}' for x in dv),
                t290=f"{d[0x10f290]:08x}" if 0x10f290 in d else '', vbl=sum(1 for op, a in s['ops'] if op == 0x14))
if __name__ == '__main__':
    lab = sys.argv[1]; C = ctx(lab)
    if len(sys.argv) < 3 or sys.argv[2].startswith('--'):
        seen = {}
        for i, s in enumerate(C):
            k = json.dumps(s['ops']); first = k not in seen; seen.setdefault(k, i); q = summary(s)
            print(f"{i:3d} t={s['t']:9.3f} записей {q['n']:3d} оп {q['nops']:3d} кадр {q['vbl']} 290={q['t290'] or '—':8s} PLL={q['pll'] or '—':8s} делитель={q['div'] or '—'} "
                  + ('' if first else f'= скрипт {seen[k]}'))
    else:
        n = int(sys.argv[2]); s = C[n]; st = {int(a, 16): v for a, v in s['st'].items()}
        steps = load('db-mem-steps')
        if '--host' in sys.argv:
            print('--- хост до пуска (последние 60 записей):')
            for wr, a, v, t in [x for x in s['pre'] if x[0]][-60:]: print(f'   {"W" if wr else "R"} {a:06x} {v:08x}  t={t:.6f}')
        print(f"--- скрипт {n}, t={s['t']}, пуск {s['t_run']}")
        for op, a in s['ops']:
            if op == 0x21:
                for i in range(0, len(a), 2):
                    r, v = a[i], a[i + 1]; b = st.get(r)
                    print(f"  W {r:06x} = {v:08x}  было {('%08x' % b) if b is not None else '   ?    '}  {'измен. %08x' % (b ^ v) if b is not None and b != v else ('БЕЗ ИЗМЕНЕНИЯ' if b == v else ''):22s} {steps.step(r, v)}")
                    st[r] = v
            else:
                print(f"  оп {op:02x} {' '.join(f'{x:x}' for x in a)}")
        if '--host' in sys.argv:
            print('--- хост после пуска (первые 80 обращений):')
            for wr, a, v, t in s['post'][:80]: print(f'   {"W" if wr else "R"} {a:06x} {v:08x}  t={t:.6f}')
