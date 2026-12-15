# Full reclocking for NVIDIA Fermi on Linux

Is your GeForce or Quadro stuck at boot clocks with Nouveau? Low GPU and memory clocks can mean low FPS in games.
This experimental Nouveau driver adjusts core and memory clocks with GPU load on supported boards. It generates
DDR3 and GDDR5 memory-switching scripts using the card's own VBIOS and register state.

Both generators have run on real hardware. We need testers with more Fermi cards. Try the build with your usual games
and applications and send us a kernel log. A clean run helps us confirm another board.

**[Try it on your card](docs/TESTING-core.md)** · **[See tested cards](#tested-cards)** · **[Report your result](https://github.com/xnderv/nouveau-fix/issues/new?template=hardware-report.md)**

## Tested cards

Results as of 15 December 2026. **Generated** means the driver built and ran the memory script on the card.
**Replay** means the driver changed the memory clock using a script previously recorded on that board.

| Card | Chip and memory | Core reclocking | Memory reclocking |
|---|---|---|---|
| GeForce GTX 560 Ti (Gigabyte) | GF114, GDDR5 | Automatic under load | Generated. 940 switches overnight and 42 more with HDMI active |
| Quadro 600 (HP) | GF108, DDR3 | Automatic under load | Generated. 507 switches across all three levels, including module reload and suspend/resume |
| GeForce GT 630M (Medion laptop) | GF108, DDR3 | Working | Generated. Direct transitions, module reload at the top level and suspend/resume passed. [Tester report](https://github.com/xnderv/nouveau-fix/issues/6#issuecomment-7268728130) |
| GeForce GTS 450 (Gigabyte) | GF106, GDDR5 | Automatic under load (07/0f) | Generated. 103 switches from 324 to 1804 MHz and 103 returns in 3 h 52 min under X11 at 1080p. An earlier replay test covered three levels. [Tester report](https://github.com/xnderv/nouveau-fix/issues/1#issuecomment-7671292049) |
| GeForce GT 630 (ASUS) | GF108, DDR3 | Working | Replay. 71 switches in three hours of use and games. A display glitch remains with two monitors |
| GeForce GT 730 4 GB | GF108, DDR3 | Working | Driver identified the two memory levels. Memory stayed at boot clock in the reported run. [Tester report](https://github.com/xnderv/nouveau-fix/issues/4#issuecomment-7253504533) |
| NVS 315 | GF119 | Working | Untested |
| GeForce 610M (ASUS K53SD) | GF119, DDR3 | Some transitions failed and the GPU temporarily disappeared from the bus | Stayed at 405 MHz in the previous build. The new single-controller generator is available for testing. [Tester report](https://github.com/xnderv/nouveau-fix/issues/5) |
| NVS 5200M (Dell) | GF108, GDDR5 | Awaiting a run | Recording available |
| GeForce GT 555M (Dell XPS L702X) | GF116M, DDR3 | Core-only cycle passed at 50, 202 and 590 MHz | Three-partition generator matched all 18 NVIDIA scripts offline. First live memory test pending. [Test instructions](docs/TESTING-memory-ddr3.md#first-gf116-ddr3-run) |
| GeForce GTX 550 Ti (Palit) | GF116, GDDR5 | Five clean transitions in a core-only run | GPU fault after a replayed switch from 324 to 2052 MHz. Generated execution unverified. [Tester report](https://github.com/xnderv/nouveau-fix/issues/7) |

We also need reports for GF100, GF104 and GF110. GF117 lacks an automatic governor in this build because Nouveau
does not run its power-management controller.

## Try it

Follow the **[tester guide](docs/TESTING-core.md)** to identify your card, build and install the module for your running
kernel, check which clocks changed, collect a log or return to your distribution's driver. Use a single monitor.
The default build compares generated scripts where a recorded transition is available. Memory can stay at boot
clock on a new board. The guide explains when to enable generated execution for everyday use.

## Status (15 Dec 2026)

- Three-partition GF116 DDR3 boards can try generated memory switching from the regular tester build. [Coverage and limitations](docs/gf116-ddr3-generator.md)
- Single-controller GF119 DDR3 boards can now run generated memory transitions. Five NVIDIA traces cover 405 MHz and raises to 500, 600, 800 or 900 MHz. The first live Nouveau results are pending. [GF119 tester instructions](docs/TESTING-memory-ddr3.md#first-gf119-run)
- The governor runs inside the driver. Core clocks, dividers, PLL settings and voltages come from the VBIOS.
  We checked clock-route selection against [473 Fermi VBIOS images](docs/2026-11-21/vbios-hit.md).
- On the Quadro 600, glmark2 rose from 749 to 1498 when memory reclocking was enabled. Raising core clocks alone
  made no measurable difference in that test.
- On our GTX 560 Ti, replay in NVIDIA's order completed 34,800 level cycles over 23 hours without an error.
  An earlier order produced a GPU fault after 6,726 cycles. Separately, running a fast hub with memory held at
  its boot clock can stall the GPU under load. [Measurements](docs/2026-12-07/hubmem-control.md)
- Two displays can glitch during level changes on the GT 630. The issue remains open. [Display investigation](docs/2026-11-26/two-monitors.md)

## Which cards

Fermi is the GPU generation of 2010–2012. If your NVIDIA card is one of these and the legacy NVIDIA 390 driver no longer
suits you (it ended in 2022 and needs patches for new kernels), this project is for you:

- **Desktop:** GT 420, GT 430, GT 440, GTS 450, GTX 460, GTX 465, GTX 470, GTX 480, GeForce 510, GT 520, GT 530,
  GTX 550 Ti, GTX 560, GTX 560 Ti, GTX 570, GTX 580, GTX 590, GT 610, GT 620, GT 630, GT 640, GT 705, GT 730.
- **Laptop:** GeForce 410M, GT 415M–GT 555M, GTX 460M–GTX 580M, GeForce 610M, GT 620M–GT 640M, GTX 670M, GTX 675M,
  GT 710M, GT 720M; NVS 4200M, NVS 5200M; Quadro 1000M–5010M.
- **Workstation:** Quadro 600, 2000, 4000, 5000, 6000; NVS 310, 315.

Many of these names were also used for Kepler or Maxwell chips (GT 630, GT 640, GT 705, GT 730, GT 720M and others), so the
name alone isn't enough: `bash tools/card-report.sh` tells you which chip you have, and `lspci -nn` shows it as well.
Status by chip is in the table above.

**Where we differ from the NVIDIA driver and the VBIOS** — VBIOS errors, NVIDIA misses and nouveau bugs, each with its
evidence: [docs/deviations.md](docs/deviations.md).

## How we work

Tester guides are in English. Issues in Russian are welcome too. The dated research notes are in Russian.

- **Observation and experiment only.** We record how the NVIDIA 390 driver talks to the hardware (the kernel's
  built-in mmiotrace), read registers and the VBIOS, test every step on the hardware, and use open sources: nouveau,
  envytools, NVIDIA's open nvgpu and Tegra code. Facts from others are hypotheses until our own traces or registers
  confirm them, and every fact records its source. No conclusions from decompiled or disassembled NVIDIA code —
  ours or anyone's ([`docs/provenance.md`](docs/provenance.md)).
- **What happened before.** Until 24 Oct 2026 we also relied on notes and a decoder from the Twilight0 project.
  Part of its findings come from decompiling NVIDIA's driver. We stopped, audited what we had taken, and on 26 Oct
  removed what we had not verified ourselves (`docs/2026-10-26/provenance-and-research.md`, part 1).
- **No NVIDIA binaries in this repository.** VBIOS images and raw traces stay private; only findings and register
  values are published.
- **One change per test.** Every step is a separate switch, tested alone on the hardware, with the logs in `results/`.

## Data from other Fermi cards (welcome, not required)

If you own another Fermi card and want to help: `bash tools/card-report.sh` only reads; it prints a summary of your VBIOS
tables and, with your consent, saves an archive. Open a **Card data** issue with the summary, and send the archive to
**xnderv@yandex.com** — not to the issue: the image belongs to NVIDIA and your card's vendor, so we never publish it, only
values from its tables. A recording of the NVIDIA driver on your card (`trace/`, one evening) helps most.

## Patches

The tester build checks five independent fixes from [docs/upstream](docs/upstream/README.md) against your Nouveau sources. It skips fixes already present, applies the missing ones, then applies the three Fermi lab patches. If a fix only partially matches, the build stops and names the patch.

| Upstream patch | Purpose |
| --- | --- |
| abi16 v2 | Wait for outstanding channel work before destroying an engine object. |
| Fan PWM v3, 1/2 | Mask the update bit when reading the fan duty cycle on the NV50 path. |
| Fan PWM v3, 2/2 | Apply the same correction on the GF119 path. |
| [MEMX 1/2](docs/upstream/v1-0001-drm-nouveau-pmu-propagate-memx-send-errors.patch) | Report a failed PMU script submission and skip reading the missing reply. |
| [MEMX 2/2](docs/upstream/v1-0002-drm-nouveau-fb-propagate-gf100-ram-exec-errors.patch) | Return the script execution status from the stock GF100 RAM path. |

| Fermi lab patch | Purpose |
| --- | --- |
| `0002` | Program core and hub clocks and voltage, apply grouped VID on GF117/GF119, and report the transition result. The builder selects the variant for the kernel's clock code. |
| `0004` | Measure GPU load in the PMU's PERF firmware and choose a performance level in the kernel governor. |
| `0007` | Generate and execute DDR3 and GDDR5 memory transitions and collect memory-script diagnostics. |

The full lab tree also includes `0003`, which fixes HDMI setup on older kernels when a monitor advertises SCDC and the GPU lacks it. The [HDMI IT content experiment (0005)](archive/hdmi-itc-2026-10/) and the [original board-specific GF114 driver](archive/stable-2026-10/) are archived.

## Where things are

| Path | Contents |
|---|---|
| `docs/TESTING-core.md` | how to test the build on your card |
| `docs/TESTING-memory-ddr3.md` | generated DDR3 memory reclocking on GF108, three-partition GF116 and single-controller GF119 |
| `docs/TESTING-memory-gddr5.md` | GDDR5 generator, comparison and execution on hardware |
| `docs/deviations.md` | VBIOS errors, NVIDIA misses, nouveau bugs — and what we do |
| `docs/model/` | the model of NVIDIA's behaviour (Russian), register coverage |
| `docs/2026-MM-DD/` | research notes by date (Russian); the newest are the most current |
| `docs/provenance.md` | where our knowledge may come from |
| `lab/` | lab driver patches, tester scripts, tests, VBIOS and trace parsers |
| `tools/card-report.sh` | read-only card report |
| `trace/` | kit for recording the NVIDIA driver (a separate boot disk with NVIDIA 390) |
| `results/` | test logs |

## License

MIT (see `LICENSE`). The patches change files of the nouveau driver, which are themselves MIT-licensed. NVIDIA binaries
and VBIOS images are not part of the repository.
