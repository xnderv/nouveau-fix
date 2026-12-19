#!/usr/bin/env python3
"""Offline GF119 DDR3 (1 FBP, 1 FBPA) PMU script generator and trace comparison."""
import argparse
from bisect import bisect_left, bisect_right
import difflib
import lzma
import json
import os
import sys
from pathlib import Path
import importlib.util

spec = importlib.util.spec_from_file_location("memgen_ddr3", Path(__file__).with_name("memgen-ddr3.py"))
g3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g3)
g5 = g3.load("memgen-gddr5")


def program_plls(g, ref, mpll):
    g.w(0x137320, 0x103, True)
    g.w(0x137330, 0x81200606, True)
    g.w(0x10fe24, ref)
    g.w(0x10fe20, g.cur(0x10fe20) | 1, True)
    g.op(0, 0x20000)
    g.op(1, 0x137390)
    g.op(0x15, 0x20000, 64000)
    g.w(0x10fe20, g.cur(0x10fe20) | 4, True)
    g.w(0x132004, mpll, True)
    g.w(0x132000, g.cur(0x132000) | 1, True)
    g.lockwait()


class Script(g3.Gen):
    def flush(self):
        # GF119 has no 0x13d834 strobe between groups of writes.
        self.pending = 0


def generate(board, state, current, target, *, early_rfc=None):
    """Emit PMU words from the VBIOS, a pre-launch snapshot and a display policy.
    Bit 14 of 0x619480 predicts the display handshake in the available captures.
    The offline audit can force either RFC ordering to test competing hypotheses.
    """
    if current not in board.flags or target not in board.flags:
        raise ValueError("requested level is absent from the VBIOS")
    C, L = (g3.level(board.vb, f) for f in (current, target))
    if any(len(lv['R']) < 14 or lv['R'][1] == 0xff or len(lv['T']) < 25 or not any(lv['T']) for lv in (C, L)):
        raise ValueError("the selected VBIOS configuration has no usable DDR3 timing entry")
    if not board.want_pll(target) or C['dlloff'] or L['dlloff']:
        raise ValueError("unsupported target clock source or DDR3 DLL mode")
    source = state[0x137360] & 3
    if source not in (0, 1):
        raise ValueError(f"unsupported GF119 clock source {source}")
    target_khz, ref, mpll = board.pll_calc(target)
    if ref is None or mpll is None:
        raise ValueError("missing dual PLL configuration")
    T, R = L['T'], L['R']
    low = bool(L['r2'] & 0x10)
    f018 = 0x1000 | (0x4000 if L['lo'] > 450 else 0) | (0x10000000 if target <= 750 else 0)
    rng = 0x6000 if L['hi'] <= 450 else 0
    g = Script(state)
    w, cur = g.w, g.cur
    if source == 1:
        program_plls(g, ref, mpll)
        w(0x132018, f018)
    else:
        w(0x137300, 0x103, True)
    w(0x137370, 1, True)
    w(0x137380, 1, True)
    if not low:
        w(0x10f808, cur(0x10f808) | 0x40000000, True)
    w(0x10f824, cur(0x10f824) & ~(0x600 if low else 0x180))
    if not state[0x619480] & 0x4000:
        g.op(0x14, 0, g3.FRAME_TO)
        g.op(0x14, 0x10000, g3.FRAME_TO)
        w(0x62c000, 0x03030000, True)
    else:
        g.op(0x14, 0x10200, g3.FRAME_TO)
    g.op(0x0b, 0x62c040)
    g.op(0x22, 10)
    g.op(0x0b, 0x616340)
    g.op(0x22, 11)
    g.op(0x34, 12)
    g.op(0x20, 1, 0)
    w(0x10f200, cur(0x10f200) & ~0x800, True)
    odt = (T[14] & 1) << 2 | (T[14] & 2) << 5 | (T[14] & 4) << 7
    if cur(0x10f304) & 0x244 & ~odt:
        w(0x10f304, cur(0x10f304) & (~0x244 | odt))
    if not low:
        w(0x10f808, cur(0x10f808) | 0x04020000)
        w(0x1373ec, cur(0x1373ec) | 0x20000)
    rfc = g3.t290(T) & 0x1ff00
    # R390 raises only the live RFC field before PRECHARGE. Older captures
    # can defer it even with identical PLL coefficients and VBIOS timings.
    if rfc > (cur(0x10f290) & 0x1ff00):
        if early_rfc is None:
            # At the same 405 MHz clock the ASUS POST timing can be shorter.
            acquire405 = source == 1 and current == target == 405 and target_khz == 405000
            if target not in (500, 600, 800, 900) and not acquire405:
                raise ValueError(f"{target} MHz: no evidence for ordering the refresh timing update")
            early_rfc = not acquire405
        if early_rfc:
            w(0x10f290, cur(0x10f290) & ~0x1ff00 | rfc)
    w(0x10f314, 1, True)
    w(0x10f210, 0, True)
    w(0x10f310, 1, True)
    w(0x10f310, 1, True)
    g.wait(1000)
    w(0x10f090, 0x60, True)
    w(0x10f090, 0xc000007e, True)
    if source == 1:
        # Temporary divider configuration observed on the initial PLL acquisition.
        w(0x137310, (cur(0x137310) & ~0x3f00) | 0x1000)
        w(0x137300, 0x103)
    else:
        w(0x137360, 1, True)
    w(0x10f830, cur(0x10f830) | 6)
    if source == 0:
        w(0x137370, 0, True)
        w(0x137380, 0, True)
        w(0x132018, cur(0x132018) & ~0x4000)
        w(0x132000, cur(0x132000) & ~1, True)
        w(0x10fe20, cur(0x10fe20) & ~5, True)
        program_plls(g, ref, mpll)
    w(0x10f874, (cur(0x10f874) & ~0x04000000) | (0x04000000 if target <= 750 else 0))
    if L['numeric']:
        w(0x10f658, R[6] << 16 | R[5] << 8 | R[5])
        w(0x132018, f018)
        w(0x10f660, R[8] << 8 | R[7], True)
        w(0x10f668, 0x80000000 | (R[9] >> 4) << 20 | (R[3] & 15) << 16 | (R[9] & 15))
        w(0x10f910, cur(0x10f910) & ~0x2000)
        w(0x10f914, cur(0x10f914) & ~0x2000)
        w(0x10f824, (cur(0x10f824) & ~0x6000) | rng)
    else:
        w(0x10f824, (cur(0x10f824) & ~0x6000) | rng)
        w(0x132018, f018)
        g.wait(20000)
        w(0x10f910, cur(0x10f910) | 0x2000)
        w(0x10f914, cur(0x10f914) | 0x2000)
        w(0x10f658, 0)
        for reg in (0x110620, 0x110628, 0x110630):
            w(reg, cur(reg) & ~0x22222222 | (0x22222222 if target <= 750 else 0))
    w(0x10f830, cur(0x10f830) & ~6)
    w(0x137370, 1, True)
    w(0x137380, 1, True)
    w(0x137360, 0, True)
    w(0x10f090, 0x4000007f, True)
    w(0x10f210, 0x80000000, True)
    g.wait(g3.dllwait(target))
    w(0x10f60c, cur(0x10f60c) & ~0x10000000 | (0x10000000 if L['lo'] > 450 else 0))
    g3.mode_registers(g, C, L)
    g3.controller_timings(g, L)
    w(0x10f200, cur(0x10f200) & ~0x1000 | (0x1000 if L['lo'] > 450 else 0))
    w(0x10f614, cur(0x10f614) & ~0xf0000100 | (T[24] & 15) << 28 | (L['r2'] & 1) << 8)
    w(0x10f610, cur(0x10f610) & ~0xf0000100 | (T[24] & 15) << 28 | (L['r2'] >> 1 & 1) << 8)
    w(0x10f808, g3.f808(L) | (cur(0x10f808) & 0x40000000) | (0x20 if low else 0))
    if low:
        w(0x1373ec, cur(0x1373ec) & ~0x20000)
    w(0x1373f8, cur(0x1373f8) & ~1 | (L['r2'] & 1))
    w(0x10f870, (R[13] & 15) * 0x11111111, True)
    if g3.uses_618(board.vb):
        w(0x10f618, (R[3] & 15) * 0x11111111)
    if cur(0x10f304) & 0x244 != odt:
        w(0x10f304, (cur(0x10f304) & ~0x244) | odt)
        g.wait(1000)
    w(0x100c00, cur(0x100c00) & ~0x080001c0 | (L['r2'] & 1) << 27 | (T[24] & 7) << 6)
    w(0x10f300, g3.mr0(T) | 0x100, True)
    g.wait(1000)
    w(0x10f300, g3.mr0(T), True)
    g.wait(1000)
    g.wait(g3.dllwait(target))
    w(0x10f830, cur(0x10f830) | 0x01000000, True)
    w(0x10f830, cur(0x10f830) & ~0x01000000, True)
    g.op(0x20, 0, 0)
    g.op(0x34, 13)
    w(0x62c000, 0x03030300, True)
    w(0x10f200, cur(0x10f200) | 0x800, True)
    g.op(0x16, 0)
    return g


def load_json(path):
    return json.loads(path.read_text())


def trace_inputs(trace, bar0, scripts):
    """Sample display state before upload and record host writes on one timeline."""
    state = {}
    snapshots = []
    writes = []
    host_reads = {}
    seen_write = set()
    pre_reads = []
    with lzma.open(trace, "rt", errors="replace") as stream:
        for line in stream:
            if not line.startswith(("R 4 ", "W 4 ")):
                continue
            fields = line.split()
            time = float(fields[2])
            while len(snapshots) < len(scripts) and scripts[len(snapshots)]['t'] <= time:
                snapshots.append(dict(state))
                pre_reads.append(host_reads)
                host_reads = {}
                seen_write.clear()
            reg = int(fields[4], 16) - bar0
            value = int(fields[5], 16)
            # Recover read-modify-write operands read inside the pre window,
            # before the host's first write to that particular register.
            index = len(snapshots)
            memory_reg = (0x10f000 <= reg < 0x112000 or 0x132000 <= reg < 0x138000
                          or reg in (0x100c00, 0x619480))
            if memory_reg and index < len(scripts) and scripts[index]['t'] - 0.020 <= time:
                if line[0] == "W":
                    seen_write.add(reg)
                elif reg not in seen_write:
                    host_reads[reg] = value
            if reg in (0x619480, 0x10f440, 0x10fe24, 0x110620, 0x110628, 0x110630):
                state[reg] = value
            if line[0] == "W" and (0x10f000 <= reg < 0x110000 or 0x132000 <= reg < 0x133000 or reg == 0x137360):
                writes.append((time, reg, value))
    if len(snapshots) != len(scripts):
        raise ValueError(f"{trace.name}: incomplete host trace")
    return snapshots, pre_reads, writes


def group_in_window(writes, times, start, end, prediction):
    observed = [(r, v) for _, r, v in writes[bisect_right(times, start):bisect_left(times, end)]]
    return any(observed[j:j+len(prediction)] == prediction for j in range(len(observed)))


def range_writes(board, get, level):
    pairs = g5.range_set(board, get, level)
    # GF119 always writes byte 9 of the VBIOS range to 0x10f440.
    if not any(reg == 0x10f440 for reg, _ in pairs):
        value = (get(0x10f440) & ~0xff0000) | (level['M'][9] << 16)
        pairs.insert(-1, (0x10f440, value))
    return pairs


def host_prepare(board, before):
    get = before.__getitem__
    pre = []
    value = g5.want050(board, get)
    if value is not None and value != get(0x10f050):
        pre.append((0x10f050, value))
    pre.extend(range_writes(board, get, board.low))
    source = get(0x137360) & 3
    if source == 3:
        pre.append((0x137360, get(0x137360) & ~2))
    if source in (1, 3) and get(0x132000) & 2:
        pre.extend([(0x132000, get(0x132000)), (0x132000, get(0x132000) & ~2)])
    return pre


def host_finish(board, after, target):
    get = after.__getitem__
    level = board.level(target)
    post = []
    if level['R'][2] & 0x10:
        post.extend([(0x132018, get(0x132018)), (0x10f824, get(0x10f824)),
                     (0x10f824, get(0x10f824) | 0x180), (0x10f808, get(0x10f808) & ~0x40000000)])
    else:
        post.append((0x10f824, get(0x10f824) | 0x600))
    post.extend(range_writes(board, get, level))
    value = g5.want050(board, get, target)
    if value is not None and value != get(0x10f050):
        post.append((0x10f050, value))
    return post


def memory_board(rom, raw):
    board = g5.Board(str(rom), raw_strap=raw, gddr5=False)
    bios = board.vb.rom
    ver, length, off = bios.ent['M']
    if ver != 2 or length < 5:
        raise ValueError("missing VBIOS memory type table")
    addr = bios.r16(bios.A(off) + 3)
    table = bios.A(addr)
    if not addr or bios.r8(table) != 0x10:
        raise ValueError("unsupported VBIOS memory type table")
    header, stride, count = [bios.r8(table+i) for i in (1, 2, 3)]
    types = {v & 15 for v in (bios.r8(table+header+i*stride) for i in range(count)) if v >> 4 == raw}
    if types != {1}:
        raise ValueError("the selected VBIOS strap does not identify a DDR3 configuration")
    return board


def emit(rom, snapshot, current, target):
    """Produce a research plan from a pre-transition register snapshot."""
    state = {int(k, 16): v for k, v in load_json(snapshot).items()}
    if any(type(v) != int or not 0 <= v <= 0xffffffff for v in state.values()):
        raise ValueError("snapshot values must be unsigned 32-bit integers")
    if (state[0] >> 20 & 0x1ff, state[0x22438], state[0x2243c], state[0x22554] & 1) != (0xd9, 1, 1, 0):
        raise ValueError("expected GF119 with one active partition and one controller")
    board = memory_board(rom, (state[0x101000] >> 2) & 15)
    pre = host_prepare(board, state)
    prepared = dict(state)
    prepared.update(pre)
    built = generate(board, prepared, current, target)
    if built.miss or built.unknown:
        regs = ', '.join(f'{r:06x}' for r in sorted(set(built.miss + built.unknown)))
        raise ValueError(f"incomplete register snapshot: {regs}")
    post = host_finish(board, built.st, target)
    return dict(pre=pre, pmu_words=g3.to_words(built.out), post=post)


def native_display(tokens, display):
    """Project just the vendor display handshake onto nouveau's DDR3 MEMX operations."""
    start = next(i for i, t in enumerate(tokens) if t[:2] == ('op', 0x14))
    enter = tokens.index(('op', 0x20, (1, 0)), start)
    leave = tokens.index(('op', 0x20, (0, 0)), enter)
    if tokens[leave+1:leave+3] != [('op', 0x34, (13,)), ('W', 0x62c000, 0x03030300)]:
        raise ValueError("unrecognised GF119 display release")
    begin = [('W', 0x62c000, 0x03030000)] if display else []
    end = [('W', 0x62c000, 0x03030300)] if display else []
    return g3.to_words(tokens[:start] + [tokens[enter]] + begin + tokens[enter+1:leave+1]
                       + end + tokens[leave+3:])


def write_cases(out, label, seq, board, current, target, state, before, built, recorded, pre, post):
    def row(name, values):
        print(name, *(format(v, 'x') for v in values), file=out)

    def pairs(name, items):
        row(name, [len(items)] + [v for pair in items for v in pair])

    fields = ('min_vco', 'max_vco', 'min_in', 'max_in', 'min_m', 'max_m', 'min_n', 'max_n', 'min_p', 'max_p')
    repeat = (label, seq) == ('nvd9#1', 0)
    legacy = label in ('nvd9#1', 'nvd9#2') and current == 405 and target > current
    if repeat:
        differences = [d for d in difflib.SequenceMatcher(None, recorded, built.out, autojunk=False).get_opcodes()
                       if d[0] != 'equal']
        if len(differences) != 1:
            raise ValueError(f"{label}: expected one redundant divider write")
        tag, first, last, _, _ = differences[0]
        if tag != 'delete' or recorded[first:last] != [('W', 0x137300, 0x103)]:
            raise ValueError(f"{label}: unexpected difference in the first script")
    if legacy:
        # Keep the captured words intact. Only the single masked write may differ.
        pos = recorded.index(('W', 0x10f314, 1))
        value = (state[0x10f290] & ~0x1ff00) | (g3.t290(board.vb.tables(target)[0]) & 0x1ff00)
        if built.out != recorded[:pos] + [('W', 0x10f290, value)] + recorded[pos:]:
            raise ValueError(f"{label}/{seq}: expected only an extra early tRFC write")
    for display in (0, 1):
        print(f'case {label}#{seq}-disp{display}', file=out)
        row('gf119', [int(not (repeat or legacy))])
        row('p', [target, int(state[0x137360] & 3 == 0), 1, display, 1, 1, current,
                  int(g3.uses_618(board.vb))])
        for name, kind in [('pll', 4), ('ref', 12)]:
            pll = board.pll[kind]
            row(name, [pll['ref'][-1]] + [pll[k] for k in fields])
        for name, level in [('c', g3.level(board.vb, current)), ('t', g3.level(board.vb, target)), ('l', board.low)]:
            for k in 'TRM':
                row(k + name, [len(level[k]), *level[k]])
        for name, regs in [('st', state), ('sp', before), ('sa', built.st)]:
            pairs(name, sorted(regs.items()))
        for name, ops in [('xr', recorded), ('xp', built.out)]:
            words = native_display(ops, display)
            row(name, [len(words), *words])
        pairs('hp', pre)
        pairs('hq', post)
        print('end', file=out)


def launch_state(board, snapshot, sampled):
    state = {int(k, 16): v for k, v in snapshot.items()}
    for reg, value in board.vb.devinit.items():
        if reg not in board.vb.devinit_unsure:
            state.setdefault(reg, value)
    for reg, value in sampled.items():
        if reg not in state or reg == 0x619480:
            state[reg] = value
    return state


def check(survey, database, detail, cases=None):
    inventory = load_json(survey / "inventory.json")
    keys = load_json(survey / "inventory-key.json")
    topology = load_json(survey / "topo.json")
    hits = total = pre_hits = post_hits = incomplete = chained_hits = 0
    for label, top in sorted(topology.items()):
        if (top['chip'], top.get('type'), top.get('fbp'), top.get('fbpa')) != ('nvd9', 'DDR3', 1, 1):
            continue
        trace = database / keys[label]
        rom = trace.with_name("vbios.rom")
        raw, = {(int(s, 16) >> 2) & 15 for s in inventory[label]['strap']}
        b = memory_board(rom, raw)
        prefix = survey / "ddr3gen" / label.replace('#', '_')
        states = load_json(Path(str(prefix) + "-st.json"))
        scripts = load_json(Path(str(prefix) + "-scr.json"))
        before = load_json(Path(str(prefix) + "-st-pre.json"))
        measured = {h['i']: h for h in load_json(Path(str(prefix) + "-host.json"))}
        raw_inputs, pre_reads, writes = trace_inputs(trace, int(inventory[label]['bar0'], 16), scripts)
        times = [row[0] for row in writes]
        frequencies = sorted(b.flags)
        if len(frequencies) != 2:
            raise ValueError(f"{label}: expected two recorded performance levels")
        seq = 0
        for i, (s, st) in enumerate(zip(scripts, states, strict=True)):
            expect = g3.from_words(s['words'])
            if not any(t[:2] == ('W', 0x132004) for t in expect):
                continue
            state = launch_state(b, st, raw_inputs[i])
            current = frequencies[0 if seq == 0 else (seq - 1) % 2]
            target = frequencies[seq % 2]
            built = generate(b, state, current, target)
            exact = g3.to_words(built.out) == s['words']
            total += 1
            hits += exact
            prestate = {r: v for r, v in b.vb.devinit.items() if r not in b.vb.devinit_unsure}
            prestate.update({int(k, 16): v for k, v in before[i].items()})
            prestate.update(pre_reads[i])
            prestate[0x619480] = raw_inputs[i][0x619480]
            for reg, value in raw_inputs[i].items():
                prestate.setdefault(reg, value)
            pre = host_prepare(b, prestate)
            prepared = dict(prestate)
            prepared.update(pre)
            chained = generate(b, prepared, current, target)
            chained_ok = (not chained.miss and not chained.unknown and g3.to_words(chained.out) == s['words'])
            chained_hits += chained_ok
            post = host_finish(b, built.st, target)
            if cases is not None:
                write_cases(cases, label, seq, b, current, target, state, prestate, built, expect, pre, post)
            host = measured[i]
            prev_launch = measured[i-1]['texec'] if i else float('-inf')
            next_upload = scripts[i+1]['t'] if i+1 < len(scripts) else float('inf')
            pre_match = group_in_window(writes, times, max(prev_launch, s['t'] - 1), s['t'], pre)
            post_match = group_in_window(writes, times, host['texec'], min(host['texec'] + 1, next_upload), post)
            incomplete += bool(built.miss or built.unknown)
            if detail and (built.miss or built.unknown):
                missing = sorted(set(built.miss + built.unknown))
                print("  missing register inputs:", " ".join(f"{r:06x}" for r in missing))
            pre_hits += pre_match
            post_hits += post_match
            print(f"{label}/{seq} -> {target} MHz: PMU {'MATCH' if exact else 'DIFF'}, "
                  f"host groups pre={int(pre_match)} post={int(post_match)}, PMU from generated pre={int(chained_ok)}")
            if detail and not exact:
                sm = difflib.SequenceMatcher(None, expect, built.out, autojunk=False)
                for tag, a, z, i, j in sm.get_opcodes():
                    if tag != 'equal':
                        print('  ', a, [g3.show(t) for t in expect[a:z]], '=>', [g3.show(t) for t in built.out[i:j]])
            if detail and not chained_ok:
                absent = sorted(set(chained.miss + chained.unknown))
                if absent:
                    print("  before host writes: missing " + ", ".join(f"{r:06x}" for r in absent))
                delta = difflib.SequenceMatcher(None, expect, chained.out, autojunk=False)
                for tag, a, z, u, v in delta.get_opcodes():
                    if tag != 'equal':
                        print("  before host writes:", a, [g3.show(t) for t in expect[a:z]], "=>", [g3.show(t) for t in chained.out[u:v]])
            seq += 1
    print(f"{hits}/{total} exact PMU buffers; complete host groups within capture windows: pre {pre_hits}/{total}, post {post_hits}/{total}")
    print(f"{incomplete}/{total} capture snapshots with missing PMU register inputs")
    print(f"{chained_hits}/{total} exact PMU buffers starting before the generated host writes")
    return 0 < total == hits == pre_hits == post_hits == chained_hits and not incomplete


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("check", help="compare against archived GF119 NVIDIA traces")
    audit.add_argument("--survey", type=Path, default=Path(os.environ.get("MEMSURVEY", "~/Home/nouveau-archive/mem-survey")).expanduser())
    audit.add_argument("--database", type=Path, default=Path(os.environ.get("TRACEDB", "~/Home/nouveau-archive/nouveau_vbios_trace")).expanduser())
    audit.add_argument("--detail", action="store_true")
    audit.add_argument("--c-cases", type=argparse.FileType("w"), help="write inputs for memgen-ddr3-ctest.sh")
    build = commands.add_parser("emit", help="write the generated offline plan as JSON")
    build.add_argument("rom", type=Path)
    build.add_argument("snapshot", type=Path, help="JSON object mapping hex addresses to unsigned 32-bit integers")
    build.add_argument("current", type=int, help="current VBIOS memory level, MHz")
    build.add_argument("target", type=int, help="target VBIOS memory level, MHz")
    args = parser.parse_args()
    try:
        if args.command == "emit":
            print(json.dumps(emit(args.rom, args.snapshot, args.current, args.target)))
        elif not check(args.survey, args.database, args.detail, args.c_cases):
            sys.exit(1)
    except (ValueError, KeyError, OSError) as exc:
        message = str(exc)
        if isinstance(exc, KeyError) and isinstance(exc.args[0], int):
            message = f"missing required input 0x{exc.args[0]:06x}"
        parser.exit(2, f"{parser.prog}: {message}\n")
