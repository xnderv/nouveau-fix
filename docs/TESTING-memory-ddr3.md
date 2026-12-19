# Generated DDR3 reclocking on GF108, GF116 and GF119

[GF108](#use-the-generator-with-the-automatic-governor) · [GF116](#first-gf116-ddr3-run) · [GF119](#first-gf119-run) · [Modes](#ddr3-memory-modes) · [Recovery](boot-recovery.md)

The tester build uses your VBIOS timings, memory configuration and current registers to build each transition.
It recognises one memory partition with two controllers on GF108, three active partitions on GF116
and one partition with one controller on GF119. All three profiles use version 1.0 memory tables.
Use a single display and save your work. A bad transition can freeze the machine.
For GF116 DDR3 start with the [one-boot test](#first-gf116-ddr3-run). For other supported cards
install the [tester build](TESTING-core.md#build-and-install) and reboot.
Run this to see which configuration the driver recognised.

```bash
sudo journalctl -k -b --no-pager | grep -E 'LAB build|LAB GF116 DDR3|LAB GF119 DDR3|LAB gen:'
```

## Use the generator with the automatic governor

For GF116 and GF119 use the board-specific first-run instructions below.
On GF108, check that the boot log recognizes the generator and that `lab_gov` reads `2`
before enabling generated DDR3 scripts for this boot.

```bash
cat /sys/module/nouveau/parameters/lab_gov
echo 1 | sudo tee /sys/module/nouveau/parameters/lab_mem_gen
```

From the next level change, the driver builds scripts from live state and checks
the resulting memory clock. Look for `LAB gen built ... memory at the target` in the
journal. Keep automatic control on while you use the desktop, then let the card idle.
[Send a session log](TESTING-core.md#what-to-send) and describe any artifacts.

Use a temporary setting for the first run so a bad script cannot run at every boot.
For issues after enabling the generator, see [recovery](boot-recovery.md).

<details>
<summary>Transition details for reviewers</summary>

On GF119, transitions are direct once the 405 MHz PLL level is acquired. The driver
writes the line registers `0x11x620/628/630` inside the script in both directions.
A level missing from a recording can still be selected, such as 135 MHz on the Quadro 600.

On the ASUS GT 630, 135 → 324 MHz goes through the highest PLL level. The direct
divider-to-divider rise (`lab_mem_gen_updiv=1`) is an experiment without a matching
recording for that route.

</details>

## First GF116 DDR3 run

<details>
<summary>Three active partitions · manual cycle, governor and recovery</summary>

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

</details>

## First GF119 run

<details>
<summary>One memory controller · check 405 MHz and the first rise</summary>

A supported board prints `LAB GF119 DDR3: one controller, dual PLL` and lists its VBIOS memory levels.
Both the GeForce 410M in [issue #4](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7845084873)
and the ASUS K53SD GeForce 610M have 405 and 800 MHz levels. If you previously used the core-only diagnostic kit,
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

We compared [six GF119 recordings](gf119-ddr3-generator.md) offline. The 410M rise matches all 205 words
from NVIDIA 390.157. The return differs in display synchronisation. Nouveau uses its own display sequence.
We still need hardware reports on load, display behaviour and suspend/resume.
The earlier K53SD GPU loss during a core raise is tracked separately. [K53SD report](https://github.com/xnderv/nouveau-fix/issues/5)

</details>

## GF108 results

The [Quadro 600](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7199218693) completed 507 generated memory switches across three levels. The
[Medion GT 630M](https://github.com/xnderv/nouveau-fix/issues/6#issuecomment-7755144364)
passed direct transitions, module reload and suspend/resume. A three-level
[GT 730](fermi-results.md#geforce-gt-730) produced 18 matching readbacks.
The offline C check reproduces all 42 distinct recorded GF108 scripts in the bundled
set, including five with differences confined to PLL status bits.

## DDR3 memory modes

| Value | What happens at a memory transition |
|---|---|
| **2** (default) | Build and log a candidate. Only an enabled recorded path can switch memory. |
| **1** | Execute the generated script. |
| **0** | Recorded scripts only, nothing is built. |

Explicit generation works without a recording. Once a generated DDR3 script has run,
returning to replay requires reloading the module or rebooting. The separate
`lab_mem_new=1` option enables untested replay. Changes take effect at the next level change.

## Compare generated scripts

<details>
<summary>Optional comparison against the recorded path</summary>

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

</details>
