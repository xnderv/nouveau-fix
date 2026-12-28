#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the register model and a real simpledrm detach in a disposable QEMU guest."""

import argparse
import re
import runpy
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
INIT = """#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
uname -r
fail() { echo "FAILED $1"; poweroff -f; exit 1; }
for a in '' test=1 test=1415 'test=1415 omit=A' 'test=1415 omit=AB' 'test=1415 omit=baseline'; do
    if insmod /f13cold14.ko $a; then fail foreign; fi
done
insmod /f13cold14.ko test=9 || fail model
rmmod f13cold14 || fail unload
D=/sys/bus/platform/drivers/simple-framebuffer
dev=simple-framebuffer.0
test -L "$D/$dev" || fail simpledrm
grep -q simpledrmdrmfb /proc/fb || fail fb
range=$(grep ' : BOOTFB$' /proc/iomem | awk '{print $1}')
test -n "$range" || fail range
start=0x${range%-*}
end=0x${range#*-}
guard() { insmod /f13quiet.ko test="$1" fbstart="$start" fbend="$end"; }
if guard 1; then fail wrong-card; fi
if guard 9; then fail already-in-use; fi
echo "$dev" > "$D/unbind" || fail unbind
sleep 1
guard 9 || fail reserve
grep f13quiet /proc/iomem || fail reservations
if insmod /f13cold14.ko test=1415 omit=A; then fail guard; fi
rmmod f13quiet || fail release
echo "$dev" > "$D/bind" || fail rebind
grep -q simpledrmdrmfb /proc/fb || fail restored
echo 'VM PASS: VGA rejected, guard acquired, simpledrm restored'
poweroff -f
"""


def check_messages(log):
    summarize = runpy.run_path(str(HERE / "run.py"))["summarize"]
    cases = re.findall(r"F13DIRECT sample begin (\w+)\r?\n(.*?)F13DIRECT sample end", log, re.S)
    if [name for name, _ in cases] != ["baseline", "A", "B", "C", "D", "baseline", "A"]:
        raise RuntimeError("incomplete sample series")
    for idx, (name, block) in enumerate(cases):
        lines = [
            "F13DIRECT " + x.partition("F13SIM ")[2] for x in block.splitlines() if "F13SIM " in x
        ]
        try:
            bad = summarize(name, lines)
        except RuntimeError as err:
            if idx == 6 and str(err) == "fault remains with A excluded":
                continue
            print(*lines, sep="\n")
            raise
        if idx == 6 or bad != (38400 if idx == 5 else 0):
            raise RuntimeError("unexpected sample result")
        for broken in (
            lines[:-1],
            lines + lines,
            lines + ["WARNING: CPU: 0"],
            [x for x in lines if "pass=9 " not in x],
            [x.replace("words=3072000", "words=0") for x in lines],
        ):
            try:
                summarize(name, broken)
            except RuntimeError:
                continue
            raise RuntimeError("accepted corrupt evidence")
    print("PASS launcher parsed 7 guest traces and rejected 30 altered traces")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "kernel", type=Path, help="Readable x86-64 kernel matching the built modules"
    )
    parser.add_argument("--bios", type=Path, default=Path("/usr/share/ovmf/OVMF.fd"))
    parser.add_argument(
        "--busybox", type=Path, default=Path("/bin/busybox"), help="static BusyBox"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for name in ("dev", "sys", "proc", "bin"):
            (d / name).mkdir()
        for name in ("f13cold14.ko", "f13quiet.ko"):
            shutil.copyfile(HERE / name, d / name)
        shutil.copyfile(args.busybox, d / "bin/busybox")
        (d / "bin/busybox").chmod(0o755)
        (d / "init").write_text(INIT)
        (d / "init").chmod(0o755)
        names = ["."] + sorted(str(p.relative_to(d)) for p in d.rglob("*"))
        with (d / "test.cpio").open("wb") as f:
            sp.run(
                ["cpio", "-o", "-H", "newc", "--quiet"],
                input=("\n".join(names) + "\n").encode(),
                cwd=d,
                stdout=f,
                check=True,
            )
        cmd = [
            "qemu-system-x86_64",
            "-no-reboot",
            "-nodefaults",
            "-display",
            "none",
            "-nic",
            "none",
            "-serial",
            "stdio",
            "-bios",
            args.bios,
            "-device",
            "VGA",
            "-machine",
            "q35,accel=tcg",
            "-cpu",
            "max",
            "-smp",
            "2",
            "-m",
            "1024",
            "-kernel",
            args.kernel,
            "-initrd",
            d / "test.cpio",
            "-append",
            "console=tty0 console=ttyS0 consoleblank=0 panic=1 oops=panic quiet loglevel=7",
        ]
        r = sp.run(cmd, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.STDOUT, timeout=140)
        log = r.stdout.decode(errors="replace")
        if (
            r.returncode
            or "VM PASS:" not in log
            or "Power down" not in log
            or "PASS baseline, A/B/C/D and mismatch stop" not in log
            or "PASS frame 3072000 comparisons bad=38400 xor=00002000" not in log
            or log.count("F13DIRECT model PASS") != 4
            or any(
                x in log
                for x in (
                    "FAILED",
                    "BUG:",
                    "Oops:",
                    "Call Trace:",
                    "Kernel panic",
                    "WARNING: CPU:",
                    "Unknown symbol",
                )
            )
        ):
            print(log[-5500:])
            raise SystemExit("VM test failed")
        check_messages(log)
        print("\n".join(line for line in log.splitlines() if "PASS" in line or "F13QUIET" in line))


if __name__ == "__main__":
    main()
