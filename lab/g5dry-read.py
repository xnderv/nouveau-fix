#!/usr/bin/env python3
# РАЗБОР ЖУРНАЛА СУХОГО ПРОГОНА ГЕНЕРАТОРА GDDR5 И СВЕРКА С РЕПЕТИЦИЕЙ (09.12.2026).
# Вход — каталог, который оставил lab/g5dry.sh (в нём journal-ktime.txt или journal.txt), или сам файл журнала ядра.
# ВРЕМЯ. Метки `journalctl -o short-iso-precise` и `-o short-monotonic` у строк ядра — это время, когда строку ПРИНЯЛ
# журнал (на тестовой машине — на полсекунды позже и по 0,5 мс на строку), а не время ядра: интервалы по ним неверны
# (09.12: выходило «−14 мс»). Время ядра — поле _SOURCE_MONOTONIC_TIMESTAMP; g5dry.sh кладёт его в journal-ktime.txt
# (строки вида «[  235.589067] …»). Добавленное время печатается только по такому файлу.
# Печатает: строки генератора при загрузке модуля; порядок шагов памяти, как они шли на карте; по каждому шагу —
# приговор двум сборкам (прогон по нашим правилам; сборка прямо перед запуском записанного скрипта), сверку записей
# хоста, копии разделов, сколько времени сухой прогон добавил между записями хоста и запуском скрипта.
# Затем запускает репетицию (lab/memgen-gddr5-gluetest.sh) с ТЕМ ЖЕ порядком шагов и сравнивает строки журнала карты
# со строками репетиции построчно: где совпало — карта ведёт себя как «карта из записи NVIDIA»; где нет — печатает обе.
# Совпадение строк — это совпадение числа слов и перечисленных отличий от записанного шага, а не побайтное совпадение
# собранных скриптов: целиком скрипт печатается в журнал только там, где он отличается от записанного.
# 09.12, ключ lab_mem_g5=1 (lab/g5run.sh): у шага печатается, из чего собран скрипт для PMU — из СОБРАННЫХ слов или из
# записанного массива (строки журнала «LAB g5 run»), и проверяется согласие: собранные слова уходят в PMU тогда и только
# тогда, когда сборка «по нашим правилам» равна записанному скрипту слово в слово. Репетиция для сверки строк идёт в
# режиме сухого прогона: строки сухого прогона от режима не зависят.
#   python3 -I lab/g5dry-read.py КАТАЛОГ_ИЛИ_ФАЙЛ [--board gf114|gf106|e6430|gf116] [--no-rehearsal] [--full]
#        --full — печатать и совпавшие строки. SRC — каталог nouveau рабочего дерева драйвера (таблицы шагов).
# Ничего не меняет; железо не трогает.
import sys, os, re, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('SRC', os.path.expanduser('~/Home/nouveau-build/lab-vbios-src/nouveau'))
TABLE = {'gf114': 'lab_steps_gf114', 'gf106': 'lab_steps_gf106', 'e6430': 'lab_steps_e6430', 'gf116': 'lab_steps_gf116'}
TS = re.compile(r'^(\d{4}-\d\d-\d\dT)?(\d\d):(\d\d):(\d\d)[.,](\d+)')
KT = re.compile(r'^\[\s*(\d+)\.(\d+)\]')          # время ядра, секунды с загрузки
KTIME = False                                       # файл с метками времени ядра
DUMP = re.compile(r'^LAB g5 dry .+?: (built|read) (\d+): (.*)$')
PICK = re.compile(r'^LAB g5 run (.+?): the PMU script is put together from the (BUILT words|RECORDED array)(.*)$')
SAME = 'the same as the recorded script word for word'
VERD = [('the same as the recorded script word for word', 'тот же, слово в слово'),
        ('the same as the recorded script token for token', 'тот же по шагам (слова упакованы иначе)'),
        ('differ only in what the hardware sets itself', 'те же шаги, отличия только в показаниях железа'),
        ('OTHER VALUES', 'ТЕ ЖЕ ШАГИ, ДРУГИЕ ЗНАЧЕНИЯ'), ('DIFFERENT STEPS', 'ДРУГИЕ ШАГИ'),
        ('THE SCRIPTS PART WAYS', 'СКРИПТЫ РАСХОДЯТСЯ'), ('A SCRIPT DOES NOT PARSE', 'СКРИПТ НЕ ЧИТАЕТСЯ')]


def step_names(board):
    text = open(os.path.join(SRC, 'nvkm/subdev/fb/ramgf100.c'), encoding='utf-8').read()
    m = re.search(r'static const struct lab_step ' + TABLE[board] + r'\[\] = \{(.*?)^\};', text, re.S | re.M)
    if not m: sys.exit('в файле драйвера нет таблицы шагов ' + TABLE[board])
    return re.findall(r'\[\w+\]\s*=\s*\{\s*"([^"]+)"', m.group(1))


def tsec(line):
    m = KT.match(line)
    if m: return int(m.group(1)) + float('0.' + m.group(2))
    m = TS.search(line.split(' ', 1)[0]) or TS.search(line)
    if not m: return None
    return int(m.group(2)) * 3600 + int(m.group(3)) * 60 + int(m.group(4)) + float('0.' + m.group(5))


def verdict(line):
    for k, v in VERD:
        if k in line: return v
    return '?'


def parse(lines):
    """строки журнала -> (строки генератора при загрузке, шаги). Шаг: имя, строки генератора, времена."""
    load = []; steps = []; cur = None; t_pre = None; faults = []; pick = None; t_prev = None
    def new(name, raw):
        nonlocal pick
        st = {'name': name, 'lines': [], 't0': tsec(raw), 't_exec': None, 'pick': None}
        if pick is not None and pick['name'] == name: st['pick'] = pick      # строка выбора идёт перед строками шага
        pick = None; steps.append(st); return st
    for raw in lines:
        t_last = t_prev; t_prev = tsec(raw) if 'nouveau' in raw or 'LAB ' in raw else t_prev
        if 'MMIO read of' in raw and 'FAULT' in raw: faults.append(raw.strip())
        if 'LAB replay: прямых записей до скрипта' in raw: t_pre = tsec(raw); continue
        m = re.search(r'LAB replay (.+?): выполнен за (\d+) мкс', raw)
        if m and cur is not None and cur['name'] == m.group(1) and cur.get('t_exec') is None:
            cur['t_exec'] = tsec(raw); cur['us'] = int(m.group(2)); cur['t_pre'] = t_pre; t_pre = None; continue
        i = raw.find('LAB g5')
        if i < 0: continue
        text = raw[i:].rstrip('\n')
        m = PICK.match(text)
        if m:       # lab_mem_g5=1: из чего собран скрипт для PMU; dt — от предыдущей строки nouveau (сверху ограничивает сборку)
            t = tsec(raw)
            pick = {'name': m.group(1), 'built': m.group(2) == 'BUILT words', 'text': text,
                    'dt': (t - t_last) if (t is not None and t_last is not None) else None}
            continue
        m = re.match(r'LAB g5 dry (.+?): (.*)$', text)
        if not m: load.append(text); continue
        if m.group(2).startswith('the recorded script read as'): cur = new(m.group(1), raw)
        elif m.group(2).startswith('the recorded script could not be read'): cur = new(m.group(1), raw)
        if cur is None or cur['name'] != m.group(1): cur = new(m.group(1), raw)      # строка шага без начала (журнал обрезан)
        cur['lines'].append(text)
    return load, steps, faults


def ours_same(st):
    """сборка «по нашим правилам» равна записанному скрипту слово в слово? None — строки сравнения в журнале нет"""
    for l in st['lines']:
        if ': what a run by our rules would execute here' in l: return SAME in l
    return None


def pick_line(st):
    p = st.get('pick')
    if p is None: return '  скрипт для PMU: записанный массив (строки выбора нет: шаг шёл в режиме сухого прогона)'
    if p['built']:
        m = re.search(r': (\d+) words', p['text'])
        out = '  скрипт для PMU: из СОБРАННЫХ слов' + (f' ({m.group(1)} слов, равны записанным)' if m else '')
    else:
        m = re.search(r'RECORDED array: (.*?)(\. So far.*)?$', p['text'])
        out = '  скрипт для PMU: записанный массив' + (f' ({m.group(1)})' if m else '')
    if KTIME and p['dt'] is not None: out += f'; от предыдущей строки журнала до строки выбора {p["dt"] * 1e6:.0f} мкс'
    same = ours_same(st)
    if same is not None and same != p['built']: out += '  !!! НЕ СОГЛАСУЕТСЯ с вердиктом сборки «по нашим правилам»'
    return out


def brief(st, picks=False):
    out = [pick_line(st)] if picks else []
    for l in st['lines']:
        body = l.split(': ', 1)[1] if ': ' in l else l
        if body.startswith('what a run by our rules would execute here'): out.append('  по нашим правилам: ' + verdict(l) + words(l))
        elif body.startswith('built from the registers right before'): out.append('  перед запуском записанного: ' + verdict(l) + words(l))
        elif body.startswith('host writes between the scripts'):
            m = re.search(r'(\d+) left from the previous step, (\d+) before this script, to (\d+) registers; after the recorded ones (\d+)', l)
            if m: out.append(f'  записи хоста между скриптами: наших {m.group(1)} + {m.group(2)} в {m.group(3)} регистров; после записанных иначе стоят {m.group(4)}'
                             + (': ' + l.split('would leave:', 1)[1].strip() if 'would leave:' in l else ''))
        elif body.startswith('host writes after the script'):
            m = re.search(r'by our rules: (\d+), to (\d+) registers \((.*?) as built ahead\); (\d+) of these registers would change now', l)
            if m: out.append(f'  записи хоста после скрипта: наших {m.group(1)} в {m.group(2)} регистров; сейчас изменили бы {m.group(4)}'
                             + (': ' + l.split('would change now:', 1)[1].strip() if 'would change now:' in l else ''))
        elif body.startswith('after the recorded host writes that follow'):
            m = re.search(r'script (\d+) of the (\d+) registers', l)
            if m: out.append(f'  после записанных записей хоста иначе стоят {m.group(1)} из {m.group(2)}')
        elif body.startswith('the build read'):
            m = re.search(r'read (\d+) registers, (\d+) of them both.*common address: (\d+)(.*)$', l)
            if m: out.append(f'  прочитано регистров {m.group(1)}, из них и по общему адресу, и по адресу раздела {m.group(2)}; копии читаются иначе: {m.group(3)}{m.group(4)}')
        elif 'not built' in body or 'could not be read' in body or 'remark' in body: out.append('  ' + body)
    if st.get('t_exec') is not None:
        start = st['t_exec'] - st['us'] / 1e6
        if not KTIME:
            out.append(f'  сам скрипт {st["us"]} мкс; время перед ним по этому файлу не измерить (метки — время приёма строки журналом, нужен journal-ktime.txt)')
        elif st.get('t_pre') is not None:
            out.append(f'  от конца записей хоста до запуска скрипта: {(start - st["t_pre"]) * 1e6:.0f} мкс (чтения и строки сухого прогона); сам скрипт {st["us"]} мкс')
        else:
            out.append(f'  записей хоста перед скриптом нет; от первой строки шага до запуска скрипта: {(start - st["t0"]) * 1e6:.0f} мкс (оба этапа сухого прогона); сам скрипт {st["us"]} мкс')
    return out


def dumps(lines):
    """скрипты, напечатанные шагом целиком: список пар (слова, прочитанные регистры в порядке чтения)"""
    out = []
    for l in lines:
        m = DUMP.match(l)
        if not m: continue
        if m.group(1) == 'built':
            if m.group(2) == '000' or not out: out.append(([], []))
            out[-1][0].extend(m.group(3).split())
        elif out: out[-1][1].extend(tuple(x.split('=')) for x in m.group(3).split())
    return out


def dump_diff(c, r):
    """напечатанные целиком скрипты карты против репетиции: разные слова и регистры, которые прочлись иначе"""
    out = []; dc = dumps(c); dr = dumps(r)
    for (wa, ra), (wb, rb) in zip(dc, dr):
        if wa == wb: out.append(f'    собранный скрипт ({len(wa)} слов): слова те же, что в репетиции')
        else:
            d = [(i, x, y) for i, (x, y) in enumerate(zip(wa, wb)) if x != y]
            out.append(f'    собранный скрипт: карта {len(wa)} слов, репетиция {len(wb)}; разных слов на тех же местах {len(d)}'
                       + ''.join(f'; слово {i}: карта {x}, репетиция {y}' for i, x, y in d[:8]))
        da = dict(ra); db = dict(rb)
        d = [(x, da[x], db.get(x, 'не читался')) for x in da if db.get(x) != da[x]] + [(x, 'не читался', db[x]) for x in db if x not in da]
        out.append(f'    прочитано регистров: карта {len(da)}, репетиция {len(db)}; прочлись иначе {len(d)}'
                   + ''.join(f'; {x}: карта {y}, репетиция {z}' for x, y, z in d[:12]))
    for wa, ra in dc[len(dr):]: out.append(f'    скрипт в {len(wa)} слов и {len(ra)} прочитанных регистров напечатаны целиком только на карте (--full покажет)')
    for wb, rb in dr[len(dc):]: out.append(f'    скрипт в {len(wb)} слов напечатан целиком только в репетиции')
    return out


def words(l):
    m = re.search(r'(\d+) words against (\d+) recorded', l) or re.search(r'(\d+) words, the same', l)
    if not m: return ''
    return f' ({m.group(1)} слов' + (f' против {m.group(2)})' if m.lastindex == 2 else ')')


def rehearsal(board, order):
    env = dict(os.environ, STEPS=' '.join(map(str, order))); env.pop('G5_MODE', None)      # строки сухого прогона от режима не зависят
    p = subprocess.run(['bash', os.path.join(HERE, 'memgen-gddr5-gluetest.sh'), board], env=env, capture_output=True, text=True)
    load = []; steps = []; cur = None; notes = None
    for l in p.stdout.splitlines():
        if l.startswith('--- шаг '): cur = {'name': l[8:], 'lines': [], 'notes': []}; steps.append(cur); continue
        if l.startswith('--- загрузка'): continue
        if l.startswith('LAB g5 run '): continue
        if l.startswith('LAB g5'):
            (cur['lines'] if cur else load).append(l)
        elif l.strip().startswith('[репетиция]') and cur: cur['notes'].append(l.strip())
        elif l.startswith('СТОП'): sys.exit('репетиция: ' + l)
    if not steps and p.returncode: sys.exit('репетиция не прошла:\n' + p.stdout[-2000:] + p.stderr[-2000:])
    return load, steps


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    board = 'gf114'
    if '--board' in sys.argv: board = sys.argv[sys.argv.index('--board') + 1]; a = [x for x in a if x != board]
    if len(a) != 1 or board not in TABLE: print(__doc__ or 'вызов: g5dry-read.py КАТАЛОГ_ИЛИ_ФАЙЛ [--board ПЛАТА] [--no-rehearsal] [--full]'); return 2
    path = a[0]
    global KTIME
    if os.path.isdir(path):
        k = os.path.join(path, 'journal-ktime.txt')
        path = k if os.path.exists(k) else os.path.join(path, 'journal.txt')
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    KTIME = bool(lines) and sum(1 for l in lines[:50] if KT.match(l)) > len(lines[:50]) // 2
    print(f'=== журнал: {os.path.basename(path)}; метки времени — ' + ('время ядра' if KTIME else 'время приёма строки журналом (интервалы по ним не считаются)'))
    load, steps, faults = parse(lines)
    names = step_names(board)
    print(f'=== загрузка модуля: строк генератора {len(load)}')
    for l in load: print('  ' + l[:400])
    if not steps: print('шагов памяти с генератором в журнале нет'); return 1
    order = []
    for st in steps:
        if st['name'] not in names: sys.exit(f'шага «{st["name"]}» нет в таблице {TABLE[board]}')
        order.append(names.index(st['name']))
    print(f'=== шагов памяти: {len(steps)}; порядок (номера в таблице шагов): {" ".join(map(str, order))}')
    if faults:
        print(f'=== ошибок чтения регистра по шине: {len(faults)}; первые:')
        for l in faults[:8]: print('  ' + l[-110:])
    rl, rs = ([], [])
    if '--no-rehearsal' not in sys.argv:
        rl, rs = rehearsal(board, order)
        same = load == rl
        print(f'=== строки при загрузке модуля против репетиции: {"те же" if same else "ОТЛИЧАЮТСЯ"}')
        if not same:
            for x, y in zip(load + [''] * len(rl), rl + [''] * len(load)):
                if x != y and (x or y): print('  карта:     ' + x[:600]); print('  репетиция: ' + y[:600])
    nsame = 0; picks = any(st.get('pick') for st in steps)
    for i, st in enumerate(steps):
        print(f'--- шаг {i + 1}: {st["name"]}')
        for l in brief(st, picks): print(l[:700])
        if not rs: continue
        r = rs[i] if i < len(rs) else None
        if r is None or r['name'] != st['name']: print('  репетиция: шага нет'); continue
        if st['lines'] == r['lines']:
            nsame += 1; print('  против репетиции: строки те же')
            for n in r['notes']: print('    ' + n[:330])
        else:
            print('  против репетиции: СТРОКИ ОТЛИЧАЮТСЯ')
            only_c = [l for l in st['lines'] if l not in r['lines'] and not DUMP.match(l)]
            only_r = [l for l in r['lines'] if l not in st['lines'] and not DUMP.match(l)]
            for l in only_c: print('    карта:     ' + l.split(': ', 1)[1][:900])
            for l in only_r: print('    репетиция: ' + l.split(': ', 1)[1][:900])
            for l in dump_diff(st['lines'], r['lines']): print(l[:1200])
            for n in r['notes']: print('    ' + n[:330])
        if '--full' in sys.argv:
            for l in st['lines']: print('    | ' + l[:1000])
    if rs: print(f'=== против репетиции: шагов с теми же строками {nsame} из {len(steps)}')
    if picks:
        ps = [st for st in steps if st.get('pick')]; nb = sum(1 for st in ps if st['pick']['built'])
        bad = [i + 1 for i, st in enumerate(steps) if st.get('pick') and ours_same(st) is not None and ours_same(st) != st['pick']['built']]
        late = [i + 1 for i, st in enumerate(steps) if st.get('pick') and st['pick']['built'] and
                not any(': built from the registers right before' in l and SAME in l for l in st['lines'])]
        print(f'=== скрипт для PMU (lab_mem_g5=1): шагов с выбором {len(ps)} из {len(steps)}; из СОБРАННЫХ слов {nb}, из записанного массива {len(ps) - nb}')
        print('    по шагам (С — собранные слова, з — записанный массив, · — без выбора): '
              + ' '.join('·' if not st.get('pick') else 'С' if st['pick']['built'] else 'з' for st in steps))
        print('    выбор согласуется с вердиктом сборки «по нашим правилам» на всех шагах' if not bad
              else f'    !!! ВЫБОР НЕ СОГЛАСУЕТСЯ с вердиктом на шагах: {" ".join(map(str, bad))}')
        if late: print(f'    шаги, где в PMU ушли собранные слова, а сборка прямо перед запуском уже не равна записанному: {" ".join(map(str, late))}'
                       ' (регистры изменились между сборкой и запуском; в PMU ушли те же слова, что в записи)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
