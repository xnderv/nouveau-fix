---
name: VRAM Recovery
about: Describe a failed driver boot or a partition change before driver startup
title: "[VRAM] "
---

**Where does the screen stop working?**
- Board, PCI and subsystem IDs, VBIOS version if known:
- Kernel, distribution and driver that fails:
- Last visible screen and whether the machine still responds:

**If a one-time text boot worked**
- Output of `cat /proc/fb`:
- NVIDIA display entry from `lspci -nnk -d 10de:`:
- Does the console switch and is independent access available?

**Only if you already have board-specific test results**
- For the GF114 lab, give the commit and the action on each cold boot.
- Copy the `F13DIRECT result`, `F13DIRECT end` and final status or first `STOP` if available.
- Did the four-partition baseline reproduce errors?
- Which partition was excluded on each run and how did you verify the active count?
- Which memory patterns and regions were compared? How many mismatches were there?
- Did the firmware console return with the GPU driver still off?
- If the driver was started later, what VRAM size and active mask did it report?

Skip unknowns. Keep serial numbers, full logs, command lines and firmware images private.
