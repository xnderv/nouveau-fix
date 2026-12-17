# Automatic reclocking on NVIDIA Fermi

17 December 2026 · [Board results](../README.md#tested-cards) · [Test instructions](TESTING-core.md) · [Report a board](https://github.com/xnderv/nouveau-fix/issues/new?template=hardware-report.md)

On tested boards, Nouveau with these patches raises core and memory clocks under load and
lowers them at idle. The PMU samples graphics/copy and video activity. The kernel governor uses the
higher load to select a performance level. The driver programs the associated clocks and voltage and builds the
memory script from the VBIOS and live registers. The PMU executes the time-critical memory
sequence. A single level request can require several steps.

Eight configurations have executed generated scripts on hardware across GF104, GF106, GF108,
GF114 and GF116, including the mobile GF116M. The count includes manual and diagnostic runs.
It excludes replay-only results, NVIDIA recordings, VBIOS checks and core-only tests.
A test covers the reported board, build, display setup and transitions.

## What upstream already provides

Source review of [drm-misc-next at 3e35b724b6b3](https://gitlab.freedesktop.org/drm/misc/kernel/-/commit/3e35b724b6b352cc8c251014306ed73a968f38f4), 16 December 2026.
The table covers discrete GPUs. Hardware results on this page are for Fermi.

| Capability | Stock Fermi | Stock Kepler | Stock Maxwell GM107 / GM108 | Fermi with these patches |
|---|---|---|---|---|
| Request a performance level | Disabled in the GF100 clock constructor | Manual pstate | Manual pstate | Manual and load-driven |
| Clock and voltage changes | Parts of the implementation exist behind the disabled path | GK104 clock path and board voltage control | Same clock path, board-dependent voltage control | Core and hub clock routing, PLLs, dividers and voltage selection |
| Change dedicated memory clocks | No enabled end-to-end pstate path | DDR3 and GDDR5 via GK104 RAM code | GM107 RAM code reuses GK104 calculation and programming | Opt-in DDR3 and GDDR5 generators on supported layouts |
| Select levels from measured workload | No | No discrete load governor found | No discrete load governor found | PMU samples the workload, kernel selects the level |

The [device table](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/engine/device/base.c#L1534) connects each chip to the relevant subdevices.
Compare the [GF100](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/clk/gf100.c#L480) and [GK104](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/clk/gk104.c#L516)
clock constructors, [GK104 memory programming](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/fb/ramgk104.c#L1093) and
[GM107 reuse](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/fb/ramgm107.c#L42). Actual transitions depend on board tables and hardware.

The [common clock code](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/clk/base.c#L481) accepts an `auto` setting and separate AC and
battery preferences. It initializes the automatic target to the highest level. A workload governor
must update that target. The caller of `nvkm_clk_astate()` in this tree is
[GK20A on Tegra K1](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/pmu/gk20a.c#L55), which [samples utilization](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/pmu/gk20a.c#L135).
That integrated GPU uses system memory. A discrete board also needs a safe VRAM transition.

On Fermi the tester build defaults to `lab_gov=2` for the core. Both memory generators default to
comparison mode. To run generated transitions follow the board-specific
[DDR3](TESTING-memory-ddr3.md) or [GDDR5](TESTING-memory-gddr5.md) instructions.
The execution settings are `lab_mem_gen=1` for DDR3 and `lab_mem_g5=4` for GDDR5.
No prior proprietary-driver recording from the board is required to run a supported generator.

The three implementation patches cover [clock and voltage control](../lab/0002-LAB-fermi-reclock-instrumented-v7.3.patch),
[PMU sampling and the kernel governor](../patches/0004-LAB-pmu-perf-load.patch) and
[memory reclocking](../lab/0007-LAB-fermi-memory-reclock.patch). They include instrumentation
for hardware experiments. The [research notes](provenance.md) describe the sources of the register rules.

## Recent hardware results

### GeForce GT 555M

Dell XPS L702X, GF116M, 3 GiB DDR3, three active partitions. The
[initial public report](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7673097352)
covered a different build. Two subsequent logs supplied privately cover
[d084647](https://github.com/xnderv/nouveau-fix/commit/d084647) on Fedora, kernel 7.3.8, on AC power.
Both runs share one boot. The second log includes the first, so only new events count.

| Check | First run | Second run |
|---|---|---|
| Initial core / memory, MHz | 202 / 324 | 50 / 135 |
| Manual requests | 07 → 0f → 07 → 03 → 0f → 07 → 03 | Same seven requests |
| Under load, then idle | 03 → 0f → 07 → 03 | 03 → 0f → 07 → 03 |
| Memory readbacks matching target | 10/10 | 10/10 |

Core / memory pairs in MHz were 50 / 135, 202 / 324 and 590 / 902. The high memory PLL
produced 902045 kHz for a nominal 900 MHz level. The direct rise and stepped return describe
the policy tested here. Other policies and starting states can produce different sequences.

The earlier helper ended at the lowest level with the governor disabled. KDE responsiveness
during extended automatic use remains to be checked. [Updated helpers](https://github.com/xnderv/nouveau-fix/commit/3404e04)
leave automatic control on for this boot after a full pass. [Three-partition coverage](gf116-ddr3-generator.md)

### GeForce GT 730

Two GF108 boards with 4 GiB DDR3 have different memory level tables.
On the three-level board, the [WR=11 build](https://github.com/xnderv/nouveau-fix/commit/8c2caed)
ran 18 generated switches with matching readbacks in a privately supplied kernel log.
Four ended at 135 MHz, eight at 324 MHz and six at 499.5 MHz. Generated execution was enabled
during the session. This run leaves startup behavior and an earlier black screen unresolved.
On the [two-level board](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7253504533)
memory stayed at boot clock during the reported test.

### GeForce GTX 550 Ti

The Palit GF116 previously stalled on the first 324 → 135 MHz descent. A diagnostic build
[completed 15 switches](https://github.com/xnderv/nouveau-fix/issues/7#issuecomment-7778586332)
including six such descents. The [general MR0 fix](gddr5-mr0.md) reproduced the diagnostic
build's 205 script words for that first descent offline. A hardware run of the general fix
is still useful. The tester also [saw the terrain artifact on stock Nouveau](https://github.com/xnderv/nouveau-fix/issues/7#issuecomment-7792207213).

## Offline checks

Run these from the repository root. The programs compare the C generators to bundled cases.
They do not change GPU clocks.

```bash
bash lab/memgen-ddr3-ctest.sh
bash lab/memgen-gddr5-ctest.sh
```

- **DDR3** — The GF108 set covers 42 distinct scripts from six captures. All 42 match NVIDIA
  after allowing for PLL status bits in five. The five distinct GF116 cases match the PMU
  buffers and host memory blocks. The [GF119 study](gf119-ddr3-generator.md) separately covers
  22 of 22 runtime transitions and four of five initial scripts.
- **GDDR5** — The C implementation matches the project reference in 229 cases from 26 boards.
  Of 135 NVIDIA 390 scripts, 127 match word for word, three differ only in PLL readback bits
  and five have structural differences. The other 94 use an older command ordering.
  See [MR0 evidence and limits](gddr5-mr0.md).

## Where more evidence would help

- **Board owners** — GF100 and GF110 hardware results, another three-partition DDR3 board,
  [GF119 with one controller](TESTING-memory-ddr3.md#first-gf119-run) and longer automatic
  runs on GF104 would extend coverage. A successful run with a log is useful.
- **Developers** — We would welcome review of PMU load accounting, clock readback and the
  [transition error path](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/clk/base.c#L289), especially what to report when a memory
  command has been submitted but completion is unknown.
- **Reporting** — Include the chip, memory type, driver revision, display setup, clocks at
  idle and under load, and the return to idle. The [tester guide](TESTING-core.md) explains
  how to collect evidence and recover. Start with one display and keep a stock boot option.
  A fast hub with slow memory [has stalled a GPU](2026-12-07/hubmem-control.md), and
  [dual-display glitches](2026-11-26/two-monitors.md) remain open.
