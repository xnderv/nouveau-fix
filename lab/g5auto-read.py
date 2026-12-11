#!/usr/bin/env python3
# РАЗБОР ЖУРНАЛА ПОЛНОГО ЗАПУСКА ГЕНЕРАТОРА GDDR5 (ключ lab_mem_g5 = 4) И СВЕРКА С РЕПЕТИЦИЕЙ (09.12.2026).
# Вход — каталог, который оставил lab/g5auto.sh (в нём journal-ktime.txt или journal.txt), или сам файл журнала ядра.
# Печатает по порядку всё, что происходило с памятью с загрузки: записанные шаги (регулятор до и после прогона), а при
# ключе 4 — каждый вызов генератора: шаг генератора (разовая работа после включения, записи хоста до и после скрипта,
# сколько слов в скрипте, совпал ли скрипт, собранный после записей, с посчитанным до них, где встала частота памяти,
# сколько шёл скрипт и сколько стояла видеопамять), отказ (причина), «память уже на месте», ошибку после скрипта.
# Затем запускает репетицию (lab/memgen-gddr5-gluetest.sh) с ТЕМИ ЖЕ запросами уровня в том же порядке и сравнивает шаг
# за шагом: имя шага (откуда и куда), запрошенный уровень, записи разовой работы, записи хоста до и после скрипта
# (адреса и значения), число слов, приговор, частоту после шага, а где скрипт напечатан целиком с обеих сторон — слова.
# «Карта из записи» в репетиции стоит в состоянии, в котором её застал драйвер NVIDIA перед своим первым скриптом; наша
# карта после включения держит в нескольких регистрах другое (до разовой работы). Эти значения берутся из журнала карты
# (строки модуля при загрузке и регистры, прочитанные при сборке первого скрипта) и подставляются в репетицию перед
# первым шагом; каждое такое значение печатается. Показания самого железа не сравниваются (таблица HWBITS, та же, что в
# lab/memgen-gddr5.py): репетиция железо не изображает. Репетиция для каждого исполненного скрипта говорит, есть ли
# такой среди собственных скриптов драйвера NVIDIA на этой плате; где карта и репетиция совпали, это верно и для
# скрипта, исполненного на карте.
# ВРЕМЯ считается только по файлу journal-ktime.txt (метки ядра); метки journal.txt — время приёма строки журналом.
#   python3 -I lab/g5auto-read.py КАТАЛОГ_ИЛИ_ФАЙЛ [--board gf114|gf106|e6430|gf116] [--no-rehearsal] [--full] [--events]
#        --full — печатать все строки шага. SRC — каталог nouveau с таблицами шагов.
# ДОЛГИЙ ПРОГОН (lab/g5gov.sh, генератор под регулятором, сотни шагов). Если событий памяти больше 40, по одному они не
# печатаются (--events — печатать все): печатаются только события, которые не являются доведённым до конца шагом
# генератора, шаги с предупреждениями и шаги, разошедшиеся с репетицией. В конце — всегда — сводка:
#   - отрезки работы (между событиями памяти больше получаса тишины — новый отрезок) и по каждому отрезку таблица видов
#     шага: сколько шагов, сколько с включённым выходом на экран (скрипт ждал кадра) и без него, число слов, время
#     скрипта и время, на которое вставала видеопамять (наименьшее, срединное, наибольшее), приговор репетиции и есть
#     ли такой скрипт у драйвера NVIDIA;
#   - решения регулятора драйвера: по уровню и причине, невыполненные, сколько шагов памяти пришлось на решение;
#   - самые долгие скрипты и остановки видеопамяти.
# Записанные шаги между вызовами генератора (ключ возвращали и ставили снова) репетиция повторяет на своём месте; на
# первом отказе, ошибке или шаге без конца сверка кончается — дальше состояние карты репетиция не знает.
# Время на часах печатается, если в каталоге есть summary.txt со строкой «загрузка ГГГГ-ММ-ДД ЧЧ:ММ:СС» (её пишут
# сценарии); оно получено сложением с меткой ядра и верно с точностью до секунды.
# Ничего не меняет; железо не трогает.
import sys, os, re, subprocess, statistics, datetime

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
ERR = ('the PMU call failed', 'after the built script the memory clock is NOT at the target', 'our host writes after the script not built')
KIND = {'gen': 'ШАГ ГЕНЕРАТОРА', 'started': 'ШАГ ГЕНЕРАТОРА НАЧАТ, КОНЦА В ЖУРНАЛЕ НЕТ', 'refused': 'ОТКАЗ ГЕНЕРАТОРА',
        'error': 'ОШИБКА ПОСЛЕ СКРИПТА', 'dropped': 'шаг генератора брошен до скрипта', 'there': 'память уже на месте — шага нет',
        'rec': 'записанный шаг'}
BOOTK = {'rule': 'по правилу', 'constant, not understood': 'постоянная, смысл не известен', 'no rule': 'правила нет', 'pattern': 'шаблон'}
GOING = re.compile(r'going by the generator\. Asked for (\d+) MHz; memory runs at (\d+) kHz on the (PLL|divider); this step goes to (\d+) MHz on the '
                   r'(PLL|divider), (the last step of the route|one more step follows)\. Memory voltage fields of the level (\d+) MHz, frame gap wait, '
                   r'partitions ([0-9a-f]+)\. Host writes before the script: (\d+) \((\d+) a recorded step before left owed, (\d+) of this step\), '
                   r'address=value:(.*?); then the script built after them - predicted: (\d+) words, about (\d+) memx words')
ONCE0 = re.compile(r'the one-time work after power-on goes first \((.*?)\): (\d+) writes - the upload of the 48 training patterns from (.*?) '
                   r'\((\d+) writes\) and (\d+) others, address=value:(.*); left out by lab_mem_g5_const=0: (\d+)')
ONCE1 = re.compile(r'the one-time work is made \(number (\d+) since the module was loaded\): (\d+) pattern writes; the others, '
                   r'address:before>written:(.*) - (each of these registers holds what was written|(\d+) of these registers do NOT hold what was written)')
DONE = re.compile(r'memory now (\d+) kHz on the (PLL|divider); asked for (\d+) MHz: (there|one more step follows)\. The script handed to the PMU: '
                  r'(\d+) words, about (\d+) memx words; against the one predicted before our writes: (.*?)\. So far: (.*)$')
REFUSED = re.compile(r'REFUSED, no script of ours runs: (.*?)\. Asked for (\d+) MHz\. (.*)$')
THERE = re.compile(r'LAB g5 auto: memory runs at (\d+) MHz on the (PLL|divider) already - nothing to do(.*)$')
EXEC = re.compile(r'LAB replay (.+?): выполнен за (\d+) мкс.*?ret (-?\d+);.*?память теперь (\d+) МГц')
FRAME = re.compile(r'LAB replay (.+?): frame wait on head (-?\d+); video memory stopped for (\d+) ns')
PLANL = re.compile(r'LAB replay \[(.+?)\]: память сейчас (\d+) МГц, цель (\d+) МГц, шагов (\d+)')
GOVL = re.compile(r'LAB gov: -> ([0-9a-f]{2}) \((.*), загрузка (\d+)‰\), ret (-?\d+), режим теперь ([0-9a-f]+)')
PROBE = re.compile(r"LAB g5: one-time write of NVIDIA's driver before its first script \([^)]*\): 0x([0-9a-f]{6}) ([0-9a-f]{8}) -> ([0-9a-f]{8}) \((.*?)\)")


def ktime(raw):
    m = KT.match(raw)
    return int(m.group(1)) + float('0.' + m.group(2)) if m else None


def step_names(board):
    text = open(os.path.join(SRC, 'nvkm/subdev/fb/ramgf100.c'), encoding='utf-8').read()
    m = re.search(r'static const struct lab_step ' + TABLE[board] + r'\[\] = \{(.*?)^\};', text, re.S | re.M)
    if not m: sys.exit('в файле драйвера нет таблицы шагов ' + TABLE[board])
    return re.findall(r'\[\w+\]\s*=\s*\{\s*"([^"]+)"', m.group(1))


def wlist(s, sep):
    """« 10f824:00007877>00007e77 …» или « 10f824=00007e77 …» -> список (адрес, было или None, записано)"""
    out = []
    for x in s.split():
        if sep == '=': a, v = x.split('='); out.append((int(a, 16), None, int(v, 16)))
        else: a, r = x.split(':'); b, v = r.split('>'); out.append((int(a, 16), int(b, 16), int(v, 16)))
    return out


def new(kind, name, t=None):
    return {'kind': kind, 'name': name, 't0': t, 'lines': [], 'notes': [], 'asked': None, 'us': None, 'ret': None, 'mhz': None, 't_exec': None,
            'stop_ns': None, 'head': None, 'going': None, 'once0': None, 'once1': None, 'pre': None, 'post': None, 'done': None, 'why': None,
            'dump': [], 'reads': [], 'tok': [], 'warn': [], 'pre_note': []}


class Parser:
    """строки «LAB …» журнала карты или вывода репетиции -> список событий памяти по порядку"""
    def __init__(self):
        self.ev = []; self.cur = None; self.load = []; self.probe = {}; self.pending = []; self.plans = []; self.lastnote = None
        self.gov = []           # решения регулятора драйвера: строка идёт ПОСЛЕ шагов памяти, которые решение вызвало

    def cut(self):          # граница блока в выводе репетиции: следующая строка начинает новое событие
        self.cur = None; self.lastnote = None

    def add(self, kind, name, t):
        e = new(kind, name, t); e['pre_note'] = self.pending; self.pending = []
        self.ev.append(e); self.cur = e; return e

    def note(self, text, detail=False):         # строка «[репетиция] …» и её пояснения
        if self.cur is None: return
        if detail and self.lastnote is not None: self.cur['notes'][self.lastnote] += ' | ' + text.strip()
        elif not detail: self.cur['notes'].append(text.strip()); self.lastnote = len(self.cur['notes']) - 1

    def feed(self, text, t=None):
        cur = self.cur; self.lastnote = None
        m = GOVL.match(text)
        if m:
            self.gov.append({'t': t, 'to': m.group(1), 'why': m.group(2), 'load': int(m.group(3)), 'ret': int(m.group(4)), 'now': m.group(5), 'nev': len(self.ev)})
            return
        m = PROBE.match(text)
        if m: self.probe[int(m.group(1), 16)] = (int(m.group(2), 16), int(m.group(3), 16), m.group(4)); self.load.append(text); return
        if text.startswith('LAB g5:'): self.load.append(text); return
        m = THERE.match(text)
        if m:
            e = self.add('there', f'{m.group(1)} МГц', t); e['asked'] = int(m.group(1)); e['lines'].append(text); e['why'] = m.group(3); return
        m = PLANL.match(text)
        if m: self.plans.append((int(m.group(2)), int(m.group(3)), int(m.group(4)))); return
        m = EXEC.match(text)
        if m:
            name = m.group(1)
            if name.startswith('auto '):
                if cur is not None and cur['kind'] in ('gen', 'started', 'error') and 'auto ' + cur['name'] == name and cur['us'] is None: e = cur
                else: e = self.add('started', name[5:], t)
            elif cur is not None and cur['kind'] == 'rec' and cur['name'] == name and cur['us'] is None: e = cur
            else: e = self.add('rec', name, t)
            e['us'] = int(m.group(2)); e['ret'] = int(m.group(3)); e['mhz'] = int(m.group(4)); e['t_exec'] = t; e['lines'].append(text); return
        m = FRAME.match(text)
        if m:
            if cur is not None and (cur['name'] == m.group(1) or 'auto ' + cur['name'] == m.group(1)):
                cur['head'] = int(m.group(2)); cur['stop_ns'] = int(m.group(3)); cur['lines'].append(text)
            return
        m = re.match(r'LAB g5 dry (.+?): (.*)$', text)
        if m:
            name, body = m.groups()
            first = body.startswith(('the recorded script read as', 'the recorded script could not be read'))
            if cur is None or cur['kind'] != 'rec' or cur['name'] != name or (first and (cur['us'] is not None or cur['lines'])): cur = self.add('rec', name, t)
            cur['lines'].append(text); return
        m = re.match(r'LAB g5 auto (.+?): (.*)$', text)
        if not m: return
        name, body = m.groups()
        live = cur is not None and cur['kind'] in ('gen', 'started') and cur['name'] == name and cur['done'] is None
        if body.startswith('the one-time work is owed') or body.startswith('the one-time work was made here, yet'):
            self.pending.append(body); return
        g = ONCE0.match(body)
        if g:
            e = self.add('started', name, t); e['lines'].append(text)
            e['once0'] = {'why': g.group(1), 'n': int(g.group(2)), 'src': g.group(3), 'npat': int(g.group(4)), 'left_out': int(g.group(7)),
                          'w': [(int(a, 16), int(v, 16), k, int(r, 16)) for a, v, k, r in re.findall(r'([0-9a-f]{6})=([0-9a-f]{8}) \(([^;]*); reads ([0-9a-f]{8})\)', g.group(6))]}
            return
        g = GOING.match(body)
        if g:
            e = cur if (live and cur['going'] is None) else self.add('started', name, t)
            e['lines'].append(text); e['asked'] = int(g.group(1))
            e['going'] = {'cur_khz': int(g.group(2)), 'cur_on': g.group(3), 'tgt': int(g.group(4)), 'tgt_on': g.group(5), 'last': g.group(6).startswith('the last'),
                          'vsrc': int(g.group(7)), 'parts': g.group(8), 'left': int(g.group(10)), 'plan': wlist(g.group(12), '='),
                          'pred': int(g.group(13)), 'pred_memx': int(g.group(14))}
            if e['t0'] is None: e['t0'] = t
            e['t_going'] = t; return
        g = REFUSED.match(body)
        if g:
            e = cur if live else self.add('refused', name, t)
            e['kind'] = 'refused'; e['why'] = g.group(1); e['asked'] = int(g.group(2)); e['rest'] = g.group(3); e['lines'].append(text); return
        if not live:
            if cur is None or cur['name'] != name or cur['kind'] == 'rec': cur = self.add('started', name, t)
        e = self.cur; e['lines'].append(text)
        g = ONCE1.match(body)
        if g:
            e['once1'] = {'num': int(g.group(1)), 'npat': int(g.group(2)), 'bad': int(g.group(5) or 0),
                          'w': [(int(a, 16), int(b, 16), int(v, 16), int(r, 16)) for a, b, v, r in re.findall(r'([0-9a-f]{6}):([0-9a-f]{8})>([0-9a-f]{8})\(reads ([0-9a-f]{8})\)', g.group(3))]}
            return
        g = re.match(r'executed\. Host writes before the script: \d+ .*?address:before>written:(.*)$', body)
        if g: e['pre'] = wlist(g.group(1), ':'); return
        g = re.match(r'host writes after the script: \d+, address:before>written:(.*)$', body)
        if g: e['post'] = wlist(g.group(1), ':'); return
        g = DONE.match(body)
        if g:
            e['kind'] = 'gen'
            e['done'] = {'khz': int(g.group(1)), 'on': g.group(2), 'asked': int(g.group(3)), 'more': g.group(4) != 'there', 'words': int(g.group(5)),
                         'memx': int(g.group(6)), 'rebuilt': g.group(7), 'sofar': g.group(8)}
            return
        g = re.match(r'(built|read) (\d+): (.*)$', body)
        if g: (e['dump'] if g.group(1) == 'built' else e['reads']).extend(g.group(3).split()); return
        if body.startswith('  token'): e['tok'].append(body.strip()); return
        if body.startswith(ERR): e['kind'] = 'error'; e['why'] = body; return
        if body.startswith('the step was dropped before its script ran'): e['kind'] = 'dropped'; e['why'] = body; return
        if 'do not hold what was written' in body: e['warn'].append(body)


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
        elif x[0] == 'W' and y[0] == 'W': bad.append(f'шаг {k}: карта {x[1]:06x}={x[2]:08x}, репетиция {y[1]:06x}={y[2]:08x}')
        else: bad.append(f'шаг {k}: карта {x}, репетиция {y}')
    if bad: return 'diff', f'шагов {len(ta)} с обеих сторон; отличий сверх показаний железа {len(bad)}: ' + '; '.join(bad[:8]) + (f'; только в показаниях железа {len(hw)}' if hw else '')
    return 'hw', '; '.join(hw)


def reads_diff(a, b):
    """два списка «адрес=значение» регистров, прочитанных при сборке -> (отличия сверх показаний железа, только показания)"""
    da = {}; db = {}
    for src, d in ((a, da), (b, db)):
        for x in src:
            if '=' not in x: continue
            r, v = x.split('=')
            try: d.setdefault(int(r, 16), int(v, 16))
            except ValueError: pass
    real = []; hw = []
    for r in da:
        if r not in db or da[r] == db[r]: continue
        (hw if not ((da[r] ^ db[r]) & ~HWBITS.get(r, 0)) else real).append((r, da[r], db[r]))
    return real, hw


def rehearsal(board, tokens, pokes):
    env = dict(os.environ, STEPS=' '.join(tokens), G5_MODE='2')
    for k in ('G5_FAULT', 'G5_KEEP', 'G5_TRACE', 'G5_CONST', 'SAN', 'G5_CHECK_DETAIL'): env.pop(k, None)
    if board in SEED: env['G5_SEED'] = SEED[board]
    if pokes:
        uniq = {}                       # одно значение на регистр и шаг: позднее названное заменяет раннее
        for a, v, n in pokes: uniq[(a, n)] = v
        if len(uniq) > 16: sys.exit(f'подстановок значений карты {len(uniq)}: стенд репетиции берёт не больше 16')
        env['G5_FAULT'] = ','.join(f'poke:{a:x}:{v:x}:{n}' for (a, n), v in uniq.items())
    p = subprocess.run(['bash', os.path.join(HERE, 'memgen-gddr5-gluetest.sh'), board], env=env, capture_output=True, text=True)
    P = Parser(); tail = []
    for l in p.stdout.splitlines():
        if l.startswith('СТОП'): sys.exit('репетиция: ' + l)
        if l.startswith('--- '): P.cut(); continue
        if l.startswith(('ИТОГ', 'СВЕРКА', 'ОШИБКА')): tail.append(l); continue
        if l.startswith('LAB '): P.feed(l.rstrip()); continue
        s = l.strip()
        if s.startswith('[репетиция]'):
            if 'нарочный отказ' in s or 'читались регистры' in s or 'команды PMU' in s or 'память теперь' in s or 'исполнение просит' in s: continue
            P.note(s)
        elif l.startswith('        ') and s: P.note(s, detail=True)
    if not P.ev or 'G5_FAULT' in p.stderr: sys.exit('репетиция не прошла:\n' + p.stdout[-1500:] + p.stderr[-1500:])
    return P, tail


def describe(i, e, kt, full):
    """строки о событии карты"""
    out = []; g = e['going']; d = e['done']
    head = f'--- {i + 1}: '
    if e['kind'] == 'rec':
        out.append(head + f'{e["name"]} — {KIND["rec"]}' + (f'; скрипт {e["us"]} мкс, ret {e["ret"]}, память после него {e["mhz"]} МГц' if e['us'] is not None else '')
                   + (f'; видеопамять стояла {e["stop_ns"] / 1000:.0f} мкс' if e['stop_ns'] is not None else ''))
    elif e['kind'] == 'there':
        out.append(head + f'запрос {e["asked"]} МГц — {KIND["there"]}' + (f' {e["why"].strip()}' if e['why'] and e['why'].strip() else ''))
    else:
        out.append(head + (f'запрос {e["asked"]} МГц: ' if e['asked'] else '') + f'{e["name"]} — {KIND.get(e["kind"], e["kind"])}'
                   + (('; это последний шаг маршрута' if g['last'] else '; дальше ещё шаг') if g else ''))
    for n in e['pre_note']: out.append('  перед этим: ' + n[:300])
    if e['kind'] in ('refused', 'error', 'dropped') and e['why']: out.append('  ' + e['why'][:700])
    if e['kind'] == 'refused' and e.get('rest'): out.append('  ' + e['rest'][:500])
    o0, o1 = e['once0'], e['once1']
    if o0:
        out.append(f'  разовая работа после включения ({"карта стоит как после VBIOS" if "VBIOS leaves" in o0["why"] else "не делалась с начала драйвера"}): записей {o0["n"]} — '
                   f'{o0["npat"]} записей шаблонов обучения ({"из таблиц VBIOS" if "VBIOS" in o0["src"] else "из постоянной таблицы"}) и {len(o0["w"])} других'
                   + (f'; пропущено ключом lab_mem_g5_const=0: {o0["left_out"]}' if o0['left_out'] else ''))
        for a, v, k, r in o0['w']:
            after = next((x[3] for x in (o1['w'] if o1 else []) if x[0] == a), None)
            out.append(f'    {a:06x}: было {r:08x}, пишем {v:08x} ({BOOTK.get(k, k)})' + ('' if after is None else f', после записи читается {after:08x}'
                       + ('' if not ((after ^ v) & ~OWN.get(a, 0)) else ' — НЕ ТО, ЧТО ЗАПИСАНО')))
        if o1 is None and e['kind'] != 'refused': out.append('    строки «разовая работа сделана» в журнале НЕТ')
        elif o1 and o1['bad']: out.append(f'    !!! регистров, которые не держат записанное: {o1["bad"]}')
    if g:
        out.append(f'  память перед шагом: {g["cur_khz"]} кГц, {"PLL" if g["cur_on"] == "PLL" else "делитель"}; цель шага {g["tgt"]} МГц, '
                   f'{"PLL" if g["tgt_on"] == "PLL" else "делитель"}; поля напряжения — уровня {g["vsrc"]} МГц; разделы {g["parts"]}')
        out.append(f'  записи хоста до скрипта: {len(g["plan"])} (оставшихся от записанного шага {g["left"]}): {wtext(g["plan"])}'[:900])
        if e['pre'] is not None:
            if not same_writes(e['pre'], g['plan']): out.append('  !!! сделанные записи до скрипта НЕ ТЕ, что объявлены строкой перед ними: ' + wtext(e['pre'])[:700])
            ch = [f'{a:06x}: {b:08x} -> {v:08x}' for a, b, v in e['pre'] if (b ^ v) & ~OWN.get(a, 0)]
            out.append(f'    из них изменили регистр {len(ch)}' + (': ' + '; '.join(ch) if ch else ''))
    if d:
        out.append(f'  скрипт: посчитан до записей {g["pred"] if g else "?"} слов; собран заново после записей — '
                   + ('тот же' if d['rebuilt'] == 'the same token for token' else 'тот же с точностью до показаний железа' if 'hardware sets itself' in d['rebuilt'] else d['rebuilt'])
                   + f'; исполнен {d["words"]} слов (команд PMU около {d["memx"]})' + ('; напечатан целиком' if e['dump'] else ''))
        ch = [f'{a:06x}: {b:08x} -> {v:08x}' for a, b, v in (e['post'] or []) if (b ^ v) & ~OWN.get(a, 0)]
        out.append(f'  записи хоста после скрипта: {len(e["post"] or [])}; изменили регистр {len(ch)}' + (': ' + '; '.join(ch) if ch else ''))
        out.append(f'  частота памяти после шага: {d["khz"]} кГц, {"PLL" if d["on"] == "PLL" else "делитель"}; запрошено {d["asked"]} МГц — '
                   + ('нужен ещё шаг' if d['more'] else 'на месте'))
    for w in e['warn']: out.append('  !!! ' + w[:500])
    for x in e['tok'][:6]: out.append('    ' + x[:300])
    if e['kind'] != 'rec':
        if e['us'] is not None:
            tm = f'  сам скрипт {e["us"]} мкс, ret {e["ret"]}, память после него {e["mhz"]} МГц'
            if e['stop_ns'] is not None: tm += f'; видеопамять стояла {e["stop_ns"] / 1000:.0f} мкс (ожидание кадра на выходе {e["head"]})'
            if kt and e.get('t_going') is not None and e['t_exec'] is not None:
                tm += f'; от строки перед первой записью до запуска скрипта {(e["t_exec"] - e["us"] / 1e6 - e["t_going"]) * 1e6:.0f} мкс'
            out.append(tm)
        elif e['kind'] in ('gen', 'started', 'error'): out.append('  строки драйвера о выполнении скрипта в журнале НЕТ')
    if full:
        for l in e['lines']: out.append('    | ' + l[:1000])
    return out


def compare(c, r):
    """шаг генератора на карте против того же шага репетиции -> (отличия, пояснение о показаниях железа, что известно о словах)"""
    diff = []; hwn = None; how = ''
    cg, rg, cd, rd = c['going'], r['going'], c['done'], r['done']
    if c['asked'] != r['asked']: diff.append(f'запрошенный уровень: карта {c["asked"]}, репетиция {r["asked"]}')
    if cg and rg:
        for k, t in (('cur_khz', 'частота перед шагом'), ('cur_on', 'источник перед шагом'), ('tgt', 'цель шага'), ('last', 'последний ли шаг маршрута'),
                     ('vsrc', 'уровень полей напряжения'), ('parts', 'разделы'), ('left', 'записей, оставшихся от записанного шага'), ('pred', 'слов в посчитанном скрипте')):
            if cg[k] != rg[k]: diff.append(f'{t}: карта {cg[k]}, репетиция {rg[k]}')
        if not same_writes(cg['plan'], rg['plan']): diff.append('записи до скрипта: карта ' + wtext(cg['plan']) + ' | репетиция ' + wtext(rg['plan']))
    elif bool(cg) != bool(rg): diff.append('строка перед записями есть только с одной стороны')
    co, ro = c['once0'], r['once0']
    if bool(co) != bool(ro): diff.append('разовая работа после включения: ' + ('на карте сделана, в репетиции нет' if co else 'в репетиции сделана, на карте нет'))
    elif co:
        if (co['n'], co['npat'], co['left_out']) != (ro['n'], ro['npat'], ro['left_out']): diff.append(f'разовая работа: записей на карте {co["n"]} (шаблонов {co["npat"]}), в репетиции {ro["n"]} (шаблонов {ro["npat"]})')
        if [(a, v) for a, v, _, _ in co['w']] != [(a, v) for a, v, _, _ in ro['w']]:
            diff.append('разовая работа, записи кроме шаблонов: карта ' + ' '.join(f'{a:06x}={v:08x}' for a, v, _, _ in co['w']) + ' | репетиция ' + ' '.join(f'{a:06x}={v:08x}' for a, v, _, _ in ro['w']))
    if cd and rd:
        if not same_writes(c['post'], r['post']): diff.append('записи после скрипта: карта ' + wtext(c['post'] or []) + ' | репетиция ' + wtext(r['post'] or []))
        if cd['words'] != rd['words']: diff.append(f'слов в исполненном скрипте: карта {cd["words"]}, репетиция {rd["words"]}')
        if (cd['khz'], cd['on'], cd['more']) != (rd['khz'], rd['on'], rd['more']): diff.append(f'после шага: карта {cd["khz"]} кГц ({cd["on"]}), репетиция {rd["khz"]} кГц ({rd["on"]})')
        if c['dump'] and r['dump']:
            kind, text = script_diff(c['dump'], r['dump'])
            if kind == 'diff': diff.append('скрипт напечатан целиком с обеих сторон: ' + text)
            elif kind == 'hw': hwn = text; how = 'шаги те же (напечатан целиком с обеих сторон)'
            else: how = 'слова те же (напечатан целиком с обеих сторон)'
        else: how = 'по числу слов (целиком напечатан не с обеих сторон: модуль печатает скрипт один раз, при первом появлении)'
    return diff, hwn, how


def hms(sec):
    sec = int(round(sec)); h, m = divmod(sec // 60, 60)
    return (f'{h} ч {m} мин' if h else f'{m} мин {sec % 60} с' if m else f'{sec} с')


def lst(x, limit=40):
    """номера событий: все, если их немного, иначе число и первые"""
    if not x: return '—'
    if len(x) <= limit: return ' '.join(map(str, x))
    return f'всего {len(x)}, первые: {" ".join(map(str, x[:12]))} …'


def rng(v, unit=''):
    """наименьшее / срединное / наибольшее"""
    if not v: return '—'
    f = (lambda x: f'{x:.0f}')
    return f'{f(min(v))}/{f(statistics.median(v))}/{f(max(v))}{unit}'


def summary(ev, gov, verd, kt, clock, did_reh):
    """сводка долгого прогона: отрезки, таблица видов шага, регулятор, самые долгие скрипты и остановки"""
    out = []
    segs = [[0, 0]]
    for i in range(1, len(ev)):
        a, b = ev[i - 1]['t0'], ev[i]['t0']
        if kt and a is not None and b is not None and b - a > 1800: segs.append([i, i])
        segs[-1][1] = i
    for n, (lo, hi) in enumerate(segs):
        part = ev[lo:hi + 1]
        t0 = part[0]['t0']; t1 = part[-1]['t_exec'] or part[-1]['t0']
        when = ''
        if kt and t0 is not None and t1 is not None:
            when = f', {t0:.0f}–{t1:.0f} с от загрузки' + (f' ({clock(t0)}–{clock(t1)})' if clock else '') + f', {hms(t1 - t0)}'
        kinds = {}
        for e in part: kinds[e['kind']] = kinds.get(e['kind'], 0) + 1
        out.append(f'=== отрезок {n + 1} из {len(segs)}: события {lo + 1}–{hi + 1}{when}: ' + '; '.join(f'{KIND.get(k, k)} — {v}' for k, v in kinds.items()))
        gen = [e for e in part if e['kind'] == 'gen']
        if not gen: continue
        names = []
        for e in gen:
            if e['name'] not in names: names.append(e['name'])
        out.append('  вид шага: шагов; с включённым выходом на экран / без него; слов в скрипте; скрипт, мкс (наим./средин./наиб.); '
                   'видеопамять стояла, мкс — с экраном | без; записей хоста до/после; против репетиции; скрипт есть у NVIDIA на этой плате')
        for nm in names:
            g = [e for e in gen if e['name'] == nm]
            on = [e for e in g if e['head'] is not None and e['head'] >= 0]; off = [e for e in g if e['head'] is not None and e['head'] < 0]
            words = sorted({e['done']['words'] for e in g})
            pre = sorted({len(e['pre']) for e in g if e['pre'] is not None}); post = sorted({len(e['post']) for e in g if e['post'] is not None})
            v = [verd.get(id(e)) for e in g]
            same = sum(1 for x in v if x and x[0]); diff = sum(1 for x in v if x and not x[0]); none = sum(1 for x in v if x is None)
            own = sum(1 for x in v if x and x[2] == 'own'); no = sum(1 for x in v if x and x[2] == 'no'); unk = sum(1 for x in v if x and x[2] == 'unk')
            reh = (f'то же {same}' + (f', ОТЛИЧАЕТСЯ {diff}' if diff else '') + (f', не сверено {none}' if none else '')) if did_reh else 'не сверялось'
            nv = (f'да {own}' if own else '') + (f'{", " if own else ""}нет {no}' if no else '') + (f'{", " if own or no else ""}не установлено {unk}' if unk else '') if did_reh else '—'
            out.append(f'  {nm}: {len(g)}; {len(on)} / {len(off)}' + (f' (без строки об ожидании кадра {len(g) - len(on) - len(off)})' if len(on) + len(off) != len(g) else '')
                       + f'; {" ".join(map(str, words))}; {rng([e["us"] for e in g if e["us"] is not None])}; '
                       + f'{rng([e["stop_ns"] / 1000 for e in on if e["stop_ns"] is not None])} | {rng([e["stop_ns"] / 1000 for e in off if e["stop_ns"] is not None])}; '
                       + f'{" ".join(map(str, pre)) or "?"}/{" ".join(map(str, post)) or "?"}; {reh}; {nv or "—"}')
        rb = {}
        for e in gen:
            r = e['done']['rebuilt']; k = 'тот же' if r == 'the same token for token' else 'тот же с точностью до показаний железа' if 'hardware sets itself' in r else r
            rb[k] = rb.get(k, 0) + 1
        bad_ret = [ev.index(e) + 1 for e in gen if e['ret'] not in (0, None)]; no_exec = [ev.index(e) + 1 for e in gen if e['us'] is None]
        out.append('  скрипт, собранный после записей хоста, против посчитанного до них: ' + '; '.join(f'{k} — {v}' for k, v in rb.items())
                   + f'; скриптов с ret не 0: {len(bad_ret)}' + (f' (события {lst(bad_ret)})' if bad_ret else '')
                   + f'; шагов без строки о выполнении скрипта: {len(no_exec)}; шагов с предупреждениями: {sum(1 for e in gen if e["warn"])}'
                   + f'; разовая работа после включения в этом отрезке: {sum(1 for e in gen if e["once0"])}')
        # маршруты: запрос уровня, на который ушло больше одного шага
        two = sum(1 for e in gen if e['done']['more'])
        if two: out.append(f'  шагов, после которых маршрут шёл дальше (запрос уровня в два шага): {two}')
        top = sorted([e for e in gen if e['us'] is not None], key=lambda e: -e['us'])[:3]
        out.append('  самые долгие скрипты: ' + '; '.join(f'событие {ev.index(e) + 1} ({e["name"]}{", " + clock(e["t_exec"]) if clock and e["t_exec"] else ""}) {e["us"]} мкс' for e in top))
        top = sorted([e for e in gen if e['stop_ns'] is not None], key=lambda e: -e['stop_ns'])[:3]
        out.append('  самые долгие остановки видеопамяти: ' + '; '.join(
            f'событие {ev.index(e) + 1} ({e["name"]}, выход {e["head"]}{", " + clock(e["t_exec"]) if clock and e["t_exec"] else ""}) {e["stop_ns"] / 1000:.0f} мкс' for e in top))
        if kt:
            lat = [(e['t_exec'] - e['us'] / 1e6 - e['t_going']) * 1e6 for e in gen if e.get('t_going') is not None and e['t_exec'] is not None and e['us'] is not None]
            if lat: out.append(f'  от строки перед первой записью хоста до запуска скрипта, мкс (наим./средин./наиб.): {rng(lat)}')
    if gov:
        by = {}
        for g in gov: by[(g['to'], g['why'])] = by.get((g['to'], g['why']), 0) + 1
        bad = [g for g in gov if g['ret'] != 0 or g['now'] != g['to']]
        # события памяти, вызванные решением: строка решения идёт сразу после них (маршрут — доли секунды). По меткам ядра
        # событие относится к решению, если началось не раньше чем за 5 с до его строки; без меток ядра — по порядку строк
        per = {}; prev = 0; mine = 0
        for g in gov:
            part = ev[prev:g['nev']]
            if kt and g['t'] is not None: part = [e for e in part if e['t0'] is not None and g['t'] - e['t0'] < 5]
            per[len(part)] = per.get(len(part), 0) + 1; mine += len(part); prev = g['nev']
        out.append(f'=== решения регулятора драйвера за весь журнал: {len(gov)}: ' + '; '.join(f'-> {k[0]} ({k[1]}) ×{v}' for k, v in sorted(by.items(), key=lambda x: -x[1]))
                   + f'; не выполнено (ret не 0 или уровень после решения не тот): {len(bad)}'
                   + '; событий памяти на одно решение: ' + ', '.join(f'{k} — ×{v}' for k, v in sorted(per.items())))
        for g in bad[:6]:
            out.append(f'    НЕ ВЫПОЛНЕНО: -> {g["to"]} ({g["why"]}), ret {g["ret"]}, уровень после {g["now"]}' + (f', {clock(g["t"])}' if clock and g['t'] else ''))
        if mine < len(ev): out.append(f'    событий памяти не от решений регулятора (уровень просили иначе, или строки решения в журнале ещё нет): {len(ev) - mine}')
    return out


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    board = 'gf114'
    if '--board' in sys.argv: board = sys.argv[sys.argv.index('--board') + 1]; a.remove(board)
    if len(a) != 1 or board not in TABLE: print('вызов: g5auto-read.py КАТАЛОГ_ИЛИ_ФАЙЛ [--board ПЛАТА] [--no-rehearsal] [--full] [--events]'); return 2
    path = a[0]; full = '--full' in sys.argv
    boot = None
    if os.path.isdir(path):
        sm = os.path.join(path, 'summary.txt')
        if os.path.exists(sm):
            m = re.search(r'загрузка (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)', open(sm, encoding='utf-8', errors='replace').read())
            if m: boot = datetime.datetime.strptime(m.group(1), '%Y-%m-%d %H:%M:%S')
        k = os.path.join(path, 'journal-ktime.txt'); path = k if os.path.exists(k) and os.path.getsize(k) else os.path.join(path, 'journal.txt')
    raw = open(path, encoding='utf-8', errors='replace').read().splitlines()
    kt = bool(raw) and sum(1 for l in raw[:50] if KT.match(l)) > len(raw[:50]) // 2
    clock = (lambda t: (boot + datetime.timedelta(seconds=t)).strftime('%H:%M:%S')) if (boot and kt) else None
    print(f'=== журнал: {os.path.basename(path)}; метки времени — ' + ('время ядра' if kt else 'время приёма строки журналом (интервалы не считаются)'))
    P = Parser(); other = []; mesa = {}
    for l in raw:
        i = l.find('LAB ')
        if i < 0:
            if 'class 9097 mthd 0804' in l:
                m = re.search(r'\[[0-9a-f]+ ([^\[\]]+)\[\d+\]\]', l); k = m.group(1) if m else '?'; mesa[k] = mesa.get(k, 0) + 1
            if re.search(r'Xid|FAULT|TRAP|DATA_ERROR|SCHED_ERROR|fifo: fault|killed|failed to idle', l) and 'MMIO read of' not in l and 'class 9097 mthd 0804' not in l: other.append(l)
            continue
        P.feed(l[i:].rstrip(), ktime(l))
    for l in P.load[:1]: print('  ' + l[:330])
    for r, (b, v, k) in P.probe.items():
        print(f'  после включения {r:06x} держит {b:08x}; драйвер NVIDIA перед первым скриптом пишет {v:08x} ({BOOTK.get(k.split(":")[0], k)})' + ('' if b != v else ' — уже так'))
    ev = P.ev
    if not ev: print('событий памяти с генератором в журнале нет'); return 1
    brief = len(ev) > 40 and '--events' not in sys.argv and not full
    cnt = {}
    for e in ev: cnt[e['kind']] = cnt.get(e['kind'], 0) + 1
    auto = [i for i, e in enumerate(ev) if e['kind'] != 'rec']
    first = auto[0] if auto else len(ev); last = auto[-1] if auto else -1
    print(f'=== событий памяти с загрузки: {len(ev)}: ' + '; '.join(f'{KIND.get(k, k)} — {v}' for k, v in cnt.items())
          + f'; записанных шагов до первого вызова генератора {first}, после последнего {len(ev) - 1 - last if auto else 0}')
    if brief:
        print('    (событий больше 40: по одному печатаются только те, что не являются доведённым до конца шагом генератора, и шаги с предупреждениями; все — с ключом --events)')
        recs = {}
        for i, e in enumerate(ev):
            if e['kind'] == 'rec': recs.setdefault(e['name'], []).append(i + 1)
        for nm, where in recs.items(): print(f'--- записанный шаг «{nm}»: {len(where)} раз, события {lst(where)}')
    for i, e in enumerate(ev):
        if brief and (e['kind'] == 'rec' or (e['kind'] == 'gen' and not e['warn'] and e['ret'] in (0, None) and e['us'] is not None
                                           and not (e['once1'] and e['once1']['bad']))): continue
        for l in describe(i, e, kt, full): print(l)
    if other:
        print(f'=== строк ошибок ядра в журнале: {len(other)}; первые:')
        for l in other[:6]: print('  ' + l[-200:])
    verd = {}; did_reh = False
    if not ('--no-rehearsal' in sys.argv or not auto):
        did_reh = True
        # ---- репетиция: те же записанные шаги и те же запросы уровня, в том же порядке. Записанные шаги повторяются в
        # режиме 2 на своём месте (до прогона и между вызовами генератора); после последнего вызова генератора — не нужны
        names = step_names(board); tokens = []; mode = None; nrec0 = 0
        c0 = next((e['once0']['left_out'] for e in ev if e['once0']), 0)
        open_req = False; stop_at = None; cg = []
        for i in range(0, last + 1):
            e = ev[i]
            if e['kind'] == 'rec':
                if e['name'] not in names:
                    if i < first: sys.exit(f'шага «{e["name"]}» нет в таблице {TABLE[board]}')
                    stop_at = i; break
                if mode != 2: tokens.append('m2'); mode = 2
                tokens.append(str(names.index(e['name']))); open_req = False
                if i < first: nrec0 += 1
                continue
            if e['asked'] is None or e['kind'] in ('refused', 'error', 'dropped', 'started'):
                stop_at = i; break
            if mode != 4: tokens.append('m4'); tokens.append('c0' if c0 else 'c1'); mode = 4
            if not open_req: tokens.append(f'L{e["asked"]}')
            open_req = bool(e['kind'] == 'gen' and e['done'] and e['done']['more'])
            cg.append(e)
        step1 = nrec0 + 1
        # что карта держала в регистрах разовой работы: при загрузке модуля (строки модуля) и перед первым шагом генератора
        # (его строка о разовой работе; после записанных шагов регулятора это уже не значения после включения)
        pokes = [(r, b, 1) for r, (b, v, k) in P.probe.items()]
        o = next((e['once0'] for e in cg if e['once0']), None)
        if o is not None and next((e for e in cg if e['going'] or e['once0']), None)['once0'] is o:
            pokes += [(a, r, step1) for a, v, k, r in o['w']]
        extra = []; rg = []; tail = []
        if cg:
            R, tail = rehearsal(board, tokens, pokes)
            rg = [e for e in R.ev if e['kind'] != 'rec']
            c1 = next((e for e in cg if e['kind'] in ('gen', 'started', 'error') and e['reads']), None)
            r1 = next((e for e in rg if e['kind'] in ('gen', 'started', 'error') and e['reads']), None)
            if c1 is not None and r1 is not None and cg.index(c1) == rg.index(r1) == next((k for k, e in enumerate(cg) if e['going']), -1):
                real, hw = reads_diff(c1['reads'], r1['reads'])
                extra = [(r, cv, step1) for r, cv, rv in real]
                if extra:
                    print('=== при сборке первого скрипта карта прочла в регистрах не то, что держит «карта из записи» (сверх показаний железа):')
                    for r, cv, rv in real: print(f'    {r:06x}: карта {cv:08x}, запись NVIDIA {rv:08x}')
                    R, tail = rehearsal(board, tokens, pokes + extra)
                    rg = [e for e in R.ev if e['kind'] != 'rec']
        nreq = sum(1 for x in tokens if x.startswith('L')); nrecs = sum(1 for x in tokens if x.isdigit())
        print('=== репетиция с теми же запросами: ' + (f'STEPS="{" ".join(tokens)}"' if not brief else
              f'запросов уровня {nreq}, записанных шагов на своих местах {nrecs}, смен режима {sum(1 for x in tokens if x in ("m2", "m4"))}; начало STEPS="{" ".join(tokens[:14])} …"')
              + '; в «карту из записи» перед первым шагом подставлены значения карты: '
              + (' '.join(f'{r:06x}={v:08x}' for r, v in dict((r, v) for r, v, _ in pokes + extra).items()) or '—'))
        nsame = 0; ngen = 0; nv_yes = []; nv_no = []; nv_unk = []; nhw = []; broke = None
        for k, c in enumerate(cg):
            i = ev.index(c)
            if k >= len(rg): broke = broke or f'событие {i + 1}: в репетиции событий меньше'; break
            r = rg[k]
            ck = 'gen' if c['kind'] in ('gen',) else c['kind']; rk = r['kind']
            if ck != rk or c['name'] != r['name']:
                broke = f'событие {i + 1}: на карте «{c["name"]}» — {KIND.get(ck, ck)}, в репетиции «{r["name"]}» — {KIND.get(rk, rk)}'
                if r['kind'] == 'refused' and r['why']: broke += f' ({r["why"][:200]})'
                break
            if c['kind'] != 'gen': continue
            ngen += 1
            diff, hwn, how = compare(c, r)
            nvn = [n for n in r['notes'] if 'исполняемый генератором' in n]
            if diff:
                print(f'--- {i + 1}: {c["name"]} — против репетиции ОТЛИЧАЕТСЯ')
                for d in diff: print('    ' + d[:1100])
                nv_unk.append(i + 1); verd[id(c)] = (False, False, 'unk')
                for n in nvn: print('    ' + n[:420])
            else:
                nsame += 1
                nv = 'own' if any('собственный скрипт NVIDIA' in n for n in nvn) else 'no' if any('ТАКОГО НЕТ' in n for n in nvn) else 'unk'
                verd[id(c)] = (True, bool(hwn), nv)
                if hwn: nhw.append(i + 1)
                (nv_yes if nv == 'own' else nv_no if nv == 'no' else nv_unk).append(i + 1)
                if not brief:
                    print(f'--- {i + 1}: {c["name"]} — против репетиции то же: запрос, цель, разовая работа, записи до и после скрипта, число слов, частота; скрипт: {how}')
                    if hwn: print(('    отличаются только биты, которые ведёт само железо (репетиция его не изображает): ' + hwn)[:900])
                    for n in nvn: print('    ' + n[:420])
                elif hwn: print((f'--- {i + 1}: {c["name"]} — то же; в напечатанном целиком скрипте отличаются только биты, которые ведёт само железо: ' + hwn)[:900])
        if broke: print('=== сверка с репетицией ОСТАНОВЛЕНА: ' + broke + ' — дальше порядок событий другой')
        if stop_at is not None:
            e = ev[stop_at]
            print(f'    (на карте событие {stop_at + 1} — {KIND.get(e["kind"], e["kind"])} «{e["name"]}»: репетиция такого не повторяет, сверка идёт до него; '
                  f'событий генератора после него: {sum(1 for x in ev[stop_at + 1:] if x["kind"] != "rec")})')
        print(f'=== против репетиции: шагов генератора с тем же результатом {nsame} из {ngen} сверенных (всего на карте доведено до конца {cnt.get("gen", 0)})'
              + (f'; из них отличаются от репетиции только показаниями железа в скрипте: {len(nhw)} (события {lst(nhw)})' if nhw else ''))
        print(f'    исполненный на карте скрипт — собственный скрипт драйвера NVIDIA на этой плате (по репетиции): события {lst(nv_yes) if not brief else lst(nv_yes, 0) if len(nv_yes) > 40 else lst(nv_yes)}')
        print(f'    у NVIDIA на этой плате такого скрипта нет (ближайший назван у события): события {lst(nv_no)}')
        if nv_unk: print(f'    не установлено (карта и репетиция разошлись или репетиция молчит): события {lst(nv_unk)}')
        if brief:      # какой именно скрипт NVIDIA не знает: по одному примеру на вид шага
            seen = set()
            for k, c in enumerate(cg):
                v = verd.get(id(c))
                if v and v[2] == 'no' and c['name'] not in seen and k < len(rg):
                    seen.add(c['name'])
                    for n in [n for n in rg[k]['notes'] if 'исполняемый генератором' in n][:1]: print(f'    пример, событие {ev.index(c) + 1} ({c["name"]}): ' + n[:420])
        for l in tail: print('    репетиция: ' + l[:420])
    if len(ev) > 16 or P.gov:
        if mesa: print('=== известная строка Mesa (gr: DATA_ERROR, class 9097 mthd 0804) по программам: ' + '; '.join(f'{k} ×{v}' for k, v in sorted(mesa.items(), key=lambda x: -x[1])))
        for l in summary(ev, P.gov, verd, kt, clock, did_reh): print(l)
    return 0


if __name__ == '__main__':
    sys.exit(main())
