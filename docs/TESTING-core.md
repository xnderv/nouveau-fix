# Try Nouveau reclocking on your Fermi card

[Install](#build-and-install) · [DDR3](TESTING-memory-ddr3.md) · [GDDR5](TESTING-memory-gddr5.md) · [Send a log](#what-to-send) · [Recovery](boot-recovery.md)

A normal session with your usual game or application and one kernel log are enough.
**A clock change can freeze the machine.** Use one monitor, save your work and check
how to [recover](boot-recovery.md) before installing. The installer does not add a fallback boot entry.

## Before you start

If the card already shows artifacts or loses video during boot, start with
[VRAM Recovery](../vram-recovery/) before trying clock changes.

You need Git, make, GCC, patch, pciutils, module tools, a kernel journal and headers for the kernel you are running.
On Debian or Ubuntu the headers package is `linux-headers-$(uname -r)`. The tester patches have been checked on
Linux 6.12, 7.0, 7.2 and 7.3. Check any custom Nouveau options left by an older build. They override the defaults.

## Build and install

```bash
git clone https://github.com/xnderv/nouveau-fix.git
cd nouveau-fix
bash tools/card-report.sh
```

For an existing checkout, run `git pull --ff-only` in it first. Check the chip in the card report against the
[hardware table](fermi-results.md#generated-memory-transitions). Some GeForce models, including the GT 730, also shipped with other
GPU architectures. Keep the card-report archive containing your VBIOS private.

Choose **one** installation method. For automatic rebuilds on kernel updates,
follow the [DKMS guide](DKMS.md) and resume at [Check that it runs](#check-that-it-runs).
For a manual installation on the running kernel, run

```bash
bash lab/tester-build.sh
bash lab/tester-build.sh install
```

The first command builds the patched driver for the running kernel. The second asks for sudo and updates the boot
image. Reboot into that kernel. If Secure Boot rejects the module, follow your distribution's module-signing procedure.

## Check that it runs

```bash
cat /sys/module/nouveau/parameters/lab_gov
sudo journalctl -k -b --no-pager | grep -E 'LAB build|LAB GF116 DDR3|LAB GF119 DDR3|LAB gen:|LAB g5:|LAB hub/mem:' | tail -30
```

`LAB build` identifies the loaded tester build. A governor setting of `2` enables automatic core clock changes
where supported. The DDR3 and GDDR5 startup messages say whether the generator recognises your hardware.
Recognition alone tells you only that scripts can be built.

## Choose a memory test

Both generators start in comparison mode. The driver may replay a known recording or
leave memory at boot clock. Enable execution only for a recognized layout.
A prior recording is optional.

| Board | Next step |
|---|---|
| GF108 DDR3 | [Enable generated DDR3 switches](TESTING-memory-ddr3.md#use-the-generator-with-the-automatic-governor) |
| GF116 DDR3, three partitions | [Manual checks, then automatic control](TESTING-memory-ddr3.md#first-gf116-ddr3-run) |
| GF119 DDR3, one controller | [Check the layout and boot options](TESTING-memory-ddr3.md#first-gf119-run) |
| GDDR5 | [Check the boot log](TESTING-memory-gddr5.md#first-run-on-any-fermi-gddr5-card), then [enable generated switches](TESTING-memory-gddr5.md#use-the-generator-with-the-automatic-governor) |

If recognition fails, a transition fails or the log reports
`LAB hub/mem: ... outside the designed range`, stop the workload and [send the log](#what-to-send).
A fast hub with slow memory has stalled a GTX 560 Ti.

## Check the clocks

While using the NVIDIA GPU and again after returning to idle, run
`sudo sh -c 'cat /sys/kernel/debug/dri/*/pstate'` and compare the core and memory MHz on the current `AC:` line.

<details>
<summary>How to read the transition messages</summary>


| Journal entry | What happened |
|---|---|
| `LAB gov: ->` with `ret 0` | The automatic governor requested a level change successfully |
| `LAB replay` with `память теперь` | A recorded script switched memory. The number is the resulting MHz |
| `LAB gen built` with `memory at the target` | A generated DDR3 script reached its target clock |
| `LAB g5 auto` with `memory now` | A generated GDDR5 step completed |
| Generator detected, zero completed steps | Report the boot log even if the memory clock stayed fixed |

</details>

## Optional full cycle

<details>
<summary>Manual levels, 50 cycles and an automatic load test</summary>

If you want to test the full sequence, first enable the memory path for your board as described
above. Run `bash lab/tester-check.sh` from the checkout in a desktop terminal. The test needs
Python 3, sudo, journalctl, coreutils and glxgears. Save your work. The script exercises all
levels, runs 50 high/low cycles, then checks rendering, an automatic rise under load and a
return to idle. Add `sleep` only if you also want to test system suspend and resume.

| Result | Governor after the test |
|---|---|
| PASS | Automatic core and memory control stays on for this boot (`lab_gov=2`). |
| FAIL | The script attempts to disable the governor (`lab_gov=0`). Check the final value and return to the stock boot entry. |
| INCOMPLETE | A skipped load, missing evidence or an interruption restores the initial governor setting. |

A full pass requires matching core and memory clocks and successful memory and governor
messages from the load and idle phases. A diagnostic run with core or memory switching
disabled restores the original governor setting. The script never enables a different
memory path. It prints boot options for the tested mode on PASS and leaves the bootloader
untouched. To keep testing after a reboot, use those options with the same lab build and
keep a stock boot entry available. After a lockup, `bash lab/tester-check.sh after-hang`
collects the previous boot journal without switching clocks.

</details>

## What to send

On GDDR5, run `bash lab/tester-gddr5-report.sh` and attach the archive it prints. For DDR3 or unknown memory, save the
Nouveau kernel messages:

```bash
sudo journalctl -k -b --no-pager | grep -i nouveau > nouveau-log.txt
```

After a freeze and reboot, use `bash lab/tester-gddr5-report.sh after-hang` or change `-b` to `-b -1` to collect
the previous boot if the journal retained it. Review the file, then attach it to your existing issue or
[open a test report](https://github.com/xnderv/nouveau-fix/issues/new?template=hardware-report.md). Include the
board model, kernel, monitor connection, what you ran, roughly how long, and whether you saw any artifacts or freezes.
If everything worked, say so.

## Remove the tester build

For a manual install, run `bash lab/tester-build.sh remove` and reboot.
For DKMS, [remove the registration and refresh the boot images](DKMS.md#remove-or-update).
If you cannot reach the desktop, see [boot recovery](boot-recovery.md).

## Share card data

To help without installing anything, run `bash tools/card-report.sh` from the checkout.
It requests sudo to read the VBIOS. Only the summary belongs in a
[Card data issue](https://github.com/xnderv/nouveau-fix/issues/new?template=card-data.yml).
If you consent to saving the archive, send it privately to **xnderv@yandex.com**.
Do not post VBIOS images or raw traces on GitHub.

[Recording the NVIDIA driver](RECORDING.md) is optional. It is most useful on GF100
and on boards with an unrecognized memory layout.

## Memory on a board that is recorded but not yet run

<details>
<summary>Optional replay of an existing recording for your exact board</summary>

Confirm that the build contains a recording for your exact board. Check its issue first.
The [Palit GTX 550 Ti](https://github.com/xnderv/nouveau-fix/issues/7) has faulted on this path.
Only for a requested replay test, enable the recorded path temporarily after boot.

```
echo 1 | sudo tee /sys/module/nouveau/parameters/lab_mem_new
```

The next level change uses the nearest available recorded memory level.
The journal shows `LAB replay` and `память теперь N МГц` (memory now at N MHz).
Keep the option temporary. Send the session log even if the clock stays fixed.

</details>
