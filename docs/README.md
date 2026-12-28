# Reviewing the Fermi patches

[Board results](fermi-results.md) · [Upstream status](upstream/README.md) · [Tester guide](TESTING-core.md)

## Run the generators without a GPU

From the repository root on Linux, with Bash, GCC, GNU core utilities, sed and gzip,
run the two checks below. Setting `SRC` to the checkout selects the bundled code
even if you have a local Nouveau build. No kernel build, root access or private traces are required.

```bash
SRC="$PWD" bash lab/memgen-ddr3-ctest.sh
SRC="$PWD" bash lab/memgen-gddr5-ctest.sh
```

Look for **42/42** GF108 and **5/5** GF116 DDR3 cases. For GDDR5, **229/229**
is agreement with our model. Against the 135 newer NVIDIA scripts, 127 match
exactly. [What differs and why it matters](fermi-results.md#offline-checks)

## Inspect a GF114 partition change

If the GPU driver cannot start, see [VRAM Recovery](../vram-recovery/)
for a firmware console boot and our live partition change before driver probe.
The [GF114 build and run guide](../vram-recovery/lab/) covers both kernel
modules, the launcher and an offline test in QEMU.

[One board with VRAM errors](gf114-recovery.md) ran the desktop on three of four
partitions. Check the recorded transitions, including the two failed attempts, with
`python3 -I tools/check-gf114-partitions.py`. This reads only the bundled data.

## Check patch compatibility

[GitHub Actions](../.github/workflows/patches.yml) checks the series on pushes to main,
pull requests and daily against Linux LTS, stable, mainline and three reference releases.
It applies the packaged patches and rejects fuzz. Compilation and hardware tests are separate.
Run `bash lab/check-tester-patches.sh stable` or pass a local Linux source directory instead.
The check works on a temporary copy.

## Follow one transition

The power management unit (PMU) samples graphics, copy and video activity. The kernel selects a performance
level. A request can take several memory steps. The PMU executes each time-critical script.

| Start here | What to inspect in the patched Nouveau tree |
|---|---|
| [0004 · Load and policy](../patches/0004-LAB-pmu-perf-load.patch) | `lab_gov_step()` in `nvkm/subdev/pmu/gf100.c` chooses a target and calls `nvkm_clk_ustate()`. |
| [0002 · Clocks and voltage](../lab/0002-LAB-fermi-reclock-instrumented-v7.3.patch) | `nvkm_pstate_prog()` in `nvkm/subdev/clk/base.c` coordinates the transition. Check `lab_pstate_finish()` for error reporting. |
| [0007 · Memory](../lab/0007-LAB-fermi-memory-reclock.patch) | In `nvkm/subdev/fb/ramgf100.c`, start with `lab_gen_calc()` for DDR3 or `lab_g5_auto_calc()` for GDDR5. Both reach `lab_replay_prog()`. |

<details>
<summary>Read the patched C files alongside a Linux checkout</summary>

Run from this repository. Set `linux` to your kernel source tree. Only the temporary copy changes.

```bash
linux=/path/to/linux
review=$(mktemp -d)
cp -R "$linux/drivers/gpu/drm/nouveau" "$review/nouveau" &&
  bash lab/apply-tester-series.sh "$review/nouveau" "$review/logs" "$PWD" &&
  echo "$review"
```

The [builder](../lab/apply-tester-series.sh) checks five independent fixes, then applies
0002, 0004 and 0007. It selects a clock patch matching the kernel. The table links to the
7.3 variant. [Compare stock Fermi, Kepler and Maxwell](fermi-results.md#what-upstream-already-provides).

</details>

## Where review would help

- **Display timing.** On a GF108 with two displays, memory transitions sometimes caused
  flicker and underflow flags. Which FIFO thresholds or timing constraints should we check?
  [Measurements](2026-11-26/two-monitors.md)
- **Partial transitions.** How should Nouveau report a PMU request whose completion
  is unknown? [MEMX patches](upstream/README.md)
- **GF100.** Five newer scripts differ in structure. A trace paired with the board’s
  VBIOS would help explain the extra writes to `0x10f870`. [Comparison](fermi-results.md#offline-checks)

[Open a technical discussion](https://github.com/xnderv/nouveau-fix/issues/new) with a function,
board or trace example. Independent implementations and review are welcome.

## Development method

Alex defines the questions, chooses experiments and evaluates the results with testers.
Claude and Codex generated **100% of the new reclocking code** and help analyze
traces, write tests and debug failures. Review of the implementation by kernel developers
is still needed.

We infer register behavior from `mmiotrace` captures, VBIOS tables, hardware experiments
and open sources. We compare generated commands with recordings, then check clock
readbacks and visible behavior on individual boards. A separate [clock routing study](2026-11-21/vbios-hit.md) covers 473 Fermi VBIOS images. Raw images stay private.

Early work used Twilight0’s notes and decoder. Some of that project’s findings came from disassembly.
We stopped using that material in October and removed unverified changes. Our current
method excludes findings derived from disassembly or decompilation of proprietary drivers.

[Source policy and history](provenance.md) · [Register map](model/registers.tsv) · [Clock model](model/README.md) · [Experiment log](tests.md) · [Deviations](deviations.md)

The dated research notes are in Russian.
