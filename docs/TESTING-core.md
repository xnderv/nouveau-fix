# Try Nouveau reclocking on your Fermi card

This is a patched Nouveau kernel module. Use a single monitor, save your work and have a way to reboot.
One ordinary session with your usual game or application and one kernel log are enough for a hardware report.

## Before you start

You need Git, make, GCC, patch, pciutils, module tools, a kernel journal and headers for the kernel you are running.
On Debian or Ubuntu the headers package is `linux-headers-$(uname -r)`. The tester patches have been checked on
Linux 6.12, 7.0, 7.2 and 7.3. If you have an older tester build, review any custom Nouveau options you added for
that build before starting. They override the defaults.

## Build and install

```bash
git clone https://github.com/xnderv/nouveau-fix.git
cd nouveau-fix
bash tools/card-report.sh
```

For an existing checkout, run `git pull --ff-only` in it first. Check the chip in the card report against the
[hardware table](../README.md#tested-cards). Some GeForce models, including the GT 730, also shipped with other
GPU architectures. Keep the card-report archive containing your VBIOS private.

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

**Choose the test for your board.** The same installer includes both generators.

- **The driver recognises your DDR3 or GDDR5 configuration.** To run generated memory switches,
  GF116 DDR3 owners can use the [three-partition test](TESTING-memory-ddr3.md#first-gf116-ddr3-run).
  GF119 owners can use the [single-controller DDR3 instructions](TESTING-memory-ddr3.md#first-gf119-run). For other boards,
  follow the [DDR3 instructions](TESTING-memory-ddr3.md) or [GDDR5 instructions](TESTING-memory-gddr5.md).
  The explicit execution mode works from the card's VBIOS and registers, including on boards without a recording.
  For everyday tests leave the governor in automatic mode, run your usual applications and let the card return to idle.
  The GF116 helper starts in manual mode and enables the governor after the manual checks pass.
- **Unknown memory configuration or a failed transition.** Send the boot log and the transition messages. A fast hub with slow memory has stalled our GTX 560 Ti. If the journal reports
  `LAB hub/mem: ... outside the designed range`, end the workload and collect the log. On a board with a known
  failed transition, include its issue number in your report.

**Check what actually changed.** While using the NVIDIA GPU and again after returning to idle, run
`sudo sh -c 'cat /sys/kernel/debug/dri/*/pstate'` and compare the core and memory MHz on the current `AC:` line.
The journal records the path used for each transition:

| Journal entry | What happened |
|---|---|
| `LAB gov: ->` with `ret 0` | The automatic governor requested a level change successfully |
| `LAB replay` with `память теперь` | A recorded script switched memory. The number is the resulting MHz |
| `LAB gen built` with `memory at the target` | A generated DDR3 script reached its target clock |
| `LAB g5 auto` with `memory now` | A generated GDDR5 step completed |
| Generator detected, zero completed steps | Report the boot log even if the memory clock stayed fixed |

## Optional full cycle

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

Run `bash lab/tester-build.sh remove` from the checkout and reboot. If you cannot reach the desktop, see
[boot recovery](boot-recovery.md).

## Memory on a board that is recorded but not yet run
For a board with a recording awaiting its first live test, the build knows the memory scripts NVIDIA's
driver uses on your board, and keeps them off until you ask. Confirm that the recording is for your exact board and read its issue for known problems. For example, the Palit GTX 550 Ti has already faulted on this path ([report](https://github.com/xnderv/nouveau-fix/issues/7)). For a first replay test on a board awaiting one, enable it temporarily after boot:
```
echo 1 | sudo tee /sys/module/nouveau/parameters/lab_mem_new
```
From the next level change the memory clock follows the level (the kernel log shows `LAB replay ...: выполнен`, and
`память теперь N МГц` is the memory clock after the step). A level the recording does not contain keeps the memory at the
nearest recorded one. **This is a first run on your board:** a wrong step can corrupt the picture or freeze the machine.
Save your work, keep a second way in (SSH) or be ready to press Reset, and see [boot-recovery.md](boot-recovery.md). Do
not put the switch into `/etc/modprobe.d` until a session has gone well. Send the kernel log as above.
