#!/usr/bin/env python3
# РАЗБОР ЖУРНАЛА ПРЯМОГО ЗАПУСКА ГЕНЕРАТОРА GDDR5 (ключ lab_mem_g5 = 3) И СВЕРКА С РЕПЕТИЦИЕЙ (09.12.2026).
# Вход — каталог, который оставил lab/g5full.sh (в нём journal-ktime.txt или journal.txt), или сам файл журнала ядра.
# Печатает по каждому шагу памяти с загрузки: как он шёл (по нашим правилам; записанным до загрузки шаблонов обучения;
# записанным после отказа; с ошибкой; в сухом режиме), какие записи хоста модуль сделал до и после скрипта, сколько слов
# в исполненном скрипте и чем он отличается от записанного, где встала частота памяти, сколько шёл скрипт.
# Затем запускает репетицию (lab/memgen-gddr5-gluetest.sh) с ТЕМ ЖЕ порядком шагов и теми же значениями ключа и
# сравнивает шаг за шагом: вид шага, записи хоста до и после скрипта (адреса и значения), число слов, приговор, а где
# скрипт напечатан целиком с обеих сторон — слова. Показания самого железа не сравниваются: два показания PLL в её
# регистре управления (биты 16–17 регистров 0x132000 и 0x10fe20), а в словах скрипта — ещё считанный уровень линий GPIO
# и результат тренировки (таблица HWBITS, та же, что в lab/memgen-gddr5.py): репетиция железо не изображает, а скрипт
# пишет эти биты так, как прочёл. Шаг, где карта и репетиция отличаются только такими битами, считается сошедшимся, но
# каждая такая запись печатается (регистр, значение на карте, значение в репетиции). Репетиция для каждого исполненного
# скрипта говорит, есть ли такой среди собственных скриптов драйвера NVIDIA на этой плате; где карта и репетиция
# совпали, это верно и для скрипта, исполненного на карте.
# ВРЕМЯ считается только по файлу journal-ktime.txt (метки ядра); метки journal.txt — время приёма строки журналом.
#   python3 -I lab/g5full-read.py КАТАЛОГ_ИЛИ_ФАЙЛ [--board gf114|gf106|e6430|gf116] [--no-rehearsal] [--full]
#        [--base КАТАЛОГ_ПРЕЖНЕГО_ПРОГОНА]   — рядом с временем скрипта печатать время того же по счёту шага в прежнем
#        прогоне (например, опыта 1); --full — печатать все строки шага. SRC — каталог nouveau с таблицами шагов.
# Ничего не меняет; железо не трогает.
import sys, os, re, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('SRC', os.path.expanduser('~/Home/nouveau-build/lab-vbios-src/nouveau'))
TABLE = {'gf114': 'lab_steps_gf114', 'gf106': 'lab_steps_gf106', 'e6430': 'lab_steps_e6430', 'gf116': 'lab_steps_gf116'}
SEED = {'gf114': '10fe20=20010002'}       # регистр, которого в записи до первого шага нет (см. lab/memgen-gddr5-gluetest.sh)
KT = re.compile(r'^\[\s*(\d+)\.(\d+)\]')
OWN = {0x132000: 0x30000, 0x10fe20: 0x30000}
# биты, которые ведёт само железо (lab/memgen-gddr5.py, HWBITS): считанный уровень линий GPIO, результат тренировки,
# показания PLL
HWBITS = {0x00e104: 0x44444444, 0x00e108: 0x44444444, 0x00e280: 0x44444444, 0x00e284: 0x44444444,
          0x10fb04: 0xffff, 0x10fb08: 0xffff, 0x132000: 0x30000, 0x10fe20: 0x30000}
CNT = re.compile(r'Same register, another value: (\d+); same op, another argument: (\d+); tokens only ours: (\d+); only recorded: (\d+)'
                 r'(?:\. Of the first (\d+) differences: PLL readings only \(bits 16-17\) (\d+), GPIO register with the same level of the memory line (\d+))?')
VERD = [('the same as the recorded script word for word', 'тот же, слово в слово', 0),
        ('the same as the recorded script token for token', 'тот же по шагам (слова упакованы иначе)', 0),
        ('differ only in what the hardware sets itself', 'те же шаги, отличия только в показаниях железа', 0),
        ('OTHER VALUES', 'ТЕ ЖЕ ШАГИ, ДРУГИЕ ЗНАЧЕНИЯ', 1), ('DIFFERENT STEPS', 'ДРУГИЕ ШАГИ', 2),
        ('THE SCRIPTS PART WAYS', 'СКРИПТЫ РАСХОДЯТСЯ', 3), ('A SCRIPT DOES NOT PARSE', 'СКРИПТ НЕ ЧИТАЕТСЯ', 4)]
KIND = {'ours': 'ПО НАШИМ ПРАВИЛАМ', 'early': 'записанный (до загрузки шаблонов обучения)', 'refused': 'ОТКАЗ — шаг сделан записанным',
        'error': 'ОШИБКА ПОСЛЕ СКРИПТА', 'dropped': 'шаг по нашим правилам брошен до скрипта', 'started': 'НАЧАТ ПО НАШИМ ПРАВИЛАМ, КОНЦА В ЖУРНАЛЕ НЕТ',
        'dry': 'записанный (ключ не 3: сухой прогон)'}
ERR = ('the PMU call failed', 'after the built script the memory clock is NOT at the target', 'our host writes after the script not built')


def ktime(raw):
    m = KT.match(raw)
    return int(m.group(1)) + float('0.' + m.group(2)) if m else None


def step_names(board):
    text = open(os.path.join(SRC, 'nvkm/subdev/fb/ramgf100.c'), encoding='utf-8').read()
    m = re.search(r'static const struct lab_step ' + TABLE[board] + r'\[\] = \{(.*?)^\};', text, re.S | re.M)
    if not m: sys.exit('в файле драйвера нет таблицы шагов ' + TABLE[board])
    return re.findall(r'\[\w+\]\s*=\s*\{\s*"([^"]+)"', m.group(1))


def new(name, kind, t=None):
    return {'name': name, 'kind': kind, 'lines': [], 't0': t, 'dry': False, 'us': None, 'ret': None, 't_exec': None, 'mhz': None}


def feed(steps, text, t=None):
    """одна строка «LAB …» -> список шагов; возвращает True, если строка взята"""
    cur = steps[-1] if steps else None
    m = re.match(r'LAB replay (.+?): выполнен за (\d+) мкс.*?ret (-?\d+);.*?память теперь (\d+) МГц', text)
    if m:
        if cur is not None and cur['name'] == m.group(1) and cur['us'] is None:
            cur['us'] = int(m.group(2)); cur['ret'] = int(m.group(3)); cur['mhz'] = int(m.group(4)); cur['t_exec'] = t
        return True
    if text.startswith('LAB g5 full: the step by our rules was dropped'):
        if cur is not None: cur['kind'] = 'dropped'; cur['lines'].append(text)
        return True
    m = re.match(r'LAB g5 (full|dry) (.+?): (.*)$', text)
    if not m: return False
    tag, name, body = m.groups()
    same = cur is not None and cur['name'] == name and cur['us'] is None
    if tag == 'full':
        if body.startswith('going by our rules'): cur = new(name, 'started', t); steps.append(cur)
        elif body.startswith('RECORDED step: '): cur = new(name, 'early', t); steps.append(cur)
        elif body.startswith('RECORDED step, not ours'):
            if same and cur['kind'] == 'started': cur['kind'] = 'refused'
            else: cur = new(name, 'refused', t); steps.append(cur)
        elif cur is None or cur['name'] != name: cur = new(name, 'started', t); steps.append(cur)
        if body.startswith('memory now'): cur['kind'] = 'ours'
        if body.startswith(ERR): cur['kind'] = 'error'
    else:
        if body.startswith(('the recorded script read as', 'the recorded script could not be read')):
            if same and cur['kind'] in ('early', 'refused') and not cur['dry']: cur['dry'] = True
            else: cur = new(name, 'dry', t); cur['dry'] = True; steps.append(cur)
        elif cur is None or cur['name'] != name: cur = new(name, 'dry', t); steps.append(cur)
    cur['lines'].append(text)
    return True


def wlist(s, sep):
    """« 10f824:00007877>00007e77 …» или « 10f824=00007e77 …» -> список (адрес, было или None, записано)"""
    out = []
    for x in s.split():
        if sep == '=': a, v = x.split('='); out.append((int(a, 16), None, int(v, 16)))
        else: a, r = x.split(':'); b, v = r.split('>'); out.append((int(a, 16), int(b, 16), int(v, 16)))
    return out


def extract(st):
    """поля шага по нашим правилам из его строк"""
    f = {'plan': None, 'pre': None, 'post': None, 'words': None, 'verd': None, 'vkey': None, 'khz': None, 'on': None, 'memx': None,
         'pred': None, 'predsame': None, 'left': None, 'dump': [], 'reads': [], 'warn': [], 'why': None, 'sofar': None, 'tok': [],
         'cnt': (0, 0, 0, 0), 'hw': 0, 'cntall': True, 'vword': False}
    for l in st['lines']:
        b = l.split(': ', 1)[1] if ': ' in l else l
        m = re.match(r'going by our rules\. Host writes before the script: (\d+) \((\d+) left from the recorded step before, (\d+) before this script\), address=value:(.*?); then the script built after them - predicted: (\d+) words, (.*)$', b)
        if m: f['plan'] = wlist(m.group(4), '='); f['left'] = int(m.group(2)); f['pred'] = int(m.group(5)); f['predsame'] = m.group(6).startswith('the recorded script'); continue
        m = re.match(r'executed by our rules\. Host writes before the script: \d+ .*?address:before>written:(.*)$', b)
        if m: f['pre'] = wlist(m.group(1), ':'); continue
        m = re.match(r'host writes after the script: \d+, address:before>written:(.*)$', b)
        if m: f['post'] = wlist(m.group(1), ':'); continue
        if b.startswith('the executed script'):
            for k, v, rank in VERD:
                if k in b: f['verd'] = v; f['vkey'] = rank; f['vword'] = k == VERD[0][0]
            m = re.search(r'(\d+) words', b); f['words'] = int(m.group(1)) if m else None
            m = CNT.search(b)
            if m:       # отличий от записанного: значений, аргументов, шагов только у нас, только в записи; из значений — показаний железа
                c = [int(x or 0) for x in m.groups()]; f['cnt'] = (c[0] - c[5] - c[6], c[1], c[2], c[3]); f['hw'] = c[5] + c[6]
                f['cntall'] = c[4] >= c[0] + c[1] + c[2] + c[3]         # все ли отличия разобраны (драйвер разбирает первые)
            continue
        m = re.match(r'memory now (\d+) kHz on the (PLL|divider)\. The script handed to the PMU: (\d+) words, about (\d+) memx words; against the one predicted before our host writes: (.*?)\. So far: (.*)$', b)
        if m: f['khz'] = int(m.group(1)); f['on'] = m.group(2); f['words'] = int(m.group(3)); f['memx'] = int(m.group(4)); f['rebuilt'] = m.group(5); f['sofar'] = m.group(6); continue
        m = re.match(r'(built|read) (\d+): (.*)$', b)
        if m and l.startswith('LAB g5 full'):
            if m.group(1) == 'built': f['dump'].extend(m.group(3).split())
            else: f['reads'].extend(m.group(3).split())
            continue
        if b.startswith('  token') and l.startswith('LAB g5 full'): f['tok'].append(b.strip()); continue
        if 'do not hold what was written' in b and b.startswith('after our host writes that follow'): f['warn'].append(b)
        if b.startswith('RECORDED step, not ours: '): f['why'] = b[len('RECORDED step, not ours: '):]
        if b.startswith('RECORDED step: '): f['why'] = b[len('RECORDED step: '):]
        if b.startswith(ERR): f['why'] = b
    return f


def same_writes(a, b):
    """два списка записей (адрес, было, записано): те же адреса и значения, кроме показаний железа?"""
    if a is None or b is None: return a is b
    if len(a) != len(b): return False
    return all(x[0] == y[0] and not ((x[2] ^ y[2]) & ~OWN.get(x[0], 0)) for x, y in zip(a, b))


def wtext(w): return ' '.join(f'{a:06x}={v:08x}' for a, _, v in w)


def unpack(words):
    """слова скрипта -> шаги: ('W', адрес, значение) у записей (операция 0x21 — пары «адрес, значение»), ('op', код,
    аргументы) у остальных; слово-заголовок — длина шага в словах << 16 | код. None, если слова так не читаются"""
    try: w = [int(x, 16) for x in words]
    except ValueError: return None
    out = []; i = 0
    while i < len(w):
        n, op = w[i] >> 16, w[i] & 0xffff
        if n < 1 or i + n > len(w): return None
        a = w[i + 1:i + n]
        if op == 0x21:
            if len(a) % 2: return None
            out += [('W', a[k], a[k + 1]) for k in range(0, len(a), 2)]
        else: out.append(('op', op, tuple(a)))
        i += n
    return out


def script_diff(a, b):
    """два скрипта (слова как в журнале) -> (вид, пояснение): 'same' — слово в слово; 'hw' — шаги те же, отличаются
    только биты, которые ведёт железо (пояснение называет каждую такую запись); 'diff' — иначе"""
    if a == b: return 'same', ''
    ta, tb = unpack(a), unpack(b)
    if ta is None or tb is None or len(ta) != len(tb):
        wd = [(k, x, y) for k, (x, y) in enumerate(zip(a, b)) if x != y]
        return 'diff', (f'карта {len(a)} слов, репетиция {len(b)}; разных слов на тех же местах {len(wd)}'
                        + ''.join(f'; слово {k}: карта {x}, репетиция {y}' for k, x, y in wd[:8]))
    hw = []; bad = []
    for k, (x, y) in enumerate(zip(ta, tb)):
        if x == y: continue
        if x[0] == 'W' and y[0] == 'W' and x[1] == y[1] and not ((x[2] ^ y[2]) & ~HWBITS.get(x[1], 0)):
            hw.append(f'{x[1]:06x}: карта {x[2]:08x}, репетиция {y[2]:08x}')
        else: bad.append(f'шаг {k}: карта {x[1]:06x}={x[2]:08x}' + f', репетиция {y[1]:06x}={y[2]:08x}' if x[0] == 'W' and y[0] == 'W'
                         else f'шаг {k}: карта {x}, репетиция {y}')
    if bad: return 'diff', f'шагов {len(ta)} с обеих сторон; отличий сверх показаний железа {len(bad)}: ' + '; '.join(bad[:8]) + (f'; только в показаниях железа {len(hw)}' if hw else '')
    return 'hw', '; '.join(hw)


def rehearsal(board, order, modes):
    steps_arg = []; m = None
    for o, md in zip(order, modes):
        if md != m: steps_arg.append(f'm{md}'); m = md
        steps_arg.append(str(o))
    env = dict(os.environ, STEPS=' '.join(steps_arg), G5_MODE='2')
    for k in ('G5_FAULT', 'G5_KEEP', 'G5_TRACE'): env.pop(k, None)
    if board in SEED: env['G5_SEED'] = SEED[board]
    p = subprocess.run(['bash', os.path.join(HERE, 'memgen-gddr5-gluetest.sh'), board], env=env, capture_output=True, text=True)
    blocks = []; notes = []; tail = []
    for l in p.stdout.splitlines():
        if l.startswith('--- шаг '): blocks.append((l[8:], [])); notes.append([]); continue
        if l.startswith('СТОП'): sys.exit('репетиция: ' + l)
        if l.startswith(('ИТОГ', 'СВЕРКА', 'ОШИБКА')): tail.append(l)
        if not blocks: continue
        if l.startswith('LAB '): blocks[-1][1].append(l)
        elif l.strip().startswith('[репетиция]'): notes[-1].append(l.strip())
    steps = []
    for name, lines in blocks:      # вид шага — по его строкам, тем же разбором, что у журнала карты
        one = []
        for l in lines: feed(one, l)
        st = one[0] if one else new(name, 'dry')
        for x in one[1:]: st['lines'].extend(x['lines']); st['kind'] = x['kind'] if x['kind'] != 'dry' else st['kind']
        st['name'] = name; steps.append(st)
    if not steps: sys.exit('репетиция не прошла:\n' + p.stdout[-1500:] + p.stderr[-1500:])
    return steps, notes, tail, ' '.join(steps_arg)


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    board = 'gf114'; base = None
    if '--board' in sys.argv: board = sys.argv[sys.argv.index('--board') + 1]; a.remove(board)
    if '--base' in sys.argv: base = sys.argv[sys.argv.index('--base') + 1]; a.remove(base)
    if len(a) != 1 or board not in TABLE: print('вызов: g5full-read.py КАТАЛОГ_ИЛИ_ФАЙЛ [--board ПЛАТА] [--no-rehearsal] [--full] [--base КАТАЛОГ]'); return 2
    path = a[0]
    if os.path.isdir(path):
        k = os.path.join(path, 'journal-ktime.txt'); path = k if os.path.exists(k) and os.path.getsize(k) else os.path.join(path, 'journal.txt')
    raw = open(path, encoding='utf-8', errors='replace').read().splitlines()
    kt = bool(raw) and sum(1 for l in raw[:50] if KT.match(l)) > len(raw[:50]) // 2
    print(f'=== журнал: {os.path.basename(path)}; метки времени — ' + ('время ядра' if kt else 'время приёма строки журналом (интервалы не считаются)'))
    steps = []; load = []; other = []
    for l in raw:
        i = l.find('LAB ')
        if i < 0:
            if re.search(r'Xid|FAULT|TRAP|DATA_ERROR|SCHED_ERROR|fifo: fault|killed|failed to idle', l) and 'MMIO read of' not in l and 'class 9097 mthd 0804' not in l: other.append(l)
            continue
        text = l[i:].rstrip()
        if not feed(steps, text, ktime(l)) and text.startswith('LAB g5:'): load.append(text)
    for l in load[:1]: print('  ' + l[:330])
    if not steps: print('шагов памяти с генератором в журнале нет'); return 1
    names = step_names(board); order = []
    for st in steps:
        if st['name'] not in names: sys.exit(f'шага «{st["name"]}» нет в таблице {TABLE[board]}')
        order.append(names.index(st['name']))
    modes = [3 if any(l.startswith('LAB g5 full') for l in st['lines']) else 2 for st in steps]
    bus = []
    if base:
        if os.path.isdir(base):
            k = os.path.join(base, 'journal-ktime.txt'); base = k if os.path.exists(k) and os.path.getsize(k) else os.path.join(base, 'journal.txt')
        bus = [int(x) for x in re.findall(r'LAB replay .+?: выполнен за (\d+) мкс', open(base, encoding='utf-8', errors='replace').read())]
    print(f'=== шагов памяти с загрузки: {len(steps)}; порядок (номера в таблице шагов): {" ".join(map(str, order))}')
    rs, rn, rtail, rarg = ([], [], [], '')
    if '--no-rehearsal' not in sys.argv:
        rs, rn, rtail, rarg = rehearsal(board, order, modes)
        print(f'=== репетиция с тем же порядком шагов и ключом: STEPS="{rarg}"')
    cnt = {}; nsame = 0; nours = 0; nv_yes = []; nv_no = []; nv_unk = []; nhw = []
    for i, st in enumerate(steps):
        f = extract(st); cnt[st['kind']] = cnt.get(st['kind'], 0) + 1
        print(f'--- шаг {i + 1}: {st["name"]} — {KIND.get(st["kind"], st["kind"])}')
        if st['kind'] in ('early', 'refused', 'error', 'dropped') and f['why']: print('  ' + f['why'][:700])
        tm = ''
        if st['us'] is not None:
            tm = f'сам скрипт {st["us"]} мкс' + (f' (в прежнем прогоне на шаге {i + 1}: {bus[i]} мкс)' if i < len(bus) else '') + f', ret {st["ret"]}, память после него {st["mhz"]} МГц'
            if kt and st['t0'] is not None and st['t_exec'] is not None and st['kind'] in ('ours', 'error'):
                tm += f'; от строки перед первой записью до запуска скрипта {(st["t_exec"] - st["us"] / 1e6 - st["t0"]) * 1e6:.0f} мкс'
        elif st['kind'] != 'dry': tm = 'строки драйвера о выполнении скрипта в журнале НЕТ'
        if st['kind'] in ('ours', 'error', 'started', 'refused', 'dropped') and f['plan'] is not None:
            print(f'  записи хоста до скрипта: {len(f["plan"])} (из них оставшихся от записанного шага {f["left"]}): {wtext(f["plan"])}'[:900])
            print(f'  скрипт, посчитанный до записей: {f["pred"]} слов, ' + ('равен записанному слово в слово' if f['predsame'] else 'не записанный'))
        if st['kind'] == 'ours':
            nours += 1
            if f['pre'] is not None and not same_writes(f['pre'], f['plan']): print('  !!! сделанные записи до скрипта НЕ ТЕ, что объявлены строкой перед ними: ' + wtext(f['pre'])[:700])
            ch = [f'{a:06x}: {b:08x} -> {v:08x}' for a, b, v in (f['post'] or []) if (b ^ v) & ~OWN.get(a, 0)]
            print(f'  записи хоста после скрипта: {len(f["post"] or [])}; изменили регистр {len(ch)}' + (': ' + '; '.join(ch) if ch else ''))
            print(f'  исполненный скрипт: {f["words"]} слов (команд PMU около {f["memx"]}); против записанного: {f["verd"]}; собран после записей — '
                  + ('как посчитан до них' if f.get('rebuilt') == 'the same token for token' else 'как посчитан до них с точностью до показаний железа'))
            print(f'  частота памяти после шага: {f["khz"]} кГц, источник — {"PLL" if f["on"] == "PLL" else "делитель"}')
            for w in f['warn']: print('  !!! ' + w[:500])
        if tm: print('  ' + tm)
        if '--full' in sys.argv:
            for l in st['lines']: print('    | ' + l[:1000])
        if not rs: continue
        r = rs[i] if i < len(rs) else None
        if r is None or r['name'] != st['name']: print('  репетиция: шага нет'); continue
        g = extract(r); diff = []
        if r['kind'] != st['kind']: diff.append(f'вид шага: карта «{KIND.get(st["kind"])}», репетиция «{KIND.get(r["kind"])}»' + (f' ({g["why"][:200]})' if g['why'] else ''))
        nvn = [n for n in rn[i] if 'исполняемый по нашим правилам' in n]
        if st['kind'] == 'ours' and r['kind'] == 'ours':
            if not same_writes(f['plan'], g['plan']): diff.append('записи до скрипта: карта ' + wtext(f['plan'] or []) + ' | репетиция ' + wtext(g['plan'] or []))
            if not same_writes(f['post'], g['post']): diff.append('записи после скрипта: карта ' + wtext(f['post'] or []) + ' | репетиция ' + wtext(g['post'] or []))
            if f['words'] != g['words']: diff.append(f'слов в скрипте: карта {f["words"]}, репетиция {g["words"]}')
            if (f['vkey'] or 0) != (g['vkey'] or 0): diff.append(f'против записанного: карта «{f["verd"]}», репетиция «{g["verd"]}»')
            if (f['khz'], f['on']) != (g['khz'], g['on']): diff.append(f'частота после шага: карта {f["khz"]} кГц ({f["on"]}), репетиция {g["khz"]} кГц ({g["on"]})')
            hwn = None
            if f['dump'] and g['dump']:
                kind, text = script_diff(f['dump'], g['dump'])
                if kind == 'diff': diff.append('скрипт напечатан целиком с обеих сторон: ' + text)
                elif kind == 'hw': hwn = text
            elif f['cnt'] != g['cnt']:      # целиком не напечатан: счёт отличий от записанного, кроме показаний железа
                diff.append(f'отличий от записанного скрипта сверх показаний железа (значений, аргументов, шагов только у нас, только в записи): карта {f["cnt"]}, репетиция {g["cnt"]}')
            elif not (f['cntall'] and g['cntall']):
                diff.append('отличия от записанного скрипта драйвер разобрал не все — сравнить нечем')
            elif f['hw'] != g['hw']: hwn = f'по счёту драйвера, записей скрипта, которые отличаются от ЗАПИСАННОГО скрипта только показаниями железа: на карте {f["hw"]}, в репетиции {g["hw"]}'
            if not diff:
                nsame += 1
                how = ('шаги те же' if hwn else 'слова те же' if (f['dump'] and g['dump']) else 'оба равны записанному слово в слово' if (f['vword'] and g['vword'])
                       else 'по числу слов, приговору и счёту отличий от записанного (целиком скрипт напечатан не с обеих сторон)')
                print(f'  против репетиции: то же — записи до и после скрипта, число слов, приговор; скрипт: {how}')
                if hwn: nhw.append(i + 1); print(('    отличаются только биты, которые ведёт само железо (репетиция его не изображает): ' + hwn)[:900])
                (nv_yes if any('собственный скрипт NVIDIA' in n for n in nvn) else nv_no if any('ТАКОГО НЕТ' in n for n in nvn) else nv_unk).append(i + 1)
            else: nv_unk.append(i + 1)
        if diff:
            print('  против репетиции: ОТЛИЧАЕТСЯ')
            for d in diff: print('    ' + d[:1100])
        elif st['kind'] != 'ours': print('  против репетиции: вид шага тот же')
        for n in nvn: print('    ' + n[:330])
    print('=== итог: ' + '; '.join(f'{KIND.get(k, k)} — {v}' for k, v in cnt.items()))
    if rs:
        print(f'=== против репетиции: шагов по нашим правилам с тем же результатом {nsame} из {nours}'
              + (f'; из них отличаются от репетиции только показаниями железа в скрипте: {len(nhw)} (шаги {" ".join(map(str, nhw))})' if nhw else ''))
        print(f'    исполненный на карте скрипт — собственный скрипт драйвера NVIDIA на этой плате (по репетиции): шаги {" ".join(map(str, nv_yes)) or "—"}')
        print(f'    у NVIDIA на этой плате такого скрипта нет (ближайший назван у шага): шаги {" ".join(map(str, nv_no)) or "—"}')
        if nv_unk: print(f'    не установлено (карта и репетиция разошлись или репетиция молчит): шаги {" ".join(map(str, nv_unk))}')
        for l in rtail: print('    репетиция: ' + l[:330])
    if other:
        print(f'=== строк ошибок ядра в журнале: {len(other)}; первые:')
        for l in other[:6]: print('  ' + l[-200:])
    return 0


if __name__ == '__main__':
    sys.exit(main())
