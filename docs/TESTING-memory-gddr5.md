# Test GDDR5 memory reclocking on Fermi

This round adds a GDDR5 generator to the usual nouveau-fix tester build. On our GTX 560 Ti (GF114), it executed 940 transitions overnight and 42 more with HDMI active. On your card the first run collects evidence in comparison mode. Use a single monitor. Save open work before testing clock changes.

## Install

Use a terminal on the machine with the NVIDIA card. You need git, make, gcc, patch, module tools, pciutils, systemd-journald and headers for the running kernel. For distro-specific details see the [core tester guide](TESTING-core.md).

```bash
git clone https://github.com/xnderv/nouveau-fix.git
cd nouveau-fix
bash tools/card-report.sh
bash lab/tester-build.sh
bash lab/tester-build.sh install
```

For an existing checkout, update its main branch with `git pull --ff-only` before building. The build selects the kernel-specific patches and applies the DDR3 and GDDR5 memory patch `lab/0007-LAB-fermi-memory-reclock.patch`. Installation requests sudo and updates the boot image. Reboot into the same kernel. If Secure Boot rejects the module, follow your distribution's module-signing procedure. The stock module remains available for rollback.

## First run on any Fermi GDDR5 card

```bash
cat /sys/module/nouveau/parameters/lab_mem_g5
sudo journalctl -k -b --no-pager | grep -F 'LAB g5:' | head
```

Expect **2** and a line identifying the VBIOS memory levels, or a reason the generator does not apply. If the parameter is missing, check which kernel and module booted. Keep the default for this run. Open a graphical workload on the NVIDIA GPU for about a minute, then close it and leave the machine idle for a minute. Collect the result:

```bash
bash lab/tester-gddr5-report.sh
```

Attach the printed archive to your issue. Include the card model, monitor connection, workload and any visible glitch. The archive contains the nouveau kernel messages and a short summary. Review it before posting. Keep any VBIOS image from the separate card-report tool private.

**Reading the result.** A positive “Recorded steps compared” count means the driver built candidate scripts while the recorded path switched memory. “Generated steps completed” should be zero on a fresh boot in mode 2. A board without a recorded path can report its VBIOS levels with zero comparisons. A board with a recorded path that has never been exercised may also keep memory at its boot clock. Send that report as it stands. For a first run of a recorded path see the [core guide](TESTING-core.md#memory-on-a-board-that-is-recorded-but-not-yet-run).

## Use the generator with the automatic governor

If the boot log says GDDR5 scripts can be built, you can enable generated memory switches for ordinary use.
Mode 4 takes its targets from your VBIOS. It also works on a new board with zero recorded comparisons.
The GTX 560 Ti in the hardware table has run generated switches. Include any previous failed transition
on your board in your report.

Save open work. After boot, check that the core governor is set to `2`, then enable GDDR5 execution for this boot:

```bash
cat /sys/module/nouveau/parameters/lab_gov
echo 4 | sudo tee /sys/module/nouveau/parameters/lab_mem_g5
```

Run your usual game or application and spend some time at idle. Let the governor select the levels. Collect
`bash lab/tester-gddr5-report.sh` when you finish. “Generated steps completed” counts actual memory switches.
A refused generated step is logged as a transition error. To return to comparison mode, reboot or write `2` to `lab_mem_g5`.

## Optional scripted execution test on a board with working recorded transitions

Start after comparison mode has produced steps and the recorded path has worked on this board. Use one nouveau GPU for this experiment and keep a way to reboot. The following test runs generated scripts on hardware. A bad transition can cause artifacts or a freeze. Run it from the checkout with mode 2 as the starting value.

```bash
bash lab/g5auto.sh
bash lab/tester-gddr5-report.sh
```

The first command pauses the governor, selects mode 4, requests levels from the card's pstate list and saves the results under `results/g5auto-*/`. It restores the memory mode at the end. On a detected failure it leaves the governor disabled. Send the archive and the run's `summary.txt` together. Check the completed and refused counts, requested and measured clocks, and whether the picture stayed normal. The full journal includes the reason for a refused step. Keep mode 4 temporary.

## Recovery and removal

After a hang, reboot and run `bash lab/tester-gddr5-report.sh after-hang` to capture the previous kernel journal if retained. Report the last visible action. To return to your distribution's driver for this kernel:

```bash
bash lab/tester-build.sh remove
```

Reboot. For a machine that cannot reach the desktop, see [boot recovery](boot-recovery.md).
