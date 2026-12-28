# GF114 · Build and run the live partition switch

[Quick start](../README.md) · [Measured results](../../docs/gf114-recovery.md) · [Register sequence](../../docs/model/gf114-partitions.md#original-18-control-writes)

**Goal** — compare the same boot framebuffer with all four partitions and
with one excluded. A successful exclusion leaves Linux on a **768 MiB
simpledrm console**, with Nouveau and NVIDIA still blocked. No flash write,
second POST, clock change or persistent installation is involved.

**Risk** — a live attempt writes GPU registers and overwrites the entire boot
framebuffer, including on the baseline. The display can stay black and the PC
can hang. Back up your work, arrange independent SSH and have physical access
to power off the machine. Keep an unmodified boot entry. Never try this
under a running graphics driver or on a machine you depend on remotely.

## Before you start

The code targets one observed configuration. Stop on any mismatch.

- One PCI display device, Gigabyte GV-N560OC-1GI, GF114, `10de:1200`,
  subsystem `1458:3515`, factory F13, four equal 256 MiB partitions.
  The original PCB revision is unknown. IDs alone cannot prove compatibility.
- x86-64 Linux, 4 KiB pages, systemd, GRUB, loadable GPU drivers and
  permission to load the local modules. The launcher stops under kernel
  lockdown. Keep your system protections in place.
- Firmware framebuffer on this GPU, **640 × 480 × 32**, stride 2560.
  BAR0/1/3 sizes must be 32/128/64 MiB with BOOTFB at BAR3 + 16 MiB.
  The worker also checks the cold display registers and timing.
  A matching desktop resolution tells you nothing about this boot mode.
- Either your own **62,464-byte factory PCI image** or an assigned
  [legacy ROM shadow](#verify-f13-without-nouveau).

We saved the cached `/sys/kernel/debug/dri/0/vbios.rom` while Nouveau
still exposed it. If that file already exists for the target in an
earlier session, you can save a private copy there before powering off.
Use a new filename.

```bash
(umask 077; set -C; sudo cat /sys/kernel/debug/dri/0/vbios.rom > "$HOME/F13.rom")
sha256sum "$HOME/F13.rom"
```

Expected SHA-256 is `c52f68f4a85d8fc9f0ef186bf870aa5464e8d48c409fd85826f447beec738641`.
The launcher verifies the file only. It cannot authenticate the installed
firmware. A simpledrm-only boot usually lacks that cache. Do not start
a failing driver to get a dump, trim another image or substitute a download.
The PCI image may cover only part of the flash. Keep it private.

## Build

On the target, use an ordinary account and headers for the kernel you will
boot. On Ubuntu with matching packaged headers, run

```bash
sudo apt install git build-essential linux-headers-$(uname -r) python3 kmod pciutils
git clone https://github.com/xnderv/nouveau-fix.git
cd nouveau-fix/vram-recovery/lab
make
make check
```

Use Python 3.10 or later. To build for a different installed kernel, use
`make KDIR=/lib/modules/7.0.0-48-generic/build` with its exact release.
Rebuild after a kernel change. Review the sources before running as root.
Use the launcher below. Loading or unloading the modules by hand skips
host checks and can strand the display.

| File | Job |
|---|---|
| [f13cold14.c](f13cold14.c) → `f13cold14.ko` | The **only switch**. Pauses scanout, optionally changes the partition layout, checks the counts, tests the framebuffer and controls display resume. See `perform()`, `switch_one()` and `frame()`. |
| [f13quiet.c](f13quiet.c) → `f13quiet.ko` | Holds exclusive PCI memory reservations while simpledrm is detached. An uncertain switch can fail module initialization. The separate guard can stay pinned across that failure. It never sets a partition mask. |
| [run.py](run.py) | Checks Linux state and the backup, detaches simpledrm, verifies the guard, runs one attempt and checks the kernel log before releasing the guard and restoring the console. |

The old POST, separate VRAM probe and accelerated driver experiments
served other purposes. No extra module from those trials is required.
The lab code in this directory is [GPL-2.0-only](COPYING).

## Verify F13 without Nouveau

If you lack a saved file, follow step 1 below and use the following
preflight in the build directory.

```bash
sudo python3 -I run.py check --shadow
```

This optional route requires the kernel to mark the assigned legacy
resource at `0xc0000` as `IORESOURCE_ROM_SHADOW`. For that resource only,
the launcher opens the [Linux sysfs ROM read gate](https://docs.kernel.org/PCI/sysfs-pci.html),
reads the [RAM copy](https://github.com/torvalds/linux/blob/v7.0/drivers/pci/rom.c)
and closes the gate in a `finally` block. It checks the same size and hash.
It never requests device enablement or falls back to the hardware ROM BAR.
We tested the gate logic with simulated input only. Like any live check,
it can fail or hang. This option does not save a firmware file.

After a match, replace the image path with `--shadow` throughout,
including `sudo python3 -I run.py baseline --shadow` and, on a separate
boot, for example `sudo python3 -I run.py A --shadow`. If neither source
matches, stop at the [offline tests](#offline-tests).

## Make a four-partition baseline

1. Power off completely. Boot using [the one-time GRUB line](../README.md#1-boot-on-the-firmware-display).
   Keep **both** drivers blocked. Leave the local text login visible on
   tty1. No local login, GPU monitor, display manager or other GPU client
   should be active. Use an interactive SSH session from a second computer.
2. On the target, check the Linux state. With a saved file, `check` reads
   metadata and the local backup. Neither preflight unbinds the display
   or loads a module.

```bash
cd "$HOME/nouveau-fix/vram-recovery/lab"
sudo python3 -I run.py check "$HOME/F13.rom"
```

3. After `PREFLIGHT OK`, run the control and type **`F13 baseline`** when
   prompted. Keep the SSH connection open. Leave the PC untouched.

```bash
sudo python3 -I run.py baseline "$HOME/F13.rom"
```

Save the output on the second computer. Look for `BASELINE bad=...`.
If the sample is clean, stop. A clean baseline gives no way to distinguish
candidates with this test. If faults appear, repeat the baseline on a
fresh cold boot to check that the symptom reproduces.

## Exclude one candidate

For **each** trial, power off with `sudo systemctl poweroff` over SSH,
wait for full shutdown, switch on and repeat the same GRUB edit. Reconnect
and leave tty1 visible. Run just one candidate. For A, type **`F13 A`**
when prompted.

```bash
cd "$HOME/nouveau-fix/vram-recovery/lab"
sudo python3 -I run.py A "$HOME/F13.rom"
```

Replace `A` with `B`, `C` or `D` on separate cold starts to compare
candidates. Every live action repeats the preflight. There is one attempt
per boot. Never remove the marker under `/run` to try again.

| Argument | Expected active partitions | Active mask | Hardware evidence for the original method |
|---|---|---|---|
| `baseline` | A B C D | `f` | Errors observed with four partitions |
| `A` | B C D | `e` | Live switch and separate POST trial |
| `B` | A C D | `d` | Separate POST trial only |
| `C` | A B D | `b` | F13 file comparison only |
| `D` | A B C | `7` | F13 file comparison only |

## Read the result

| Output | Next action |
|---|---|
| `BASELINE bad=0` | Stop. This sample cannot locate the fault. |
| `BASELINE bad=...` above zero on repeated cold starts | Record the count and `xor`. Compare one exclusion per new boot. |
| Complete `result` with `bad` above zero and `STOP: fault remains with ... excluded` | The sample still fails. Expect **HOLD** and a dark screen. Save the output and power off over SSH. |
| `SAMPLE CLEAN` | Check the reported letter, 768 MiB, visible text and **Ctrl+Alt+F3**, then **Ctrl+Alt+F1**. Confirm on another cold boot. |
| Any other **STOP**, **HOLD**, missing result, wrong count or frozen display | Treat the trial as inconclusive. Save the output, power off and investigate before continuing. |

**After a failure**, use SSH for shutdown. If necessary, reconnect and
save the relevant lines with `sudo journalctl -k -b -o cat | grep -E 'F13QUIET|F13DIRECT'`.
Never force a rebind, unload the guard, retry or start graphics in that boot.
If SSH is lost the machine may need a physical power cycle. To recover the
original layout, start cold using the text boot and skip the launcher.

Only a repeatable, unique clean exclusion against a failing baseline
implicates a partition. If multiple exclusions work, none work, or other
trials never finished, the evidence is incomplete. A clean sample cannot
distinguish a DRAM chip from its connections or the GPU memory controller.

For a **confirmed** letter, repeat that single exclusion on later cold
boots to use the console. The kernel blacklist lasts for the entire boot.
[Our accelerated desktop](../../docs/gf114-recovery.md#two-boot-entries)
used a separate startup path. The launcher ends at the console.

## What the numbers mean

Each attempt writes nine pattern passes and one final clear to the same
1,228,800 bytes of BOOTFB. Ten reads of 307,200 words give **3,072,000
comparisons**. `bad` counts unequal words across passes. `xor` combines
all differing bits with bitwise OR. Neither value is a partition number.
The switch also checks four counters (FBP, LTC, FB, GR) and each active
partition's capacity. It never tests all 768 MiB.

In the [earlier five-window experiment](../../docs/gf114-recovery.md#which-part-was-failing),
B excluded left 356,030 errors in 2,949,120 comparisons. A excluded gave
zero twice. That test used a second POST. The later live A exclusion
used 14 control writes and kept the console. The switch can take a 15th
write if the command word needs restoring. Neither the old counts nor
the old frame patterns are acceptance thresholds for the public code.

## Offline tests

`make check` exercises the launcher with simulated inputs. No root,
firmware or GPU is required. For a stronger check, build both modules and
use a **readable matching** kernel image with built-in simpledrm. Our QEMU
run used Ubuntu `7.0.0-48-generic`. On Ubuntu, install `qemu-system-x86`,
`ovmf`, `cpio` and `busybox-static`, then run as an ordinary user

```bash
python3 -I vm-test.py /path/to/vmlinuz-7.0.0-48-generic
```

Use `--bios` for a different OVMF firmware path and `--busybox` for a
different static BusyBox path. [vm-test.py](vm-test.py) loads the modules
only inside a disposable guest. It checks refusal on virtual VGA, exercises
simpledrm detach and rebind, simulates A–D and checks the launcher's
interpretation of complete and damaged logs.

**Validation boundary.** The public port adds PCI discovery, an explicit
four-partition control, candidate selection and extended frame checks.
It built against `7.0.0-48-generic` and `7.0.0-56-generic`. The port has
been tested in QEMU only. No live B, C or D switch has been demonstrated
on this card. The [board record](../../docs/model/gf114-partitions.md)
describes the original hardware experiments.
