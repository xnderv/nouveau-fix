#!/usr/bin/env python3
"""Read tester-check.sh evidence. Exit 0 for a full pass, 1 for a fault, 2 for missing evidence."""
import re
import sys
from pathlib import Path


class Incomplete(Exception):
    pass


class Fault(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Incomplete(reason)


def close(actual, target):
    return abs(actual - target) * 1000 <= target * 15


def clocks(line):
    # The driver requests the high end of a VBIOS core range.
    m = re.search(r"\bcore (?:\d+-)?(\d+) MHz .*?\bmemory (\d+) MHz", line)
    require(m, "Missing core or memory clock")
    return tuple(map(int, m.groups()))


def check_samples(table, samples, stage="full"):
    levels = sorted(table)
    lo, hi = levels[0], levels[-1]
    require(len(levels) >= 2 and all(a < b for a,b in zip(table[lo], table[hi])),
            "Need distinct low and high core and memory clocks")
    manual = []
    load, rest = [], []
    for line in samples.splitlines():
        label, _, raw = line.partition(" ")
        pair = clocks(raw)
        if label == "load":
            load.append(pair)
        elif label == "rest":
            rest.append(pair)
        else:
            require(label in table, "Missing requested level")
            if not all(close(a, t) for a,t in zip(pair, table[label])):
                raise Fault(f"Read back {pair} MHz at {label}, expected {table[label]}")
            manual.append(label)
    plan = levels + levels[-2::-1]
    if stage != "sweep":
        plan += [hi, lo] * 50
    require(manual[:len(plan)] == plan, "Incomplete manual cycle")
    if stage in ("sweep", "cycles"):
        return
    require(len(load) == len(rest) == 4, "Missing load or idle samples")
    require(any(all(close(a,t) for a,t in zip(pair, table[hi])) for pair in load),
            "Top clocks not observed under load")
    require(all(close(a,t) for a,t in zip(rest[-1], table[lo])),
            "Low clocks not observed at idle")


GOV = re.compile(r"LAB gov: -> ([0-9a-f]{2}) .*?ret (-?\d+), .*? ([0-9a-f]{2})\s*$")
PROOF = {
    "DDR3": re.compile(r"LAB gen built .*?: memory at the target, (\d+) kHz"),
    "GDDR5": re.compile(r"LAB g5 auto .*?: memory now (\d+) kHz"),
    "replay": re.compile(r"LAB replay (?!built |auto ).*?ret 0; .*?память теперь (\d+) МГц"),
}


def check_governor(table, load, rest):
    # Match the final memory readback of each request with the corresponding
    # governor result. A high -> low transition can include several PMU steps.
    lo, hi = min(table), max(table)
    prev = lo
    paths = set()
    for phase, target in ((load, hi), (rest, lo)):
        proof = None
        reached = False
        for line in phase.splitlines():
            for kind, pattern in PROOF.items():
                m = pattern.search(line)
                if m:
                    proof = kind, int(m[1]) * (1000 if kind == "replay" else 1)
            if "LAB gov: ->" not in line:
                continue
            step = GOV.search(line)
            require(step and step[1] in table, "Unknown governor result")
            if step[2] != "0" or step[1] != step[3]:
                raise Fault("Governor did not reach the requested level")
            level = step[1]
            if table[level][1] != table[prev][1]:
                require(proof, f"No memory result for automatic {prev} -> {level}")
                if not close(proof[1], table[level][1] * 1000):
                    raise Fault(f"Memory did not reach level {level}")
                paths.add(proof[0])
            prev, proof = level, None
            reached |= level == target
        require(reached and prev == target, f"Automatic level {target} not confirmed")
    require(len(paths) == 1, "Missing or mixed memory paths")
    return paths.pop()


def boot_options(path, params):
    opts = ["lab_core=1", "lab_mem=1", "lab_mem_only=0"]
    if path == "DDR3":
        require(params.get("lab_mem_gen") == "1", "DDR3 generator not enabled")
        opts.append("lab_mem_gen=1")
    elif path == "GDDR5":
        require(params.get("lab_mem_g5") == "4", "GDDR5 generator not enabled")
        opts.append("lab_mem_g5=4")
    else:
        require(params.get("lab_mem_g5") in ("0", "2") and params.get("lab_mem_gen") in ("0", "2"),
                "No confirmed generator result or standard replay")
        # Never turn a recording-only run into an untested generator run.
        for key in ("lab_mem_replay", "lab_mem_new", "lab_mem_gen", "lab_mem_g5"):
            value = params.get(key, "")
            require(value.isdecimal(), f"Missing {key}")
            opts.append(f"{key}={value}")
    require(params.get("lab_gov_nv") in ("0", "1"), "Unknown governor policy")
    opts += ["lab_gov=2", "lab_gov_nv=" + params["lab_gov_nv"]]
    return " ".join("nouveau." + option for option in opts)


def validate(folder, stage="full"):
    def read(name):
        return (folder / name).read_text(errors="replace")
    params = dict(line.split("=", 1) for line in read("params.txt").splitlines())
    require(params.get("lab_core") == params.get("lab_mem") == "Y"
            and params.get("lab_mem_only") == "N", "Diagnostic configuration")
    require(params.get("lab_gov_two") == "0", "Restricted two-level test")
    rows = re.findall(r"^([0-9a-f]{2}): (.+)$", read("initial.txt"), re.M)
    require(len(rows) >= 2, "No performance table")
    table = {level: clocks(line) for level,line in rows}
    if stage in ("sweep", "cycles"):
        check_samples(table, read("clocks.log"), stage)
        return ""
    path = check_governor(table, read("load.log"), read("rest.log"))
    check_samples(table, read("clocks.log"))
    return boot_options(path, params)


if __name__ == "__main__":
    try:
        print(validate(Path(sys.argv[1]), *sys.argv[2:]))
    except Fault as error:
        print(error)
        sys.exit(1)
    except (OSError, ValueError, Incomplete) as error:
        print(error)
        sys.exit(2)
