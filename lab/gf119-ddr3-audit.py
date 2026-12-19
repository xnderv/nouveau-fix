#!/usr/bin/env python3
"""Compare GF119 DDR3 clock acquisition and refresh-timing hypotheses offline."""
import argparse
import csv
import hashlib
import json
import os
import runpy
import struct
from collections import Counter
from fractions import Fraction
from pathlib import Path

LAB = Path(__file__).resolve().parent
model = runpy.run_path(str(LAB / "memgen-ddr3-gf119.py"))
g3 = model["g3"]
corpus = runpy.run_path(str(LAB / "vbios-gddr5-corpus.py"))
RFC_MASK = 0x1ff00


def load(path):
    return json.loads(path.read_text())


def pll_ratio(coef):
    m, n, p = coef & 255, (coef >> 8) & 255, (coef >> 16) & 63
    if not (m and n and p):
        raise ValueError(f"incomplete PLL coefficient {coef:#x}")
    return Fraction(n, m * p)


def divider_mhz(source, control):
    """Nominal MHz assuming a 1620 MHz parent. A mux read is needed to confirm use."""
    if source != 0x103 or control is None or not control & 0x80000000:
        return None
    return Fraction(3240, 2 + ((control >> 8) & 63))


def compare_traces(survey, database, firmware):
    topo = load(survey / "topo.json")
    keys = load(survey / "inventory-key.json")
    inventory = load(survey / "inventory.json")
    pairs = {}
    if firmware:
        with firmware.open() as stream:
            for row in csv.DictReader(stream, delimiter='\t'):
                pairs[row["trace"]] = (row["fecs_sha256"], row["gpccs_sha256"])
    counts = Counter()
    settings = set()
    print("capture step source target_MHz PLL_P RFC_before RFC_after order freq_rule P_rule FECS/GPCCS")
    for label, top in sorted(topo.items()):
        if (top['chip'], top.get('type'), top.get('fbp'), top.get('fbpa')) != ('nvd9', 'DDR3', 1, 1):
            continue
        path = database / keys[label]
        prefix = label.replace('#', '_')
        scripts = load(survey / 'ddr3gen' / (prefix + '-scr.json'))
        states = load(survey / 'ddr3gen' / (prefix + '-st.json'))
        raw, = {(int(v, 16) >> 2) & 15 for v in inventory[label]['strap']}
        board = model["memory_board"](path.with_name("vbios.rom"), raw)
        reads, _, _ = model["trace_inputs"](path, int(inventory[label]['bar0'], 16), scripts)
        previous_target = None
        step = 0
        for script, state, sample in zip(scripts, states, reads, strict=True):
            tokens = g3.from_words(script['words'])
            writes = {t[1]: t[2] for t in tokens if t[0] == 'W'}
            if 0x132004 not in writes:
                continue
            if writes.get(0x137360, 3) & 3:
                raise ValueError(f"{label}/{step}: final memory clock source is not the PLL")
            # Reconstruct the achieved clock from the captured coefficients.
            # Only use the VBIOS levels to assign its nominal label.
            ref = writes.get(0x10fe24, state.get('10fe24', sample.get(0x10fe24)))
            if ref is None:
                raise ValueError(f"{label}/{step}: missing reference PLL")
            khz = board.pll[12]['ref'][-1] * pll_ratio(ref) * pll_ratio(writes[0x132004])
            matches = [f for f in board.flags if f and abs(khz - 1000*f) <= 15*f]
            if len(matches) != 1:
                raise ValueError(f"{label}/{step}: {float(khz):.0f} kHz matches {matches}")
            target, = matches
            p = writes[0x132004] >> 16 & 63
            switch = tokens.index(('W', 0x10f210, 0))
            before = state['10f290']
            early = [t[2] for t in tokens[:switch] if t[:2] == ('W', 0x10f290)]
            after = writes.get(0x10f290, before)
            if after != g3.t290(g3.level(board.vb, target)['T']):
                raise ValueError(f"{label}/{step}: final timing differs from VBIOS")
            old, new = (v >> 8 & 511 for v in (before, after))
            if early and early != [(before & ~RFC_MASK) | (after & RFC_MASK)]:
                raise ValueError(f"{label}/{step}: unexpected pre-refresh write {early}")
            sel = state['137360'] & 3
            source = {0: 'PLL', 1: 'divider', 3: 'divider'}.get(sel)
            if source is None:
                raise ValueError(f"{label}/{step}: unknown source {sel}")
            if not step:
                counts['first'] += 1
                counts['first matches minimum'] += target == min(f for f in board.flags if f)
                counts['first from divider'] += source == 'divider'
                if source == 'divider':
                    counts['first matches nominal divider'] += target == divider_mhz(state['137300'], state['137310'])
            order = 'early' if early else ('late' if after != before else 'unchanged')
            freq_rule = p_rule = '-'
            if new > old:
                counts['RFC increases'] += 1
                level = g3.level(board.vb, target)
                settings.add((label, target, order, bytes(level['M']).hex(), level['R'][2], level['T'][5]))
                freq_rule = 'early' if target <= 750 else 'late'
                p_rule = 'early' if p >= 3 else 'late'
                counts['frequency rule matches'] += order == freq_rule
                counts['P rule matches'] += order == p_rule
                if previous_target is not None:
                    launch = model["launch_state"](board, state, sample)
                    counts['paired full-script tests'] += 1
                    for candidate in ('early', 'late'):
                        built = model["generate"](board, launch, previous_target, target,
                                                  early_rfc=(candidate == 'early'))
                        if built.miss or built.unknown:
                            raise ValueError(f"{label}/{step}: incomplete generator inputs")
                        if g3.to_words(built.out) == script['words']:
                            counts[f'{candidate} full-script matches'] += 1
                            counts['matches with opposite ordering'] += candidate != order
            signature = '/'.join(h[:8] for h in pairs.get(label, ()) if h) or '-'
            print(label, step, source, target, p, old, new, order, freq_rule, p_rule, signature)
            counts['steps'] += 1
            previous_target = target
            step += 1
        if not step:
            raise ValueError(f"{label}: no clock programming captured")
    if not counts['steps']:
        raise ValueError("no eligible GF119 DDR3 recordings")
    print("Rising RFC: capture target_MHz order rammap_hex ramcfg_byte2 timing_byte5")
    for label, target, order, rammap, cfg, timing in sorted(settings):
        print(label, target, order, rammap, f"{cfg:02x}", f"{timing:02x}")
    print(json.dumps(counts, sort_keys=True))


def compare_boards(roots):
    seen = set()
    totals = Counter()
    print("ROM_SHA256_12 low high valid_configs ref_div_MHz* target_P RFC_increases freq/P_disagree path")
    for root in roots:
        if not root.exists():
            raise FileNotFoundError(root)
        paths = sorted(root.rglob('*')) if root.is_dir() else [root]
        for path in paths:
            if path.name.lower() != 'vbios' and path.suffix.lower() not in ('.rom', '.bin'):
                continue
            if not path.is_file():
                continue
            with path.open('rb') as stream:
                signature = stream.read(2)
                if signature != b'\x55\xaa':
                    continue
                data = signature + stream.read()
            try:
                version = corpus['version'](data) or ''
            except (IndexError, struct.error) as error:
                raise ValueError(f"{path}: truncated VBIOS version table") from error
            if version[:5] not in ('70.19', '75.19'):
                continue
            digest = hashlib.sha256(data).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            vb = model['g5'].mg.Vbios(str(path), 0)
            straps = corpus['mtypes'](vb.rom)
            configs = set()
            rows = Counter()
            divergent = False
            first_divergent = False
            for raw, (kind, _, _) in sorted(straps.items()):
                if kind != 1:
                    continue
                board = model["memory_board"](path, raw)
                if board.idx in configs:
                    continue
                levels = sorted(f for f in board.flags if f)
                if len(levels) < 2:
                    continue
                # tables() now rejects empty and out-of-range TIMING references.
                # Count the rejected strap without aborting the rest of the corpus.
                try:
                    tables = [board.vb.tables(f) for f in levels]
                except model['g5'].mg.TimingError:
                    totals['straps with missing timing'] += 1
                    continue
                if any(len(r) < 14 or len(t) < 25 or not any(t) for t, r, _ in tables):
                    continue
                configs.add(board.idx)
                dev = board.vb.devinit
                div = None
                if not ({0x137300, 0x137310} & board.vb.devinit_unsure):
                    div = divider_mhz(dev.get(0x137300), dev.get(0x137310))
                if div is not None and div != levels[0]:
                    first_divergent = True
                for i, lo in enumerate(levels):
                    for j in range(i + 1, len(levels)):
                        hi = levels[j]
                        p = board.pll_calc(hi)[2] >> 16 & 63 if board.want_pll(hi) else None
                        rises = (g3.t290(tables[j][0]) & RFC_MASK) > (g3.t290(tables[i][0]) & RFC_MASK)
                        disagree = rises and p is not None and (hi <= 750) != (p >= 3)
                        divergent |= disagree
                        rows[lo, hi, div, p, rises, disagree] += 1
            for (lo, hi, div, p, rises, disagree), n in rows.items():
                print(digest[:12], lo, hi, n, div if div is not None else '?', p or '-', int(rises), int(disagree), path)
            totals['ROMs with valid DDR3 levels'] += bool(configs)
            totals['valid configurations'] += len(configs)
            totals['ROMs discriminating frequency vs P'] += divergent
            totals['ROMs discriminating minimum vs nominal divider'] += first_divergent
    print(json.dumps(totals, sort_keys=True))
    if not totals['valid configurations']:
        raise ValueError("no eligible GF119 DDR3 configurations")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='mode', required=True)
    t = subs.add_parser('traces', help='measure both events from archived script words and register reads')
    t.add_argument('--survey', type=Path, default=Path(os.environ.get('MEMSURVEY', '~/Home/nouveau-archive/mem-survey')).expanduser())
    t.add_argument('--database', type=Path, default=Path(os.environ.get('TRACEDB', '~/Home/nouveau-archive/nouveau_vbios_trace')).expanduser())
    t.add_argument('--firmware', type=Path, help='optional traces.tsv with previously measured FECS/GPCCS hashes')
    b = subs.add_parser('boards', help='find VBIOS configurations on which the hypotheses differ')
    b.add_argument('paths', nargs='+', type=Path)
    args = parser.parse_args()
    if args.mode == 'traces':
        compare_traces(args.survey, args.database, args.firmware)
    else:
        compare_boards(args.paths)
