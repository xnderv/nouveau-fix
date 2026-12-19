#!/usr/bin/env python3
# НЕЗАВИСИМАЯ СВЕРКА ШАГОВ, ИСПОЛНЕННЫХ ПО НАШИМ ПРАВИЛАМ, С ЭТАЛОНОМ (09.12.2026).
# Репетиция (lab/memgen-gddr5-gluetest.sh, ключ lab_mem_g5 = 3) исполняет шаги памяти текстом драйвера: связка
# (lab/memgen-gddr5-glue.c) делает записи хоста, отдаёт собранный скрипт толкователю, делает записи после скрипта.
# Ядро генератора на C сверено с эталоном стендом (lab/memgen-gddr5-ctest.sh) — по одному вызову на случай. Здесь
# сверяется другое: ПОРЯДОК, в котором связка ведёт шаг на «карте» (что записано в регистры до скрипта, от какого
# состояния собран скрипт, что записано после), — с тем, как тот же шаг от того же состояния регистров ведёт эталон
# (lab/memgen-gddr5.py, transition: записи «до» → скрипт от состояния после них → записи «после» от состояния после
# скрипта). Эталон здесь считает сам, с нуля: от связки берутся только состояние регистров перед шагом и после
# скрипта и то, для чего шаг (цель, уровень напряжения, ожидание кадра — прочитано из записанного скрипта).
# Вход — след репетиции (его пишет lab/memgen-gddr5-gluetest.c в файл G5_TRACE), образ VBIOS платы и её ремешок.
#   python3 -I lab/memgen-gddr5-fullcheck.py СЛЕД ОБРАЗ_VBIOS РЕМЕШОК [--detail]
# По каждому шагу, исполненному по нашим правилам, проверяется:
#   1) записи хоста, оставшиеся от записанного шага перед ним (их связка делает первыми), — это записи «после» эталона
#      от состояния после скрипта того шага;
#   2) записи хоста перед скриптом — записи «до» эталона от состояния после (1);
#   3) слова скрипта, ушедшие толкователю, — скрипт эталона от состояния после (2), слово в слово;
#   4) записи хоста после скрипта — записи «после» эталона от состояния «карты» после скрипта.
# У шага, оставленного записанным, проверяется, что записи связки в регистры (сделала и взяла назад) в сумме ничего
# не изменили. Код возврата 1 — есть расхождение. Ничего не меняет; железо не трогает.
# 09.12, ключ lab_mem_g5 = 4 («всё делает генератор»): шаг задан запросом уровня, и связка решает больше — значит, и
# сверяется больше. По каждому вызову подготовки шага эталон сам, от состояния регистров перед ним, выводит:
#   а) нужна ли разовая работа после включения (не сделана с начала драйвера, или карта сама это показывает: запись
#      «по правилу» ещё меняла бы регистр) и можно ли её делать сейчас (только пока память на делителе), и её записи
#      (host_boot; при ключе lab_mem_g5_const = 0 — без двух непонятых постоянных);
#   б) маршрут — цель очередного шага. Правила записаны здесь отдельно от текста на C (функция route): с PLL вниз —
#      сначала на верхний уровень делителя; вверх на PLL — одним скриптом, если не надо менять напряжение питания
#      памяти (это говорит пробная сборка эталона: её замечание «смена напряжения … в скрипте с участием PLL»), иначе
#      сначала на верхний уровень делителя; между уровнями делителя — одним скриптом; на месте — шага нет;
#   в) задание шага: поля напряжения — верхнего уровня, ожидание кадра, обвязка по заголовку rammap;
#   г) дальше как у шага по нашим правилам: записи до скрипта, скрипт слово в слово, записи после него, и что
#      исполнение просит ещё шаг ровно тогда, когда цель шага — не запрошенный уровень.
import sys, os, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    sp = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m


def own(reg):
    """биты, которые железо выставляет само (как lab_g5_own в связке): показания PLL, считанные уровни линий GPIO"""
    if reg in (0x132000, 0x10fe20): return 0x00030000
    if 0x00e100 <= reg < 0x00e300: return 0x44444444
    return 0


class Card:
    """«карта из записи», как её ведёт репетиция (nvkm_rd32 и wr32 в lab/memgen-gddr5-gluetest.c): общий адрес 0x10fXXX
    и адреса разделов 0x11pXXX — одни и те же регистры"""
    def __init__(self, raw, parts):
        self.r = dict(raw); self.parts = parts

    def get(self, reg):
        r = self.r
        if reg in r: return r[reg]
        if 0x110000 <= reg < 0x120000 and (0x10f000 | (reg & 0xfff)) in r: return r[0x10f000 | (reg & 0xfff)]
        if 0x10f000 <= reg < 0x120000:
            for p in self.parts:
                a = 0x110000 + p * 0x1000 + (reg & 0xfff)
                if a in r: return r[a]
        return 0

    def put(self, reg, val):
        r = self.r; r[reg] = val & 0xffffffff
        if 0x10f000 <= reg < 0x110000:
            for p in self.parts: r[0x110000 + p * 0x1000 + (reg & 0xfff)] = val & 0xffffffff
        elif 0x110000 <= reg < 0x120000:
            c = 0x10f000 | (reg & 0xfff)
            if c in r and r[c] != val: del r[c]

    def flat(self, extra=()):
        """состояние словарём для эталона: каждый регистр контроллера памяти, известный хоть под одним адресом, — под
        всеми адресами (общим и всех активных разделов), со значением, какое по этому адресу отдала бы «карта»"""
        out = dict(self.r)
        for off in {a & 0xfff for a in self.r if 0x10f000 <= a < 0x120000}:
            for a in [0x10f000 | off] + [0x110000 + p * 0x1000 + off for p in self.parts]: out[a] = self.get(a)
        for a in extra: out.setdefault(a, self.get(a))
        return out


def read_trace(path):
    steps = []; cur = None; parts = 0; L = open(path, encoding='utf-8').read().splitlines(); i = 0
    def state(n):
        nonlocal i
        d = {}
        for k in range(n):
            a, v = L[i + 1 + k].split(); d[int(a, 16)] = int(v, 16)
        i += n; return d
    def writes(n):
        nonlocal i
        w = []
        for k in range(n):
            p = L[i + 1 + k].split(); assert p[0] == 'w', L[i + 1 + k]; w.append((int(p[1], 16), int(p[2], 16)))
        i += n; return w
    while i < len(L):
        p = L[i].split()
        if p[0] == 'parts': parts = int(p[1], 16)
        elif p[0] == 'step':
            cur = dict(n=int(p[1]), name=L[i].split(' ', 2)[2], ran=None, full=False, auto=False, calc_w=[], prog_w=[], calc=None, prog=None,
                       level=int(p[3]) if p[2] == 'level' else None)
            steps.append(cur)
        elif p[0] == 'pend': cur['pend'] = int(p[1])
        elif p[0] == 'once': cur['once0'] = int(p[1]); cur['const'] = int(p[2])
        elif p[0] == 'auto': cur['armed'] = p[1] == '1'; cur['want'] = int(p[2]); cur['once_made'] = int(p[3]); cur['nbw'] = int(p[4])
        elif p[0] == 'mode': cur['mode'] = int(p[1])
        elif p[0] == 'state0': cur['state0'] = state(int(p[1]))
        elif p[0] == 'state1': cur['state1'] = state(int(p[1]))
        elif p[0] == 'calc':
            cur['calc'] = int(p[1]); cur['full'] = p[2] == '1'; cur['auto'] = p[2] == '2'; cur['fleft'] = int(p[3]); cur['calc_w'] = writes(int(p[4]))
        elif p[0] == 'ran': cur['ran'] = p[1] != '0'; cur['live'] = len(p) > 2 and p[2] == '1'
        elif p[0] == 'in':
            cur['in'] = dict(tgt=int(p[1]), vsrc=int(p[2]) or None, wrap=None if p[3] == '0' else (int(p[4], 16) or False),
                             gen2=None if p[5] == '-1' else bool(int(p[5])), disp=[None, 'on', 'vblank'][int(p[6])],
                             parts=[k for k in range(16) if int(p[7], 16) >> k & 1])
        elif p[0] == 'scr': cur['scr'] = [int(x, 16) for x in p[2:]]; assert len(cur['scr']) == int(p[1])
        elif p[0] == 'prog': cur['prog'] = int(p[1]); cur['prog_w'] = writes(int(p[2]))
        i += 1
    return parts, steps


def same_writes(a, b):
    return len(a) == len(b) and all(x[0] == y[0] and not (x[1] ^ y[1]) & ~own(x[0]) & 0xffffffff for x, y in zip(a, b))


def show(w):
    if len(w) > 24: return ' '.join(f'{a:06x}={v & 0xffffffff:08x}' for a, v in w[:8]) + f' … (всего {len(w)})'
    return ' '.join(f'{a:06x}={v & 0xffffffff:08x}' for a, v in w) or '—'


ONCE_REGS = (0x10f440, 0x10f160, 0x10f050, 0x137360, 0x132000, 0x10f968, 0x10f96c, 0x10f920, 0x10f924, 0x10f918, 0x10f91c)
def once_reg(r): return ((0x10f000 | (r & 0xfff)) if 0x110000 <= r < 0x120000 else r) in ONCE_REGS


VOLT_NOTE = 'смена напряжения питания памяти в скрипте с участием PLL'


def build(G, B, card, tgt, parts, disp, vsrc, wrap, gen2):
    """переход эталона от состояния «карты»: (записи до, токены, записи после в уме, замечания)"""
    extra = set()
    for _ in range(8):
        st = card.flat(extra); cur_real, cur_pll = G.mem_now(B, st)
        pre, toks, post_mind, notes, miss = G.transition(B, st, cur_real, tgt, parts, disp, vsrc, wrap, gen2)
        if not set(miss) - extra: break
        extra |= set(miss)
    return pre, toks, post_mind, notes


def levels_of(B):
    """уровни памяти из таблицы VBIOS, для которых есть запись rammap: (все, верхний, верхний на делителе)"""
    lv = sorted({f for f in B.vb.mem.values() if f and B.entry(f)})
    div = [f for f in lv if not B.want_pll(f)]
    return lv, (max(lv) if lv else None), (max(div) if div else None)


def route(G, B, card, parts, want):
    """наш маршрут, записанный независимо от текста на C: цель очередного шага к уровню want от состояния «карты».
    Возвращает (цель, почему); цель None — память уже на месте; исключение ValueError — маршрута нет."""
    lv, top, dtop = levels_of(B)
    if want not in lv: raise ValueError('запрошенной частоты нет среди уровней VBIOS')
    cur_real, cur_pll = G.mem_now(B, card.flat())
    cur = G.snap(lv, cur_real) if cur_real else None
    if cur is None: raise ValueError('память идёт на частоте, которой нет среди уровней VBIOS')
    if cur == want and cur_pll == B.want_pll(want): return None, 'память уже на месте'
    for f in (cur, want):
        B.level(f)
        for k in {B.kinds.get(p, 0) for p in parts} - {0}:
            B.kind_level(f, k)
    B.voltage_nibble(top)
    if B.want_pll(want):
        if cur_pll: raise ValueError('PLL → PLL')
        notes = build(G, B, card, want, parts, 'vblank', top, None, None)[3]
        if any(VOLT_NOTE in str(n) for n in notes):
            if dtop is None: raise ValueError('надо менять напряжение, а уровня на делителе нет')
            return dtop, 'вверх на PLL, но напряжение питания памяти надо менять — сначала верхний уровень делителя'
        return want, 'вверх на PLL одним скриптом'
    if cur_pll: return dtop, 'с PLL вниз — сначала верхний уровень делителя'
    return want, 'между уровнями делителя — одним скриптом'


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]; detail = '--detail' in sys.argv
    if len(a) != 3: print(__doc__ or 'вызов: memgen-gddr5-fullcheck.py СЛЕД ОБРАЗ_VBIOS РЕМЕШОК [--detail]'); return 2
    G = load('memgen-gddr5'); B = G.Board(a[1], int(a[2]))
    pmask, steps = read_trace(a[0]); parts = [k for k in range(16) if pmask >> k & 1]
    nfull = bad = nrec_touched = 0; owed = None      # owed — исполненный записанный шаг, записи «после» которого ещё не сделаны
    nauto = nthere = nrefused = nonce = 0; lv, top, dtop = levels_of(B)
    for s in steps:
        if s['auto'] or (s['level'] is not None and s.get('mode') == 4 and s['calc'] == 0 and not s.get('armed')):
            # ---- lab_mem_g5 = 4: шаг генератора, или «память уже на месте»
            errs = []; card = Card(s['state0'], parts); want = s['level']
            st0 = card.flat(); cur_real, cur_pll = G.mem_now(B, st0)
            boot = G.host_boot(B, card.get); rule = any(k == 'правило' for _, _, k, _ in boot)
            if not s['auto']:
                nthere += 1
                try: t, why = route(G, B, card, parts, want)
                except ValueError as e: t, why = -1, str(e)
                if t is not None: errs.append(f'связка шага не взвела («память на месте»), а по эталону шаг нужен: цель {t} ({why})')
                if s['calc_w']: errs.append(f'шага нет, а записи в регистры сделаны: {show(s["calc_w"])}')
                if errs:
                    bad += 1; print(f'шаг {s["n"]} «{s["name"]}»: РАСХОЖДЕНИЕ С ЭТАЛОНОМ')
                    for e in errs: print('    ' + e[:1500])
                elif detail: print(f'шаг {s["n"]} «{s["name"]}»: память уже на месте — как у эталона')
                continue
            nauto += 1; P = s['in']
            if P['parts'] != parts: errs.append(f'разделы шага {P["parts"]} — не те, что у «карты» {parts}')
            if s.get('want') != want: errs.append(f'связка поняла запрос как {s.get("want")} МГц, а просили {want}')
            # а) должок записанного шага перед этим; он снят, если карта сама показывает состояние после включения
            want_left = []
            if owed is not None and not rule:
                c1 = Card(owed['state1'], parts)
                for k in range(len(G.host_post(B, c1.get, owed['in']['tgt'], owed['in']['gen2']))):
                    r, v = G.host_post(B, c1.get, owed['in']['tgt'], owed['in']['gen2'])[k]; c1.put(r, v); want_left.append((r, v))
                want_left = [(r, (v & ~own(r)) | (card.get(r) & own(r))) for r, v in want_left]
            # б) разовая работа после включения
            due = (not s.get('once0')) or rule; once_now = due and not cur_pll
            want_boot = [(a, v) for a, v, k, _ in boot if not (k == 'постоянная' and not s.get('const'))] if once_now else []
            fl = s['fleft']; nb = s.get('nbw', 0)
            got_left = s['calc_w'][:fl]; got_boot = s['calc_w'][fl:fl + nb]; got_pre = s['calc_w'][fl + nb:]
            if once_now: nonce += 1
            if bool(s.get('once_made')) != once_now:
                errs.append('разовая работа после включения: связка ' + ('сделала' if s.get('once_made') else 'не делала') + ', по эталону '
                            + ('нужна и можно' if once_now else ('нужна, но память на PLL — откладывается' if due else 'не нужна')))
            if not same_writes(got_boot, want_boot):
                d = [(i, x, y) for i, (x, y) in enumerate(zip(got_boot, want_boot)) if x[0] != y[0] or (x[1] ^ y[1]) & ~own(x[0])]
                errs.append(f'записи разовой работы: связка {len(got_boot)}, эталон {len(want_boot)}; первое расхождение: '
                            + (f'№ {d[0][0]}: связка {d[0][1][0]:06x}={d[0][1][1]:08x}, эталон {d[0][2][0]:06x}={d[0][2][1]:08x}' if d else 'в длине'))
            if not same_writes(got_left, want_left):
                errs.append(f'записи, оставшиеся от записанного шага: связка {show(got_left)}; эталон {show(want_left)}')
            for r, v in got_left: card.put(r, v)
            for r, v in want_boot: card.put(r, v)
            # в) маршрут и задание
            try: t, why = route(G, B, card, parts, want)
            except ValueError as e: t, why = -1, str(e)
            if t != P['tgt']: errs.append(f'маршрут: связка ведёт шаг к {P["tgt"]} МГц, эталон — к {t} ({why})')
            if P['vsrc'] != top: errs.append(f'поля напряжения: связка берёт уровень {P["vsrc"]}, по правилу — верхний ({top})')
            if P['disp'] != 'vblank': errs.append(f'ожидание кадра: связка — {P["disp"]}, по правилу — всегда')
            if P['wrap'] is not None or P['gen2'] is not None: errs.append('обвязка или поколение чипа заданы связкой, а должны выводиться из VBIOS и регистров')
            # г) переход эталона от состояния после (а) и (б)
            pre, toks, post_mind, notes = build(G, B, card, P['tgt'], P['parts'], P['disp'], P['vsrc'], P['wrap'], P['gen2'])
            words = G.pack(toks)
            if not same_writes(got_pre, pre): errs.append(f'записи перед скриптом: связка {show(got_pre)}; эталон {show(pre)}')
            got = s.get('scr', [])
            if [w & 0xffffffff for w in words] != got:
                d = [(i, x, y) for i, (x, y) in enumerate(zip(got, words)) if x != (y & 0xffffffff)]
                errs.append(f'скрипт: связка отдала {len(got)} слов, эталон {len(words)}; разных слов на тех же местах {len(d)}'
                            + ''.join(f'; слово {i}: связка {x:08x}, эталон {y & 0xffffffff:08x}' for i, x, y in d[:6]))
            if notes: errs.append('эталон собрал скрипт с замечаниями: ' + '; '.join(str(n) for n in notes))
            post = []
            if 'state1' in s:
                c1 = Card(s['state1'], parts)
                for k in range(len(G.host_post(B, c1.get, P['tgt'], P['gen2']))):
                    r, v = G.host_post(B, c1.get, P['tgt'], P['gen2'])[k]; c1.put(r, v); post.append((r, v))
                more = 1 if P['tgt'] != want else 0
                if s['prog'] is not None and s['prog'] >= 0:
                    if not same_writes(s['prog_w'], post): errs.append(f'записи после скрипта: связка {show(s["prog_w"])}; эталон {show(post)}')
                    if s['prog'] != more: errs.append(f'исполнение вернуло {s["prog"]}, а по маршруту ' + ('нужен ещё шаг' if more else 'это последний шаг'))
                    if not same_writes(post, post_mind):
                        errs.append(f'записи после скрипта от состояния «карты» {show(post)} — не те, что эталон вывел в уме {show(post_mind)}'
                                    ' (толкователь исполнил скрипт иначе, чем его читает эталон)')
                elif s['prog'] is not None and s['prog_w']:
                    errs.append(f'шаг завершился ошибкой {s["prog"]}, а записи после скрипта сделаны: {show(s["prog_w"])}')
            if errs:
                bad += 1; print(f'шаг {s["n"]} «{s["name"]}»: РАСХОЖДЕНИЕ С ЭТАЛОНОМ')
                for e in errs: print('    ' + e[:1500])
            elif detail:
                print(f'шаг {s["n"]} «{s["name"]}»: {"разовая работа " + str(len(got_boot)) + " записей; " if got_boot else ""}цель шага {P["tgt"]} МГц ({why}); '
                      f'записей до скрипта {len(got_pre)} (оставшихся {fl}), скрипт {len(got)} слов, записей после {len(s["prog_w"])}'
                      + (f' (шаг завершился ошибкой {s["prog"]})' if s['prog'] and s['prog'] < 0 else '') + ' — как у эталона')
            if s['ran'] is not None: owed = None
            continue
        if not s['full']:
            if s['level'] is not None and s.get('mode') == 4:
                if s['calc'] < 0: nrefused += 1
                if s.get('armed'):
                    bad += 1; print(f'шаг {s["n"]}: режим 4 запустил записанный сценарий')
            # шаг оставлен записанным: записи связки при подготовке шага (сделала и взяла назад) в сумме ничего не меняют
            if s['calc_w']:
                nrec_touched += 1; c = Card(s['state0'], parts); before = {r: c.get(r) for r, _ in s['calc_w']}
                for r, v in s['calc_w']: c.put(r, v)
                # разовая работа после включения (lab_mem_g5 = 4), если сделана в этом вызове, назад не берётся
                left = [r for r in before if (c.get(r) ^ before[r]) & ~own(r) and not (s.get('once_made') and once_reg(r))]
                if left:
                    bad += 1; print(f'шаг {s["n"]} «{s["name"]}»: оставлен записанным, а записи связки не взяты назад: '
                                    + ' '.join(f'{r:06x}' for r in left))
                elif detail: print(f'шаг {s["n"]} «{s["name"]}»: оставлен записанным; записей связки {len(s["calc_w"])}, в сумме ничего не изменили')
            if s['ran'] is not None: owed = s if s.get('live') else None      # шаг исполнен: должок прежнего шага снят, появился свой
            continue
        nfull += 1; P = s['in']; errs = []; card = Card(s['state0'], parts)
        if P['parts'] != parts: errs.append(f'разделы шага {P["parts"]} — не те, что у «карты» {parts}')
        # 1) записи, оставшиеся от записанного шага перед этим
        want_left = []
        if bool(s.get('pend')) != (owed is not None):
            errs.append('пометка связки «от записанного шага остались несделанные записи» — ' + ('стоит' if s.get('pend') else 'не стоит')
                        + ', а по ходу шагов ' + ('таких записей нет' if owed is None else f'они остались от шага {owed["n"]}'))
        if owed is not None:
            c1 = Card(owed['state1'], parts)
            for k in range(len(G.host_post(B, c1.get, owed['in']['tgt'], owed['in']['gen2']))):
                r, v = G.host_post(B, c1.get, owed['in']['tgt'], owed['in']['gen2'])[k]; c1.put(r, v); want_left.append((r, v))
            want_left = [(r, (v & ~own(r)) | (card.get(r) & own(r))) for r, v in want_left]
        got_left = s['calc_w'][:s['fleft']]; got_pre = s['calc_w'][s['fleft']:]
        if not same_writes(got_left, want_left):
            errs.append(f'записи, оставшиеся от записанного шага: связка {show(got_left)}; эталон {show(want_left)}')
        for r, v in got_left: card.put(r, v)
        # 2) и 3) переход эталона от состояния после (1): записи «до», скрипт, записи «после» (в уме)
        extra = set()
        for _ in range(8):
            st = card.flat(extra); cur_real, cur_pll = G.mem_now(B, st)
            pre, toks, post_mind, notes, miss = G.transition(B, st, cur_real, P['tgt'], P['parts'], P['disp'], P['vsrc'], P['wrap'], P['gen2'])
            if not set(miss) - extra: break
            extra |= set(miss)
        words = G.pack(toks)
        if not same_writes(got_pre, pre): errs.append(f'записи перед скриптом: связка {show(got_pre)}; эталон {show(pre)}')
        got = s.get('scr', [])
        if [w & 0xffffffff for w in words] != got:
            d = [(i, x, y) for i, (x, y) in enumerate(zip(got, words)) if x != (y & 0xffffffff)]
            errs.append(f'скрипт: связка отдала {len(got)} слов, эталон {len(words)}; разных слов на тех же местах {len(d)}'
                        + ''.join(f'; слово {i}: связка {x:08x}, эталон {y & 0xffffffff:08x}' for i, x, y in d[:6]))
        if notes: errs.append('эталон собрал скрипт с замечаниями: ' + '; '.join(str(n) for n in notes))
        # 4) записи после скрипта — от состояния «карты» после скрипта
        post = []
        if 'state1' in s:
            c1 = Card(s['state1'], parts)
            for k in range(len(G.host_post(B, c1.get, P['tgt'], P['gen2']))):
                r, v = G.host_post(B, c1.get, P['tgt'], P['gen2'])[k]; c1.put(r, v); post.append((r, v))
            if s['prog'] == 0 and not same_writes(s['prog_w'], post):
                errs.append(f'записи после скрипта: связка {show(s["prog_w"])}; эталон {show(post)}')
            if s['prog'] != 0 and s['prog_w']:
                errs.append(f'шаг завершился ошибкой {s["prog"]}, а записи после скрипта сделаны: {show(s["prog_w"])}')
            if s['prog'] == 0 and not same_writes(post, post_mind):
                errs.append(f'записи после скрипта от состояния «карты» {show(post)} — не те, что эталон вывел в уме {show(post_mind)}'
                            ' (толкователь исполнил скрипт иначе, чем его читает эталон)')
        if errs:
            bad += 1; print(f'шаг {s["n"]} «{s["name"]}»: РАСХОЖДЕНИЕ С ЭТАЛОНОМ')
            for e in errs: print('    ' + e[:1500])
        elif detail:
            print(f'шаг {s["n"]} «{s["name"]}»: записей до скрипта {len(s["calc_w"])} (оставшихся {s["fleft"]}), скрипт {len(got)} слов, '
                  f'записей после {len(s["prog_w"])}' + (f' (шаг завершился ошибкой {s["prog"]})' if s['prog'] else '') + ' — как у эталона')
        if s['ran'] is not None: owed = None      # шаг по нашим правилам исполнен: свои записи «после» он делает сам
    if nauto or nthere or nrefused:
        print(f'СВЕРКА С ЭТАЛОНОМ на Python («всё делает генератор»): шагов генератора {nauto} (с разовой работой после включения: {nonce}), '
              f'запросов «память уже на месте» {nthere}, вызовов с отказом генератора {nrefused}; шагов по нашим правилам {nfull}; '
              f'всего с расхождением {bad}; шагов, оставленных записанными после записей связки, {nrec_touched}' + ('' if not bad else ' — ЕСТЬ РАСХОЖДЕНИЯ'))
        return 1 if bad else 0
    print(f'СВЕРКА С ЭТАЛОНОМ на Python: шагов по нашим правилам {nfull}, из них с расхождением {bad if nfull else 0}; '
          f'шагов, оставленных записанными после записей связки, {nrec_touched}' + ('' if not bad else ' — ЕСТЬ РАСХОЖДЕНИЯ'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
