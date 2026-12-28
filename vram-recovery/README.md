# VRAM Recovery

**Colored blocks, lines in GRUB or a black screen when Linux starts?**
Start here before installing the clock patches. The three checks below
need no driver installation, administrator password or firmware change.

[1 · Screen](#1-check-the-screen) · [2 · Emergency console](#2-get-a-text-console) · [3 · Card ID](#3-identify-your-card) · [Report a case](https://github.com/xnderv/nouveau-fix/issues/new?template=vram-recovery.md)

**Can I keep using a card with less memory?** We recovered a GTX 560 Ti
with 768 MiB out of 1 GiB. [How we found the faulty partition](#how-we-recovered-one-card)
explains what worked. The public kit helps diagnose symptoms and regain
console access. It cannot turn off a partition. Leave the firmware alone.

## 1. Check the screen

**No desktop?** Note the last screen you could see and go to [step 2](#2-get-a-text-console).
You can still check the same monitor from a laptop.

On a stable desktop, save your work. Open `vram-recovery/screen.html`
from your local copy or **[save screen.html](https://raw.githubusercontent.com/xnderv/nouveau-fix/main/vram-recovery/screen.html)**
and open it in your browser. If you see code, use **Save page as** and
keep the `.html` extension. This single file works offline.

1. Choose **Show full screen**. Look for repeated lines, blocks or wrong
   colors. Click or press **→** to advance, **←** to go back and **Esc**
   to finish. Gray appears twice so you can compare the same area.
2. Repeat with another computer if available. Keep the **same monitor,
   input and cable**, resolution and refresh rate where possible.
3. Pick what you saw in the two lists. **Copy observations** gives you
   two lines for a report. A cropped phone photo helps if a screenshot
   viewed elsewhere looks clean.

| What you see | Next step |
|---|---|
| Same marks on both computers | Try another cable, then another display. Change one thing at a time. |
| Marks on this PC in GRUB | The fault appears before Linux loads Nouveau. Collect the card IDs in step 3. |
| Black screen as Linux starts | Try step 2. Several hardware and driver faults can look like this. |
| One flash when opening a window or going idle | Note the display mode and timing. [Clock changes can cause flicker](../docs/gf114-recovery.md#what-the-driver-did-afterwards). |
| Clean on every color | Only the visible output was checked. Other areas of memory can still fail. |

![A measured gray frame with repeating green lines. The same 38,400 of 307,200 pixels changed from gray to pale green on all four reads.](readback.svg)

We reconstructed this example from our GTX 560 Ti. Green, blue and near
black looked clean on the same board. The [screen check](screen.html)
only shows solid colors. It does not capture screenshots, read VRAM or
identify a faulty chip.

## 2. Get a text console

Already have a stable shell? Skip to [step 3](#3-identify-your-card).
These steps are for **GRUB, systemd and Nouveau built as a module**.
They cannot block the proprietary NVIDIA driver or a built-in driver.
If GRUB is unreadable, use a known working video output or recovery
environment. Avoid editing boot settings blind.

1. Save your work. At GRUB highlight your usual Linux entry and press
   **e**. Find the line beginning with `linux` or `linuxefi`.
2. Leave its existing arguments in place. Append a space and the following
   text at the end of that line. Use **=** after `blacklist`.

   ```text
   module_blacklist=nouveau systemd.unit=multi-user.target
   ```

3. Press **Ctrl+X** to boot. A text login is the intended result.
   Sign in if you can. If the screen stays dark, use an existing SSH
   connection or your usual rescue option. Stop if the PC is unstable.

This blocks [module loading](https://docs.kernel.org/admin-guide/kernel-parameters.html)
and requests a [text boot](https://www.freedesktop.org/software/systemd/man/latest/kernel-command-line.html)
**for this boot only**. A firmware framebuffer may keep the console
visible. Back up important files while you have access. The next normal
boot restores the previous behavior, including any fault.

<details>
<summary>Can I reach a basic desktop to copy files?</summary>

If the text boot is stable and you normally start a graphical desktop,
you can try a separate one-time GRUB edit. Append only
`module_blacklist=nouveau` to the usual entry. Leave out the text target.
On our PC the desktop used software rendering and the firmware display.
It was slow and still showed artifacts. The faulty memory was still in
use. This depends on your system and may leave the screen blank.
Stick with a working shell if you already have access to your files.

</details>

If the problem started only after installing our tester driver,
[return to the distribution driver](../docs/boot-recovery.md) first.

## 3. Identify your card

From a Linux terminal, run the following and look for the NVIDIA **VGA**,
**3D** or **Display** entry. Skip HDMI audio.

```bash
lspci -nnk -d 10de:
```

For a short report including the boot check, [save card.py](https://raw.githubusercontent.com/xnderv/nouveau-fix/main/vram-recovery/card.py)
and run `python3 -I card.py` from its folder. With a checkout, run this
from the repository root instead.

```bash
python3 -I vram-recovery/card.py
```

The [script](card.py) reads Linux metadata only. It prints each NVIDIA
display device separately. It never opens the GPU, reads a firmware image,
uploads a report or prints the full boot command line.

| Example result | What it means |
|---|---|
| `driver none` and Nouveau blocked | Expected on our text boot. Record whether the marks are still visible. |
| `driver nouveau` | Nouveau owns this card. If you tried to block it, check the spelling and whether it is built in. |
| `driver nvidia` | The Nouveau option does not isolate this driver. Skip that comparison. |
| `PCI 10de:1200  subsystem 1458:3515` | Same IDs as our board. The revision and firmware may differ. |
| Other IDs or no NVIDIA device listed | Our board-specific workaround has not been validated here. |

**[Open a VRAM Recovery report](https://github.com/xnderv/nouveau-fix/issues/new?template=vram-recovery.md)**
with the IDs, first visible symptom, second-source comparison and console
result. Unknowns are fine. Keep serial numbers, full logs and ROMs private.
For a repair shop, bring the same notes and request an independent memory
test before replacing a chip. Connections, power delivery and the memory
controller can produce similar symptoms.

## How we recovered one card

A memory partition is a group of memory resources the GPU can use together.
Our Gigabyte GV-N560OC-1GI (GF114, F13) had four equal groups. We had to
find which group to leave out before Linux started using that memory.

| Configuration | What happened |
|---|---|
| **A + B + C + D** · 1024 MiB | Repeating lines and trouble starting the driver. |
| **A + C + D** · 768 MiB | Leaving B out still gave 356,030 incorrect words in 2,949,120 comparisons. |
| **B + C + D** · 768 MiB | Leaving A out gave zero errors in the same sample twice. Later the desktop ran at 2560 × 1440. |

Both reduced layouts have the same size. **Simply limiting memory to
768 MiB would not tell the GPU to avoid A.** The data test made that
distinction. The partition letter is specific to this result.

### Can I switch off the same partition?

**There is no general “disable A” option in Nouveau.** Our experimental
helper ran before Nouveau owned any buffers. It is specific to the test
board and is not included in this kit. Copying a firmware file into RAM
alone has not been shown to perform the switch.

If someone offers to apply this workaround to your card, ask for three
checks. A smaller memory size on its own is insufficient.

1. **Find the failing path.** Compare repeatable data errors with different
   partitions excluded. A photo cannot select A, B, C or D. Even a match
   to our model and PCI IDs does not select A.
2. **Verify the change before starting the driver.** We paused display
   access and changed the layout. In one failed attempt the masks changed
   but the card still counted four partitions. We stopped there. In the
   successful run several independent counts agreed on three, and two
   test images read back correctly.
3. **Check real use and keep a way back.** After a cold start we verified
   the driver saw B/C/D, hardware rendering worked and the desktop returned.
   We checked display flicker separately under load and at idle. A spare
   boot entry skipped both the helper and Nouveau.

We also restored four partitions temporarily before driver startup. That
brought the faulty path back into the layout. It did not heal it. We
kept the factory firmware in flash. A failed flash could prevent the
machine from reaching the rescue menu.

### For people reproducing the research

- [Board report](../docs/gf114-recovery.md) covers the memory tests, display recovery, clock transitions and remaining errors.
- [Register map](../docs/model/gf114-partitions.md) covers the original 18 writes, the shorter cold start and the failed attempts.
- [Run index](../docs/model/gf114-runs.tsv) and [event log](../docs/model/gf114-events.txt) show what we measured.

To check **our archived experiments** without a GPU, run
`python3 -I tools/check-gf114-partitions.py` from the repository root.
Expect 20 records, 34 completed transitions and two stops. This command
does not test the card in your computer. The regular Lab and DKMS
installers do not reconfigure memory partitions.
