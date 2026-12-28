# VRAM Recovery · Switch off a faulty partition before Nouveau starts

**GRUB works but the screen goes black when the GPU driver starts?**
Try step 1 first. It leaves Linux on the display set up by the firmware.

On one Gigabyte GTX 560 Ti we could then exclude a failing memory path
**while Linux stayed up**. The console worked with **768 of 1024 MiB**.
We left the VBIOS unchanged. The change lasts until the card resets.

**[Build and run the experiment](lab/README.md)** ·
[Switch source](lab/f13cold14.c) · [Guard source](lab/f13quiet.c) ·
[What we measured](../docs/gf114-recovery.md)

## 1. Boot on the firmware display

At GRUB highlight your usual Linux entry and press **e**. Append a space and
this one line to the `linux` or `linuxefi` line. Boot with **Ctrl+X**.

```text
module_blacklist=nouveau,nvidia,nvidia_modeset,nvidia_drm,nvidia_uvm systemd.unit=multi-user.target
```

This one-time edit assumes [loadable GPU drivers](https://docs.kernel.org/admin-guide/kernel-parameters.html)
and [systemd](https://www.freedesktop.org/software/systemd/man/latest/kernel-command-line.html).
At the login prompt leave tty1 visible. From another computer, connect
over SSH and run

```bash
cat /proc/fb
lspci -nnk -d 10de:
```

Look for **`0 simpledrmdrmfb`** and no **`Kernel driver in use`** on the
NVIDIA display device. A list of available `Kernel modules` is fine.
This step leaves all memory partitions alone.

**Stop here on other hardware.** Steps 2–3 target only the Gigabyte
GV-N560OC-1GI, `10de:1200` / `1458:3515`, factory F13, four 256 MiB
partitions and the [exact boot display layout](lab/README.md#before-you-start).
Back up your files. The experiment overwrites the boot framebuffer
and can freeze the PC. You need independent SSH and physical access.

## 2. Find which partition to exclude

[Build the two modules](lab/README.md#build) and use the launcher from
`vram-recovery/lab`. Replace the path with your own factory backup.

```bash
sudo python3 -I run.py check /path/to/F13.rom
```

After `PREFLIGHT OK`, run the control and type `F13 baseline`.

```bash
sudo python3 -I run.py baseline /path/to/F13.rom
```

**No backup and Nouveau cannot load?** On a machine with a
[legacy F13 shadow in RAM](lab/README.md#verify-f13-without-nouveau),
replace the file path with `--shadow` in every command.

The baseline tests all four partitions together. **If `bad=0`, stop.**
The sample did not reproduce the fault. A photo or a failing bit alone
cannot tell you which partition to exclude.

## 3. Switch live and verify the console

Power off fully, start again with step 1 and try **one** letter per
cold boot. For example, to exclude A, run

```bash
sudo python3 -I run.py A /path/to/F13.rom
```

Use [the result table](lab/README.md#read-the-result) to compare A, B,
C or D. The right letter depends on your card. On **STOP** or **HOLD**, save the
output and power off over SSH. Never retry in that boot.

Look for **`SAMPLE CLEAN`**, 768 MiB and a working **Ctrl+Alt+F3**, then
**Ctrl+Alt+F1**. Confirm the same result on a fresh cold boot. If several
letters work, or none do, the partition is unresolved.

You can keep using the console with both GPU drivers blocked. To return
to the original configuration, power off and skip the launcher next time.
[Our accelerated desktop used a separate boot path](../docs/gf114-recovery.md#two-boot-entries).
