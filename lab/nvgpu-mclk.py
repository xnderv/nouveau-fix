#!/usr/bin/env python3
# СКРИПТЫ ПАМЯТИ GDDR5 ИЗ ОТКРЫТОГО КОДА NVIDIA (08.12.2026). В открытом драйвере NVIDIA для платформ Tegra (nvgpu,
# лицензия MIT/GPL, архивы исходников Jetson — см. docs/provenance.md) есть файл gp106/mclk_gp106.c: смена частоты памяти
# дискретного чипа GP106 (GDDR5; стоял рядом с Tegra в автомобильном блоке). В нём — готовые скрипты для того же
# исполнителя в прошивке PMU, что и у Fermi (тот же язык: операции 0x21, 0x2e, 0x34, 0x20, 0x00/0x01/0x15, 0x16),
# таблица образцов обучения линий и код хоста вокруг скрипта. Блок контроллера памяти у GP106 лежит по адресу 0x9a0000,
# разделы — 0x900000 + номер * 0x4000; смещения регистров внутри блока те же, что у Fermi (0x10f000 и 0x110000 +
# номер * 0x1000); регистры такта 0x132xxx / 0x137xxx — по тем же адресам.
# Инструмент разбирает эти скрипты нашим разборщиком и печатает их в адресах Fermi — как свидетеля порядка шагов
# генератора (lab/memgen-gddr5.py). Только чтение файла из архива.
#   python3 -I lab/nvgpu-mclk.py list                — список скриптов и переходов
#   python3 -I lab/nvgpu-mclk.py show ИМЯ            — скрипт по шагам в адресах Fermi
#   python3 -I lab/nvgpu-mclk.py skeleton            — скелет каждого скрипта (события по порядку) и сверка с генератором
#   python3 -I lab/nvgpu-mclk.py pattern             — таблица образцов обучения и порядок её загрузки
import sys, os, re, struct, collections
SRC = os.environ.get('NVGPU_MCLK') or os.path.expanduser(
    '~/Home/nouveau-archive/open-src/nvgpu-r32.7.5-t186/drivers/gpu/nvgpu/gp106/mclk_gp106.c')

def load():
    txt = open(SRC, encoding='utf-8', errors='replace').read()
    scripts = collections.OrderedDict()
    for m in re.finditer(r'static u8 (seq_script_\w+)\[\] = \{(.*?)\};', txt, re.S):
        b = bytes(int(x, 16) for x in re.findall(r'0x([0-9A-Fa-f]{2})', m.group(2)))
        scripts[m.group(1)] = b
    pat = re.search(r'memory_pattern_gp106\[\] = \{(.*?)\n\};', txt, re.S)
    pattern = [(int(a, 16), int(v, 16)) for a, v in re.findall(r'\{\s*0x([0-9a-fA-F]+),\s*0x([0-9a-fA-F]+)\s*\}', pat.group(1))] if pat else []
    trans = collections.OrderedDict()
    for cfg, body in re.findall(r'\[GP106_MEM_CONFIG_GDDR5_(\w+)\] = \{(.*?)\n\t\}', txt, re.S):
        for a, b_, s in re.findall(r'S\((\w+), (\w+), (\w+)\)', body): trans.setdefault(s, []).append((cfg, a, b_))
    return scripts, pattern, trans

def parse(b):
    w = struct.unpack('<%dI' % (len(b) // 4), b[:len(b) // 4 * 4]); i = 0; ops = []
    while i < len(w):
        ln, op = w[i] >> 16, w[i] & 0xffff
        if ln == 0: break
        ops.append((op, list(w[i + 1:i + ln]))); i += ln
        if op == 0x16: break
    return ops

def fermi(a):
    """адрес GP106 → (адрес-аналог Fermi или None, подпись)"""
    if 0x9a0000 <= a < 0x9a1000: return 0x10f000 + (a - 0x9a0000), f'{0x10f000 + (a - 0x9a0000):06x}'
    if 0x9a1000 <= a < 0x9a4000: return None, f'контроллер+{a - 0x9a0000:04x} (у Fermi такого смещения нет)'
    if 0x900000 <= a < 0x920000:
        p, off = (a - 0x900000) // 0x4000, (a - 0x900000) % 0x4000
        if off < 0x1000: return 0x110000 + p * 0x1000 + off, f'{0x110000 + p * 0x1000 + off:06x}'
        return None, f'раздел {p}+{off:04x}'
    return a, f'{a:06x}'

# смысл регистров — из наших карт (docs/2026-11-25/ddr3-field-map.md, docs/2026-11-16/field-map.md) и стандарта памяти
NAME = {0x210: 'автообновление памяти (бит 31)', 0x310: 'команда «обновить»', 0x314: 'команда «закрыть строки»',
        0x090: 'покой интерфейса памяти (самообновление)', 0x200: 'состояние контроллера (бит 11 снимают на время смены)',
        0x300: 'MR0', 0x330: 'MR1', 0x334: 'MR2', 0x338: 'MR3', 0x33c: 'MR4', 0x340: 'MR5', 0x344: 'MR6', 0x348: 'MR7', 0x34c: 'MR8',
        0x290: 'тайминги: RC, RFC, RAS, RP', 0x294: 'тайминги: CL, CWL, RCD', 0x298: 'тайминги: WTR, WR', 0x29c: 'тайминги: XPDLL, CKE, FAW',
        0x2a0: 'тайминги: RRD', 0x910: 'обучение линий: пуск (чтение)', 0x914: 'обучение линий: пуск (запись)', 0x974: 'обучение линий: занято (биты 0–3)',
        0x830: 'приёмный тракт (бит 24 — импульс сброса)', 0x824: 'режим линий', 0x808: 'режим контроллера', 0x800: 'режим контроллера',
        0x65c: 'fbio_delay: какой набор задержек линий данных действует (имя NVIDIA)', 0x8e0: 'fbio_cmd_delay: какой набор задержек командных линий действует (имя NVIDIA)',
        0xeb0: 'fbio_iref_byte_rx_ctrl (имя NVIDIA)', 0x318: 'команда (у Fermi в скриптах нет)'}
CLK = {0x132000: 'PLL памяти: управление (бит 0 — включена, бит 1 — питание снято)', 0x132004: 'PLL памяти: коэффициенты',
       0x132020: 'вторая PLL: управление', 0x132024: 'вторая PLL: коэффициенты', 0x137390: 'захват PLL (бит 1)', 0x137300: 'источник пути делителя',
       0x137310: 'делитель пути', 0x137320: 'источник опоры PLL', 0x137330: 'делитель опоры', 0x1373ec: 'настройка такта памяти',
       0x1373f0: 'переключатель такта памяти (Fermi)', 0x1373f4: 'переключатель такта памяти (GP106)', 0x1373f8: 'такт по разделам'}
def what(a):
    f, lab = fermi(a)
    if a in CLK: return CLK[a]
    if 0x9a0000 <= a < 0x9a1000: return NAME.get(a - 0x9a0000, '')
    if 0x900000 <= a < 0x920000: return NAME.get((a - 0x900000) % 0x4000, '')
    return ''

def events(ops):
    """скелет: значимые события скрипта по порядку (одни и те же имена для GP106 и для Fermi)"""
    ev = []
    def add(x):
        if not ev or ev[-1] != x: ev.append(x)
    for op, a in ops:
        if op == 0x34: add(f'метка времени {a[0]:x}')
        elif op == 0x20: add('доступ к памяти остановлен' if a[0] else 'доступ к памяти возвращён')
        elif op == 0x16: add('конец')
        elif op == 0x15 and len(a) >= 1: pass
        elif op == 0x01:
            f, lab = fermi(a[0])
            if a[0] == 0x137390: add('ждать захвата PLL')
            elif f and (f & 0xfff) == 0x974: add('ждать конца обучения')
        elif op == 0x21:
            for k in range(0, len(a), 2):
                r, v = a[k], a[k + 1]; f, lab = fermi(r); off = (f & 0xfff) if f and 0x10f000 <= f < 0x120000 else None
                if off == 0x200: add('0x200: бит 11 ' + ('стоит' if v & 0x800 else 'снят'))
                elif off == 0x210: add('автообновление ' + ('включено' if v & 0x80000000 else 'выключено'))
                elif off == 0x310: add('обновить')
                elif off == 0x314: add('закрыть строки')
                elif off == 0x090: add({0x61: 'покой: подготовка', 0xc000007f: 'покой: вход', 0x4000007e: 'покой: выход'}.get(v, f'покой: {v:08x}'))
                elif off in (0x910, 0x914): add('обучение: пуск')
                elif off == 0x830 and v & 0x01000000: add('импульс сброса приёмного тракта')
                elif off in (0x300, 0x330, 0x334, 0x338, 0x33c, 0x340, 0x344, 0x348, 0x34c): add('регистры режима')
                elif off in (0x290, 0x294, 0x298, 0x29c, 0x2a0): add('тайминги')
                elif r in (0x1373f0, 0x1373f4): add('переключатель такта')
                elif r in (0x132000, 0x132004, 0x132020, 0x132024): add('PLL памяти')
    return ev

def main():
    scripts, pattern, trans = load(); cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if cmd == 'list':
        for n, b in scripts.items():
            ops = parse(b); nw = sum(len(a) // 2 for op, a in ops if op == 0x21)
            print(f'{n}: {len(b)} байт, операций {len(ops)}, записей регистров {nw}; переходы: ' + ', '.join(f'{c}: {a}→{t}' for c, a, t in trans.get(n, [])))
    elif cmd == 'show':
        for op, a in parse(scripts[sys.argv[2]]):
            if op == 0x21:
                for k in range(0, len(a), 2):
                    f, lab = fermi(a[k]); print(f'   запись {a[k]:06x} [Fermi: {lab}] = {a[k + 1]:08x}   {what(a[k])}')
            elif op == 0x2e: print(f'ждать {a[0]} нс')
            elif op == 0x13: print(f'ждать {a[0]} (операция 0x13)')
            elif op == 0x34: print(f'метка времени в ячейку {a[0]:x}')
            elif op == 0x20: print('остановить доступ к памяти' if a[0] else 'вернуть доступ к памяти')
            elif op == 0x00: print(f'значение для ожидания = {a[0]:x}')
            elif op == 0x01: print(f'адрес для ожидания = {a[0]:06x} [Fermi: {fermi(a[0])[1]}]   {what(a[0])}')
            elif op == 0x15: print(f'ждать по маске {a[0]:x}, не дольше {a[1]} нс')
            elif op == 0x16: print('конец')
            else: print(f'операция {op:02x} {[hex(x) for x in a]}')
    elif cmd == 'skeleton':
        seen = {}
        for n, b in scripts.items():
            ev = tuple(events(parse(b))); seen.setdefault(ev, []).append(n)
        for ev, ns in seen.items():
            print('== ' + ', '.join(ns)); print('   ' + ' → '.join(ev))
    elif cmd == 'pattern':
        # две части: 48 образцов (индекс, девятый бит и данные — по два набора на каждый из двух наборов регистров) и
        # таблица из 256 значений в регистры 0x900 / 0x904 (у Fermi в записях второй части нет)
        cut = next((i for i, (a, v) in enumerate(pattern) if (a & 0xfff) in (0x900, 0x904)), len(pattern)) - 1
        first, second = pattern[:cut], pattern[cut:]; grp = []; order = collections.Counter()
        for a, v in first:
            if (a & 0xfff) == 0x968: grp.append([])
            grp[-1].append((a & 0xfff, v))
        for g_ in grp: order[' '.join(f'{o:03x}' for o, v in g_)] += 1
        print(f'часть 1: записей {len(first)}, образцов {len(grp)}')
        for k, n in order.items(): print(f'  порядок записей на образец ×{n}: {k}')
        for g_ in grp[:12]: print('  ', ' '.join(f'{o:03x}={v:08x}' for o, v in g_))
        c2 = collections.Counter(a & 0xfff for a, v in second)
        print(f'часть 2: записей {len(second)}: ' + ', '.join(f'{o:03x} ×{n}' for o, n in sorted(c2.items())))
        print('   значения 0x900:', ' '.join(f'{v:x}' for a, v in second if (a & 0xfff) == 0x900)[:200], '…')
main()
