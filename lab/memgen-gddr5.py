#!/usr/bin/env python3
# ГЕНЕРАТОР СКРИПТОВ ПАМЯТИ GDDR5 ДЛЯ FERMI ИЗ VBIOS (08.12.2026, первая проба). Собирает скрипт смены частоты памяти
# без записи NVIDIA на этой плате: порядок шагов — правилами (не копией скелета одной платы), значения — из таблиц VBIOS
# платы и текущего состояния регистров. Проверка — сравнение слово в слово со скриптами драйвера NVIDIA 390 в записях
# (кеш контекста lab/db-gddr5-ctx.py: скрипт + состояние регистров в момент пуска).
#
# Механизмы — те же, что нашлись на DDR3 (lab/memgen-ddr3.py), проверены здесь на GDDR5:
#   1) «запись, только если значение меняется» — для большинства регистров; часть пишется всегда (список в коде);
#   2) «строб»: записи в блоки настроек контактов копятся; перед записью в регистры такта, в 0x100xxx, в линии GPIO и перед
#      ожиданием по регистрам разделов скрипт пишет 0 в регистр строба (адрес — от числа активных разделов) и ждёт
#      столько единиц, сколько записей накопилось (операция 0x3a); единицу задаёт операция 0x39 — 25 периодов такта памяти;
#   3) общий адрес 0x10fXXX — это все разделы 0x11pXXX сразу: сравнение «меняется ли» идёт по разделам.
# Каждое место, где смысл не понят и значение просто повторяется, помечено в коде словом НЕПОНЯТО.
# Только чтение файлов.
#   python3 -I lab/memgen-gddr5.py check [МЕТКА ...] [--detail] [--old]   — сверка со скриптами записей (по умолчанию —
#        все записи нового драйвера в кеше); --old — и записи старого драйвера (сравнение значений по регистрам)
#   python3 -I lab/memgen-gddr5.py hostcheck [МЕТКА ...] [--old]          — сверка записей хоста до и после скрипта
#   python3 -I lab/memgen-gddr5.py hostseq [МЕТКА ...] [--detail]         — сверка ПОРЯДКА записей хоста между скриптами:
#        наши записи должны быть подпоследовательностью записей NVIDIA, а её лишние — ничего не менять
#   python3 -I lab/memgen-gddr5.py bootcheck [МЕТКА ...] [--detail]       — сверка части «до первого скрипта»: разовые
#        записи хоста, шаблоны тренировки и состояние прихода (нужен кеш lab/db-gddr5-boot.py)
#   python3 -I lab/memgen-gddr5.py chaincheck [МЕТКА ...] [--detail]      — сверка цепочкой: состояние от скрипта к
#        скрипту ведётся самими правилами (скрипт → записи «после» → записи «до»), от него собирается следующий скрипт
#   python3 -I lab/memgen-gddr5.py cases ФАЙЛ [--synth] [МЕТКА ...]       — случаи для стенда ядра на C
#        (lab/memgen-gddr5-ctest.sh): плата глазами генератора, состояние регистров, ожидаемые записи и слова скрипта
#   python3 -I lab/memgen-gddr5.py boards КАТАЛОГ_ВЫВОДА КАТАЛОГ_ОБРАЗОВ ...  — платы по всем образам VBIOS для сверки
#        разбора VBIOS на C
#   python3 -I lab/memgen-gddr5.py stress КАТАЛОГ_ВЫВОДА [МЕТКА ...]       — «трясучка»: образы VBIOS плат записей с
#        испорченными наугад байтами таблиц и случаи по ним (STRESS_N — образов на плату, STRESS_SEED — зерно)
import sys, os, json, importlib.util, hashlib, collections, difflib, math, struct
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get('MEMSURVEY') or os.path.expanduser('~/Home/nouveau-archive/mem-survey')
DB = os.environ.get('TRACEDB') or os.path.expanduser('~/Home/nouveau-archive/nouveau_vbios_trace')
CHIP = {'nvc0': 'GF100', 'nvc1': 'GF108', 'nvc3': 'GF106', 'nvc4': 'GF104', 'nvc8': 'GF110', 'nvce': 'GF114', 'nvcf': 'GF116'}
def load(name):
    sp = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py')); m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m); return m
mg = load('memgen2')
lo, hi = (lambda x: x & 0xf), (lambda x: x >> 4)
PART0, PART1 = 0x110000, 0x120000      # регистры разделов памяти: 0x110000 + номер раздела * 0x1000
A = 'A'      # писать всегда
C = 'C'      # писать, если значение меняется (по текущему состоянию с учётом уже сделанных записей скрипта)
O = 'O'      # писать, если значение отличается от состояния ДО скрипта (собственные записи скрипта не учитываются)


# ---------------------------------------------------------------- плата: VBIOS и то, что читается из железа
class Board:
    def __init__(self, rom, raw_strap=None, idx=None, chip='?', lab='?', *, gddr5=True):
        self.lab = lab; self.chip = chip; self.rom = rom
        self.raw = raw_strap
        self.vb = vb = mg.Vbios(rom, idx, raw_strap=raw_strap, gddr5=gddr5)
        bios = vb.rom
        self.idx = vb.strap
        if vb.rom.r8(vb.timing) != 0x10 or vb.th < 4:
            raise ValueError('invalid TIMING header')
        self.bid = hashlib.sha256(vb.b).hexdigest()[:8] + f'/{self.idx}/{vb.init_col}/{raw_strap}'
        self.lv = {}
        for f in sorted(set(vb.mem.values())):
            try: T, R, M = vb.tables(f)
            except ValueError: continue
            self.lv[f] = dict(f=f, T=T, R=R, M=M)
        self.flags = self._flags(); self.pll = self._plltab(); self.gpio = self._gpio(); self.cfgs = self._allcfg()
        self.kinds, self.sets = self._memkinds(bios, raw_strap)
        # запись таблицы типов памяти для набора платы (BIT 'M' версии 2, указатель по смещению 3). Публично описаны
        # только тип памяти, ремешок и номер набора (апстрим, bios/M0203.c). По данным корпуса: старший полубайт
        # байта 1 — код производителя чипов (1 — Samsung, 3 — Elpida, 6 — Hynix: те же коды, что в открытых
        # заголовках NVIDIA, ctrl2080fb.h, MEMORYINFO_VENDOR_ID), байт 2 — ёмкость чипа (0x20 и 0x30 — у пар «тот же
        # ремешок, память вдвое больше»), байт 4 — вид памяти при смешанной набивке. Байт 3 не описан нигде.
        self.mtype = self._mtype(bios, raw_strap)
        # НЕПОНЯТО, ПРАВИЛО ПО ОДНОЙ ПЛАТЕ: бит 3 байта 3 этой записи. В корпусе (2499 вариантов) он стоит у четырёх,
        # все — с кодом производителя 6; в записях такая плата одна (1c2d), и только у неё тренировка на уровне PLL
        # идёт в два приёма с переключением битов 10–11 регистра режима MR7 (см. generate). Таблицы уровней у 1c2d и
        # у платы без этого бита (db77) совпадают байт в байт, так что причина — не в них.
        self.split_train = bool(self.mtype and len(self.mtype) > 3 and self.mtype[3] & 0x08)
        # заголовок таблицы rammap. Имена двух его полей — из открытого кода NVIDIA для GP106 (nvgpu, include/nvgpu/bios.h,
        # struct vbios_memory_clock_header_1x; там таблица версии 0x11, у Fermi — 0x10, места полей те же):
        #   байт 7 — fbvdd_settle_time, время установления напряжения питания памяти, мкс: столько скрипт ждёт после
        #            смены линии питания памяти (у всех плат записей 64, у 1c2d — 70, и в её скриптах пауза 70 мкс);
        #   байты 8–11 — cfg_pwrd_val: значение регистра 0x10f824 на время смены напряжения. Поле есть только у
        #            заголовка длиной 16 байт; где оно ненулевое (в записях: платы GF114 — 0x7e76, у 1c2d — 0x7e55),
        #            драйвер 390 окружает смену напряжения «обвязкой», где нулевое (GF104, GF110, GF116) — нет.
        hdr = vb.b[vb.rammap:vb.rammap + vb.rh]
        self.settle = hdr[7] if len(hdr) > 7 and hdr[7] else None
        self.pwrd = int.from_bytes(hdr[8:12], 'little') if len(hdr) >= 12 else None
        # семейство «большого» контроллера памяти (GF100/GF110 в записях): отличается набором шагов. Признак берётся из VBIOS,
        # не из названия чипа: бит 3 байта 8 записи rammap у уровней на делителе (по корпусу VBIOS он стоит у всех
        # вариантов этих двух чипов и ни у одного другого). НЕПОНЯТО: причинная связь не доказана — это наблюдение.
        self.big = False
        for f in sorted(set(vb.mem.values())):
            # This flag belongs to RAMMAP, independent of the TIMING reference.
            L = next((row for row in self.cfgs if self.span(row)[0] <= f <= self.span(row)[1]), None)
            if L is None: continue
            if not f and self.flags.get(f) not in (1, 2):
                raise ValueError('a level of 0 MHz without a clock source flag')
            if not self.want_pll(f) and L['M'][8] & 0x08:
                self.big = True
                break

    def _memkinds(self, rom, raw_strap):
        """смешанная память: на плате могут стоять чипы двух видов (у GTX 550 Ti — как правило: один раздел 512 МБ и два
        по 256). VBIOS описывает это двумя таблицами блока BIT 'M' версии 2:
          - таблица сведений о разделах (указатель по смещению 13; заголовок: версия 0x10, длина заголовка, длина записи,
            число записей): запись i — раздел i, младший полубайт её первого байта — вид памяти раздела (0 — основной);
          - таблица типов памяти: у ремешка платы несколько записей GDDR5; байт 4 записи — вид памяти, младший полубайт
            байта 1 — номер набора таблиц ramcfg для этого вида.
        Формат таблицы разделов выведен из данных (корпус: 760 образов, порядок записей везде совпадает с номером раздела),
        публичного описания её полей нет. Возвращает ({раздел: вид}, {вид: набор})."""
        kinds, sets = {}, {0: self.idx}
        if raw_strap is None or 'M' not in rom.ent: return kinds, sets
        r8, r16, r32 = rom.r8, rom.r16, rom.r32; ver, ln, off = rom.ent['M']; o = rom.A(off)
        try:
            if ver == 2 and ln >= 5 and r16(o + 3):
                t = rom.A(r16(o + 3)); th, tl, tc = r8(t + 1), r8(t + 2), r8(t + 3)
                if r8(t) == 0x10 and tl >= 5:
                    for i in range(tc):
                        e = t + th + i * tl
                        if (r8(e) & 0x0f) == 3 and (r8(e) >> 4) == raw_strap and r8(e + 4): sets.setdefault(r8(e + 4), r8(e + 1) & 0x0f)
            if ver == 2 and ln >= 17 and r32(o + 13):
                q = rom.A(r32(o + 13)); qh, ql, qc = r8(q + 1), r8(q + 2), r8(q + 3)
                if r8(q) == 0x10 and qh >= 4 and ql and qc <= 16:
                    for i in range(qc): kinds[i] = r8(q + qh + i * ql) & 0x0f
        except (IndexError, struct.error):
            pass
        return kinds, sets

    def _mtype(self, rom, raw_strap):
        """запись таблицы типов памяти для ремешка платы и её набора (bytes) или None"""
        if 'M' not in rom.ent: return None
        r8, r16 = rom.r8, rom.r16; ver, ln, off = rom.ent['M']; o = rom.A(off)
        try:
            if ver == 2 and ln >= 5 and r16(o + 3):
                t = rom.A(r16(o + 3)); th, tl, tc = r8(t + 1), r8(t + 2), r8(t + 3)
                if r8(t) == 0x10:
                    ents = [bytes(r8(t + th + i * tl + k) for k in range(tl)) for i in range(tc)]
                    ents = [e for e in ents if (e[0] & 0x0f) == 3 and (e[1] & 0x0f) == self.idx]
                    for e in ents:
                        if raw_strap is not None and (e[0] >> 4) == raw_strap: return e
                    return ents[0] if ents else None
        except (IndexError, struct.error):
            pass
        return None

    def kind_level(self, mhz, kind):
        """уровень из набора таблиц вида памяти kind (None — набора для такого вида в VBIOS нет)"""
        if kind not in self.sets:
            raise ValueError(f'active memory kind {kind} has no RAMCFG set')
        T, R, M = self.vb.tables(mhz, self.sets[kind])
        return dict(f=mhz, T=bytes(T), R=bytes(R), M=bytes(M))

    def _gpio(self):
        """линии GPIO памяти из таблицы DCB: функция 0x2e — опорное напряжение, 0x18 — напряжение питания памяти.
        Возвращает {функция: (регистр, сдвиг, log0, log1)}; раскладка регистров — как у NV50 (8 линий на регистр)"""
        b = open(self.rom, 'rb').read(); r8 = lambda o: b[o]; base = self.vb.rom.base       # начало образа x86 в файле
        r16 = lambda o: struct.unpack_from('<H', b, o)[0]; r32 = lambda o: struct.unpack_from('<I', b, o)[0]; out = {}
        try:
            dcb = base + r16(base + 0x36); gp = r16(dcb + 0x0a) if r8(dcb + 1) >= 0x0c else 0
            if not gp: return out
            gp += base
            gver, ghdr, gcnt, glen = r8(gp), r8(gp + 1), r8(gp + 2), r8(gp + 3)
            for e in range(gcnt):
                d = gp + ghdr + e * glen
                if gver < 0x41:
                    info = r32(d); line, func, l0, l1 = info & 0x1f, (info >> 8) & 0xff, (info >> 27) & 3, (info >> 29) & 3
                else:
                    info, i1 = r32(d), r8(d + 4); line, func, l0, l1 = info & 0x3f, (info >> 8) & 0xff, (i1 >> 4) & 3, (i1 >> 6) & 3
                if func in (0x18, 0x2e) and func not in out and line < 32:
                    out[func] = ((0x00e104, 0x00e108, 0x00e280, 0x00e284)[line >> 3], (line & 7) * 4, l0, l1)
        except (IndexError, struct.error):
            pass
        return out

    def vddq_out(self, mhz):
        """какой уровень на выходе линии питания памяти хочет VBIOS для уровня: бит 3 байта 4 ramcfg (1 — пониженное
        напряжение, состояние 0 линии). None — линии на плате нет"""
        if 0x18 not in self.gpio: return None
        reg, sh, l0, l1 = self.gpio[0x18]
        return (l0 if (self.entry(mhz) or self.level(mhz))['R'][4] & 8 else l1) & 1

    def _flags(self):
        """флаг источника такта памяти по уровням (биты 14–15 частоты в таблице уровней VBIOS): 1 — PLL, 2 — делитель"""
        vb = self.vb; r8, r16, r32 = vb.rom.r8, vb.rom.r16, vb.rom.r32
        perf = vb.rom.A(r32(vb.po)); hdr, ln, ssz, snr, cnt = (r8(perf + k) for k in (1, 2, 3, 4, 5)); out = {}
        for i in range(cnt):
            e = perf + hdr + i * (ln + snr * ssz)
            if r8(e) == 0xff: continue
            v = r16(e + ln + 5 * ssz); out[v & 0x3fff] = v >> 14
        return out

    def _plltab(self):
        """таблица PLL VBIOS (версия 0x40): запись типа 0x04 — PLL памяти, 0x0c — опорная PLL памяти. У записи две опорные
        частоты (слова +7 и +9)."""
        rom = self.vb.rom; r8, r16, r32 = rom.r8, rom.r16, rom.r32
        ver_c, ln, off = rom.ent['C']; off = rom.A(off)
        data = rom.A(r32(off) if ver_c == 2 else r16(off + 8))
        ver, hdr, ln, cnt = r8(data), r8(data + 1), r8(data + 2), r8(data + 3); out = {}
        d = data + hdr
        for _ in range(cnt):
            q = rom.A(r16(d + 1))
            out[r8(d)] = dict(reg=r32(d + 3), ref=[r16(d + 7) * 1000, r16(d + 9) * 1000] if ln >= 11 else [r16(d + 9) * 1000],
                              min_vco=r16(q) * 1000, max_vco=r16(q + 2) * 1000, min_in=r16(q + 4) * 1000, max_in=r16(q + 6) * 1000,
                              min_m=r8(q + 8), max_m=r8(q + 9), min_n=r8(q + 10), max_n=r8(q + 11), min_p=r8(q + 12), max_p=r8(q + 13))
            d += ln
        return out

    def _allcfg(self):
        """все записи таблицы rammap (для набора этой платы), включая пустую запись-заглушку «0–0 МГц», если она есть"""
        vb = self.vb; out = []
        for i in range(vb.rc):
            T, R, M = vb.row(i)
            out.append(dict(T=T, R=R, M=M))
        return out

    def varies(self, fn):
        """различается ли поле между записями rammap этой платы. Считаются ВСЕ записи таблицы, и пустая заглушка тоже —
        так же строит свои признаки «поле различается» апстрим для Kepler (ramgk104.c, ram->diff). В записях это видно на
        0x10f870: 0e29 — у трёх рабочих уровней значение одно (8), но есть заглушка с нулём, и регистр пишется; c84b и
        36c1 — заглушки нет, значение всюду 0, регистр не пишется."""
        return len({fn(L) for L in self.cfgs}) > 1

    @staticmethod
    def span(L):
        """диапазон частот записи rammap, МГц: (от, до)"""
        return L['M'][0] | L['M'][1] << 8, L['M'][2] | L['M'][3] << 8

    def entry(self, mhz):
        """запись таблицы rammap, в чей диапазон частот попадает mhz (заглушка «0–0» не в счёт); None — такой нет.
        У записи без доступных таймингов T равно None."""
        for L in self.cfgs:
            a, b = self.span(L)
            if b and a <= mhz <= b: return L
        return None

    @property
    def low(self):
        """запись самого нижнего диапазона частот"""
        return min((L for L in self.cfgs if self.span(L)[1]), key=lambda L: self.span(L)[0])

    def want_pll(self, mhz):
        f = self.flags.get(mhz, 0)
        if f == 1: return True
        if f == 2: return False
        return (3240 % mhz) != 0 or not 0 <= 3240 // mhz - 2 <= 63

    def level(self, mhz):
        if mhz in self.lv: return self.lv[mhz]
        T, R, M = self.vb.tables(mhz); return dict(f=mhz, T=bytes(T), R=bytes(R), M=bytes(M))

    def voltage_nibble(self, mhz):
        L = self.entry(mhz)
        if L is None: raise ValueError('no RAMMAP range for voltage source')
        if L['T'] is not None: return L['T'][24] & 7
        # GF110 has a voltage-only range without a PERF level or a timing.
        if L['R'][1] == 0xff and not any(f and self.entry(f) is L for f in self.vb.mem.values()):
            return 0
        raise mg.TimingError(f'{mhz} MHz, invalid voltage timing {L["R"][1]:#x}')

    def pll_calc(self, mhz):
        """коэффициенты опорной PLL и PLL памяти: перебор в пределах VBIOS, берётся наименьшая ошибка частоты (при равной
        ошибке — первый найденный). Вся арифметика точная, в целых и дробях: то же самое считает ядро на C
        (lab/memgen-gddr5-core.h), и ответы обязаны совпадать до бита.
        Возвращает (кГц — точная дробь, слово 0x10fe24 или None, слово 0x132004)."""
        mp = self.pll[0x04]; rp = self.pll.get(0x0c); want = mhz * 1000; refs = []
        if rp and rp['max_n'] > rp['min_n']:
            for n1 in range(rp['min_n'], rp['max_n'] + 1):
                for m1 in range(rp['min_m'], rp['max_m'] + 1):
                    f1 = rp['ref'][-1] * n1 // m1
                    if rp['min_vco'] <= f1 <= rp['max_vco']: refs.append((f1, 1 << 16 | n1 << 8 | m1))
        else:
            refs.append((mp['ref'][-1], None))
        best = None
        for ref, rc in refs:
            for P in range(mp['min_p'], mp['max_p'] + 1):
                vco = want * P
                if vco < mp['min_vco'] or vco > mp['max_vco']: continue
                for M in range(mp['min_m'], mp['max_m'] + 1):
                    if not mp['min_in'] * M <= ref <= mp['max_in'] * M: continue
                    N = (2 * vco * M + ref) // (2 * ref)
                    if N < mp['min_n'] or N > mp['max_n']: continue
                    got = Fraction(ref * N, M * P); err = abs(got - want)
                    if best is None or err < best[0]: best = (err, got, rc, P << 16 | N << 8 | M)
        if best is None: raise ValueError(f'PLL памяти: нет коэффициентов для {mhz} МГц')
        return best[1], best[2], best[3]


# ---------------------------------------------------------------- состояние регистров и сборка скрипта
class Gen:
    def __init__(self, st, parts, odd=()):
        self.st = dict(st); self.st0 = dict(st); self.parts = list(parts); self.out = []; self.pending = 0
        # разделы основного вида памяти: по ним читается общий регистр и решается «меняется ли» (у разделов другого вида
        # значения свои; NVIDIA на c13c читает как основной раздел 1, а раздел 0 — отдельно)
        self.main = [p for p in parts if p not in odd] or list(parts)
        self.miss = []; self.strobe = 0x13d834 + 0x40 * (len(parts) - 1) if parts else None

    def cur(self, reg):
        """текущее значение. Общий адрес 0x10fXXX и адреса разделов 0x11pXXX — одни и те же регистры: чего нет под одним
        адресом, берётся под другим (NVIDIA часть регистров читает именно по адресу раздела 0)"""
        if reg in self.st: return self.st[reg]
        if PART0 <= reg < PART1 and (0x10f000 | (reg & 0xfff)) in self.st: return self.st[0x10f000 | (reg & 0xfff)]
        if 0x10f000 <= reg < 0x110000:
            for p in self.main:
                a = PART0 + p * 0x1000 + (reg & 0xfff)
                if a in self.st: return self.st[a]
        self.miss.append(reg); return 0

    def _differs(self, st, reg, val):
        if PART0 <= reg < PART1:
            if reg in st: return st[reg] != val
            b = 0x10f000 | (reg & 0xfff)
            return st[b] != val if b in st else True
        if 0x10f000 <= reg < 0x110000:
            vals = [st[a] for a in [reg] + [PART0 + p * 0x1000 + (reg & 0xfff) for p in self.main] if a in st]
            return not vals or any(v != val for v in vals)
        return reg not in st or st[reg] != val

    def flush(self):
        if self.pending and self.strobe is not None:
            self.out.append(('W', self.strobe, 0)); self.out.append(('op', 0x3a, (self.pending,)))
        self.pending = 0

    @staticmethod
    def counted(reg):       # записи, которые копит счётчик строба
        return 0x10f600 <= reg < 0x10f900 or 0x10fb00 <= reg < 0x10fd00
    @staticmethod
    def flushes(reg):       # записи, перед которыми накопленное сбрасывается стробом
        return (0x137000 <= reg < 0x138000 or 0x132000 <= reg < 0x133000 or 0x100000 <= reg < 0x101000
                or PART0 <= reg < PART1 or 0x00e100 <= reg < 0x00e300 or reg == 0x61c140)

    def w(self, reg, val, mode=C):
        val &= 0xffffffff
        if mode == C and not self._differs(self.st, reg, val): return False
        if mode == O and not self._differs(self.st0, reg, val): return False
        if self.flushes(reg): self.flush()
        self.out.append(('W', reg, val)); self.st[reg] = val
        if 0x10f000 <= reg < 0x110000:
            for p in self.parts: self.st[PART0 + p * 0x1000 + (reg & 0xfff)] = val
        if self.counted(reg): self.pending += 1
        return True

    def op(self, code, *a): self.out.append(('op', code, tuple(a)))
    def wait(self, ns): self.op(0x2e, ns)
    def waitparts(self, zero=True):
        """ждать конца обучения: биты 0–3 регистра 0x974 каждого активного раздела = 0"""
        self.flush()
        if zero: self.op(0x00, 0)
        for p in self.parts:
            self.op(0x01, PART0 + 0x974 + p * 0x1000); self.op(0x15, 0xf, 0x7a120)


def crystal_khz(st):
    """частота кварца по ремешкам (регистр 0x101000, биты 22 и 6) — как определяет её апстрим"""
    s = st.get(0x101000)
    return None if s is None else {0: 13500, 0x40: 14318, 0x400000: 27000, 0x400040: 25000}[s & 0x00400040]

def clk_src(st, sel):
    """sel — значение регистра выбора источника такта (0x137300 — для делителя памяти, 0x137320 — для опоры PLL памяти).
    Бит 8 выбирает один из двух опорных генераторов (0x00e800 или 0x00e820), а с ним и байт поля делителя в регистре
    делителя: бит 8 = 1 — биты 13:8, иначе биты 5:0 (так же читает частоты апстрим, clk/gf100.c; в записях бит 8 = 0
    только у GF100). Частота генератора = кварц × N / M из его регистра коэффициентов; на выходе делителя — удвоенная
    частота генератора / (поле + 2). Возвращает (сдвиг поля, удвоенная частота генератора в кГц или None)."""
    pll = 0x00e820 if sel & 0x100 else 0x00e800; xt = crystal_khz(st); coef = st.get(pll + 4)
    f2 = Fraction(2 * xt * ((coef >> 8) & 0xff), coef & 0xff) if xt and coef and coef & 0xff and coef & 0xff00 else None
    return (8 if sel & 0x100 else 0), f2


def unit(mhz_real, down=False):
    """единица ожидания после строба: 25 периодов такта памяти, нс. В начале скрипта и после перехода на делитель —
    вверх до целого, после перехода на PLL — вниз (так во всех записях; почему округление разное — НЕПОНЯТО)."""
    x = Fraction(25000) / Fraction(mhz_real)
    return math.floor(x) if down else math.ceil(x)


def rnd(x):
    """округление до ближайшего целого, половина — вверх (точно, по дроби)"""
    return math.floor(Fraction(x) + Fraction(1, 2))


def t290(T): return T[9] << 24 | T[7] << 17 | T[5] << 8 | T[3]


def gen2_by_state(st):
    """признак второго поколения чипа по состоянию: три регистра 0x10076x после запуска VBIOS ненулевые. None — регистры
    не прочитаны (тогда признак не определён: «не прочитано» — не то же, что «ноль»)"""
    rs = [st[r] for r in (0x100760, 0x100764, 0x100768) if r in st]
    return None if not rs else any(rs)


def generate(B, st, cur_real, tgt, parts, display=True, vsrc=None, wrap=None, gen2=None):
    """скрипт перехода памяти на уровень tgt (МГц по VBIOS). st — состояние регистров сейчас; cur_real — текущая частота
    памяти, МГц (для единицы ожидания); parts — номера активных разделов памяти; display — состояние вывода на экран:
    'vblank' — есть включённый выход, память останавливают в гашении кадра; 'on' — блок вывода работает, но ждать гашения
    не нужно; None — блока вывода нет или он не запущен.
    vsrc — частота (МГц), по записи rammap которой в ЭТОМ скрипте ставятся напряжение питания памяти и поля, идущие
    вместе с ним (сила выходных каскадов); это не обязательно уровень: на промежуточном шаге драйвер NVIDIA берёт запись
    диапазона сразу над делителем (у 6e05 — запись 541–1700 МГц без тайминга, и поле из тайминга там 0); None —
    напряжение и эти поля не трогать. wrap — обвязка смены напряжения: None — по заголовку таблицы rammap (поле
    cfg_pwrd_val ненулевое — обвязка есть, и 0x10f824 на время смены получает это значение); число — обвязка с этим
    значением (для сверки со старыми драйверами: у плат с коротким заголовком, без поля, они брали 0x7e76); False —
    без обвязки. gen2 — второе поколение чипа (в записях GF110, GF114, GF116 — в VBIOS они названы
    GF110, GF104B, GF106B); None — определить по состоянию регистров 0x10076x.
    Возвращает (токены, замечания, регистры без состояния)."""
    L = B.level(tgt); T, R, M = L['T'], L['R'], L['M']; F = mg.formulas(tgt); notes = []
    # разделы с другим видом памяти и их уровень из второго набора таблиц
    odd = {}
    for p in parts:
        k = B.kinds.get(p, 0)
        if not k: continue
        L2 = B.kind_level(tgt, k)
        odd[p] = L2
        # в записях (одна плата, c13c) у второго набора отличались только CL (байт 2 тайминга) и байт 12 ramcfg, и отдельные
        # записи по разделу были для MR0, 0x10f294 и MR6. Остальные отличия — случай вне записей: о нём сказать
        used = [2, 4, 11, 13] + ([] if B.want_pll(tgt) else [5, 7] + ([6, 10] if M[13] & 2 else []))     # байты ramcfg на этом пути
        dT = [i for i in (0, 1, 3, 5, 7, 9, 12, 13, 14, 19, 20, 21, 22, 24) if T[i] != L2['T'][i]]
        dR = [i for i in used if i < len(R) and R[i] != L2['R'][i]] + ([3] if (R[3] ^ L2['R'][3]) & ~0x40 else [])
        dM = [i for i in (8, 13) if M[i] != L2['M'][i]]
        if dT or dR or dM:
            notes.append(f'ВНЕ ЗАПИСЕЙ: у раздела {p} (память вида {k}) таблицы отличаются ещё и в байтах тайминга {dT}, ramcfg {dR}, rammap {dM} — отдельных записей по разделу для них в записях не было, не делаются')
    g = Gen(st, parts, odd); cur, w = g.cur, g.w
    # Два признака семейства чипа, от которых зависит набор шагов. Оба — косвенные (НЕПОНЯТО: причинная связь не
    # доказана), оба берутся из железа/VBIOS, а не из названия чипа:
    #   B.big — «большой» контроллер памяти (в записях GF100 и GF110): бит 3 байта 8 записи rammap;
    #   gen2  — второе поколение (в записях GF110, GF114, GF116): три регистра 0x10076x после запуска VBIOS ненулевые
    #           (у GF100 нулевые; у GF104/106/108 драйвер NVIDIA их не читает — их значение в железе неизвестно).
    r76 = [reg for reg in (0x100760, 0x100764, 0x100768) if g.st.get(reg)]
    if gen2 is None:
        gen2 = gen2_by_state(g.st)
        if gen2 is None:
            gen2 = False; notes.append('ВНЕ ПРАВИЛ: поколение чипа не определено (регистры 0x10076x не прочитаны) — принято первое')
    def per_part(reg):
        """после общей записи — своё значение разделам с другим видом памяти (та же формула по второму набору таблиц),
        если оно отличается от того, что в разделе сейчас"""
        mask, fn = F[reg]; done = False
        for p, L2 in odd.items():
            a = PART0 + p * 0x1000 + (reg & 0xfff)
            done |= w(a, (cur(a) & ~mask) | (fn(L2['T'], L2['R'], L2['M']) & mask))
        return done
    b4 = bool(R[2] & 0x10)
    tgt_pll = B.want_pll(tgt); cur_pll = bool(cur(0x1373f0) & 2)
    def src(sel_reg):                # источник такта: (сдвиг поля делителя, удвоенная частота генератора, кГц)
        sh, f2 = clk_src(g.st, cur(sel_reg))
        if f2 is None:
            f2 = Fraction(3240000); notes.append(f'частота опорного генератора для {sel_reg:06x} не прочитана — принята 1620 МГц')
        return sh, f2
    def fv(reg, base=None):          # формула VBIOS по маске поверх текущего значения
        mask, fn = F[reg]; b = cur(reg) if base is None else base
        if reg == 0x10f300 and b == 0x00e00020:
            b, p0 = B.vb.init_mr0
            if b in (0, 0xffffffff) or p0 not in (0, b):
                raise ValueError('GDDR5: missing or conflicting VBIOS MR0 timing')
        return (b & ~mask) | (fn(T, R, M) & mask)
    # MR1 (0x10f330): биты 0–1 — сила выходов, 2–3 — согласование линий данных, 4–5 — согласование адресных линий.
    # Для адресных линий в байте 22 тайминга ДВА значения: биты 1:0 и биты 3:2. Второе берут платы, у которых в регистре
    # 0x10f200 стоит бит 22 (в записях — 5 плат обоих драйверов; у всех них на раздел приходится 4 чипа памяти вместо 2,
    # то есть адресная шина раздела нагружена двумя чипами, и каждому нужно вдвое более слабое согласование).
    # НЕПОНЯТО: что бит 22 значит именно «два чипа на адресной шине» — вывод по совпадению, не из документации.
    at = (T[22] >> 2) & 3 if cur(0x10f200) & 0x00400000 else T[22] & 3
    def mr1(): return (cur(0x10f330) & ~0x3f) | at << 4 | (T[14] & 3) << 2 | (T[14] & 0x30) >> 4
    ec = (0x10000 if tgt_pll else 0) | (0 if b4 else 0x20000) | (lo(R[0x0b]) * 0x101 if len(R) > 11 else cur(0x1373ec) & 0x0f0f)   # 0x1373ec цели
    # два правила, неразличимые по записям (на всех уровнях записей дают одно и то же): «уровень на PLL» и «бит 0 байта 14
    # тайминга (согласование линий данных 60 Ом)». Где они расходятся — случай вне записей, генератор об этом говорит.
    odt = bool(T[14] & 1)            # согласование линий данных 60 Ом
    if tgt_pll != odt:
        notes.append('ВНЕ ЗАПИСЕЙ: уровень на PLL без согласования 60 Ом или на делителе с ним — порядок записи линии опорного напряжения и 0x10f298 не проверены')
    if T[19]:
        notes.append('ВНЕ ЗАПИСЕЙ: в тайминге задана задержка записи (байт 19) — в записях она всюду 0 и берётся из регистров')

    # ---- напряжение питания памяти и поля, идущие с ним
    vd = B.gpio.get(0x18); dv = None
    if vsrc is not None:
        gnib = B.voltage_nibble(vsrc); g604 = B.entry(vsrc)['R'][4] & 3
        if vd:
            reg, sh, l0, l1 = vd; out = B.vddq_out(vsrc); nv = (cur(reg) & ~(1 << sh)) | out << sh
            if nv != cur(reg): dv = (reg, nv)
    else:
        g604, gnib = (cur(0x10f604) >> 8) & 3, (cur(0x10f614) >> 28) & 7
    if dv and (cur_pll or tgt_pll):
        notes.append('ВНЕ ЗАПИСЕЙ: смена напряжения питания памяти в скрипте с участием PLL (NVIDIA делает её только между уровнями на делителе)'); dv = None
    if wrap is None:
        wrap = B.pwrd or False
        if dv and B.pwrd is None:
            notes.append('ВНЕ ЗАПИСЕЙ нового драйвера: в заголовке rammap нет поля cfg_pwrd_val (заголовок короткий) — смена напряжения собрана без обвязки; старые драйверы на такой плате делали её со значением 0x7e76')
    if dv and B.settle is None:
        notes.append('ВНЕ ЗАПИСЕЙ: в заголовке rammap нет времени установления напряжения питания памяти — взято 64 мкс, как у всех плат записей')
    # ---- линия опорного напряжения (функция 0x2e): состояние 1 — когда у цели согласование линий данных 60 Ом (бит 0
    # байта 14 тайминга), иначе 0; состояние 1 ставится до смены частоты, состояние 0 — после. У GT215 в апстриме порядок
    # тот же, а условие шире — «согласование включено» (timing_10_ODT не 0); на Fermi оно не подходит: у GF110 на 324 МГц
    # согласование 120 Ом (поле = 2), а линия в состоянии 0. В записях «60 Ом» всюду совпадает с «цель на PLL» — случая,
    # где эти два условия расходятся, не было (генератор о таком скажет).
    vr = B.gpio.get(0x2e)
    def vref():
        if not vr: return False
        reg, sh, l0, l1 = vr
        return w(reg, (cur(reg) & ~(1 << sh)) | ((l1 if odt else l0) & 1) << sh)

    # ---------------- до остановки памяти
    g.op(0x39, unit(cur_real))
    w(0x132100, 0x00000001, A)
    got = None
    if tgt_pll and not cur_pll:
        # память идёт от делителя: опорную PLL и PLL памяти можно пустить и захватить заранее
        got, rcoef, coef = B.pll_calc(tgt)
        # вход первой PLL цепочки (опорной, а где её нет — самой PLL памяти) берётся с опорного генератора через
        # делитель: частоту входа задаёт таблица PLL VBIOS (у всех плат записей 405 МГц = 3240 / 8 — поле 6)
        refk = (B.pll[0x0c] if rcoef is not None else B.pll[0x04])['ref'][-1]
        sh_r, f2r = src(0x137320); nref = rnd(f2r / refk) - 2
        if not 0 <= nref <= 63: raise ValueError('делитель опоры PLL вне диапазона')
        if f2r != (nref + 2) * refk:
            notes.append('ВНЕ ЗАПИСЕЙ: делитель не даёт нужную частоту точно (опора PLL) — в записях все деления точные, округление NVIDIA неизвестно')
        if rcoef is not None:
            v = cur(0x10fe20) & ~5; w(0x10fe20, v, A)
        w(0x137320, cur(0x137320) | 3, A); w(0x137330, (cur(0x137330) & ~(0x3f << sh_r)) | nref << sh_r, A)
        if rcoef is not None:
            w(0x10fe24, rcoef)
            w(0x10fe20, v | 1, A); g.op(0x00, 0x20000); g.op(0x01, 0x137390); g.op(0x15, 0x20000, 0xfa00)
            w(0x10fe20, v | 5, A)
        w(0x132004, coef, A); w(0x132000, cur(0x132000) | 0x101, A)
        g.op(0x00, 2); g.op(0x01, 0x137390); g.op(0x15, 2, 0xfa00)
        w(0x10fb04, cur(0x10fb04) & ~0xffff, A); w(0x10fb08, cur(0x10fb08) & ~0xffff, A)     # НЕПОНЯТО: смысл 0x10fb04/08
    if not tgt_pll:
        sh_d, f2d = src(0x137300); n = rnd(f2d / (tgt * 1000)) - 2
        if not 0 <= n <= 63: raise ValueError('делитель такта памяти вне диапазона')
        if f2d != (n + 2) * tgt * 1000:
            notes.append('ВНЕ ЗАПИСЕЙ: делитель не даёт нужную частоту точно (такт памяти) — в записях все деления точные, округление NVIDIA неизвестно')
        dmask = 0x3f << sh_d; n <<= sh_d
    if cur_pll and not tgt_pll:
        # память идёт от PLL: делитель цели можно выставить заранее (он пока отключён битом 27)
        w(0x137310, (cur(0x137310) & ~dmask) | n)
        w(0x137300, cur(0x137300) | 3, A)
    # настройки обучения: набор для цели на PLL и набор для цели на делителе. НЕПОНЯТО: смысл полей; числа одни на всех платах
    for reg, vp, vdv in ((0x10f988, 0x2004ff00, 0x20010000), (0x10f98c, 0x003fc040, 0x00000000),
                         (0x10f990, 0x20012001, 0x20012001), (0x10f998, 0x00011a00, 0x00010a00)):
        w(reg, vp if tgt_pll else vdv, A)
    g.op(0x39, unit(cur_real))
    w(0x100b0c, 0x00080012, A)
    if display == 'vblank':
        g.op(0x14, 0, 0x02b5f070); g.op(0x14, 0x10000, 0x02b5f070)
    if display:
        w(0x611200, 0x00003300, A)
    g.op(0x34, 0xa); g.op(0x20, 1, 0)

    # ---------------- память остановлена
    if B.big and gen2:
        # НЕПОНЯТО: импульс бита 16 регистра 0x10f050 — чтение, установка, запись, пауза, снятие (операции скрипта
        # 0x0b читать, 0x02 ИЛИ, 0x04 И, 0x0d записать, 0x22 пауза). В записях — только GF110 (две платы, все скрипты)
        g.op(0x0b, 0x10f050); g.op(0x02, 0x10000); g.op(0x01, 0x10f050); g.op(0x0d)
        g.op(0x0b, 0x10f050); g.op(0x22, 0xb); g.op(0x04, 0xfffeffff); g.op(0x0d)
    # MR1 заранее: согласование, которое у цели ВКЛЮЧЕНО, ставится до смены такта — линий данных (поле не 0) и адресных
    # линий (поле не 3) порознь; выключается согласование позже, общей записью MR1 (так же, одним условием на оба поля,
    # делает апстрим для Kepler: «turn termination on early»). Сила выходов (биты 0–1) — только в общей записи.
    e1 = cur(0x10f330)
    if T[14] & 3: e1 = (e1 & ~0x0c) | (T[14] & 3) << 2
    if at != 3: e1 = (e1 & ~0x30) | at << 4
    if (T[14] >> 4) & 3 != cur(0x10f330) & 3:
        notes.append('ВНЕ ЗАПИСЕЙ: у цели другая сила выходов памяти (MR1, биты 0–1) — в записях она всюду 0')
    w(0x10f330, e1)
    if odt:
        # у цели согласование включено: линия опорного напряжения — заранее
        if vref(): g.wait(20000)
    # бит 11 регистра 0x10f200 на время смены частоты снимается всегда (апстрим для NV50 и GT215: «always disable this
    # bit during reclock»), а в конце ставится, только если у цели стоит бит 1 байта 4 записи rammap (так же у GT215 в
    # апстриме: rammap_10_04_02). В записях бит rammap = 0 только у уровня на PLL платы 7893 (старый драйвер): там бит 11
    # в конце не ставится, а в следующем скрипте, где он уже снят, нет и записи снятия. По корпусу VBIOS бит = 0 у 28 из 40
    # уровней на PLL плат GF108 и больше нигде. НЕПОНЯТО: что этот бит включает.
    w(0x10f200, cur(0x10f200) & ~0x800)
    if not b4:
        w(0x10f808, cur(0x10f808) | 0x40000000, A)
    if not tgt_pll:
        w(0x10f824, cur(0x10f824) & ~(0x600 if b4 else 0x180), A)
    w(0x10f210, 0x00000000, A); g.wait(1000)
    if cur_pll:
        w(0x10f910, cur(0x10f910) & ~0x01000000); w(0x10f914, cur(0x10f914) & ~0x01000000)
    w(0x10f310, 0x00000001, A); g.wait(1000)
    w(0x10f090, 0x00000061, A); w(0x10f090, 0xc000007f, A); g.wait(1000)

    # ---------------- смена такта
    if not cur_pll and not tgt_pll:
        w(0x1373ec, ec)
        if dv:
            if wrap:
                # обвязка смены напряжения: четыре регистра ставятся перед записью линии и возвращаются после.
                # 0x10f824 получает значение cfg_pwrd_val из заголовка rammap (в записях биты 16–31 регистра и поля
                # нулевые — берётся поле целиком). НЕПОНЯТО: три остальные записи — постоянные биты, одни на всех платах
                keep = [(r, cur(r)) for r in (0x10f800, 0x10f828, 0x10f614, 0x10f824)]
                w(0x10f800, keep[0][1] | 0x2000, A); w(0x10f828, keep[1][1] | 0x00300000, A)
                w(0x10f614, keep[2][1] & ~0x100, A); w(0x10f824, wrap, A)
            w(*dv)
        w(0x137310, (cur(0x137310) & ~dmask) | n)
        if dv:
            g.wait((B.settle or 64) * 1000)      # время установления напряжения питания памяти (заголовок rammap, байт 7)
            if wrap:
                for r, v in keep: w(r, v, A)
    elif not cur_pll and tgt_pll:
        w(0x10f824, (cur(0x10f824) & ~0x23) | 0x780)
        w(0x10f800, cur(0x10f800) & ~4)
        w(0x1373ec, (cur(0x1373ec) & ~0x0f0f) | lo(R[0x0b]) * 0x101, A)      # всегда (6efe: то же значение — и пишется)
        w(0x1373f0, cur(0x1373f0) | 2)
        v = (cur(0x10f830) & ~7) | 0x40600000
        w(0x10f830, v, A); w(0x10f830, v & ~0x00200000, A)
        w(0x1373f8, cur(0x1373f8) & ~0x2000)
        w(0x132100, 0x00000101, A)
        w(0x137310, cur(0x137310) | 0x08000000)
        w(0x10f050, cur(0x10f050), A)                         # НЕПОНЯТО: пишется текущее значение
        w(0x1373ec, ec)
        w(0x1373f0, 0x00000002)
        g.op(0x39, unit(got / 1000, down=True))
        w(0x132100, 0x00000001, A)
        w(0x1373f8, cur(0x1373f8) | 0x2000)
        g.wait(2000)
        w(0x10f808, cur(0x10f808) | 0x00080000)
        w(0x10f830, cur(0x10f830) & ~0x40000000)
        w(0x10f200, cur(0x10f200) & ~0x8000)
    elif cur_pll and not tgt_pll:
        # бит 16 (такт от PLL) снимается, бит 17 сразу ставится по цели; полубайты — позже, второй записью
        w(0x1373ec, (cur(0x1373ec) & ~0x30000) | (0 if b4 else 0x20000))
        w(0x10f808, cur(0x10f808) & ~0x00080000)
        w(0x10f200, cur(0x10f200) | 0x8000)
        v = cur(0x10f830)
        w(0x10f830, v | 0x41000000, A); w(0x10f830, v | 0x40000000, A)
        w(0x132100, 0x00000101, A)
        w(0x137310, (g.st0.get(0x137310, 0) & ~dmask) | n, O)
        w(0x10f050, cur(0x10f050), A)                         # НЕПОНЯТО: пишется текущее значение
        w(0x1373ec, ec)
        w(0x1373f0, cur(0x1373f0) | 1)
        w(0x137310, cur(0x137310) & ~0x08000000)
        w(0x132100, 0x00000001, A)
        g.op(0x39, unit(tgt))
        w(0x10f830, (v & ~0x40400000) | 0x00200007)
        w(0x1373f0, 0x00000001)
        w(0x10f824, (cur(0x10f824) | 0x23) & ~0x180)          # снятие 0x180 видно только при уходе с PLL на уровень с битом 4 (c5f6)
        w(0x132000, cur(0x132000) & ~0x100)
    else:
        notes.append('ВНЕ ЗАПИСЕЙ: переход PLL → PLL в записях нового драйвера не встречался, шаг смены такта не собран')

    # ---------------- память на новом такте: выход из паузы, регистры режима, тайминги
    w(0x10f090, 0x4000007e, A); g.wait(2000)
    w(0x10f314, 0x00000001, A); w(0x10f210, 0x80000000, A)
    w(0x10f338, fv(0x10f338))
    w(0x10f300, fv(0x10f300), A); per_part(0x10f300); g.wait(1000)
    w(0x10f290, t290(T))
    w(0x10f294, fv(0x10f294)); per_part(0x10f294)
    w(0x10f298, (cur(0x10f298) & 0xff000000) | T[0] << 16 | T[1] << 8 | (0 if tgt_pll else 0x11))
    w(0x10f29c, (cur(0x10f29c) & ~0x3fff) | (T[20] & 0x1f) << 9 | (T[21] & 0xf) << 5 | (T[13] & 0x1f)); w(0x10f2a0, fv(0x10f2a0))
    v604 = (cur(0x10f604) & ~0xf1000300) | (0xf0000000 if R[2] & 0x20 else 0) | (0 if R[2] & 4 else 0x01000000) | g604 << 8
    w(0x10f604, v604)
    w(0x10f614, (cur(0x10f614) & ~0x70000100) | gnib << 28 | (R[2] & 1) << 8)
    w(0x10f610, (cur(0x10f610) & ~0x70000100) | gnib << 28 | ((R[2] >> 1) & 1) << 8)
    w(0x10f808, fv(0x10f808))
    # 0x1373f8: по биту (чётному) на каждый активный раздел = бит 0 байта 2 ramcfg; у выключенных разделов — как было.
    # НЕПОНЯТО: у GF100 (большой контроллер первого поколения, одна плата записей) этих битов не трогают
    if not (B.big and not gen2):
        pm = sum(1 << 2 * p for p in parts)
        w(0x1373f8, (cur(0x1373f8) & ~pm) | (pm if R[2] & 1 else 0))
    # 0x10f870 пишется всегда, но только на платах, где его значение (байт 13 ramcfg) РАЗЛИЧАЕТСЯ между уровнями VBIOS;
    # где оно у всех уровней одно, регистр не трогают (в записях: c84b и 36c1). Тот же приём «поле различается между
    # уровнями» есть в апстриме для Kepler (ram->diff). НЕПОНЯТО: у GF100 c5f6 запись ramcfg короче (13 байт), а NVIDIA
    # пишет 9 на PLL и 0 на делителе — источник не найден, генератор эту запись не делает и говорит об этом.
    if len(R) > 13:
        if B.varies(lambda L: lo(L['R'][13])): w(0x10f870, lo(R[13]) * 0x11111111, A)
    else:
        notes.append('ВНЕ ПРАВИЛ: в записи ramcfg нет байта 13 — значение 0x10f870 неизвестно, запись пропущена')
    # регистры режима памяти по порядку MR1, MR5, MR6, MR7; после каждого из первых трёх, если он записан, — пауза 1 мкс
    if not tgt_pll:
        if w(0x10f330, mr1()): g.wait(1000)
    if not B.big:
        # MR5: бит 2 (режим экономии LP3) снимается на время настройки; поле tRAS (биты 6–11) обновляется, только если
        # оно уже ненулевое. НЕПОНЯТО: правило по одной плате записей (e3fd) — VBIOS ставит ей tRAS при старте, остальным
        # платам записей нет, и у них поле остаётся 0; признака в таблицах VBIOS не нашлось (корпус: 66 вариантов из 2499)
        mr5 = cur(0x10f340) & ~4
        if mr5 & 0xfc0: mr5 = (mr5 & ~0xfc0) | (T[7] & 0x3f) << 6
        if w(0x10f340, mr5): g.wait(1000)
    if len(R) > 12:
        if w(0x10f344, fv(0x10f344)) | per_part(0x10f344): g.wait(1000)
    else:
        # запись ramcfg короче 13 байт (GF100 старых VBIOS): байта 12 (поле MR6) нет — меняется только бит 0
        notes.append('ВНЕ ПРАВИЛ: в записи ramcfg нет байта 12 — поле MR6 (биты 4–11) оставлено как есть')
        if w(0x10f344, (cur(0x10f344) & ~1) | (R[3] >> 6) & 1): g.wait(1000)
    w(0x10f348, fv(0x10f348))
    # копия полей силы каскадов: в блоке PFB (0x100c00) либо, у «большого» контроллера, в 0x61c140
    if not B.big:
        w(0x100c00, (cur(0x100c00) & ~0x0b0001c0) | (R[2] & 1) << 27 | g604 << 24 | gnib << 6)
    else:
        w(0x61c140, (cur(0x61c140) & ~0x17c00000) | (R[2] & 1) << 28 | g604 << 25 | gnib << 22)
    # НЕПОНЯТО: три регистра 0x10076x переписываются текущими значениями после паузы — только там, где они ненулевые
    # (в записях: GF110, GF114, GF116; у GF100 читаются нулями, у GF104/106/108 драйвер их не читает)
    if r76:
        g.wait(1000)
        for reg in r76: w(reg, cur(reg), A)

    # ---------------- задержки линий и обучение
    if tgt_pll:
        if B.big and not gen2:
            notes.append('ВНЕ ПРАВИЛ: у GF100 (одна плата записей) задержки 0x10f644/0x10f640 на уровне PLL NVIDIA пишет общим адресом и с другим значением (4 вместо 0 из VBIOS) — источник не найден')
        for p in parts:
            for off in (0x644, 0x640):
                reg = PART0 + p * 0x1000 + off
                if reg in B.vb.unk1c: w(reg, B.vb.unk1c[reg])
        # команда тренировки: бит 31 — пуск, биты 17, 18, 19 — три вида тренировки (так же набирает команду апстрим
        # для Kepler, gk104_ram_train: маска 0xbc0f0000; у GP106 в открытом коде NVIDIA те же биты видов)
        if B.split_train:
            # ПРАВИЛО ПО ОДНОЙ ПЛАТЕ (1c2d): тренировка в два приёма. Сначала вид «бит 17» при бите 11 регистра MR7,
            # потом бит 10 вместо бита 11 на 2 мкс, оба снимаются — и виды «биты 18 и 19». Биты 10–11 MR7, насколько
            # помнится стандарт GDDR5, — управление коррекцией скважности такта в чипе памяти (DCC); по тексту стандарта
            # не проверено (где смотреть: описание MR7 в даташите чипа, например Hynix H5GQ1H24AFR)
            notes.append('ПО ОДНОЙ ПЛАТЕ: тренировка в два приёма с битами 10–11 MR7 — правило выведено по единственной записи (1c2d), признак — бит 3 байта 3 записи таблицы типов памяти')
            m7 = cur(0x10f348) & ~0xc00
            w(0x10f348, m7 | 0x800, A); g.wait(1000)
            w(0x10f910, 0x80021008, A); w(0x10f914, 0x80021008, A)
            g.waitparts()
            w(0x10f348, m7 | 0x400, A); g.wait(2000)
            w(0x10f348, m7, A)
            w(0x10f910, 0x800c1008, A); w(0x10f914, 0x800c1008, A)
        else:
            w(0x10f910, 0x800e1008, A); w(0x10f914, 0x800e1008, A)
        g.waitparts(); g.wait(1000)
        w(0x10f800, cur(0x10f800) | 4)
    else:
        # пара задержек: после PLL пишется всегда (разделы были заданы порознь); между уровнями на делителе — обе сразу,
        # если меняется хоть одна (в записях 31 раз меняется только первая — пишутся обе; случая «только вторая» нет)
        v644, v640 = lo(R[7]) * 0x11111111, hi(R[7]) * 0x11111111
        d644, d640 = g._differs(g.st, 0x10f644, v644), g._differs(g.st, 0x10f640, v640)
        if cur_pll or d644 or d640:
            if not cur_pll and not d644: notes.append('ВНЕ ЗАПИСЕЙ: из пары 0x10f644/0x10f640 меняется только вторая')
            w(0x10f644, v644, A); w(0x10f640, v640, A)
        if not odt and vref(): g.wait(20000)
        w(0x10f830, cur(0x10f830), A)
        w(0x10f628, hi(R[5]) * 0x11111111); w(0x10f62c, lo(R[5]) * 0x11111111)
        w(0x10f910, 0x80021001, A); w(0x10f914, 0x80021001, A)
        g.waitparts(zero=False)
        # вторая часть: либо запись задержек контактов, либо второе обучение — по биту 1 байта 13 записи rammap
        # (на большинстве плат он совпадает с битом 4 байта 2 ramcfg; разводят их 8eca, c5f6 и три GF110 — везде бит rammap)
        if M[13] & 2:
            g.op(0x13, 1000)
            w(0x10f630, hi(R[6]) * 0x11111111, A); w(0x10f634, lo(R[6]) * 0x11111111, A)
            for i in range(8): w(0x10fc20 + i * 0xc, lo(R[0x0a]), A)
            g.flush(); g.op(0x13, 1000)
        else:
            w(0x10f910, 0x80081001, A); w(0x10f914, 0x80081001, A)
            g.waitparts()
        if not B.big:
            w(0x10f340, cur(0x10f340) | 4); g.wait(1000)
        v = cur(0x10f830)
        w(0x10f830, v | 0x01000000, A); w(0x10f830, v, A)
    # метка времени в конце: у GF110 — ячейка c, у всех остальных — b (НЕПОНЯТО; от состояния экрана не зависит)
    g.op(0x20, 0, 0); g.op(0x34, 0xc if B.big and gen2 else 0xb)

    # ---------------- память снова доступна
    w(0x100b0c, 0x00080028, A)
    w(0x611200, 0x00003330, A)
    if tgt_pll:
        g.wait(100000)
        if not gen2:
            # НЕПОНЯТО: две постоянные настройки обучения пишутся перед последним обучением только у чипов первого
            # поколения (в записях: GF100, GF104, GF106, GF108) и не пишутся у второго (GF110, GF114, GF116). Признак
            # здесь — косвенный: у второго поколения регистры 0x10076x после запуска VBIOS ненулевые, у GF100 нулевые,
            # у GF104/106/108 драйвер NVIDIA их не читает (значение в железе неизвестно — нужна проверка на такой плате)
            w(0x10f9b0, 0x05313f41, A); w(0x10f9b4, 0x00002f50, A)
        w(0x10f910, 0x010c1001, A); w(0x10f914, 0x010c1001, A)
    if M[4] & 2:
        w(0x10f200, cur(0x10f200) | 0x800)
    else:
        notes.append('ВНЕ ЗАПИСЕЙ нового драйвера: у цели бит 1 байта 4 rammap = 0 — бит 11 регистра 0x10f200 в конце не ставится (так в записи старого драйвера на 7893 и у GT215 в апстриме)')
    g.op(0x16, 0)
    return g.out, notes, sorted(set(g.miss))


# ---------------------------------------------------------------- записи хоста вокруг скрипта
# Скрипт — не всё: до и после него драйвер NVIDIA пишет в регистры сам, прямо с хоста. Без этих записей карта приходит к
# скрипту и уходит от него не в том состоянии (на DDR3 это стоило нам порчи изображения на GT 630M). Правила — те же, что
# найдены на DDR3 (lab/memgen-ddr3.py, host_writes), здесь сверены на записях GDDR5 (команда hostcheck).
def range_set(B, get, L):
    """«регистры диапазона частот» 0x10f4xx из записи rammap L: упакованное слово (байты 5–8) и байт 10. Раскладка слова —
    как у Kepler в апстриме (fb/ramgk104.c, gk104_ram_prog_0); байт 10 идёт в биты 8–15 регистра 0x10f444 (у Kepler туда
    же идёт байт 0x0e его записи). На DDR3 мы считали эти биты постоянной 0x8800 — там байт 10 равен 0x88 у всех записей."""
    M = L['M']; word = M[5] | M[6] << 8 | M[7] << 16 | M[8] << 24
    out = [(0x10f468, (get(0x10f468) & ~0x001ff1ff) | (word & 0x1ff) | ((word >> 9) & 0x1ff) << 12),
           (0x10f420, (get(0x10f420) & ~1) | (word >> 18) & 1),
           (0x10f430, (get(0x10f430) & ~1) | (word >> 19) & 1),
           # биты 8–12 (0x1700) регистр отдаёт сам: сценарий VBIOS пишет туда 0x7, а читается 0x1707 — сразу после
           # включения, до любой записи драйвера (все 45 записей). Поэтому здесь только замена поля, без добавок
           (0x10f400, (get(0x10f400) & ~0x1f) | (word >> 20) & 0x1f),
           (0x10f410, (get(0x10f410) & ~0x200) | ((word >> 25) & 1) << 9)]
    # 0x10f440, биты 16–23 = байт 9 записи rammap — только на платах, где этот регистр задают и сценарии запуска VBIOS
    # (в записях: все GF110). НЕПОНЯТО: на остальных платах драйвер 390 один раз при запуске пишет туда 0x22f84f10 и
    # больше не трогает (после VBIOS на нашей плате там 0x22442410); мы этого не делаем, память работает.
    # Место в группе — как у NVIDIA: перед 0x10f444 (сверка порядка: команда hostseq, 09.12).
    if 0x10f440 in B.vb.devinit:
        out.append((0x10f440, (get(0x10f440) & ~0x00ff0000) | M[9] << 16))
    out.append((0x10f444, (get(0x10f444) & ~0xffa0) | M[10] << 8 | ((word >> 26) & 1) << 5 | ((word >> 27) & 1) << 7))
    return out

def want050(B, get, tgt=None):
    """каким правила хотят видеть 0x10f050 (биты 10 и 12 — выбор диапазона частот): перед скриптом (tgt не задан) —
    нижний диапазон, бит 10; после скрипта — диапазон цели: бит 12, если запись rammap цели начинается выше 450 МГц,
    иначе бит 10. None — регистр не трогают: ни один из двух битов не стоит (GF100)."""
    c = get(0x10f050)
    if not c & 0x1400: return None
    if tgt is None: return (c & ~0x1400) | 0x400
    return (c & ~0x1400) | (0x1000 if B.span(B.entry(tgt) or B.level(tgt))[0] > 450 else 0x400)

def host_pre(B, get, tgt, cur_pll):
    """записи хоста ДО скрипта (по порядку). get(адрес) — текущее значение регистра.
    1) 0x10f050, биты 10 и 12 — выбор диапазона частот: на время перехода ставится нижний (бит 10). Только там, где хоть
       один из двух битов уже стоит: у GF100 (обе платы записей) оба бита 0 и регистр не трогают. Запись делается,
       только если значение меняется (см. ниже «09.12»).
    2) регистры диапазона — на значения нижней записи rammap, каким бы ни был переход; пишутся всегда.
    3) цель на PLL, а память на делителе, и у опорной PLL стоит бит 1 регистра управления: регистр пишется как есть,
       затем со снятым битом. Бит 1 — IDDQ, «питание PLL снято» (имя — из открытого драйвера NVIDIA nvgpu, hw_trim;
       раскладка регистра та же, что у PLL ядра — наша карта ядра docs/2026-11-16/field-map.md). После запуска VBIOS
       бит стоит у обеих PLL (обе обесточены); у PLL памяти драйвер снимает его один раз до первого скрипта
       (host_boot), у опорной — здесь, перед первым подъёмом на PLL. Дальше бит снят и записи нет.
    09.12, сверка ПОРЯДКА записей с записями NVIDIA (команда hostseq; до неё сверялся только итог по регистрам, и он
    сходился): прежнее правило делало больше, чем NVIDIA. (а) Перед каждым подъёмом на PLL оно ставило и снимало бит
    IDDQ у обеих PLL — снимало и возвращало им питание. NVIDIA так не делает ни разу: у PLL памяти — 0 случаев из 89
    подъёмов на 13 платах, у опорной — только когда бит стоит. (б) 0x10f050 писался перед каждым скриптом и после
    каждого; NVIDIA пишет его в начале и в конце смены уровня ядра (смена — один или несколько скриптов подряд), между
    скриптами одной смены — нет. Все лишние записи 0x10f050 были записями того же значения, поэтому правило теперь —
    «писать, если меняется»: наши записи — подмножество записей NVIDIA, а её записи, которых у нас нет, ничего не
    меняют."""
    pre = []; n = want050(B, get)
    if n is not None and n != get(0x10f050): pre.append((0x10f050, n))
    pre += range_set(B, get, B.low)
    if B.want_pll(tgt) and not cur_pll:
        ref = B.pll.get(0x0c)
        if ref and ref['max_n'] > ref['min_n'] and get(0x10fe20) & 2:
            pre += [(0x10fe20, get(0x10fe20)), (0x10fe20, get(0x10fe20) & ~2)]
    return pre

def host_post(B, get, tgt, gen2=None):
    """записи хоста ПОСЛЕ скрипта (по порядку); get — значения после скрипта.
    0) только GF110 (большой контроллер второго поколения): импульс бита 16 регистра 0x10f050 — тот же, что в начале
       скрипта (НЕПОНЯТО; все платы GF110 записей, оба поколения драйвера).
    1) пара битов 0x10f824 и бит 30 регистра 0x10f808 — по биту 4 байта 2 ramcfg цели. Это вторая половина того, что скрипт
       начал до остановки памяти (там одну пару битов 0x10f824 сняли). Так же, одним куском, это делает апстрим для GT215
       («pre, NVIDIA does this outside the script» и «post fiddlings», регистры 0x111104 и 0x111100).
    2) цель на делителе: снять бит включения PLL памяти.
    3) регистры диапазона — на значения записи rammap цели; 0x10f050 — диапазон цели (бит 12, если запись цели
       начинается выше 450 МГц, иначе бит 10), если значение меняется (см. host_pre, «09.12»)."""
    L = B.entry(tgt) or B.level(tgt); R = L['R']; post = []
    if gen2 is None: gen2 = any(get(r) for r in (0x100760, 0x100764, 0x100768))
    if B.big and gen2:
        post += [(0x10f050, get(0x10f050) | 0x10000), (0x10f050, get(0x10f050) & ~0x10000)]
    if R[2] & 0x10:
        post += [(0x10f824, get(0x10f824) | 0x180), (0x10f808, get(0x10f808) & ~0x40000000)]
    else:
        post += [(0x10f824, get(0x10f824) | 0x600)]
    if not B.want_pll(tgt):
        post += [(0x132000, get(0x132000) & ~1)]
    post += range_set(B, get, L)
    n = want050(B, get, tgt)
    if n is not None and n != get(0x10f050): post.append((0x10f050, n))
    return post

def transition(B, st, cur_real, tgt, parts, display=True, vsrc=None, wrap=None, gen2=None):
    """переход целиком, как его надо выполнить на плате: записи хоста «до» → скрипт → записи хоста «после».
    Скрипт собирается по состоянию ПОСЛЕ записей «до» (он сам читает регистры, которые они меняют: 0x10f050, биты
    управления PLL), записи «после» — по состоянию после скрипта. Возвращает (до, токены скрипта, после, замечания,
    регистры без состояния)."""
    S_ = dict(st); miss = []
    def get(a):
        if a in S_: return S_[a]
        if PART0 <= a < PART1 and (0x10f000 | (a & 0xfff)) in S_: return S_[0x10f000 | (a & 0xfff)]
        miss.append(a); return 0
    def put(a, v):
        S_[a] = v & 0xffffffff
        if 0x10f000 <= a < 0x110000:
            for p_ in parts: S_[PART0 + p_ * 0x1000 + (a & 0xfff)] = v & 0xffffffff
    cur_pll = bool(get(0x1373f0) & 2)
    pre = host_pre(B, get, tgt, cur_pll)
    for a, v in pre: put(a, v)
    toks, notes, m2 = generate(B, S_, cur_real, tgt, parts, display, vsrc, wrap, gen2)
    for t in toks:
        if t[0] == 'W': put(t[1], t[2])
    post = []
    for k_ in range(len(host_post(B, get, tgt, gen2))):
        a, v = host_post(B, get, tgt, gen2)[k_]; post.append((a, v)); put(a, v)        # каждая запись — от состояния перед ней
    return pre, toks, post, notes, sorted(set(miss) | set(m2))


# ---------------------------------------------------------------- до первого скрипта: шаблоны тренировки и разовые записи
# Постоянная таблица шаблонов — 12 значений по кругу на 48 шаблонов. Её же грузит апстрим для Fermi (fb/ramgf100.c,
# gf100_ram_init) и открытый драйвер NVIDIA для GP106 (nvgpu, gp106/mclk_gp106.c, memory_pattern_gp106).
TRAIN0 = (0x00, 0xff, 0x55, 0xaa, 0x33, 0xcc, 0x00, 0xff, 0xff, 0x00, 0xff, 0x00)
TRAIN1 = (0x00000000, 0xffffffff, 0x55555555, 0xaaaaaaaa, 0x33333333, 0xcccccccc,
          0xf0f0f0f0, 0x0f0f0f0f, 0x00ff00ff, 0xff00ff00, 0x0000ffff, 0xffff0000)
PATREG = (0x10f918, 0x10f91c, 0x10f920, 0x10f924, 0x10f968, 0x10f96c)

def train_tables(rom, idx):
    """шаблоны тренировки из VBIOS: ({тип данных: [значение по номеру шаблона]}, пояснение) либо (None, причина).
    Две таблицы блока BIT 'M' версии 2: по смещению 5 — какого типа данные лежат в какой записи и где они для набора
    памяти платы; по смещению 9 — сами данные, упакованные по битам, иногда через таблицу перестановки. Разбор — как в
    апстриме для Kepler (bios/M0205.c, bios/M0209.c, fb/ramgk104.c: gk104_ram_train_type)."""
    r8, r32 = rom.r8, rom.r32
    if 'M' not in rom.ent: return None, 'в VBIOS нет блока M'
    ver, ln, off = rom.ent['M']; o = rom.A(off)
    if ver != 2 or ln <= 0x0c: return None, f'блок M версии {ver}, длина {ln} — таблиц шаблонов нет'
    p5, p9 = r32(o + 5), r32(o + 9)
    if not p5 or not p9: return None, 'указатели на таблицы шаблонов пусты'
    t5, t9 = rom.A(p5), rom.A(p9)
    if r8(t5) != 0x10 or r8(t9) != 0x10: return None, f'версии таблиц шаблонов {r8(t5):02x}/{r8(t9):02x}'
    h5, l5, ss5, sn5, c5 = (r8(t5 + k) for k in (1, 2, 3, 4, 5))
    h9, l9, ss9, c9 = (r8(t9 + k) for k in (1, 2, 3, 4))
    def data(ent):
        if ent >= c9: return None
        e = t9 + h9 + ent * (l9 + ss9); bits, modulo, kind, link = r8(e) & 0x3f, r8(e + 1), r8(e + 2) & 7, r8(e + 3)
        d = e + l9; out = []
        for i in range(0x200):
            bo = (i % modulo) * bits if modulo else 0
            out.append((r32(d + bo // 8) >> (bo % 8)) & ((1 << bits) - 1))
        return out, kind, link
    T = {}
    for i in range(c5):
        e = t5 + h5 + i * (l5 + sn5 * ss5); typ = r8(e) & 0x0f
        if typ not in (0, 1, 4, 6, 7, 8, 9): continue
        if idx >= sn5: return None, 'в таблице шаблонов нет подзаписи для набора памяти платы'
        m = data(r8(e + l5 + idx * ss5))
        if m is None: return None, 'таблица шаблонов ссылается на несуществующую запись данных'
        val, kind, link = m
        if kind == 2:
            rm = data(link)
            if rm is None: return None, 'нет записи перестановки'
            val = [rm[0][v] if v < len(rm[0]) else 0 for v in val]
        elif kind != 1: return None, f'вид данных {kind} не разобран'
        T[typ] = val
    return T, ''

def train_upload(B):
    """загрузка 48 шаблонов тренировки в контроллер памяти — её драйвер NVIDIA делает с хоста один раз, перед первым
    скриптом. Регистры-порты (пара на каждую половину контроллера): 0x10f968/96c — номер шаблона (сдвинут на 8),
    0x10f920/924 — два полубайта и бит 8 «вторая половина шаблона», 0x10f918/91c — слово данных.
    Источник — таблицы VBIOS, если они есть и в них есть все шесть типов данных (в записях: 36 записей, совпало слово в
    слово); иначе — постоянная таблица (6 записей). Возвращает (записи, источник, причина выбора)."""
    T, why = train_tables(B.vb.rom, B.idx)
    if T is not None and all(k in T for k in (0, 1, 6, 7, 8, 9)):
        out = []
        for i in range(0x30):
            for j in (0, 4):
                out += [(0x10f968 + j, i << 8), (0x10f920 + j, T[8][i] << 4 | T[6][i]), (0x10f918 + j, T[0][i]),
                        (0x10f920 + j, 0x100 | T[9][i] << 4 | T[7][i]), (0x10f918 + j, T[1][i])]
        return out, 'таблицы VBIOS', ''
    out = []
    for i in range(0x30):
        a, d = TRAIN0[i % 12], TRAIN1[i % 12]
        out += [(0x10f968, i << 8), (0x10f96c, i << 8), (0x10f920, 0x100 | a), (0x10f924, 0x100 | a), (0x10f918, d), (0x10f91c, d),
                (0x10f920, a), (0x10f924, a), (0x10f918, d), (0x10f91c, d)]
    return out, 'постоянная таблица', why or f'в таблицах VBIOS нет типов данных {sorted(set((0, 1, 6, 7, 8, 9)) - set(T))}'

def host_boot(B, get, gen2=None):
    """разовые записи хоста между включением и первым скриптом: то, что драйвер NVIDIA 390 делает с регистрами памяти
    сам, до первой смены частоты (сверка — команда bootcheck). get(адрес) — значение регистра после запуска VBIOS.
    Возвращает [(адрес, значение, вид, пояснение)] по порядку; вид:
      'правило'     — значение выводится из VBIOS и состояния регистров и сошлось на записях;
      'постоянная'  — одно и то же число на всех платах записей, смысл не понят (НЕПОНЯТО) — повторяем как есть;
      'без правила' — драйвер делает это не на всех чипах, а признака в железе или VBIOS не найдено;
      'шаблон'      — загрузка шаблонов тренировки (train_upload).
    Чего здесь нет намеренно: включения энергосбережения (0x10f000 = 0x42 и соседние регистры отключения такта) — мы его
    не включаем, память работает; слепой записи 0x132000 = 2 при запуске драйвера (на нашей плате регистр после неё
    читается прежним)."""
    if gen2 is None: gen2 = any(get(r) for r in (0x100760, 0x100764, 0x100768))
    out = []
    # 0x10f440: там, где сценарии запуска VBIOS этот регистр не задают, драйвер один раз пишет в него 0x22f84f10 (после
    # VBIOS там 0x22442410) и больше не трогает; где задают (в записях — GF110), ведёт его по диапазонам (range_set).
    # НЕПОНЯТО: смысл полей. У Kepler в апстриме в биты 16–23 и 8–15 этого регистра идут два байта записи rammap.
    if 0x10f440 not in B.vb.devinit:
        out.append((0x10f440, 0x22f84f10, 'постоянная', 'сценарии VBIOS регистр не задают'))
    # 0x10f160: бит 4. НЕПОНЯТО: смысл; ставится на всех чипах записей обоими поколениями драйвера
    out.append((0x10f160, get(0x10f160) | 0x10, 'постоянная', 'бит 4'))
    # 0x10f050, биты 10 и 12 — выбор диапазона частот. Перед первым скриптом ставится нижний (бит 10), даже если после
    # VBIOS оба бита сняты (GF110). У «большого» контроллера первого поколения (GF100, две платы записей) оба бита
    # нулевые всегда и регистр не трогают — НЕПОНЯТО: видимо, выбора диапазона там нет; признак косвенный
    c = get(0x10f050)
    if not (B.big and not gen2) and not c & 0x1400:
        out.append((0x10f050, c | 0x400, 'правило', 'нижний диапазон частот'))
    # 0x137360: после VBIOS 3, драйвер 390 пишет 1 — на всех чипах записей, кроме GF108 (три записи: остаётся 3). У
    # GF108 с памятью DDR3 этот регистр — переключатель такта памяти (наша карта DDR3); на остальных чипах смысл не
    # известен. Признака, отличающего GF108, в VBIOS и в регистрах не найдено — правила нет.
    if get(0x137360) != 1:
        out.append((0x137360, 1, 'без правила', 'в записях — все чипы, кроме GF108'))
    pat, src, why = train_upload(B)
    out += [(a, v, 'шаблон', src) for a, v in pat]
    # 0x132000, бит 1 (IDDQ — питание PLL памяти снято): после VBIOS стоит, драйвер снимает его перед первым скриптом
    c = get(0x132000)
    if c & 2: out.append((0x132000, c & ~2, 'правило', 'подать питание на PLL памяти (IDDQ = 0)'))
    return out


HOSTREG = (0x10f050, 0x10f468, 0x10f420, 0x10f430, 0x10f400, 0x10f410, 0x10f444, 0x10f440, 0x10f824, 0x10f808, 0x132000, 0x10fe20)


# ---------------------------------------------------------------- сверка с записями
def roms(lab, key):
    d = os.path.dirname(os.path.join(DB, key[lab].split(':')[0]))
    return [os.path.join(d, x) for x in sorted(os.listdir(d)) if not x.endswith('.eml') and (x.lower().endswith(('.rom', '.bin')) or 'vbios' in x.lower())]
def toks_of(s):
    t = []
    for op, a in s['ops']:
        if op == 0x21: t += [('W', a[k], a[k + 1]) for k in range(0, len(a), 2)]
        else: t.append(('op', op, tuple(a)))
    return t
def norm(toks):
    """для сравнения: в слове 0x132000 биты 16–17 — показания самой PLL (драйвер пишет то, что прочёл раньше; бит 16
    поднимается сам через ~14 мкс после чтения), они не часть решения"""
    return [('W', t[1], t[2] & ~0x00030000) if t[0] == 'W' and t[1] == 0x132000 else t for t in toks]
def show(t):
    if t[0] == 'W': return f'{t[1]:06x}={t[2]:08x}'
    return '[%02x %s]' % (t[1], ' '.join(f'{x:x}' for x in t[2]))
def snap(levels, f):
    lv = min(levels, key=lambda x: abs(x - f)); return lv if abs(lv - f) <= 0.02 * lv else None
def mem_now(B, st):
    """текущая частота памяти по состоянию: (МГц настоящие — точная дробь, на PLL ли)"""
    if st.get(0x1373f0, 0) & 2:
        c = st.get(0x132004, 0); m, n, p = c & 0xff, (c >> 8) & 0xff, (c >> 16) & 0x3f
        rc = st.get(0x10fe24); ref = Fraction(B.pll[0x04]['ref'][-1], 1000)
        if rc and rc & 0xff and 0x0c in B.pll: ref = Fraction(B.pll[0x0c]['ref'][-1], 1000) * ((rc >> 8) & 0xff) / (rc & 0xff)
        return (ref * n / m / p if m and p else 0), True
    d = st.get(0x137310)
    if d is None: return None, False
    sh, f2 = clk_src(st, st.get(0x137300, 0x103))
    return (f2 or Fraction(3240000)) / 1000 / (((d >> sh) & 0x3f) + 2), False
def with_devinit(B, st):
    """состояние для сверки: регистр, который хост до скрипта не читал и не писал, хранит то, что записали сценарии
    VBIOS при запуске (кроме значений, в которых разбор сценариев не уверен)"""
    out = dict(st)
    for r, v in B.vb.devinit.items():
        if r in st or r in B.vb.devinit_unsure: continue
        if 0x10f000 <= r < 0x110000 and any(PART0 + p * 0x1000 + (r & 0xfff) in st for p in range(16)): continue
        if PART0 <= r < PART1 and (0x10f000 | (r & 0xfff)) in st: continue
        out[r] = v
    return out
def classify(B, s):
    st = with_devinit(B, {int(a, 16): v for a, v in s['st'].items()}); rec = toks_of(s)
    cur_real, cur_pll = mem_now(B, st)
    cw = [t[2] for t in rec if t[0] == 'W' and t[1] == 0x132004]; dw = [t[2] for t in rec if t[0] == 'W' and t[1] == 0x137310]
    levels = sorted(B.lv)
    if cw:
        tgt = max(levels)             # цель на PLL; точнее — по таймингам
    elif dw:
        sh, f2 = clk_src(st, st.get(0x137300, 0x103))
        tgt = snap(levels, (f2 or Fraction(3240000)) / 1000 / (((dw[-1] >> sh) & 0x3f) + 2))
    else:
        tgt = snap(levels, cur_real) if cur_real else None
    t = [x[2] for x in rec if x[0] == 'W' and x[1] == 0x10f290]
    if t:
        byt = [f for f in levels if t290(B.lv[f]['T']) == t[-1]]
        if tgt not in byt and len(byt) == 1: tgt = byt[0]
    parts = sorted({(x[2][0] - PART0) >> 12 for x in rec if x[0] == 'op' and x[1] == 0x01 and PART0 <= x[2][0] < PART1})
    disp = ('vblank' if any(x[0] == 'op' and x[1] == 0x14 for x in rec) else
            'on' if any(x[0] == 'W' and x[1] == 0x611200 and x[2] == 0x00003300 for x in rec) else None)
    return st, rec, cur_real, cur_pll, tgt, parts, disp

def policy(B, st, rec, tgt):
    """что при сверке берётся ИЗ САМОЙ ЗАПИСИ, а не выводится: (1) под какой уровень драйвер в этом скрипте поставил
    напряжение питания памяти и поля, идущие с ним (поле 0x10f604[9:8] и старший полубайт 0x10f614/610) — это решение
    планировщика драйвера (он может вести напряжение отдельным скриптом и не опускать его вовсе), генератор получает его
    как вход vsrc; ищется уровень VBIOS, которому отвечает состояние ПОСЛЕ скрипта (сначала цель, потом уровни сверху
    вниз); (2) обвязка смены напряжения — только для плат с коротким заголовком rammap (без поля cfg_pwrd_val): старые
    драйверы на них делали обвязку со своим значением 0x10f824, оно берётся из записи; иначе None — по заголовку."""
    wrap = None
    if B.pwrd is None:
        k = next((i for i, t in enumerate(rec) if t[0] == 'W' and t[1] == 0x10f800 and t[2] & 0x2000), None)
        wrap = next((t[2] for t in rec[k:] if t[0] == 'W' and t[1] == 0x10f824), False) if k is not None else False
    if tgt not in B.lv: return None, wrap
    def after(reg):
        ws = [t[2] for t in rec if t[0] == 'W' and t[1] == reg]
        if ws: return ws[-1]
        if reg in st: return st[reg]
        a = PART0 + (reg & 0xfff)                              # общий адрес не читался — берём раздел 0... или любой
        for p in range(16):
            if a + p * 0x1000 in st: return st[a + p * 0x1000]
        return None
    a604, a614 = after(0x10f604), after(0x10f614); vd = B.gpio.get(0x18); out = None
    if vd:
        v = after(vd[0]); out = None if v is None else (v >> vd[1]) & 1
    if a604 is None or a614 is None: return None, wrap
    have = ((a604 >> 8) & 3, (a614 >> 28) & 7)
    # кандидаты: цель, уровни сверху вниз, затем записи rammap, в которых уровня нет (берётся нижняя граница диапазона)
    other = [max(B.span(L)[0], 1) for L in B.cfgs if B.span(L)[1] and not any(B.span(L)[0] <= f <= B.span(L)[1] for f in B.lv)]
    for f in [tgt] + sorted(B.lv, reverse=True) + other:
        L = B.entry(f) or B.lv[f]
        try: nib = B.voltage_nibble(f)
        except ValueError: continue
        if (L['R'][4] & 3, nib) == have and (out is None or B.vddq_out(f) == out): return f, wrap
    return None, wrap

def pick_board(lab, S, inv, key, quiet=False):
    """плата записи: (Board, контекст скриптов) или None. Если в записи несколько образов VBIOS — тот, чьи тайминги
    уровней встречаются в скриптах записи"""
    rs = roms(lab, key); raw = {(int(x, 16) >> 2) & 0xf for x in inv[lab]['strap']}
    if not rs or len(raw) != 1: return None
    ctx = json.load(open(os.path.join(OUT, 'gddr5gen', lab.replace('#', '_') + '.json'))); raw = raw.pop(); cand = []
    for r in rs:
        try: cand.append(Board(r, raw, chip=CHIP.get(S[lab]['chip'], '?'), lab=lab))
        except Exception: pass
    if not cand: return None
    if len(cand) > 1:
        seen290 = {a[k + 1] for s_ in ctx for op, a in s_['ops'] if op == 0x21 for k in range(0, len(a), 2) if a[k] == 0x10f290}
        cand.sort(key=lambda b_: -len(seen290 & {t290(L['T']) for L in b_.lv.values()}))
    return cand[0], ctx


def hostcheck(labs, S, inv, key, old=False, detail=False):
    """сверка записей хоста вокруг скриптов. Три проверки по каждой записи (скрипты идут подряд, как в записи):
      1) каждая запись хоста в «хостовые» регистры памяти (HOSTREG) между скриптами должна объясняться правилами:
         значение равно тому, что даёт host_post для прошедшего скрипта или host_pre для него же или для следующего —
         считая от состояния регистров прямо перед этой записью;
      2) в момент пуска скрипта регистры должны стоять так, как их оставляет host_pre;
      3) в конце окна после скрипта (0,5 с; если следом сразу идёт другой скрипт — проверка не делается) — так, как их
         оставляет host_post."""
    tot = collections.Counter(); unexpl = collections.Counter(); ex = {}; perb = collections.OrderedDict()
    for lab in labs:
        pk = pick_board(lab, S, inv, key)
        if pk is None: continue
        B, ctx = pk; pb = perb.setdefault((B.chip, B.bid[:4]), collections.Counter())
        g2c = B.chip in ('GF110', 'GF114', 'GF116'); info = []
        for s in ctx:
            new = any(op == 0x3a for op, a in s['ops']); has13 = any(op == 0x13 for op, a in s['ops'])
            try: st, rec, cur_real, cur_pll, tgt, parts, display = classify(B, s)
            except Exception: tgt = None; cur_pll = False; rec = toks_of(s)
            info.append((new, has13, tgt, cur_pll, rec))
        for i, s in enumerate(ctx):
            new, has13, tgt, cur_pll, rec = info[i]
            if not (new or has13) or tgt is None or (not new and not old): continue
            raw = {int(a, 16): v for a, v in s['st'].items()}
            def getter(state, miss):
                def get(a):
                    if a in state: return state[a]
                    miss.append(a); return 0
                return get
            nxt = info[i + 1] if i + 1 < len(ctx) else None
            soon = nxt is not None and ctx[i + 1]['t_run'] - s['t_run'] < 0.5
            # 2) состояние в момент пуска
            miss = []; pre = host_pre(B, getter(raw, miss), tgt, cur_pll)
            pre = [(r, v) for k_, (r, v) in enumerate(pre) if r not in [x for x, _ in pre[k_ + 1:]]]         # последняя запись в регистр
            # 0x10f050 пишется, только если меняется, — сверяется то значение, которое правила хотят в нём видеть
            w5 = want050(B, getter(raw, miss)) if 0x10f050 in raw else None
            if w5 is not None and not any(r == 0x10f050 for r, v in pre): pre.insert(0, (0x10f050, w5))
            for r, v in pre:
                if r in miss: continue
                ok = raw[r] == v; pb['пуск: верно' if ok else 'пуск: не так'] += 1
                if not ok:
                    k = ('пуск', f'{r:06x}'); unexpl[k] += 1; ex.setdefault(k, f'{lab} скрипт {i}: стоит {raw[r]:08x}, правило даёт {v:08x}')
            # 1) записи хоста после пуска — по порядку, с прогоном состояния
            S_ = dict(raw)
            for t in rec:
                if t[0] == 'W':
                    S_[t[1]] = t[2]
                    if 0x10f000 <= t[1] < 0x110000:
                        for p_ in range(8):
                            kk = PART0 + p_ * 0x1000 + (t[1] & 0xfff)
                            if kk in S_: S_[kk] = t[2]
            for w_, a_, v_, t_ in s['post']:
                if t_ - s['t_run'] > 0.5: break
                if w_ and a_ in HOSTREG:
                    m = []; g_ = getter(S_, m)
                    E = set(host_post(B, g_, tgt, g2c)) | set(host_pre(B, g_, tgt, cur_pll))
                    if soon and nxt[2] is not None: E |= set(host_pre(B, g_, nxt[2], B.want_pll(tgt)))
                    if a_ == 0x10f050 and a_ in S_:          # NVIDIA пишет его и тем же значением: объяснение — что правила хотят в нём видеть
                        E |= {(0x10f050, x) for x in (want050(B, g_), want050(B, g_, tgt)) if x is not None}
                    if a_ in m: pb['хост: нет состояния'] += 1
                    else:
                        msk = ~0x00030000 if a_ in (0x132000, 0x10fe20) else ~0
                        ok = any(r == a_ and not (v ^ v_) & msk for r, v in E)
                        pb['хост: объяснено' if ok else 'хост: не объяснено'] += 1
                        if not ok:
                            k = ('запись хоста', f'{a_:06x}'); unexpl[k] += 1
                            ex.setdefault(k, f'{lab} скрипт {i} (→{tgt}): было {S_.get(a_, 0):08x}, хост пишет {v_:08x}, правила дают {" ".join(sorted({"%08x" % v for r, v in E if r == a_})) or "ничего"}')
                S_[a_] = v_
            # 3) состояние в конце окна
            if not soon:
                m = []; post = host_post(B, getter(S_, m), tgt, g2c)
                post = [(r, v) for k_, (r, v) in enumerate(post) if r not in [x for x, _ in post[k_ + 1:]]]      # последняя запись в регистр
                w5 = want050(B, getter(S_, m), tgt) if 0x10f050 in S_ else None
                if w5 is not None and not any(r == 0x10f050 for r, v in post): post.append((0x10f050, w5))
                for r, v in post:
                    if r in m: continue
                    msk = ~0x00030000 if r == 0x132000 else ~0
                    ok = not (S_[r] ^ v) & msk; pb['конец: верно' if ok else 'конец: не так'] += 1
                    if not ok:
                        k = ('конец окна', f'{r:06x}'); unexpl[k] += 1; ex.setdefault(k, f'{lab} скрипт {i} (→{tgt}): стоит {S_[r]:08x}, правило даёт {v:08x}')
    print('| чип | плата | при пуске: верно / не так | записи хоста после скрипта: объяснено / не объяснено | в конце окна: верно / не так |\n|---|---|---|---|---|')
    for (chip, bid), c in perb.items():
        print(f"| {chip} | {bid} | {c['пуск: верно']} / {c['пуск: не так']} | {c['хост: объяснено']} / {c['хост: не объяснено']} | {c['конец: верно']} / {c['конец: не так']} |")
        for k in c: tot[k] += c[k]
    print('\nВсего: ' + '; '.join(f'{k} {n}' for k, n in sorted(tot.items())))
    for k, n in unexpl.most_common(40): print(f'  {k[0]} {k[1]} ×{n}: например {ex[k]}')


def hostseq(labs, S, inv, key, detail=False):
    """сверка ПОРЯДКА записей хоста между двумя подряд идущими скриптами нового драйвера (09.12). hostcheck сверяет
    итог: что стоит в регистрах при пуске и в конце окна, и что каждая запись NVIDIA объяснима правилами. Он не видит
    записей, которые делаем мы, а NVIDIA — нет. Здесь сверяется сама последовательность.
    Наши записи — host_post прошедшего скрипта, затем host_pre следующего, каждая от состояния перед ней. Записи
    NVIDIA — все её записи в те же регистры (HOSTREG) между пусками двух скриптов, по порядку. Требуется:
      1) наши записи — подпоследовательность записей NVIDIA (тот же регистр, то же значение; у регистров управления
         PLL биты 16–17 — показания железа — не сравниваются);
      2) в момент каждой нашей записи и в конце окна все эти регистры у NVIDIA стоят так же, как у нас. Записи
         NVIDIA, которых у нас нет, либо пишут то, что уже стоит, либо меняют регистр и возвращают его до следующей
         нашей записи (так NVIDIA переключает 0x10f050 при смене уровня ядра без скрипта памяти) — такие окна
         считаются сошедшимися и показаны отдельным столбцом.
    Состояние: регистры на пуск прошедшего скрипта плюс его записи; если первое обращение NVIDIA к регистру в окне —
    чтение, берётся прочитанное (так видны перемены, которых в записи нет, например повторный запуск VBIOS).
    Окна, где драйвер NVIDIA запускается заново (запись 0x132000 с поднятым битом 1: новый драйвер ставит его только
    в начале работы), считаются отдельно: там идут разовые записи запуска, их сверяет bootcheck."""
    msk = lambda a: 0xfffcffff if a in (0x132000, 0x10fe20) else 0xffffffff
    tot = collections.Counter(); perb = collections.OrderedDict(); pat = collections.Counter(); ex = {}
    for lab in labs:
        pk = pick_board(lab, S, inv, key)
        if pk is None: continue
        B, ctx = pk; pb = perb.setdefault((B.chip, B.bid[:4]), collections.Counter())
        g2c = B.chip in ('GF110', 'GF114', 'GF116'); info = []
        for s in ctx:
            new = any(op == 0x3a for op, a in s['ops'])
            try: st, rec, cur_real, cur_pll, tgt, parts, display = classify(B, s)
            except Exception: tgt = None; rec = None
            info.append((new, tgt, rec))
        for i in range(1, len(ctx)):
            p, s = ctx[i - 1], ctx[i]; (newp, tgtp, recp), (new, tgt, rec) = info[i - 1], info[i]
            if not (newp and new) or tgtp is None or tgt is None: continue
            if len(p['post']) >= 4000 or len(s['pre']) >= 6000: pb['окно обрезано'] += 1; continue
            st0 = {int(a, 16): v for a, v in p['st'].items()}; miss = []
            def mk(S_):
                def put(a, v):
                    S_[a] = v & 0xffffffff
                    if 0x10f000 <= a < 0x110000:
                        for q in range(8):
                            kk = PART0 + q * 0x1000 + (a & 0xfff)
                            if kk in S_: S_[kk] = v & 0xffffffff
                def get(a):
                    if a in S_: return S_[a]
                    if PART0 <= a < PART1 and (0x10f000 | (a & 0xfff)) in S_: return S_[0x10f000 | (a & 0xfff)]
                    miss.append(a); return 0
                return put, get
            put, get = mk(st0)
            for t in recp:
                if t[0] == 'W': put(t[1], t[2])
            acc = p['post'] + s['pre']; nv = [(a, v) for w, a, v, t in acc if w and a in HOSTREG]
            if any(a == 0x132000 and v & 2 for a, v in nv): pb['перезапуск драйвера в окне'] += 1; continue
            seen = set()
            for w, a, v, t in acc:
                if a in HOSTREG and a not in seen:
                    seen.add(a)
                    if not w: st0[a] = v
            So = dict(st0); puto, geto = mk(So); ours = []
            for k in range(len(host_post(B, geto, tgtp, g2c))):
                a, v = host_post(B, geto, tgtp, g2c)[k]; ours.append((a, v)); puto(a, v)
            for a, v in host_pre(B, geto, tgt, bool(geto(0x1373f0) & 2)): ours.append((a, v))
            if miss: pb['нет состояния'] += 1; continue
            # две модели состояния: Sn — по записям NVIDIA, Sm — по нашим; сверка в момент каждой нашей записи и в конце
            Sn = dict(st0); putn, getn = mk(Sn); Sm = dict(st0); putm, getm = mk(Sm)
            j = 0; only_a = []; drift = []; trans = 0
            def same():
                return [r for r in HOSTREG if r in Sn and (Sn[r] ^ Sm.get(r, Sn[r])) & msk(r)]
            for a, v in ours:
                k = next((k for k in range(j, len(nv)) if nv[k][0] == a and not (nv[k][1] ^ v) & msk(a)), None)
                if k is None: only_a.append((a, v)); putm(a, v); continue
                for q in range(j, k):
                    if (getn(nv[q][0]) ^ nv[q][1]) & msk(nv[q][0]): trans += 1
                    putn(*nv[q])
                d = same()
                if d: drift += [(r, Sn[r], Sm.get(r, 0), f'перед нашей записью {a:06x}') for r in d]
                putn(*nv[k]); putm(a, v); j = k + 1
            for q in range(j, len(nv)):
                if (getn(nv[q][0]) ^ nv[q][1]) & msk(nv[q][0]): trans += 1
                putn(*nv[q])
            d = same()
            if d: drift += [(r, Sn[r], Sm.get(r, 0), 'в конце окна') for r in d]
            pb['окон'] += 1
            if not only_a and not drift:
                pb['сошлось'] += 1; pb['из них: NVIDIA по пути меняла и возвращала'] += bool(trans); continue
            pb['не сошлось'] += 1
            kind = f"{'PLL' if B.want_pll(tgtp) else 'делитель'} → {'PLL' if B.want_pll(tgt) else 'делитель'}"
            k = (kind, 'только у нас: ' + (' '.join(sorted({f'{a:06x}' for a, v in only_a})) or '—') +
                 '; у NVIDIA стоит не то, что у нас: ' + (' '.join(sorted({f'{r:06x}' for r, x, y, w_ in drift})) or '—'))
            pat[k] += 1
            ex.setdefault(k, f"{lab} скрипты {i - 1}→{i} ({tgtp}→{tgt}): наши [{' '.join(f'{a:06x}={v:08x}' for a, v in ours)}]; NVIDIA [{' '.join(f'{a:06x}={v:08x}' for a, v in nv)}]")
            if detail: print(f'  {lab} скрипты {i - 1}→{i} ({tgtp}→{tgt}): ' + '; '.join([f'только у нас {a:06x}={v:08x}' for a, v in only_a] + [f'{r:06x}: у NVIDIA {x:08x}, у нас {y:08x} ({w_})' for r, x, y, w_ in drift]))
    print('| чип | плата | окон между скриптами | сошлось: наши записи — подпоследовательность записей NVIDIA, регистры при каждой нашей записи и в конце те же | из них NVIDIA по пути меняла регистр и возвращала | не сошлось | перезапуск драйвера в окне | окно обрезано |\n|---|---|---|---|---|---|---|---|')
    for (chip, bid), c in perb.items():
        if not (c['окон'] or c['перезапуск драйвера в окне'] or c['окно обрезано']): continue
        print(f"| {chip} | {bid} | {c['окон']} | {c['сошлось']} | {c['из них: NVIDIA по пути меняла и возвращала']} | {c['не сошлось']} | {c['перезапуск драйвера в окне']} | {c['окно обрезано']} |")
        for k in c: tot[k] += c[k]
    print('\nВсего: ' + '; '.join(f'{k} {n}' for k, n in sorted(tot.items())))
    for k, n in pat.most_common(40): print(f'  ×{n} [{k[0]}] {k[1]}\n      например {ex[k][:1200]}')


def bootcheck(labs, S, inv, key, detail=False):
    """сверка части «до первого скрипта» со всеми записями (кеш lab/db-gddr5-boot.py: первое обращение хоста к каждому
    регистру и все его записи до первого скрипта). Три проверки по каждой записи:
      1) разовые записи (host_boot): значение регистра при пуске первого скрипта NVIDIA = то, что даёт правило от
         значения после включения (первое чтение регистра хостом; если его не было — из сценариев VBIOS);
      2) шаблоны тренировки: загрузка NVIDIA = train_upload, слово в слово;
      3) состояние прихода: все регистры, которые генератор ЧИТАЕТ при сборке первого скрипта, — у нас (значения после
         включения + host_boot + host_pre) и у NVIDIA при пуске её первого скрипта."""
    BOOT = os.path.join(OUT, 'gddr5gen', 'boot')
    used = set(); _cur, _dif = Gen.cur, Gen._differs
    def cur_(self, reg): used.add(reg); return _cur(self, reg)
    def dif_(self, st, reg, val): used.add(reg); return _dif(self, st, reg, val)
    one = collections.OrderedDict(); pat = collections.Counter(); arr = collections.OrderedDict(); nrec = collections.Counter()
    ex = {}; noimg = []
    for lab in labs:
        f = os.path.join(BOOT, lab.replace('#', '_') + '.json')
        if not os.path.exists(f): continue
        b = json.load(open(f))
        try: pk = pick_board(lab, S, inv, key)
        except Exception: pk = None
        if pk is None: noimg.append(lab); continue
        B, ctx = pk
        if not ctx: continue
        s = ctx[0]; new = any(op == 0x3a for op, a in s['ops']); old13 = any(op == 0x13 for op, a in s['ops'])
        if not (new or old13): continue
        era = 'новый' if new else 'старый'; nrec[era] += 1
        P = {int(a, 16): v[1] for a, v in b['first'].items() if v[0] == 'R'}          # после включения: первое чтение
        L = {int(a, 16): v for a, v in b['last'].items()}; L.update({int(a, 16): v for a, v in s['st'].items()})   # при пуске
        miss = []
        def post(a):
            if a in P: return P[a]
            if a in B.vb.devinit and a not in B.vb.devinit_unsure: return B.vb.devinit[a]
            miss.append(a); return 0
        g2 = gen2_by_state(P)
        if g2 is None: g2 = B.chip in ('GF110', 'GF114', 'GF116')
        items = host_boot(B, post, g2)
        # 1) разовые записи
        for a, v, kind, note in items:
            if kind == 'шаблон': continue
            k = (f'{a:06x}', kind, era); c = one.setdefault(k, collections.Counter())
            if a in miss: c['после включения не видно'] += 1; continue
            if a not in L: c['при пуске не видно'] += 1; continue
            msk = ~0x00030000 if a == 0x132000 else ~0
            ok = not (L[a] ^ v) & msk; c['верно' if ok else 'не так'] += 1
            if not ok: ex.setdefault(k, []).append(f'{lab}({B.chip}): после включения {post(a):08x}, правило {v:08x}, у NVIDIA {L[a]:08x}')
        # регистры из списка, которые правило НЕ трогает на этой плате: значение должно остаться как после включения
        touched = {a for a, v, kind, note in items if kind != 'шаблон'}
        for a, kind in ((0x10f440, 'постоянная'), (0x10f050, 'правило'), (0x137360, 'без правила'), (0x132000, 'правило')):
            if a in touched or a not in P or a not in L: continue
            k = (f'{a:06x}', kind + ' (не трогаем)', era); c = one.setdefault(k, collections.Counter())
            msk = ~0x00030000 if a == 0x132000 else ~0
            ok = not (L[a] ^ P[a]) & msk; c['верно' if ok else 'не так'] += 1
            if not ok: ex.setdefault(k, []).append(f'{lab}({B.chip}): после включения {P[a]:08x}, у NVIDIA {L[a]:08x}')
        # 2) шаблоны
        got = [(a, v) for a, v, p_, t in b['writes'] if a in PATREG]; want, src, why = train_upload(B)
        verdict = 'совпало' if got == want else ('загрузки в записи нет' if not got else 'НЕ СОВПАЛО')
        pat[(src, era, verdict)] += 1
        if verdict != 'совпало': ex.setdefault(('шаблоны', src, era), []).append(f'{lab}({B.chip}): {verdict}' + (f' — записей у NVIDIA {len(got)}, у нас {len(want)}' if got else ''))
        # 3) состояние прихода
        try: st, rec, cur_real, cur_pll, tgt, parts, display = classify(B, s)
        except Exception: tgt = None
        if tgt is None or cur_real is None: continue
        used.clear(); Gen.cur, Gen._differs = cur_, dif_
        try:
            vsrc, wrap = policy(B, st, rec, tgt); generate(B, st, cur_real, tgt, parts, display, vsrc, wrap, g2)
        except Exception: pass
        finally: Gen.cur, Gen._differs = _cur, _dif
        regs = set(used) | set(HOSTREG) | {0x101000, 0x00e804, 0x00e824}
        ours = dict(P); blind = set(miss)          # blind — регистры, чьё значение после включения в записи не видно
        def og(a):
            if a in ours: return ours[a]
            if a in B.vb.devinit and a not in B.vb.devinit_unsure: return B.vb.devinit[a]
            blind.add(a); return 0
        for a, v, kind, note in items: ours[a] = v
        for a, v in host_pre(B, og, tgt, cur_pll): ours[a] = v
        for a in blind: ours.pop(a, None)
        raw = {int(a, 16): v for a, v in s['st'].items()}
        for r in sorted(regs):
            if r not in raw: continue
            x = arr.setdefault(r, collections.Counter())
            if r in blind: x['у нас не определено'] += 1; continue
            if r in ours: have = ours[r]
            elif r in B.vb.devinit and r not in B.vb.devinit_unsure: have = B.vb.devinit[r]
            else: x['у нас не определено'] += 1; continue
            msk = ~0x00030000 if r in (0x132000, 0x10fe20) else ~0
            if not (have ^ raw[r]) & msk: x['как у NVIDIA'] += 1
            else:
                x['иначе'] += 1; ex.setdefault(('приход', r), collections.Counter())[f'у нас {have:08x}, у NVIDIA {raw[r]:08x} [{era}]'] += 1
                ex.setdefault(('приход-где', r), []).append(lab)
    print(f'Записей: драйвер 390 — {nrec["новый"]}, старые драйверы — {nrec["старый"]}' + (f'; без образа VBIOS: {" ".join(noimg)}' if noimg else ''))
    print('\n### 1. Разовые записи хоста до первого скрипта\n| регистр | вид | драйвер | верно | не так | не видно |\n|---|---|---|---|---|---|')
    for (a, kind, era), c in sorted(one.items()):
        print(f"| 0x{a} | {kind} | {era} | {c['верно']} | {c['не так']} | {c['после включения не видно'] + c['при пуске не видно']} |")
        if c['не так'] and (detail or len(ex[(a, kind, era)]) <= 4):
            for e in ex[(a, kind, era)][:12]: print(f'|  | ↳ {e} | | | | |')
    print('\n### 2. Шаблоны тренировки\n| источник по правилу | драйвер | итог | записей |\n|---|---|---|---|')
    for (src, era, v), n in sorted(pat.items()): print(f'| {src} | {era} | {v} | {n} |')
    for k, v in ex.items():
        if k[0] == 'шаблоны':
            for e in v[:8]: print(f'  {k[1]}, {k[2]}: {e}')
    print('\n### 3. Состояние прихода к первому скрипту: регистры, которые читает генератор')
    same = [r for r, x in arr.items() if not x['иначе'] and x['как у NVIDIA']]
    print(f'как у NVIDIA во всех записях, где регистр виден: {len(same)} регистров' + (': ' + ' '.join(f'{r:06x}' for r in same) if detail else ''))
    for r, x in sorted(arr.items()):
        if not x['иначе']: continue
        print(f"  0x{r:06x}: как у NVIDIA {x['как у NVIDIA']}, иначе {x['иначе']}" + (f", у нас не определено {x['у нас не определено']}" if x['у нас не определено'] else ''))
        for k, n in ex[('приход', r)].most_common(4 if not detail else 20): print(f'       {k} ×{n}')
        if detail: print('       записи:', ' '.join(ex[('приход-где', r)][:30]))


# биты, которые ведёт само железо: считанный уровень линий GPIO (бит 2 каждой тетрады), результаты тренировки (младшие
# 16 бит 0x10fb04/08 — скрипт обнуляет их перед пуском PLL, после тренировки там задержки), показания PLL (биты 16–17).
# Генератор обязан читать эти регистры с железа прямо перед сборкой: вести их «в уме» от скрипта к скрипту нельзя.
HWBITS = {0x00e104: 0x44444444, 0x00e108: 0x44444444, 0x00e280: 0x44444444, 0x00e284: 0x44444444,
          0x10fb04: 0xffff, 0x10fb08: 0xffff, 0x132000: 0x30000, 0x10fe20: 0x30000}

def chaincheck(labs, S, inv, key, detail=False):
    """сверка «цепочкой»: проверяется вся связка «записи хоста после скрипта → записи хоста до следующего → скрипт».
    От состояния при пуске скрипта k состояние ведётся САМИМИ правилами (скрипт NVIDIA k → host_post → host_pre для
    скрипта k+1), и от него собирается скрипт k+1; он должен совпасть со скриптом NVIDIA k+1 слово в слово. Биты,
    которые меняет само железо (HWBITS), берутся из записи. Только пары подряд идущих скриптов драйвера 390."""
    used = set(); _cur, _dif = Gen.cur, Gen._differs
    def cur_(self, reg): used.add(reg); return _cur(self, reg)
    def dif_(self, st, reg, val): used.add(reg); return _dif(self, st, reg, val)
    perb = collections.OrderedDict(); dreg = collections.Counter(); dex = {}; dlab = {}
    for lab in labs:
        try: pk = pick_board(lab, S, inv, key)
        except Exception: pk = None
        if pk is None: continue
        B, ctx = pk; g2c = B.chip in ('GF110', 'GF114', 'GF116'); pb = perb.setdefault((B.chip, B.bid[:4]), collections.Counter())
        info = []
        for s in ctx:
            try: info.append(classify(B, s))
            except Exception: info.append(None)
        for i in range(len(ctx) - 1):
            a, b = info[i], info[i + 1]
            if a is None or b is None: continue
            if not any(op == 0x3a for op, x in ctx[i]['ops']) or not any(op == 0x3a for op, x in ctx[i + 1]['ops']): continue
            st, rec, cur_real, cur_pll, tgt, parts, disp = a
            st2, rec2, cur_real2, cur_pll2, tgt2, parts2, disp2 = b
            if tgt is None or tgt2 is None or cur_real2 is None: continue
            M = dict(st); miss = []
            def put(r, v):
                M[r] = v & 0xffffffff
                if 0x10f000 <= r < 0x110000:
                    for p_ in range(8):
                        kk = PART0 + p_ * 0x1000 + (r & 0xfff)
                        if kk in M or p_ in parts: M[kk] = v & 0xffffffff
            def get(r):
                if r in M: return M[r]
                if PART0 <= r < PART1 and (0x10f000 | (r & 0xfff)) in M: return M[0x10f000 | (r & 0xfff)]
                miss.append(r); return 0
            for t in rec:
                if t[0] == 'W': put(t[1], t[2])
            for k_ in range(len(host_post(B, get, tgt, g2c))):
                r, v = host_post(B, get, tgt, g2c)[k_]; put(r, v)
            for r, v in host_pre(B, get, tgt2, bool(get(0x1373f0) & 2)): put(r, v)
            for r in set(miss): M.pop(r, None)                 # значение до наших записей в записи не видно — не сравниваем
            for r, m_ in HWBITS.items():
                if r in M and r in st2: M[r] = (M[r] & ~m_) | (st2[r] & m_)
            mine = dict(st2); mine.update(M)
            vsrc, wrap = policy(B, st2, rec2, tgt2)
            used.clear(); Gen.cur, Gen._differs = cur_, dif_
            try: toks = generate(B, mine, cur_real2, tgt2, parts2, disp2, vsrc, wrap, g2c)[0]
            except Exception: toks = None
            finally: Gen.cur, Gen._differs = _cur, _dif
            try: toks_nv = generate(B, st2, cur_real2, tgt2, parts2, disp2, vsrc, wrap, g2c)[0]
            except Exception: toks_nv = None
            if toks is None or toks_nv is None: continue
            ok_nv = norm(toks_nv) == norm(rec2); ok = norm(toks) == norm(rec2)
            pb['пар'] += 1; pb['от состояния NVIDIA'] += ok_nv; pb['от своего состояния'] += ok
            diff = [(r, M[r], st2[r]) for r in sorted(used) if r in M and r in st2 and M[r] != st2[r]]
            for r, x, y in diff:
                dreg[r] += 1; dex.setdefault(r, collections.Counter())[f'у нас {x:08x}, у NVIDIA {y:08x}'] += 1
                dlab.setdefault(r, []).append(f'{lab}:{i + 1}')
            if ok_nv and not ok and detail:
                print(f'  {lab} скрипт {i + 1} (→{tgt2}), через {ctx[i + 1]["t_run"] - ctx[i]["t_run"]:.1f} с после →{tgt}: от своего состояния не совпал; состояние расходится в: ' + (' '.join(f'{r:06x}:{x:08x}/{y:08x}' for r, x, y in diff[:10]) or '—'))
    print('| чип | плата | пар подряд идущих скриптов | скрипт от состояния NVIDIA совпал | от состояния, которое вели сами, совпал |\n|---|---|---|---|---|')
    tot = collections.Counter()
    for (chip, bid), c in perb.items():
        if c['пар']: print(f"| {chip} | {bid} | {c['пар']} | {c['от состояния NVIDIA']} | {c['от своего состояния']} |")
        for k in c: tot[k] += c[k]
    print(f"\nВсего пар {tot['пар']}: от состояния NVIDIA совпало {tot['от состояния NVIDIA']}, от состояния, которое вели сами, — {tot['от своего состояния']}")
    print('Регистры-входы генератора, где своё состояние разошлось с состоянием NVIDIA при пуске следующего скрипта:')
    for r, n in dreg.most_common(30):
        print(f'  0x{r:06x} ×{n}: ' + '; '.join(f'{k} ×{m}' for k, m in dex[r].most_common(3)) + (f'   [{" ".join(dlab[r][:8])}]' if detail else ''))


# ---------------------------------------------------------------- выгрузка для стенда ядра на C
# Ядро генератора на C (lab/memgen-gddr5-core.c) сверяется с этим файлом слово в слово. Для стенда выгружаются: плата так,
# как её видит генератор (всё, что он берёт из VBIOS), состояния регистров и ожидаемый результат — записи хоста «до»,
# слова скрипта в формате NVIDIA, записи хоста «после», замечания.
NOTE_KEYS = ('но набора таблиц', 'таблицы отличаются ещё', 'поколение чипа не определено', 'частота опорного генератора',
             'уровень на PLL без согласования', 'задана задержка записи', 'в скрипте с участием PLL', 'нет поля cfg_pwrd_val',
             'нет времени установления', 'другая сила выходов', 'переход PLL → PLL', 'нет байта 13', 'нет байта 12',
             'задержки 0x10f644/0x10f640 на уровне PLL', 'тренировка в два приёма', 'меняется только вторая',
             'бит 11 регистра 0x10f200 в конце не ставится', 'делитель не даёт нужную частоту точно')
BOOT_KINDS = ('правило', 'постоянная', 'без правила', 'шаблон')

def note_mask(notes):
    m = 0
    for s in notes:
        k = [i for i, key in enumerate(NOTE_KEYS) if key in s]
        if len(k) != 1: raise RuntimeError('замечание без кода: ' + s)
        m |= 1 << k[0]
    return m

def pack(toks):
    """токены → слова скрипта в формате NVIDIA: подряд идущие записи — одной операцией 0x21"""
    out = []; run = None
    for t in toks:
        if t[0] == 'W':
            if run is None: run = len(out); out.append(0x00010021)
            out += [t[1], t[2]]; out[run] += 0x00020000
        else:
            run = None; out += [(1 + len(t[2])) << 16 | t[1]] + list(t[2])
    return out

def words_of(s):
    """слова записанного скрипта NVIDIA как они были"""
    out = []
    for op, a in s['ops']: out += [(1 + len(a)) << 16 | op] + list(a)
    return out

def board_lines(B):
    """плата так, как её видит ядро на C (struct lab_g5_board): всё, что генератор берёт из VBIOS"""
    vb = B.vb; out = []
    if not (12 <= vb.rs <= 16 and 14 <= vb.rl <= 16 and 25 <= vb.tl <= 32 and 1 <= vb.rc <= 8):
        raise ValueError('таблицы памяти непривычного размера')
    slots = [0] + sorted(k for k in B.sets if k)
    if len(slots) > 4: raise ValueError('видов памяти больше четырёх')
    if any(B.sets[k] >= vb.rn for k in slots): raise ValueError('набора ramcfg с таким номером в таблице нет')
    pslot = [(0 if not B.kinds.get(p_, 0) else slots.index(B.kinds[p_]) if B.kinds[p_] in B.sets else 255) for p_ in range(16)]
    pad = lambda x, n: (bytes(x) + bytes(n))[:n].hex()
    tabs = []
    for k in slots:
        t = []
        for i in range(vb.rc):
            T, R, M = vb.row(i, B.sets[k])
            t.append((M, R, T if T is not None else bytes(vb.tl)))
        tabs.append(t)
    out.append(f'dims {vb.rs} {vb.rc} {len(slots)} {vb.tc} {B.raw} {vb.init_col} ' +
               ' '.join(str(B.sets[k]) for k in slots))
    out.append('partslot ' + ' '.join(str(x) for x in pslot))
    fl = sorted(B.flags.items())
    if len(fl) > 16: raise ValueError('уровней больше шестнадцати')
    out.append(f'lv {len(fl)} ' + ' '.join(f'{f} {x}' for f, x in fl))
    for i in range(vb.rc):
        out.append('M ' + pad(tabs[0][i][0], 16))
        for j in range(len(slots)):
            out.append('R ' + pad(tabs[j][i][1], 16)); out.append('T ' + pad(tabs[j][i][2], 32))
    for typ in (0x04, 0x0c):
        q = B.pll.get(typ)
        out.append('pll ' + ('0 0 0 0 0 0 0 0 0 0 0 0' if q is None else '1 ' + ' '.join(str(q[k]) for k in ('min_vco', 'max_vco', 'min_in', 'max_in', 'min_m', 'max_m', 'min_n', 'max_n', 'min_p', 'max_p')) + f" {q['ref'][-1]}"))
    for fn in (0x18, 0x2e):
        q = B.gpio.get(fn)
        out.append('gpio ' + ('0 0 0 0 0' if q is None else f'1 {q[0]:x} {q[1]} {q[2]} {q[3]}'))
    out.append(f'hdr {int(B.settle is not None)} {B.settle or 0} {int(B.pwrd is not None)} {B.pwrd or 0:x}')
    v13 = int(vb.rs > 13 and B.varies(lambda L: lo(L['R'][13])))
    out.append(f'flags {int(B.big)} {int(B.split_train)} {v13} {int(0x10f440 in vb.devinit)} {vb.init_mr0[0]:x} {vb.init_mr0[1]:x}')
    for off in (0x644, 0x640):
        have = [PART0 + p_ * 0x1000 + off in vb.unk1c for p_ in range(16)]
        out.append('delay ' + f'{sum(1 << p_ for p_ in range(16) if have[p_]):x} ' + ' '.join(f'{vb.unk1c.get(PART0 + p_ * 0x1000 + off, 0):x}' for p_ in range(16)))
    T, why = train_tables(vb.rom, B.idx)
    if T is not None and all(k in T for k in (0, 1, 6, 7, 8, 9)):
        out.append('pat 1')
        for k in (0, 1, 6, 7, 8, 9): out.append('p ' + ' '.join(f'{x & 0xffffffff:x}' for x in T[k][:0x30]))
    else:
        out.append('pat 0')
    return out

def case_run(B, st, tgt, parts, disp, vsrc, wrap, gen2):
    """эталонный результат одного перехода для стенда: (до, слова, после, код замечаний, сбой, регистры без состояния)"""
    try:
        cur_real, cur_pll = mem_now(B, st)
        pre, toks, post, notes, miss = transition(B, st, cur_real, tgt, parts, disp, vsrc, wrap, gen2)
        return pre, pack(toks), post, note_mask(notes), 0, miss
    except RuntimeError: raise
    except Exception: return [], [], [], 0, 1, []

class CaseFile:
    """файл случаев для стенда ядра на C: платы (как их видит генератор), состояния регистров, случаи с ожидаемым
    результатом эталона"""
    def __init__(self):
        self.L = []; self.nb = self.ns = self.nc = 0; self.boards = {}; self.stat = collections.Counter()
    def board(self, B):
        """номер платы в файле; None — плату выгрузить нельзя (таблицы непривычного размера и т. п.)"""
        if B.bid not in self.boards:
            try: bl = board_lines(B)
            except Exception as e: self.stat[f'плата не выгружена ({type(e).__name__})'] += 1; self.boards[B.bid] = None; return None
            self.nb += 1; self.boards[B.bid] = self.nb; self.L.append(f'board {self.nb} {B.chip} {B.bid[:4]}'); self.L.extend(bl)
        return self.boards[B.bid]
    def state(self, st):
        self.ns += 1; self.L.append(f'state {self.ns} {len(st)}'); self.L.extend(f'{a:x} {v:x}' for a, v in sorted(st.items())); return self.ns
    def case(self, tag, bid, sid, B, st, tgt, parts, disp, vsrc, wrap, gen2, nv=None):
        pre, scr, post, nm, err, miss = case_run(B, st, tgt, parts, disp, vsrc, wrap, gen2)
        self.nc += 1; L = self.L
        wm, wv = (0, 0) if wrap is None else (1, int(wrap or 0))
        L.append(f'case {self.nc} {bid} {sid} {tag}')
        L.append(f'in {tgt} {vsrc or 0} {wm} {wv:x} {-1 if gen2 is None else int(gen2)} {0 if not disp else 2 if disp == "vblank" else 1} {sum(1 << p_ for p_ in parts):x}')
        L.append(f'pre {len(pre)} ' + ' '.join(f'{a:x} {v & 0xffffffff:x}' for a, v in pre))
        L.append(f'scr {len(scr)} ' + ' '.join(f'{x & 0xffffffff:x}' for x in scr))
        L.append(f'post {len(post)} ' + ' '.join(f'{a:x} {v & 0xffffffff:x}' for a, v in post))
        L.append(f'res {nm:x} {err} {len(miss)} ' + ' '.join(f'{a:x}' for a in miss))
        L.append(f'nv {len(nv or [])} ' + ' '.join(f'{x:x}' for x in nv or []))
        self.stat['случаев'] += 1; self.stat['эталон не собрал'] += err
        for k in range(len(NOTE_KEYS)):
            if nm >> k & 1: self.stat[f'замечание {k}'] += 1
        return scr
    def boot(self, lab, bid, B, P, gg):
        get = lambda a: P.get(a, 0)
        try: items = host_boot(B, get, gg); err = 0
        except Exception: items = []; err = 1
        sid = self.state(P)
        self.L.append(f'boot {lab} {bid} {sid} {-1 if gg is None else int(gg)} {err}')
        self.L.append(f'out {len(items)} ' + ' '.join(f'{a:x} {v & 0xffffffff:x} {BOOT_KINDS.index(kind)}' for a, v, kind, note in items))
        self.stat['случаев «до первого скрипта»'] += 1
    def save(self, path):
        with open(path, 'w') as fo: fo.write('\n'.join(self.L) + '\nend\n')
    def summary(self):
        notes = ' '.join(f'{k}:{self.stat[f"замечание {k}"]}' for k in range(len(NOTE_KEYS)))
        return (f'плат {self.nb}, состояний {self.ns}; ' + '; '.join(f'{k} {v}' for k, v in self.stat.items() if not k.startswith('замечание'))
                + f'; замечания по номерам (номер:случаев) {notes}')

def boot_state(B, lab):
    """состояние после включения для части «до первого скрипта»: первое чтение хоста, иначе сценарии VBIOS; None — нет кеша"""
    f = os.path.join(OUT, 'gddr5gen', 'boot', lab.replace('#', '_') + '.json')
    if not os.path.exists(f): return None
    b = json.load(open(f)); P = {int(a, 16): v[1] for a, v in b['first'].items() if v[0] == 'R'}
    for a, v in B.vb.devinit.items():
        if a not in P and a not in B.vb.devinit_unsure: P[a] = v
    return P

def cases(labs, S, inv, key, out_path, synth=False):
    """файл случаев для стенда. Основной набор — по одному случаю на каждый разный скрипт каждой записи (оба поколения
    драйвера) плюс часть «до первого скрипта»; synth — дополнительно искусственные случаи: от тех же состояний все цели,
    все источники напряжения, все состояния экрана (у них нет записи NVIDIA, сверяется только C с эталоном)."""
    cf = CaseFile(); stat = cf.stat
    for lab in labs:
        try: pk = pick_board(lab, S, inv, key)
        except Exception: pk = None
        if pk is None: continue
        B, ctx = pk; bid = cf.board(B)
        if bid is None: continue
        seen = set(); g2c = B.chip in ('GF110', 'GF114', 'GF116'); done = collections.Counter()
        for i, s in enumerate(ctx):
            new = any(op == 0x3a for op, a in s['ops'])
            try: st, rec, cur_real, cur_pll, tgt, parts, disp = classify(B, s)
            except Exception: continue
            k = (json.dumps(s['ops']), st.get(0x10f290), st.get(0x1373f0), st.get(0x137310))
            if k in seen or tgt is None or cur_real is None: continue
            seen.add(k)
            vsrc, wrap = policy(B, st, rec, tgt)
            g2s = gen2_by_state({int(a, 16): v for a, v in s['st'].items()})
            g2 = g2c if g2s is None else None
            sid = cf.state(st)
            scr = cf.case(f'{lab}:{i}:{"new" if new else "old"}', bid, sid, B, st, tgt, parts, disp, vsrc, wrap, g2, words_of(s))
            if new:
                stat['скриптов драйвера 390'] += 1
                same = norm(toks_of(s)) == norm(toks_of(dict(ops=unpack(scr))))
                stat['из них эталон = NVIDIA по смыслу'] += same; stat['из них эталон = NVIDIA по словам'] += same and scr_eq(scr, words_of(s))
            if synth:
                # Replay the same transition with an init command left in MR0.
                # Compare the entire script against the original recorded state.
                cold = {**st, 0x10f300: 0x00e00020}
                retry = cf.case(f'{lab}:{i}:synth-mr0', bid, cf.state(cold), B, cold,
                                tgt, parts, disp, vsrc, wrap, g2)
                if retry != scr:
                    raise ValueError(f'{lab}:{i}: MR0 recovery changed the script')
                stat['искусственных'] += 1
                cl = snap(sorted(B.lv), cur_real)
                if done[(cl, cur_pll)] >= 2: continue
                done[(cl, cur_pll)] += 1
                lv = sorted(B.lv); top = lv[-1]
                for t2 in lv:
                    combos = [(None, 'vblank', None, None), (t2, 'on', None, None), (top, None, None, None), (lv[0], 'vblank', None, False),
                              (lv[len(lv) // 2], 'vblank', True, 0x7e76), (t2, 'vblank', False, None), (None, None, None, None)]
                    for vs, dp, gg, wr in combos:
                        cf.case(f'{lab}:{i}:synth', bid, sid, B, st, t2, parts, dp, vs, wr, gg)
                        stat['искусственных'] += 1
                # те же переходы при другом наборе активных разделов (один раздел; все, кроме первого)
                for pp in ([parts[0]], parts[1:]):
                    if pp and pp != parts: cf.case(f'{lab}:{i}:synth-parts', bid, sid, B, st, tgt, pp, disp, vsrc, wrap, g2); stat['искусственных'] += 1
        # часть «до первого скрипта»
        P = boot_state(B, lab)
        if P is not None and ctx:
            g2 = gen2_by_state(P)
            if g2 is None: g2 = g2c
            for gg in (g2, None): cf.boot(lab, bid, B, P, gg)
    cf.save(out_path)
    print(cf.summary())

def stress_regions(B):
    """места образа VBIOS, откуда генератор берёт данные: [(смещение, длина, вес)] — для «трясучки»"""
    vb = B.vb; rom = vb.rom; r8, r16, r32 = rom.r8, rom.r16, rom.r32; reg = []
    def add(o, n, w):
        if n > 0 and 0 <= o < len(vb.b): reg.append((o, n, w))
    add(vb.rammap, vb.rh, 3)
    for i in range(vb.rc):
        e = vb.rammap + vb.rh + i * (vb.rl + vb.rn * vb.rs)
        add(e, vb.rl, 8); add(e + vb.rl + B.idx * vb.rs, vb.rs, 10)
        try: r1 = r8(e + vb.rl + B.idx * vb.rs + 1)
        except IndexError: r1 = 0xff
        if r1 < vb.tc: add(vb.timing + vb.th + r1 * vb.tl, vb.tl, 10)
        for k, s_ in B.sets.items():
            if k: add(e + vb.rl + s_ * vb.rs, vb.rs, 3)
    add(vb.timing, vb.th, 1); add(vb.po, 0x20, 1); add(rom.bit, 12, 1)
    try:
        perf = rom.A(r32(vb.po)); hdr, ln, ssz, snr, cnt = (r8(perf + k) for k in (1, 2, 3, 4, 5)); add(perf, hdr, 1)
        for i in range(cnt):
            e = perf + hdr + i * (ln + snr * ssz); add(e, 1, 1); add(e + ln + 5 * ssz, 2, 25)
        ver_c, ln, off = rom.ent['C']; off = rom.A(off); data = rom.A(r32(off) if ver_c == 2 else r16(off + 8))
        hdr, ln, cnt = r8(data + 1), r8(data + 2), r8(data + 3); add(data, hdr, 1)
        for i in range(cnt):
            d = data + hdr + i * ln
            if r8(d) in (0x04, 0x0c): add(d, ln, 3); add(rom.A(r16(d + 1)), 14, 4)
        if 'M' in rom.ent:
            ver, ln, off = rom.ent['M']; o = rom.A(off); add(o, ln, 2)
            if ver == 2 and ln >= 5 and r16(o + 3):
                t = rom.A(r16(o + 3)); add(t, r8(t + 1) + r8(t + 2) * r8(t + 3), 6)
            if ver == 2 and ln >= 17 and r32(o + 13):
                q = rom.A(r32(o + 13)); add(q, r8(q + 1) + r8(q + 2) * r8(q + 3), 3)
            if ver == 2 and ln > 0x0c:
                for k in (5, 9):
                    if r32(o + k): add(rom.A(r32(o + k)), 0x60, 2)
        if 'I' in rom.ent: add(rom.A(rom.ent['I'][2]), rom.ent['I'][1], 1)
        for sc in rom.scripts()[:8]: add(rom.A(sc), 0x40, 1)
        if r16(vb.po + 0x1c): add(rom.A(r16(vb.po + 0x1c)), 0x80, 2)
        base = rom.base; dcb = base + r16(base + 0x36); add(dcb, 0x10, 1)
        if r8(dcb + 1) >= 0x0c and r16(dcb + 0x0a):
            gp = base + r16(dcb + 0x0a); add(gp, r8(gp + 1) + r8(gp + 2) * r8(gp + 3), 3)
    except (IndexError, struct.error, KeyError):
        pass
    return reg

def stress(labs, S, inv, key, out_dir, per_board=40, seed=20261208):
    """«трясучка»: образы VBIOS плат записей с испорченными наугад байтами (в таблицах, откуда генератор берёт данные) —
    и по ним то же, что по настоящим образам: плата глазами эталона (для сверки разбора VBIOS на C) и переходы от
    состояний записей (для сверки ядра генератора). Нужна, чтобы ядро на C и эталон сошлись и там, куда записи не
    заходят: отказы, редкие ветви, замечания. Набор воспроизводим (seed). Пишет в out_dir образы NNNNN.rom, boards.lst,
    boards-py.txt и cases.txt; образы — производные от чужих VBIOS, в хранилище не идут."""
    import random
    rr = random.Random(seed); cf = CaseFile(); lst = []; txt = []; done = set(); stat = collections.Counter()
    os.makedirs(out_dir, exist_ok=True)
    for lab in labs:
        try: pk = pick_board(lab, S, inv, key)
        except Exception: pk = None
        if pk is None: continue
        B0, ctx = pk
        if B0.bid in done: continue
        done.add(B0.bid)
        raw = {(int(x, 16) >> 2) & 0xf for x in inv[lab]['strap']}.pop()
        img = open(B0.rom, 'rb').read(); regs = stress_regions(B0); wts = [w * n for o, n, w in regs]
        # состояния записи: по одному на каждое сочетание «уровень сейчас, источник такта»
        sts = {}
        for i, s in enumerate(ctx):
            try: st, rec, cur_real, cur_pll, tgt, parts, disp = classify(B0, s)
            except Exception: continue
            if cur_real is None or not parts: continue
            sts.setdefault((snap(sorted(B0.lv), cur_real), cur_pll), (i, st, parts))
        sts = list(sts.values())[:4]
        if not sts: continue
        variants = []        # (метка, состояние, разделы, номер состояния в файле — заводится при первом случае)
        for i, st, parts in sts:
            variants.append([f'{lab}:{i}', st, parts, None])
            thin = {a: v for a, v in st.items() if rr.random() > 0.03}
            variants.append([f'{lab}:{i}:thin', thin, parts, None])
            if 0x1373f0 in st:
                # источник такта «наоборот»; у состояния на делителе коэффициенты PLL памяти пустые — ставятся какие-нибудь
                flip = dict(st); flip[0x1373f0] ^= 2
                if flip[0x1373f0] & 2 and not (flip.get(0x132004, 0) & 0xff and flip.get(0x132004, 0) & 0x3f0000):
                    flip[0x132004] = rr.choice((0x00012e08, 0x00021708, 0x00010b06, 0x00000000))
                variants.append([f'{lab}:{i}:flip', flip, parts, None])
            no76 = {a: v for a, v in st.items() if a not in (0x100760, 0x100764, 0x100768, 0x101000)}
            variants.append([f'{lab}:{i}:no76', no76, parts, None])
        P = boot_state(B0, lab)
        for k in range(per_board):
            b = bytearray(img)
            for _ in range(rr.choice((1, 1, 1, 2, 2, 3)) if k else 0):          # первый «испорченный» образ — нетронутый
                o, n, w = rr.choices(regs, wts)[0]; o += rr.randrange(n)
                if o >= len(b): continue
                m = rr.random()
                if m < 0.5: b[o] ^= 1 << rr.randrange(8)
                elif m < 0.8: b[o] = rr.randrange(256)
                else: b[o] = rr.choice((0, 0xff))
            p = os.path.join(out_dir, f'{len(lst):05d}.rom'); open(p, 'wb').write(b)
            tag = f's{len(lst):05d}/{raw}'; lst.append(f'{p}\t{raw}\t{tag}'); stat['образов'] += 1
            try: B = Board(p, raw, chip=B0.chip, lab=lab); lines = board_lines(B)
            except RecursionError: txt += [f'board {tag}', 'fail']; stat['эталон не разобрал (глубина вложенности)'] += 1; continue
            except Exception: txt += [f'board {tag}', 'fail']; stat['эталон не разобрал'] += 1; continue
            txt += [f'board {tag}'] + lines; stat['эталон разобрал'] += 1
            bid = cf.board(B)
            if bid is None: continue
            lv = [f for f in sorted(B.lv) if f] or [324]
            for _ in range(12):
                v = rr.choice(variants)
                if v[3] is None: v[3] = cf.state(v[1])
                name, st, parts, sid = v
                tgt = rr.choice(lv + lv + lv + [rr.randrange(30, 2600), rr.randrange(1, 60), rr.randrange(2100, 16384)])
                vsrc = rr.choice((None, None, tgt, lv[-1], rr.choice(lv), rr.randrange(30, 2600)))
                disp = rr.choice((None, 'on', 'vblank', 'vblank')); gen2 = rr.choice((None, None, True, False))
                wrap = rr.choice((None, None, None, 0x7e76, False))
                pp = rr.choice((parts, parts, parts, [parts[0]], parts[1:] or parts, sorted(set(parts) | {rr.randrange(16)})))
                cf.case(f'{name}:stress', bid, sid, B, st, tgt, pp, disp, vsrc, wrap, gen2)
            if P is not None: cf.boot(lab, bid, B, P, rr.choice((None, True, False)))
    open(os.path.join(out_dir, 'boards.lst'), 'w').write('\n'.join(lst) + '\n')
    open(os.path.join(out_dir, 'boards-py.txt'), 'w').write('\n'.join(txt) + '\n')
    cf.save(os.path.join(out_dir, 'cases.txt'))
    print('; '.join(f'{k} {v}' for k, v in stat.items())); print(cf.summary())

def unpack(words):
    """слова скрипта → операции (код, аргументы), как в кеше записей"""
    i, ops = 0, []
    while i < len(words):
        ln, op = words[i] >> 16, words[i] & 0xffff; ops.append((op, list(words[i + 1:i + ln]))); i += max(ln, 1)
    return ops

def scr_eq(a, b):
    """равенство слов двух скриптов без учёта показаний PLL (биты 16–17 значения, записываемого в 0x132000)"""
    if len(a) != len(b): return False
    return pack(norm(toks_of(dict(ops=unpack(a))))) == pack(norm(toks_of(dict(ops=unpack(b))))) and [x >> 16 for x in a if x & 0xffff == 0x21] == [x >> 16 for x in b if x & 0xffff == 0x21]

def boards_dump(dirs, out_dir):
    """выгрузка для сверки разбора VBIOS на C: по всем образам Fermi в каталогах dirs — плата для каждого ремешка с памятью
    GDDR5. В out_dir пишутся boards.lst (путь, ремешок, метка — файл местный, с путями, в хранилище не идёт) и
    boards-py.txt (плата глазами эталона либо причина отказа)."""
    seen = set(); lst = []; txt = []; stat = collections.Counter()
    for a in dirs:
        for d, _, fs in os.walk(a):
            for f in sorted(fs):
                if f.endswith('.eml') or not (f.lower().endswith(('.rom', '.bin')) or 'vbios' in f.lower()): continue
                p = os.path.join(d, f)
                try: b = open(p, 'rb').read()
                except OSError: continue
                h = hashlib.sha256(b).hexdigest()
                if h in seen or len(b) < 0x4000 or b.find(b'\xff\xb8BIT') < 0: continue
                seen.add(h); stat['образов с таблицей BIT'] += 1
                # ремешки, для которых таблица типов памяти VBIOS называет память GDDR5 (тип 3)
                try:
                    rom = mg.vd.Rom(b); ver, ln, off = rom.ent['M']; o = rom.A(off); r8, r16 = rom.r8, rom.r16
                    t = rom.A(r16(o + 3)) if ver == 2 and ln >= 5 and r16(o + 3) else None
                    if t is None or r8(t) != 0x10: continue
                    th, tl, tc = r8(t + 1), r8(t + 2), r8(t + 3)
                    raws = sorted({r8(t + th + i * tl) >> 4 for i in range(tc) if (r8(t + th + i * tl) & 0x0f) == 3})
                except Exception: continue
                for raw in raws:
                    tag = f'{h[:8]}/{raw}'
                    lst.append(f'{p}\t{raw}\t{tag}'); stat['вариантов «образ + ремешок» с GDDR5'] += 1
                    try: lines = board_lines(Board(p, raw)); txt.append(f'board {tag}'); txt.extend(lines); stat['эталон разобрал'] += 1
                    except Exception as e: txt.append(f'board {tag}'); txt.append('fail'); stat['эталон не разобрал'] += 1
    os.makedirs(out_dir, exist_ok=True)
    open(os.path.join(out_dir, 'boards.lst'), 'w').write('\n'.join(lst) + '\n')
    open(os.path.join(out_dir, 'boards-py.txt'), 'w').write('\n'.join(txt) + '\n')
    print('; '.join(f'{k} {v}' for k, v in stat.items()))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]; detail = '--detail' in sys.argv
    if args and args[0] == 'boards':
        return boards_dump(args[2:], args[1])
    S = json.load(open(OUT + '/scripts.json')); inv = json.load(open(OUT + '/inventory.json')); key = json.load(open(OUT + '/inventory-key.json'))
    labs = args[1:] or [l for l, d in sorted(S.items(), key=lambda kv: (kv[1]['chip'], int(kv[0].split('#')[1])))
                        if d['gen'] == 'Fermi' and d['type'] == 'GDDR5' and os.path.exists(os.path.join(OUT, 'gddr5gen', l.replace('#', '_') + '.json'))]
    if args and args[0] in ('cases', 'stress'):
        labs = args[2:] or [l for l, d in sorted(S.items(), key=lambda kv: (kv[1]['chip'], int(kv[0].split('#')[1])))
                            if d['gen'] == 'Fermi' and d['type'] == 'GDDR5' and os.path.exists(os.path.join(OUT, 'gddr5gen', l.replace('#', '_') + '.json'))]
        if args[0] == 'stress':
            return stress(labs, S, inv, key, args[1], per_board=int(os.environ.get('STRESS_N', '40')), seed=int(os.environ.get('STRESS_SEED', '20261208')))
        return cases(labs, S, inv, key, args[1], synth='--synth' in sys.argv)
    if args and args[0] == 'hostcheck':
        return hostcheck(labs, S, inv, key, old='--old' in sys.argv, detail=detail)
    if args and args[0] == 'hostseq':
        return hostseq(labs, S, inv, key, detail=detail)
    if args and args[0] == 'bootcheck':
        return bootcheck(labs, S, inv, key, detail=detail)
    if args and args[0] == 'chaincheck':
        return chaincheck(labs, S, inv, key, detail=detail)
    tot = collections.Counter(); perboard = collections.OrderedDict(); diffreg = collections.Counter()
    for lab in labs:
        rs = roms(lab, key); raw = {(int(s, 16) >> 2) & 0xf for s in inv[lab]['strap']}
        if not rs or len(raw) != 1: print(f'## {lab}: пропуск (образов VBIOS {len(rs)}, ремешков {len(raw)})'); continue
        ctx = json.load(open(os.path.join(OUT, 'gddr5gen', lab.replace('#', '_') + '.json'))); raw = raw.pop(); cand = []
        for r in rs:
            try: cand.append(Board(r, raw, chip=CHIP.get(S[lab]['chip'], '?'), lab=lab))
            except Exception as e: print(f'## {lab}: образ VBIOS не разобран ({type(e).__name__}) — в нём нет таблиц памяти в открытом виде')
        if not cand: continue
        if len(cand) > 1:
            # в записи несколько образов VBIOS: берётся тот, чьи тайминги уровней встречаются в скриптах записи
            seen290 = {a[k + 1] for s_ in ctx for op, a in s_['ops'] if op == 0x21 for k in range(0, len(a), 2) if a[k] == 0x10f290}
            cand.sort(key=lambda b_: -len(seen290 & {t290(L['T']) for L in b_.lv.values()}))
            print(f'## {lab}: образов VBIOS {len(cand)}, взят {cand[0].bid[:4]} (таймингов из записи в нём {len(seen290 & {t290(L["T"]) for L in cand[0].lv.values()})} из {len(seen290)}; в следующем — {len(seen290 & {t290(L["T"]) for L in cand[1].lv.values()})})')
        B = cand[0]
        seen = set(); pb = perboard.setdefault((B.chip, B.bid), collections.Counter())
        for i, s in enumerate(ctx):
            new = any(op == 0x3a for op, a in s['ops'])
            if not new and '--old' not in sys.argv: continue
            st, rec, cur_real, cur_pll, tgt, parts, display = classify(B, s)
            k = (json.dumps(s['ops']), st.get(0x10f290), st.get(0x1373f0), st.get(0x137310))
            if k in seen: continue
            seen.add(k)
            if tgt is None or cur_real is None: print(f'  {lab} скрипт {i}: уровень не определён'); pb['не определён'] += 1; continue
            vsrc, wrap = policy(B, st, rec, tgt)
            g2s, g2c = gen2_by_state({int(a, 16): v for a, v in s['st'].items()}), B.chip in ('GF110', 'GF114', 'GF116')
            if g2s is not None: tot['признак поколения прочитан'] += 1; tot['признак поколения совпал с чипом'] += g2s == g2c
            try: toks, notes, miss = generate(B, st, cur_real, tgt, parts, display, vsrc, wrap, g2c if g2s is None else None)
            except Exception as e:
                print(f'  {lab} скрипт {i}: генератор не собрал ({type(e).__name__}: {e})'); pb['не собран'] += 1; continue
            rec, toks = norm(rec), norm(toks)
            if not new:
                # старый драйвер собирает скрипт иначе (другой порядок шагов, паузы операцией 0x13, нет стробов), поэтому
                # сравнивается не текст, а ИТОГ: значения регистров после скрипта NVIDIA и после скрипта генератора
                # (по всем регистрам, которые писал хоть один из них; регистр строба и команды-импульсы не в счёт)
                pb = perboard.setdefault((B.chip, B.bid + ' стар'), collections.Counter())
                ga, gb = Gen(st, parts), Gen(st, parts)
                for g_, tk in ((ga, rec), (gb, toks)):
                    for t in tk:
                        if t[0] == 'W': g_.w(t[1], t[2], A)
                PULSE = (0x10f090, 0x10f210, 0x10f310, 0x10f314, 0x10f910, 0x10f914, 0x132100, 0x100b0c, 0x611200)
                regs = sorted({t[1] for tk in (rec, toks) for t in tk if t[0] == 'W' and not 0x13d000 <= t[1] < 0x13e000 and t[1] not in PULSE})
                # самые старые драйверы возвращают бит 11 регистра 0x10f200 не в скрипте, а с хоста сразу после него —
                # к итогу NVIDIA добавляется запись хоста в этот регистр (за 0,3 с после пуска). Регистры, которые
                # ведёт хост (HOSTREG), сверяются отдельно командой hostcheck
                for w_, a_, v_, t_ in s['post']:
                    if w_ and a_ == 0x10f200 and t_ - s['t_run'] <= 0.3: ga.w(a_, v_, A)
                known = set(st) | {t[1] for t in rec if t[0] == 'W'}
                seen_reg = lambda r: r in known or (0x10f000 <= r < 0x110000 and any(PART0 + p_ * 0x1000 + (r & 0xfff) in known for p_ in range(16)))
                blind = [r for r in regs if not seen_reg(r)]; pb['не видно в записи'] += len(blind)
                regs = [r for r in regs if seen_reg(r) and r not in HOSTREG]
                msk = lambda r: ~0x00030000 if r == 0x132000 else ~0          # биты состояния PLL не сравниваются
                bad = [(r, ga.cur(r), gb.cur(r)) for r in regs if (ga.cur(r) ^ gb.cur(r)) & msk(r)]
                pb['скриптов'] += 1; pb['совпало'] += not bad; pb['мест расхождения'] += len(bad)
                for r, a_, b_ in bad: diffreg[('итог', f'{r:06x}')] += 1
                print(f'  {lab} скрипт {i} [старый драйвер, итог по регистрам]: {float(cur_real):.0f} МГц ({"PLL" if cur_pll else "делитель"}) → {tgt} МГц: '
                      + ('ИТОГ СОВПАЛ' if not bad else 'расходятся ' + ' '.join(f'{r:06x}: NVIDIA {a_:08x} / генератор {b_:08x}' for r, a_, b_ in bad))
                      + (f'; замечания: {notes}' if notes else ''))
                continue
            same = rec == toks; pb['скриптов'] += 1; pb['совпало'] += same
            Ar = [show(t) for t in rec]; Bg = [show(t) for t in toks]
            sm = difflib.SequenceMatcher(None, Ar, Bg, autojunk=False); nd = 0; lines = []
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == 'equal': continue
                nd += 1
                for t in rec[i1:i2]: diffreg[('NVIDIA', show(t)[:6] if t[0] == 'W' else f'оп{t[1]:02x}')] += 1
                for t in toks[j1:j2]: diffreg[('генератор', show(t)[:6] if t[0] == 'W' else f'оп{t[1]:02x}')] += 1
                lines.append(f'       NVIDIA:    {" ".join(Ar[i1:i2]) or "—"}\n       генератор: {" ".join(Bg[j1:j2]) or "—"}')
            pb['мест расхождения'] += nd
            head = f'  {lab} скрипт {i}: {float(cur_real):.0f} МГц ({"PLL" if cur_pll else "делитель"}) → {tgt} МГц, разделы {parts}, слов NVIDIA {len(rec)}, собрано {len(toks)}: '
            print(head + ('СОВПАЛО' if same else f'мест расхождения {nd}') + (f'; замечания: {notes}' if notes else '') + (f'; нет состояния: {" ".join("%06x" % a for a in miss)}' if miss else ''))
            if not same and detail: print('\n'.join(lines[:40]))
    print('\n| чип | плата | разных скриптов | совпало (новый драйвер — слово в слово, старый — итог по регистрам) | мест расхождения |\n|---|---|---|---|---|')
    for (chip, bid), c in perboard.items():
        if c['скриптов'] or c['не собран']: print(f"| {chip} | {bid[:4]}{' (старый драйвер)' if bid.endswith(' стар') else ''} | {c['скриптов']} | {c['совпало']} | {c['мест расхождения']} |" + (f" не собрано {c['не собран']}" if c['не собран'] else '') + (f" (регистров, чьё значение в записи не видно: {c['не видно в записи']})" if c['не видно в записи'] else ''))
    print(f"\nПризнак поколения чипа по регистрам 0x10076x: прочитан в {tot['признак поколения прочитан']} скриптах, совпал с названием чипа в {tot['признак поколения совпал с чипом']}")
    print('\nЧаще всего расходятся: ' + ', '.join(f'{k[1]} ({k[0]})×{n}' for k, n in diffreg.most_common(40)))

if __name__ == '__main__':
    main()
