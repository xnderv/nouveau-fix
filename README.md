# Automatic reclocking for NVIDIA Fermi on Linux

Nouveau can leave a Fermi GeForce, Quadro or NVS at its boot clocks. These experimental patches
raise GPU and memory clocks under load and lower them at idle. The driver builds DDR3
and GDDR5 switching sequences from the card’s VBIOS and live registers.

**[Test reclocking](docs/TESTING-core.md)** · **[Troubleshoot artifacts](vram-recovery/)** · **[Review the code](docs/README.md)** · **[Hardware results](docs/fermi-results.md)** · **[Upstream submissions](docs/upstream/README.md)**

## [VRAM Recovery](vram-recovery/)

**Colored blocks in GRUB or a black screen when Linux starts?**
[Start with three checks](vram-recovery/) before installing any driver.
Compare the screen, try a one-time text boot and identify the card.

We brought a **GTX 560 Ti back to a working desktop with 768 MiB out of 1 GiB**
without flashing the card. [How we isolated one faulty partition](vram-recovery/#how-we-recovered-one-card)
explains the experiment. The public checks leave all partitions as they are.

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

[MIT license](LICENSE) · Questions and reports are welcome in English or Russian.
