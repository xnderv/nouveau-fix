# VRAM Recovery · Switch off a faulty partition before Nouveau starts

**GRUB works but Linux loses video when the driver loads?** On one
GTX 560 Ti we kept Linux running, excluded one of four memory partitions
and got a **768 MiB console with Nouveau still off**. The VBIOS stayed
in flash unchanged.

## 1. Boot on the firmware display

At GRUB highlight your usual Linux entry and press **e**. Append a space
and the following to the `linux` or `linuxefi` line. Boot with **Ctrl+X**.

```text
module_blacklist=nouveau systemd.unit=multi-user.target
```

If NVIDIA's proprietary modules are also installed, use this line instead.

```text
module_blacklist=nouveau,nvidia,nvidia_modeset,nvidia_drm,nvidia_uvm systemd.unit=multi-user.target
```

These one-time options assume [systemd](https://www.freedesktop.org/software/systemd/man/latest/kernel-command-line.html)
and [loadable modules](https://docs.kernel.org/admin-guide/kernel-parameters.html).
We tested the first line. At the text login, sign in and run

```bash
cat /proc/fb
lspci -nnk -d 10de:
```

Look for **`0 simpledrmdrmfb`** and no **`Kernel driver in use`** on the
NVIDIA display device. A `Kernel modules` list is fine. Linux is using the
firmware display. All four partitions may still be active.

**Back up your files.** Steps 2–3 require independent SSH access and
board-specific lab modules **not included here**. Stop without them.
Changing the layout can blank the screen or freeze the PC.

## 2. Find which partition to exclude

On separate cold starts we tried [one exclusion at a time](../docs/gf114-recovery.md#what-the-vbios-comparison-told-us)
using temporary F13 copies in RAM. We repeated the [same memory patterns](../docs/gf114-recovery.md#which-part-was-failing)
on five 256 KiB regions of our Gigabyte GF114.

| Excluded | Active | Size | Wrong words per 2,949,120 comparisons |
|---|---|---:|---:|
| B | A, C, D | 768 MiB | 356,030 |
| A | B, C, D | 768 MiB | 0 in both runs |

**The same capacity gave opposite results.** Choose by repeatable data
checks. If no exclusion clears the errors, stop. A is specific to our card.

## 3. Switch live and verify the console

On a fresh text boot we [excluded A without repeating the full card initialization](../docs/model/gf114-partitions.md#original-18-control-writes).

1. Our lab module detached simpledrm, blocked other access to the framebuffer
   and paused display reads.
2. It reset the internal bus (PIBUS), set both masks for A and recounted
   the partitions. [Changing the masks alone left the count at four](../docs/model/gf114-events.txt#L1-L7).
3. It restored simpledrm only after [all four counters read 3 and both
   frame tests had zero errors](../docs/model/gf114-events.txt#L8-L24).
   If a count disagrees or data is wrong, stop before driver startup.

Check **Ctrl+Alt+F3**, then **Ctrl+Alt+F1**. If the consoles switch,
you can stay on simpledrm. A power cycle loses the exclusion.

**On later boots**, repeat the verified change before any GPU driver
starts. Keep a rescue entry that skips it. For an accelerated desktop,
[delay Nouveau instead of blocking it for the entire boot](../docs/gf114-recovery.md#two-boot-entries).
