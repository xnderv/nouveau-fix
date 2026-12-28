# Automatic reclocking for NVIDIA Fermi on Linux

Nouveau can leave a Fermi GeForce, Quadro or NVS at its boot clocks. These experimental patches
raise GPU and memory clocks under load and lower them at idle. The driver builds DDR3
and GDDR5 switching sequences from the card’s VBIOS and live registers.

**[Test reclocking](docs/TESTING-core.md)** · **[VRAM Recovery](vram-recovery/README.md)** · **[Review the code](docs/README.md)** · **[Hardware results](docs/fermi-results.md)** · **[Upstream submissions](docs/upstream/README.md)**

## [VRAM Recovery](vram-recovery/README.md)

**GRUB works but Nouveau or NVIDIA cannot start?** [Boot on the firmware display](vram-recovery/README.md#1-boot-on-the-firmware-display)
and [compare one memory partition at a time](vram-recovery/README.md#2-find-which-partition-to-exclude).
On a Gigabyte GTX 560 Ti with factory F13 we excluded A while Linux was
running and recovered a **768 MiB console** before starting Nouveau.
We left the VBIOS in flash unchanged.

**[Build and run the GF114 experiment](vram-recovery/lab/README.md)** ·
[Partition switch](vram-recovery/lab/f13cold14.c) ·
[PCI guard](vram-recovery/lab/f13quiet.c) ·
[Hardware results and limits](docs/gf114-recovery.md)

The live test overwrites the boot framebuffer and can hang the PC.
Check the exact board and firmware requirements first.

## Tested cards

Eight configurations ran generated memory transitions on hardware. Some tests used
manual requests or a diagnostic build. [See the evidence and limits for each card](docs/fermi-results.md#generated-memory-transitions).

| Memory | Desktop and workstation | Laptop |
|---|---|---|
| DDR3 | Quadro 600, GT 730 (GF108, three levels) | GT 630M, GT 555M |
| GDDR5 | GTX 560 Ti, GTS 450, GTX 550 Ti | Quadro 3000M |

The GTX 560 Ti completed **940 automatic memory transitions** overnight.
On the GT 555M both clocks rose under load and returned to idle in two steps.

<details>
<summary>Which cards might have a Fermi chip?</summary>

Look for a GF1xx chip with `lspci -nn` or `bash tools/card-report.sh`.
Examples include the GeForce GTX 460, GTX 470, GTX 480, GTX 570, GTX 580, GT 520,
GT 630, GT 640, GT 710M, GeForce 610M, Quadro 2000, NVS 315 and NVS 5200M.
These are candidates for testing. Model names alone cannot confirm support.
If you use NVIDIA 390, check which driver is loaded before testing Nouveau.

</details>

## Try it

**A transition can freeze the machine.** Use one monitor, save your work and keep
a [way to boot the stock driver](docs/boot-recovery.md). Check the chip first.
Several models, including the GT 730, also shipped with other GPUs.

[Build for one kernel](docs/TESTING-core.md#build-and-install) or
[use DKMS for automatic rebuilds](docs/DKMS.md).

The tester build enables automatic core control by default. To run generated
memory transitions, follow the [DDR3](docs/TESTING-memory-ddr3.md) or
[GDDR5](docs/TESTING-memory-gddr5.md) guide. No NVIDIA recording is required.

[Report a test](https://github.com/xnderv/nouveau-fix/issues/new?template=hardware-report.md) · [Share card data privately](docs/TESTING-core.md#share-card-data) · [Cards we still need](docs/fermi-results.md#where-more-evidence-would-help)

## How we work

AI generated **100% of the new driver code for this prototype**.
Alex directs the research and plans experiments. Card owners run hardware tests and report failures.
[Review the method and run the offline tests](docs/README.md) without a GPU.

[MIT license](LICENSE) · [GF114 lab code under GPL-2.0-only](vram-recovery/lab/COPYING)

Questions and reports are welcome in English or Russian.
