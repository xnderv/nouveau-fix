# Generated DDR3 reclocking on GF108, GF116 and GF119

The tester build uses your VBIOS timings, memory configuration and current registers to build each transition.
It recognises one memory partition with two controllers on GF108, three active partitions on GF116
and one partition with one controller on GF119. All three profiles use version 1.0 memory tables.
For GF116 DDR3 start with the [one-boot test](#first-gf116-ddr3-run). For other supported cards
install the [tester build](TESTING-core.md#build-and-install) and reboot.
Run this to see which configuration the driver recognised.

```bash
sudo journalctl -k -b --no-pager | grep -E 'LAB build|LAB GF116 DDR3|LAB GF119 DDR3|LAB gen:'
```

## First GF116 DDR3 run

Use the regular `main` branch. The [Dell XPS L702X with a GT 555M](fermi-results.md#geforce-gt-555m)
passed two manual and automatic core + DDR3 runs on one boot.
These instructions cover the first test on another board with the same memory layout.
Save work and keep your normal boot entry available. A graphics hang can require a forced reboot.

1. Update your checkout with `git pull --ff-only` on `main` and run `bash lab/tester-build.sh`.
   Use the printed `nouveau.ko` in your separate test image if you have one. Otherwise follow the
   [build and install instructions](TESTING-core.md#build-and-install). Use the same kernel for the build and boot.
2. Replace any previous test options for one boot with the following line. The helper starts in manual mode.

   ```text
   nouveau.lab_core=1 nouveau.lab_mem=1 nouveau.lab_mem_gen=1 nouveau.lab_gov=0 nouveau.lab_gov_nv=1
   ```

3. Connect AC power. Close other GPU workloads and clock controllers. From a regular desktop terminal in the
   checkout, run `python3 lab/tester-gf116-ddr3.py`. The helper needs Python 3, sudo, journalctl, stdbuf,
   glxgears and X11 or Xwayland. Keep the gears visible. It reads the card's frequency table and checks the
   profile, renderer, frame progress, kernel messages, PLL results and actual clocks at each step.
4. The helper requests `07 → 0f → 07 → 03 → 0f → 07 → 03`. On success it enables the governor,
   resumes rendering, checks for a direct rise to `0f` and then pauses rendering while waiting for
   `07 → 03`. On this Dell the expected core/memory pairs are 50/135, 202/324 and 590/902 MHz.
   The high memory target is nominally 900 MHz.
5. On **PASS**, the governor stays on for the current boot. Send the printed `gf116-run-….tar.gz`
   and use the desktop normally. Tell us if it still feels sluggish after idle. There is no need to
   repeat the helper. For everyday testing on the same build, use the printed boot options below.
   The script does not change your bootloader.

   ```text
   nouveau.lab_core=1 nouveau.lab_mem=1 nouveau.lab_mem_gen=1 nouveau.lab_gov=2 nouveau.lab_gov_nv=1
   ```

On **FAIL** or **INCOMPLETE**, the helper attempts to return to its initial manual mode.
Send the partial archive and the last visible step. If the screen freezes or shows corruption,
interrupt once if possible and return to your usual boot entry. No retry needed.

If the system locked up, boot the stock image and run the following command using the actual directory
printed at startup. Recovery reads the saved boot journal without switching clocks.

```sh
python3 lab/tester-gf116-ddr3.py --recover ./gf116-run-XXXXXXXX
```

If the previous journal is unavailable, the partial archive is still useful. Review it before sharing.
It includes boot and PCI identifiers, module settings, graphics output, load samples and GPU kernel messages.
No new NVIDIA recording is needed for the Dell.

The driver selects this path by GF116 memory topology and VBIOS tables. It requires three enabled partitions,
two slices per partition, compatible dual PLLs and a 324 MHz PLL level. The helper covers three levels
named 03, 07 and 0f. See the [trace comparison and limits](gf116-ddr3-generator.md).

## First GF119 run

A supported board prints `LAB GF119 DDR3: one controller, dual PLL` and lists its VBIOS memory levels.
On the ASUS K53SD GeForce 610M these are 405 and 800 MHz. If you previously used the core-only diagnostic kit,
build and install from the updated Git checkout and use your normal boot entry. A core-only boot disables the
governor and memory switching. On hybrid laptops run your usual application on the NVIDIA GPU.

With a fresh tester build, the automatic governor is already enabled. Check the following values after reboot.
They should be `2`, `Y`, `Y` and `N` respectively. If they differ, remove the old diagnostic options from this
boot or set `nouveau.lab_gov=2 nouveau.lab_core=1 nouveau.lab_mem=1 nouveau.lab_mem_only=0` for one boot.

```bash
for p in lab_gov lab_core lab_mem lab_mem_only; do
    printf '%s ' "$p"; cat "/sys/module/nouveau/parameters/$p"
done
echo 1 | sudo tee /sys/module/nouveau/parameters/lab_mem_gen
```

Use the machine under load and then let it idle. A GPU starting on the divider acquires the 405 MHz PLL level
before its first raise. Look for `LAB gen built ... memory at the target` going up and coming down.
The GF119 line preceding it reports the MEMX result and both PLL coefficients. Save the kernel log even if the
first transition fails. After a freeze and reboot, use `-b -1` for the previous boot.

```bash
sudo journalctl -k -b --no-pager | grep -i nouveau > nouveau-log.txt
```

The memory and host sequences were compared offline with five GF119 recordings. Nouveau uses its own PMU
display sequence. Operation under load, display behaviour and suspend/resume on GF119 are awaiting hardware
reports. The earlier K53SD GPU loss during a core raise is tracked separately. [K53SD report](https://github.com/xnderv/nouveau-fix/issues/5)

## GF108 results

The Quadro 600 completed 507 generated memory switches across its three levels. The
[Medion GT 630M](https://github.com/xnderv/nouveau-fix/issues/6#issuecomment-7755144364)
passed direct transitions, module reload and suspend/resume. A three-level
[GT 730](fermi-results.md#geforce-gt-730) produced 18 matching readbacks.
The offline C check reproduces all 42 distinct recorded GF108 scripts in the bundled
set, including five with differences confined to PLL status bits.

## DDR3 memory modes

| Value | What happens at a memory transition |
|---|---|
| **2** (default) | The script is built and printed to the kernel log. The switch itself is done by the recorded scripts of your board, exactly as in the previous build. A board with no recording: memory stays where it is. |
| **1** | The built script runs. |
| **0** | Recorded scripts only, nothing is built. |

It can be changed at run time: `echo 1 | sudo tee /sys/module/nouveau/parameters/lab_mem_gen`. One exception: after a
built script has run, going back to the recorded scripts (0 or 2) needs a module reload or a reboot.
Explicit generation works without a recording. The separate `lab_mem_new=1` setting opts into replay of an
untested recording. Changes take effect at the next level change.

## Compare generated scripts

Install the [tester build](TESTING-core.md) and use a single monitor. With the default `lab_mem_gen=2` the memory is switched as before, and each distinct script the driver
would have built is printed once. Then:

```
journalctl -k -b | python3 lab/memgen-ddr3-logcheck.py -
```

For GF108, this says whether it **matches a recorded NVIDIA script word for word**, or which recorded script
is nearest and which register writes differ. A transition that is not in any recording of your board (for example a
direct 324 -> 896 MHz on the GT 630M, where NVIDIA went through 135) cannot match exactly; the differences are still
worth seeing. A script may also be reported as matching "except the frame wait and the display pause": NVIDIA leaves
these out when no display is active (at its driver start, or on a GPU that drives no screen), the lab driver always has
them at run time. The [session log](TESTING-core.md#what-to-send) includes the data for this comparison.

This step tells us whether the driver reads your VBIOS tables and the register state the way the offline check assumes.
On a board without a recording, the boot log shows whether the generator recognises the configuration.

## Use the generator with the automatic governor

If the boot log says DDR3 scripts can be built, check that the core governor is set to `2`, then enable generated DDR3 scripts for this boot.

```bash
cat /sys/module/nouveau/parameters/lab_gov
echo 1 | sudo tee /sys/module/nouveau/parameters/lab_mem_gen
```

From the next level change the built scripts run. What differs from the recorded path:

- after GF119 has acquired its 405 MHz PLL level, subsequent switches between recorded frequencies are direct;
- the state comes from the registers each time: module reload at any level and suspend/resume are exactly what we would
  like to see tested here;
- the line registers `0x11x620/628/630` are written inside the script, in both directions, where NVIDIA has them;
- a level your board's recording lacks becomes reachable (135 MHz on the Quadro 600);
- after each script the driver checks on the registers that the memory clock is where the script should have left it,
  and logs `LAB gen ...: memory at the target` or an error.

For everyday testing, leave the core governor enabled, run your usual applications and collect the session log. A wrong script can corrupt the picture, hang the GPU or freeze the machine,
as any memory experiment so far. Save your work, keep a second way in (SSH) or be ready to press Reset, and see
[boot-recovery.md](boot-recovery.md). Please do not put `lab_mem_gen=1` into `/etc/modprobe.d` yet: set it by hand after
boot, so that a bad script cannot run at every start.

**One kind of transition has no recording behind it:** from one divider-clocked level up to another (it needs two memory
levels on the divider; of the boards we know only the ASUS GT 630 has that, 135 -> 324 MHz). By default the driver goes
through the highest PLL level there, in two steps of recorded kinds: the route the recorded plan of that board took.
`lab_mem_gen_updiv=1` allows the direct step instead; treat it as a separate experiment.

Attach the [session log](TESTING-core.md#what-to-send) and describe what you ran and what you saw.
