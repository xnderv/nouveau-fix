#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cold-boot GF114 experiment. Use an independent SSH terminal. See README.md."""

import argparse
import errno
import hashlib
import mmap
import os
import re
import signal
import stat
import subprocess as sp
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
K = Path("/sys/module")
FB = Path("/sys/class/graphics/fb0")
DEV = "simple-framebuffer.0"
D = Path("/sys/bus/platform/drivers/simple-framebuffer")
MARK = Path("/run/gf114-cold14.attempt")
ROM_SHA = "c52f68f4a85d8fc9f0ef186bf870aa5464e8d48c409fd85826f447beec738641"
PCI_IDS = ["0x10de", "0x1200", "0x1458", "0x3515"]
CANDIDATES = ("baseline", "A", "B", "C", "D")
problem = r"BUG:|WARNING:|Call Trace:|Oops:|AER:.*(Fatal|Uncorrected)|PCIe Bus Error|Unknown symbol|soft lockup|hard LOCKUP|Kernel panic|NVRM:|nouveau [0-9a-f]{4}:"
P = S = CARD = None
BARS = {}


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def read(p):
    return Path(p).read_text().strip()


def emit(*fields):
    print(*fields, flush=True)


def command(*args):
    return sp.check_output(args, stdin=sp.DEVNULL, text=True, timeout=12).strip()


def status(unit):
    return command("/usr/bin/systemctl", "show", "-p", "ActiveState", "--value", unit)


def verify_rom(path):
    check(
        not path.is_symlink() and path.is_file() and path.stat().st_size == 62464,
        "use your own 62,464-byte factory F13 PCI image",
    )
    verify_bytes(path.read_bytes())


def verify_bytes(data):
    check(len(data) == 62464 and hashlib.sha256(data).hexdigest() == ROM_SHA, "F13 image mismatch")


def shadow_range(resources):
    # Linux PCI_ROM_RESOURCE (6), IORESOURCE_MEM | IORESOURCE_ROM_SHADOW.
    # Reject ordinary ROM BARs, disabled/unassigned resources and non-legacy addresses.
    check(len(resources) > 6, "missing PCI ROM resource")
    lo, hi, flags = (int(x, 16) for x in resources[6].split())
    check(
        lo == 0xC0000
        and lo + 62463 <= hi < 0x100000
        and flags & 0x1F00 == 0x200
        and flags & 2
        and not flags & 0x30000000,
        "no assigned legacy ROM shadow, use your own saved F13 image",
    )


def rom_gate(path, value):
    # pci_write_rom() expects exactly b"0\n" at offset zero to disable reads.
    fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        check(os.write(fd, value) == 2, "short sysfs gate write")
    finally:
        os.close(fd)


def verify_shadow():
    shadow_range(read(P / "resource").splitlines())
    rom = P / "rom"
    check(rom.is_file() and not rom.is_symlink(), "no PCI shadow attribute")
    emit("Checking the legacy RAM shadow through the Linux PCI ROM read gate.")
    try:
        rom_gate(rom, b"1\n")
        with rom.open("rb") as image:
            data = image.read(62465)
    finally:
        rom_gate(rom, b"0\n")
    verify_bytes(data)
    emit("Factory F13 shadow matched. Read gate closed.")


def geometry(rows, frame):
    spans = {}
    for i, size in ((0, 32), (1, 128), (3, 64)):
        lo, hi, flags = (int(x, 16) for x in rows[i].split())
        check(
            flags & 0x200 and lo > 0 and hi - lo + 1 == size * (1 << 20) and lo % 4096 == 0,
            "BAR layout",
        )
        check(all(hi < a or lo > b for a, b in spans.values()), "overlapping BARs")
        spans[i] = (lo, hi)
    start = spans[3][0] + 0x1000000
    check(frame == (start, start + 640 * 480 * 4 - 1), "unexpected BOOTFB range")
    return spans


def discover():
    global P, S, CARD, BARS
    cards = [
        p for p in Path("/sys/bus/pci/devices").iterdir() if read(p / "class").startswith("0x03")
    ]
    check(len(cards) == 1, "need exactly one PCI display device")
    P = cards[0]
    check(
        [read(P / k) for k in ("vendor", "device", "subsystem_vendor", "subsystem_device")]
        == PCI_IDS,
        "only Gigabyte 10de:1200 / 1458:3515",
    )
    S = P / DEV
    CARD = Path("/sys/class/drm/card0")
    BARS = geometry(read(P / "resource").splitlines(), frame_range())


def boot_options(args):
    options = [a.split("=", 1)[1] for a in args if a.startswith("module_blacklist=")]
    check(len(options) == 1, "use one module_blacklist option")
    blocked = set(options[0].split(","))
    check({"nouveau", "nvidia"} <= blocked, "boot with both GPU drivers blocked as documented")
    check("3" in args or "systemd.unit=multi-user.target" in args, "need a text boot")
    check(not any(x in args for x in ("iomem=relaxed", "nomodeset")), "unsupported kernel options")


def host():
    boot_options(read("/proc/cmdline").split())
    check(
        [
            read(P / k)
            for k in (
                "vendor",
                "device",
                "subsystem_vendor",
                "subsystem_device",
                "boot_vga",
                "class",
                "power_state",
            )
        ]
        == PCI_IDS + ["1", "0x030000", "D0"],
        "wrong GPU or power state",
    )
    check(
        not (P / "driver").is_symlink()
        and not any(
            (K / n).exists()
            for n in ("nouveau", "nvidia", "nvidia_drm", "nvidia_modeset", "nvidia_uvm")
        ),
        "GPU in use",
    )
    check(read("/sys/class/tty/tty0/active") == "tty1", "leave tty1 visible")
    check(status("multi-user.target") == "active", "multi-user.target inactive")
    for unit in (
        "graphical.target",
        "display-manager.service",
        "gpu-blackbox.service",
        "gpu-manager.service",
    ):
        check(status(unit) == "inactive", "service not idle: " + unit)
    check(not list(Path("/dev/dri").glob("renderD*")), "render node present")


def preflight():
    check(os.geteuid() == 0, "need root to inspect process and kernel mappings")
    check(
        os.uname().machine == "x86_64" and os.sysconf("SC_PAGE_SIZE") == 4096,
        "need x86-64 with 4 KiB pages",
    )
    check(not MARK.exists(), "one attempt per boot, do not retry")
    discover()
    host()
    check(
        not any(K.glob("f13*")) and read("/proc/sys/kernel/modules_disabled") == "0",
        "module state",
    )
    lock = Path("/sys/kernel/security/lockdown")
    if lock.exists():
        check("[none]" in read(lock), "kernel lockdown, stop")
    check(
        display() and all((D / x).exists() for x in ("bind", "unbind")),
        "need 640x480x32 simpledrm on the target GPU",
    )
    sessions = command("/usr/bin/loginctl", "list-sessions", "--no-legend", "--no-pager")
    check(not re.search(r"\btty1\b", sessions), "log out of tty1")
    for name in ("f13quiet", "f13cold14"):
        obj = HERE / (name + ".ko")
        check(obj.is_file() and not obj.is_symlink(), "build modules first")
        check(command("/usr/sbin/modinfo", "-F", "name", obj) == name, "wrong module")
        check(
            command("/usr/sbin/modinfo", "-F", "vermagic", obj).split()[0] == os.uname().release,
            "rebuild for running kernel",
        )
    history = command("/usr/bin/journalctl", "-k", "-b", "--no-pager", "-o", "cat")
    check(
        "Linux version" in history and not re.search(problem + "|F13DIRECT|F13QUIET", history),
        "incomplete history, prior attempt or kernel warning",
    )
    users()
    maps = mapped()
    check(
        len(maps) == 1
        and maps[0][:2] == (3, frame_range()[0])
        and maps[0][2] in (1228800, 1232896),
        "unexpected existing kernel maps",
    )
    return maps


def frame_range():
    items = regions("BOOTFB")
    check(
        len(items) == 1 and items == regions("simpledrm"), "unconfirmed BOOTFB or simpledrm range"
    )
    return items[0]


def display():
    return (
        bound()
        and read("/proc/fb") == "0 simpledrmdrmfb"
        and (FB / "device").resolve() == S.resolve()
        and (CARD / "device").resolve() == S.resolve()
        and read(FB / "virtual_size") == "640,480"
        and read(FB / "stride") == "2560"
        and read(FB / "bits_per_pixel") == "32"
        and read(FB / "state") == "0"
        and any(
            "frame buffer" in read(c / "name") and read(c / "bind") == "1"
            for c in Path("/sys/class/vtconsole").glob("vtcon*")
        )
    )


def bound():
    return (
        (S / "driver").is_symlink()
        and (S / "driver").resolve() == D.resolve()
        and (D / DEV).resolve() == S.resolve()
    )


def run(*a):
    return sp.run(a, stdin=sp.DEVNULL, check=True)


def regions(label):
    return [
        (int(a, 16), int(b, 16))
        for a, b in re.findall(
            r"^\s*([0-9a-f]+)-([0-9a-f]+) : " + re.escape(label) + r"$",
            Path("/proc/iomem").read_text(),
            re.M,
        )
    ]


def mapped():
    found = []
    text = read("/proc/vmallocinfo")
    check("phys=" in text, "no kernel mapping metadata")
    for line in text.splitlines():
        m = re.search(r"^\S+\s+([0-9]+)\s+.*\bphys=(?:0x)?([0-9a-f]+)\b", line)
        if not m:
            continue
        pos = int(m[2], 16)
        n = int(m[1])
        for r, (a, b) in BARS.items():
            if a <= pos <= b or (pos < a and pos + n - 4096 > a):
                found.append((r, pos, n))
    return sorted(found)


def users():
    # Report PIDs/counts only. No process names, unrelated mappings or command lines.
    token = re.compile(
        r"(?:/dev/(?:fb\d+|dri/[^/ ]+|mem|uio\d+|vfio/\d+)|/proc/bus/pci/[^/]+/[^/]+|/[0-9a-f:]+\.[0-7]/resource[013](?:_wc)?)(?:$| \(deleted\))"
    )
    hits = set()
    for task in Path("/proc").glob("[0-9]*"):
        try:
            for f in (task / "fd").iterdir():
                try:
                    dest = os.readlink(f)
                except (FileNotFoundError, ProcessLookupError):
                    continue
                if token.search(dest):
                    hits.add(int(task.name))
            with (task / "maps").open("rb") as lines:
                for line in lines:
                    if token.search(line.decode("utf-8", "replace").rstrip()):
                        hits.add(int(task.name))
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError:
            if task.exists():
                raise RuntimeError("cannot audit process " + task.name)
    check(not hits, "GPU clients still present PIDs " + str(sorted(hits)))


def detached():
    host()
    check(
        S.exists() and not (S / "driver").is_symlink() and not (D / DEV).exists(),
        "unbind not confirmed",
    )
    check(
        not read("/proc/fb")
        and not FB.exists()
        and not CARD.exists()
        and not regions("simpledrm"),
        "fb or DRM still registered",
    )
    check(
        any(
            "dummy" in read(c / "name") and read(c / "bind") == "1"
            for c in Path("/sys/class/vtconsole").glob("vtcon*")
        ),
        "console not on dummy",
    )


def driver(which):
    with (D / which).open("w") as f:
        f.write(DEV + "\n")


def reserve_ok(fb):
    a, b = fb
    spans = [BARS[0], BARS[1], (BARS[3][0], a - 1), (a, b)]
    if b < BARS[3][1]:
        spans.append((b + 1, BARS[3][1]))
    check(sorted(regions("f13quiet")) == sorted(spans), "exclusive coverage")
    mm = mapped()
    check(
        len(mm) == 1 and mm[0][0:2] == (0, BARS[0][0]) and 0x61D000 <= mm[0][2] <= 0x61E000,
        "unexpected kernel BAR map while reserved " + str(mm),
    )
    # No load or store through these file descriptors. Even success is a failure.
    denied = []
    for bar in (0, 1, 3):
        fd = os.open(P / ("resource%d" % bar), os.O_RDONLY | os.O_SYNC | os.O_NOFOLLOW)
        try:
            try:
                window = mmap.mmap(fd, 4096, mmap.MAP_SHARED, mmap.PROT_READ)
            except OSError as e:
                check(
                    e.errno in (errno.EINVAL, errno.EACCES, errno.EPERM),
                    "unexpected mmap rejection " + str(e.errno),
                )
                denied.append(bar)
            else:
                window.close()
                raise RuntimeError("new mmap allowed on BAR" + str(bar))
        finally:
            os.close(fd)
    emit(
        "guard",
        len(spans),
        "spans exclusive, sysfs mmap denied",
        *denied,
        "kernel maps BAR0 registers only",
    )


# Keep the same read-only descriptor across the test. Reclaiming a message
# already read is normal. EPIPE, a gap or an unreadable record is fatal.
class KernelWindow:
    def __init__(self):
        self.fd = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
        self.rows = []
        self.last = None
        self.failed = True
        meta = os.fstat(self.fd)
        check(
            stat.S_ISCHR(meta.st_mode) and meta.st_rdev == os.makedev(1, 11),
            "unexpected /dev/kmsg device",
        )
        self.failed = False

    def snapshot(self):
        check(not self.failed, "lost kernel log window, no retry")
        self.failed = True
        try:
            for _ in range(65536):
                try:
                    record = os.read(self.fd, 65536)
                except BlockingIOError:
                    break
                head, sep, rest = record.partition(b";")
                fields = head.split(b",")
                check(
                    sep and len(fields) >= 3 and fields[1].isdigit() and record.endswith(b"\n"),
                    "bad kernel message",
                )
                seq = int(fields[1])
                check(self.last is None or seq == self.last + 1, "gap in kernel messages")
                self.last = seq
                self.rows.append(rest.split(b"\n", 1)[0].decode("utf-8", "replace"))
            else:
                raise RuntimeError("kernel messages not settling")
        except OSError as e:
            if e.errno == errno.EPIPE:
                raise RuntimeError("unread kernel messages lost") from e
            raise
        check(self.last is not None, "no kernel log available")
        self.failed = False
        return self.rows.copy()


_window = None


def dmesg():
    global _window
    if _window is None:
        _window = KernelWindow()
    return _window.snapshot()


def since(before):
    current = dmesg()
    check(current[: len(before)] == before, "kernel log cache changed")
    return current[len(before) :]


def release():
    for name in ("f13cold14", "f13quiet"):
        if (K / name).exists():
            run("/usr/sbin/rmmod", name)
            emit("released", name)
    check(not any(K.glob("f13*")) and not regions("f13quiet"), "guard still held")
    if not (S / "driver").is_symlink() and S.exists():
        driver("bind")
    for i in range(50):
        if display():
            break
        time.sleep(0.1)
    check(display(), "no firmware console")


def summarize(choice, lines):
    check(not re.search(problem, "\n".join(lines)), "kernel warning")
    raw = [x.removeprefix("F13DIRECT ") for x in lines if x.startswith("F13DIRECT ")]

    def one(pattern):
        hits = [m for x in raw if (m := re.fullmatch(pattern, x))]
        check(len(hits) == 1, "missing or duplicate evidence: " + pattern)
        return hits[0]

    change = choice != "baseline"
    bit = (1 << "ABCD".index(choice)) if change else 0
    n = 3 if change else 4

    def layout(stage, count, mask, req):
        cfg = "2136002a" if count == 3 else "21360038"
        one(
            f"{stage} part={mask:08x} mc={mask:08x} count={count:08x} ltc={count:08x} fb={count:08x} gr={count:08x} cfg={cfg} req={req:08x} head=00000150 uf=00000000"
        )

    layout("before", 4, 0, 0x31)
    one("baseline gate=00000000")
    pause = one(r"paused line=(\d+) verified_us=(\d+)")
    check(int(pause[1]) <= 11 and int(pause[2]) >= 32000, "pause")
    writes = 2
    if change:
        one("pmc before=e011313d low=e011311d restored=e011313d")
        one(f"masks part={bit:08x} mc={bit:08x}")
        for cmd in (3, 1):
            one(rf"cmd={cmd} last=00000000 us=\d+")
        stations = f"stations hub=00000001 fbp={n:08x} gpc=00000002 intr=00000000/00000000"
        one("stations hub=00000001 fbp=00000004 gpc=00000002 intr=00000000/00000000")
        layout("copies", n, bit, 0x300)
        probe = one(r"probe observed=([0-9a-f]{8}) wrote=([01]) gate_end=00000000")
        word = int(probe[1], 16)
        check(
            word not in (0xFFFFFFFF, 0xDEADBEEF)
            and word >> 16 != 0xBADF
            and int(probe[2]) == int(word != 0x503B4B49),
            "command data",
        )
        writes = 14 + int(probe[2])
        one(f"excluded={choice} active={15 ^ bit:x} total=768 MiB")
    passes = [int(one(rf"frame pass={i} words=307200 bad=(\d+)")[1]) for i in range(10)]
    check(max(passes) <= 307200, "invalid error count")
    result = one(rf"result omit={choice} words=3072000 bad=(\d+) xor=([0-9a-f]{{8}})")
    bad = int(result[1])
    check(sum(passes) == bad and bool(bad) == bool(int(result[2], 16)), "inconsistent result")
    if change:
        check(raw.count(stations) == (2 if bad else 3), "unexpected station count")
        if bad:
            one(
                f"end rc=-84 phase=11 writes={writes - 1} pulse=1 touched=1 ring=1 frame=1 resume=0 bind=0"
            )
            raise RuntimeError("fault remains with " + choice + " excluded")
    layout("restored", n, bit, 0x331)
    flag = int(change)
    end = one(
        f"end rc=0 phase=13 writes={writes} pulse={flag} touched={flag} ring={flag} frame=1 resume=1 bind=1"
    )
    check(raw[-1] == end[0], "unexpected trailing events")
    return bad


def guard_before(fb):
    detached()
    users()
    check(regions("BOOTFB") == [fb] and not mapped(), "kernel still maps a BAR")
    run(
        "/usr/sbin/insmod",
        str(HERE / "f13quiet.ko"),
        "test=1",
        "bdf=" + P.name,
        "fbstart=" + hex(fb[0]),
        "fbend=" + hex(fb[1]),
    )
    reserve_ok(fb)
    time.sleep(0.25)
    detached()
    reserve_ok(fb)
    users()


def run_trial(choice, initial_maps):
    fb = frame_range()
    before = dmesg()
    check(not re.search(problem, "\n".join(before)), "kernel warning")
    # Exclusive even if two SSH sessions both passed the preflight.
    with MARK.open("x") as stamp:
        stamp.write(choice + "\n")
    host()
    users()
    check(display() and mapped() == initial_maps, "initial state changed")
    driver("unbind")
    safe = True
    try:
        guard_before(fb)
        latest = "\n".join(since(before))
        check(
            not re.search(problem, latest)
            and latest.count("F13QUIET before req=00000031 ") == 1
            and latest.count("F13QUIET guard test=1 spans=5 rc=0") == 1
            and "F13DIRECT" not in latest,
            "guard or kernel warning",
        )
        safe = False
        result = sp.call(
            ["/usr/sbin/insmod", str(HERE / "f13cold14.ko"), "test=1415", "omit=" + choice],
            stdin=sp.DEVNULL,
        )
        lines = since(before)
        for msg in lines:
            if msg.startswith("F13DIRECT "):
                emit(msg)
        bad = summarize(choice, lines)
        check(result == 0 and (K / "f13cold14").exists(), "worker failed")
        detached()
        reserve_ok(fb)
        check(not re.search(problem, "\n".join(since(before))), "kernel warning before release")
        safe = True
    finally:
        if safe:
            release()
        else:
            emit("HOLD: Do not rebind, unload, start graphics or retry. Power off from SSH.")
    host()
    check(display() and frame_range() == fb and mapped() == initial_maps, "console restoration")
    lines = since(before)
    check(
        lines.count("F13QUIET released spans=0") == 1 and summarize(choice, lines) == bad,
        "final evidence",
    )
    if choice == "baseline":
        emit(
            "BASELINE",
            "bad=" + str(bad),
            "of 3072000",
            "fault reproduced" if bad else "inconclusive: stop",
        )
    else:
        emit(
            "SAMPLE CLEAN",
            choice,
            "excluded, 768 MiB, simpledrm restored. Check console switching.",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", *CANDIDATES])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "image",
        nargs="?",
        type=Path,
        help="your own 62,464-byte factory F13 file, checked offline only",
    )
    source.add_argument(
        "--shadow",
        action="store_true",
        help="verify an assigned legacy PCI RAM shadow through the sysfs ROM read gate",
    )
    args = parser.parse_args()
    if args.image:
        verify_rom(args.image)
    initial_maps = preflight()
    if args.shadow:
        verify_shadow()
    emit("PREFLIGHT OK", P.name, "4 x 256 MiB expected. No switch attempted.")
    if args.action == "check":
        return
    check(
        sys.stdin.isatty() and os.ttyname(0).startswith("/dev/pts/"),
        "use an interactive SSH terminal",
    )
    emit("One cold boot attempt. Writes the firmware frame and GPU registers. The PC may hang.")
    emit("Confirm an independent SSH connection, a cold boot and factory F13 on this board.")
    expected = "F13 " + args.action
    check(input("Type " + expected + " to proceed: ") == expected, "cancelled")
    check(preflight() == initial_maps, "machine changed")
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    run_trial(args.action, initial_maps)


if __name__ == "__main__":
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C")
    try:
        main()
    except (
        RuntimeError,
        OSError,
        ValueError,
        sp.SubprocessError,
        KeyboardInterrupt,
        EOFError,
    ) as e:
        sys.exit("STOP: " + str(e) + "\nIf a live attempt started, do not retry in this boot.")
