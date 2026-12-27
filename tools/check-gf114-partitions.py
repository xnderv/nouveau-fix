#!/usr/bin/env python3
"""Check the recorded GF114 F13 case offline. Reads three local files only."""
import csv
import hashlib
import re
from pathlib import Path

MODEL = Path(__file__).resolve().parents[1] / "docs" / "model"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def rows(name):
    with (MODEL / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def check_patterns():
    table = rows("gf114-patterns.tsv")
    require([int(r["pass"]) for r in table] == list(range(9)), "pattern order")
    require(all(int(r["words"]) == 5 * 256 * 1024 // 4 for r in table), "window sizes")
    for field in ("B_off_bad", "A_off_bad", "A_off_repeat_bad"):
        bad = [int(r[field]) for r in table]
        require(all(0 <= n <= 327680 for n in bad), field)
        if field == "B_off_bad":
            require(sum(bad) == 356030 and bad[4:6] == [0, 54784], field)
        else:
            require(sum(bad) == 0, field)
    print("Bad words per 2,949,120 comparisons: B off 356,030, A off 0 and 0")


def sections():
    groups = {}
    current = None
    for line in (MODEL / "gf114-events.txt").read_text(encoding="ascii").splitlines():
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            require(current and current not in groups, "duplicate or empty heading")
            groups[current] = []
        else:
            require(current and line.startswith("F13"), "event outside section")
            groups[current].append(line)
    return groups


def layout(line, count, req):
    fields = dict(re.findall(r"(\w+)=([0-9a-f]{8})\b", line))
    mask = {4: 0, 3: 1}[count]
    expected = dict(part=mask, mc=mask, count=count, ltc=count, fb=count, gr=count,
                    cfg={4: 0x21360038, 3: 0x2136002a}[count], uf=0)
    if req is not None:
        expected["req"] = req
    for field, value in expected.items():
        require(fields.get(field) == f"{value:08x}", f"{field} in {line}")


def check_run(row, lines):
    name = row["id"]
    digest = hashlib.sha256(("\n".join(lines) + "\n").encode("ascii")).hexdigest()
    require(digest == row["events_sha256"], "event digest")
    path = [int(n) for n in row["observed_counts"].split("-")]
    writes = int(row["writes"])
    log = [line.split(" ", 1)[1] for line in lines]
    if name.startswith("CHAIN") or name == "FOUR":
        step = name[5:] if name.startswith("CHAIN") else "10"
        require(log.pop(0) == f"step={step} begin", "probe identity")
    end = log[-1]
    require(log[0].startswith("before part="), "missing initial state")
    layout(log[0], path[0], None)
    require(end.startswith("end ") and f"writes={writes}" in end.split(), "write count")

    # Two negative controls. Neither counts as a working three-partition boot.
    if name == "LIVEA":
        require((row["status"], path, writes) == ("STOP-ring", [4, 4], 8), "LIVEA index")
        require(any(s.startswith("masks part=00000001 mc=00000001 count=00000004 ")
                    for s in log), "old count after masks")
        require("rc=-5 " in end and end.endswith("frame=0 resume=0 bind=0"), "ring stop")
        return 0
    if name == "KEEP31":
        require((row["status"], path, writes) == ("STOP-pause", [4], 2), "KEEP31 index")
        require("rc=-110 " in end and "pulse=0 touched=0 ring=0" in end, "pause stop")
        layout(log[-2], 4, 0x31)
        return 0

    require(row["status"] in ("PASS", "WORKER_PASS"), "unexpected status")
    require(path[-1] == 3 and len(path) >= 2, "final layout")
    require(end == f"end rc=0 phase=13 writes={writes} pulse=1 touched=1 ring=1 "
            "frame=1 resume=1 bind=1", "incomplete handoff")
    events = [s for s in log if s.startswith(("pmc ", "masks ", "cmd=", "copies "))]
    require(len(events) == 5 * (len(path) - 1), "transition count")
    for i, (start, target) in enumerate(zip(path, path[1:])):
        require({start, target} == {3, 4}, "expected a change")
        pulse, masks, first, second, copies = events[5*i:5*i+5]
        require(pulse == "pmc before=e011313d low=e011311d restored=e011313d", "PIBUS")
        mask = 4 - target
        require(masks == f"masks part={mask:08x} mc={mask:08x}", "effective masks")
        require(first.startswith("cmd=3 last=00000000 ") and
                second.startswith("cmd=1 last=00000000 "), "ring commands")
        require(copies.startswith("copies "), "missing block counts")
        layout(copies, target, 0x300)
    frames = [s for s in log if s.startswith("frame ")]
    require(frames == [f"frame value={v} words=307200 cumulative_errors=0"
                       for v in ("00948f00", "00000000")], "frame comparison")
    require("A disabled, B=256 C=256 D=256 total=768 MiB" in log, "size")
    restored, = [s for s in log if s.startswith("restored ")]
    layout(restored, 3, 0x331)
    if name == "ROUND":
        require(path == [4, 3, 4, 3] and writes == 50, "round trip")
    elif name == "FOUR":
        require(path == [3, 4, 3] and writes == 30, "combined omissions")
        require("probe step=10 observed=503b4b49 wrote=0 omitted=3 gate_end=00000000"
                in log, "FOUR conditional write")
    elif name in ("COLD14", "HDMI297"):
        require(path == [4, 3] and writes == 14, "cold path")
        require("probe observed=503b4b49 wrote=0 gate_end=00000000" in log, "step 10")
    return len(path) - 1


def main():
    check_patterns()
    index, groups = rows("gf114-runs.tsv"), sections()
    require(len(index) == 20, "expected 20 records for this study")
    require([r["id"] for r in index] == list(groups), "index and event sections differ")
    require({"LIVEA", "KEEP31", "ROUND", "FOUR", "COLD14", "HDMI297"} <= groups.keys(),
            "missing control or demonstration")
    transitions = stops = 0
    for row in index:
        try:
            count = check_run(row, groups[row["id"]])
        except ValueError as exc:
            raise SystemExit(f"{row['id']}: {exc}") from exc
        transitions += count
        stops += count == 0
    require((transitions, stops) == (34, 2), "unexpected totals")
    print(f"{len(groups)} records, {transitions} completed transitions, {stops} stops")
    print("ROUND 4 -> 3 -> 4 -> 3, COLD14 and HDMI297 4 -> 3 with 14 writes")


if __name__ == "__main__":
    main()
