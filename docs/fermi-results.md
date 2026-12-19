# Fermi reclocking results

17 December 2026 · [Test a card](TESTING-core.md) · [Run the offline checks](README.md#run-the-generators-without-a-gpu) · [Compare upstream](#what-upstream-already-provides)

## Generated memory transitions

The driver generated and executed memory scripts on **eight board configurations**.
Each row covers the listed build and test. A clock readback alone cannot establish
display stability or long-term reliability.

| Board | GPU and memory | Mode | Observed on hardware |
|---|---|---|---|
| Gigabyte GTX 560 Ti | GF114 GDDR5 | Automatic | [940 switches overnight, then 42 with HDMI active](https://github.com/xnderv/nouveau-fix/blob/a12456752a2d8bf97ee708aed5b50d795565692a/docs/tests.md?plain=1#L62-L63) |
| Gigabyte GTS 450 | GF106 GDDR5 | Automatic, 07 and 0f | [103 rises and 103 returns](https://github.com/xnderv/nouveau-fix/issues/1#issuecomment-7671292049) between 324 and 1804 MHz in 3 h 52 min |
| Quadro 3000M, HP EliteBook 8760w | GF104 GDDR5, 2 GiB | Manual | [15 steps](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7646425833) from 135 to 1247.4 MHz and back |
| Palit GTX 550 Ti | GF116 GDDR5 | Automatic, diagnostic build | [15 switches](#geforce-gtx-550-ti) including six descents to 135 MHz |
| HP Quadro 600 | GF108 DDR3 | Manual and automatic | [507 switches](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7199218693) across three levels, including reload and suspend tests |
| Medion GT 630M | GF108 DDR3 | Manual and automatic | [Direct switches, suspend/resume and module reload](https://github.com/xnderv/nouveau-fix/issues/6#issuecomment-7755144364) |
| GT 730, three levels | GF108 DDR3, 4 GiB | Automatic, enabled at runtime | [18 matching readbacks](#geforce-gt-730) at 135, 324 and 499.5 MHz |
| GT 555M, Dell XPS L702X | GF116M DDR3, 3 GiB | Manual and automatic | [20 matching readbacks](#geforce-gt-555m) on one boot, three partitions |

<details>
<summary>Other reports · core only, recorded scripts or pending tests</summary>

Replay runs a previously recorded script. These boards are outside the count above.

| Board | What we know |
|---|---|
| ASUS GT 630, GF108 DDR3 | Core changes and 71 replay switches in three hours. [Two displays can glitch](2026-11-26/two-monitors.md). |
| GT 730, GF108 DDR3, two levels | [Core changed](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7253504533). Memory stayed at boot clock. |
| NVS 315, GF119 | Core changed. Memory untested. |
| ASUS K53SD GeForce 610M, GF119 DDR3 | [Three core round trips](https://github.com/xnderv/nouveau-fix/issues/5#issuecomment-7690530821) between 270 and 850 MHz with memory at 405 MHz. Earlier GPU loss remains unexplained. |
| Dell NVS 5200M, GF108 GDDR5 | NVIDIA recording available. Nouveau run pending. |

</details>

## Offline checks

The [bundled tests](README.md#run-the-generators-without-a-gpu) compare the C generators
with data used during development. These are regression checks. They cannot verify
physical PLL lock, display behavior or governor decisions.

| Comparison | Result |
|---|---|
| GF108 DDR3 vs six NVIDIA captures | 37 of 42 distinct scripts match exactly. Five more match after masking PLL status. |
| [GF116 DDR3](gf116-ddr3-generator.md) vs one capture | 5/5 distinct cases match the PMU buffers and host memory writes. |
| GDDR5 vs our reference model | 229/229 cases across 26 board configurations. |
| GDDR5 vs 135 newer NVIDIA scripts | 127 exact, three PLL status differences, five structural differences on GF100. |
| GDDR5 vs 94 older scripts | Different write order. None match word for word. |

The [GF119 DDR3 study](gf119-ddr3-generator.md) covers six recordings. After adapting display commands
to Nouveau, 25 of 30 scripts match, including all three from the
[GeForce 410M](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7845084873).
Four older rises lack the early tRFC write and one initial script repeats a divider write.
The 410M still needs a hardware test.

On older GDDR5 scripts the
[Python model](../lab/memgen-gddr5.py) matched observable final register values in 92/94 cases.
Both remaining cases were GF100. Script format alone cannot identify an exact driver version.

## Recent hardware results

### Quadro 600

In one [glmark2 comparison](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7170675720),
the score went from 749 at boot clocks to 754 with just the core raised and 1498 with
both clocks raised. This test used replay. The [later generator test](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7199218693)
found similar performance for generated and recorded scripts, with lower absolute scores.

### GeForce GT 555M

On Fedora with kernel 7.3.8, AC power, [build d084647](https://github.com/xnderv/nouveau-fix/commit/d084647),
two logs from one boot showed the same response to load. We counted overlapping events once.
The [earlier report](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7673097352) used another build.

| Phase | Level | Core / memory, MHz |
|---|---|---|
| Idle | 03 | 50 / 135 |
| Under load | 0f | 590 / 902 |
| Returning to idle | 07 | 202 / 324 |
| Idle again | 03 | 50 / 135 |

Each run included seven manual requests and three automatic transitions.
All ten memory readbacks matched in each run. The nominal 900 MHz setting produced 902.045 MHz. Longer desktop use with the [updated helper](https://github.com/xnderv/nouveau-fix/commit/3404e04) remains to be checked.

### GeForce GT 730

The [WR=11 build](https://github.com/xnderv/nouveau-fix/commit/8c2caed) reached 135 MHz four times,
324 MHz eight times and 499.5 MHz six times on the three-level board.
The tester enabled generation during the session. Startup and an earlier black screen remain unresolved.

### GeForce GTX 550 Ti

The [diagnostic build](https://github.com/xnderv/nouveau-fix/issues/7#issuecomment-7778586332)
completed the previously failing 324 → 135 MHz descent. Offline, the [general MR0 fix](gddr5-mr0.md)
reproduced all 205 words of that first descent. A hardware run of the general fix is still useful.
The tester also [saw the terrain artifact on stock Nouveau](https://github.com/xnderv/nouveau-fix/issues/7#issuecomment-7792207213).

## What upstream already provides

Source review of [drm-misc-next at 3e35b724b6b3](https://gitlab.freedesktop.org/drm/misc/kernel/-/commit/3e35b724b6b352cc8c251014306ed73a968f38f4), 16 December 2026.
The table covers discrete GPUs. Hardware results on this page are for Fermi.

| Capability | Stock Fermi | Stock Kepler | Stock Maxwell GM107 / GM108 | Fermi with these patches |
|---|---|---|---|---|
| Request a performance level | Disabled in the GF100 clock constructor | Manual pstate | Manual pstate | Manual and load-driven |
| Clock and voltage changes | Parts of the implementation exist behind the disabled path | GK104 clock path and board voltage control | Same clock path, board-dependent voltage control | Core and hub clock routing, PLLs, dividers and voltage selection |
| Change dedicated memory clocks | No enabled end-to-end pstate path | DDR3 and GDDR5 via GK104 RAM code | GM107 RAM code reuses GK104 calculation and programming | Opt-in DDR3 and GDDR5 generators on supported layouts |
| Select levels from measured workload | No | No discrete load governor found | No discrete load governor found | PMU samples the workload, kernel selects the level |

<details>
<summary>Kernel source references</summary>

The [device table](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/engine/device/base.c#L1534) connects each chip to the relevant subdevices.
Compare the [GF100](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/clk/gf100.c#L480) and [GK104](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/clk/gk104.c#L516)
clock constructors, [GK104 memory programming](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/fb/ramgk104.c#L1093) and
[GM107 reuse](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/fb/ramgm107.c#L42). Actual transitions depend on board tables and hardware.

The [common clock code](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/clk/base.c#L481) accepts an `auto` setting and separate AC and
battery preferences. It initializes the automatic target to the highest level. A workload governor
must update that target. The caller of `nvkm_clk_astate()` in this tree is
[GK20A on Tegra K1](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/pmu/gk20a.c#L55), which [samples utilization](https://gitlab.freedesktop.org/drm/misc/kernel/-/blob/3e35b724b6b352cc8c251014306ed73a968f38f4/drivers/gpu/drm/nouveau/nvkm/subdev/pmu/gk20a.c#L135).
That integrated GPU uses system memory. A discrete board also needs a safe VRAM transition.

</details>

## Where more evidence would help

- **Hardware** · GF100, GF110, another three-partition DDR3 board, [single-controller GF119](TESTING-memory-ddr3.md#first-gf119-run)
  and longer automatic use on GF104. GF117 lacks an automatic governor because Nouveau does not start its PMU in this build.
- **Displays** · On a GF108 with two monitors, changing memory clocks could produce flicker.
  The role of display watermarks remains open. [Measurements](2026-11-26/two-monitors.md)
- **Clock coordination** · A fast hub with slow memory [has stalled a GTX 560 Ti](2026-12-07/hubmem-control.md).

[Send a test report](TESTING-core.md#what-to-send) · [Questions for reviewers](README.md#where-review-would-help)
