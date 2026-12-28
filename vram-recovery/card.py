#!/usr/bin/env python3
"""Identify NVIDIA display devices from Linux metadata. No GPU or ROM access."""

from pathlib import Path
import platform
import re
import sys


def read(path):
    try:
        return path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return None


def pci_id(path):
    value = read(path)
    return value[2:].lower() if value and re.fullmatch("0x[0-9a-fA-F]{4}", value) else "????"


def identify(pci, cmdline, module):
    """Return copyable lines and an exit status. Never include a raw kernel command line."""
    if not pci.is_dir():
        return ["Cannot read the Linux PCI directory. Record the board label if known."], 2

    args = read(cmdline)
    flags = [] if args is None else [
        token.split("=", 1)[1] for token in args.split() if token.startswith("module_blacklist=")
    ]
    blocked = any("nouveau" in group.split(",") for group in flags)
    lines = [
        "Nouveau on module_blacklist: " + ("unknown" if args is None else "yes" if blocked else "no"),
        "Nouveau present in /sys/module: " + ("yes" if module.is_dir() else "no"),
    ]
    count = 0
    incomplete = False
    for dev in sorted(pci.iterdir()):
        if not re.fullmatch(r"[0-9a-fA-F]{4,8}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]", dev.name):
            continue
        vendor = pci_id(dev / "vendor")
        kind = read(dev / "class")
        if vendor == "????" or kind is None:
            incomplete = True
            continue
        if vendor != "10de" or not kind.lower().startswith("0x03"):
            continue
        count += 1
        device = vendor + ":" + pci_id(dev / "device")
        board = pci_id(dev / "subsystem_vendor") + ":" + pci_id(dev / "subsystem_device")
        try:
            driver = (dev / "driver").resolve(strict=True).name
        except FileNotFoundError:
            driver = "none"
        except (OSError, RuntimeError):
            driver = "unknown"
        lines.append(f"{dev.name}  PCI {device}  subsystem {board}  driver {driver}")
        if "?" in device + board:
            lines.append("  Board IDs incomplete.")
        elif (device, board) == ("10de:1200", "1458:3515"):
            lines.append("  Same PCI IDs as the study. PCB revision and firmware remain unknown.")
        else:
            lines.append("  Different PCI IDs from the study. Its partition settings are untested here.")
        if driver == "nouveau" and blocked:
            lines.append("  Nouveau still owns this device. The one-boot comparison is inconclusive.")
    if incomplete:
        lines.append("Some PCI metadata was unavailable.")
    if not count:
        lines.append("No NVIDIA display device identified. This does not diagnose hardware failure.")
        return lines, 1
    lines.append("Identification only. Memory contents and partition health were not tested.")
    return lines, 0


def main():
    if len(sys.argv) != 1 or sys.platform != "linux":
        print("On Linux, run python3 -I card.py without arguments. No sudo needed.")
        return 2
    print("VRAM Recovery | Linux", platform.release())
    try:
        lines, status = identify(Path("/sys/bus/pci/devices"), Path("/proc/cmdline"),
                                 Path("/sys/module/nouveau"))
    except OSError:
        print("PCI metadata unavailable. Skip this step if you cannot read it.")
        return 2
    print(*lines, sep="\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
