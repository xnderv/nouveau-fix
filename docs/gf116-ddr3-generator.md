# GF116 DDR3 generation and trace coverage

**Hardware update, 17 December 2026.** A Dell XPS L702X with a GT 555M completed two runs under
Nouveau on the same boot. All 14 manual and six automatic memory readbacks matched their targets.
[Run details and limits](fermi-results.md#geforce-gt-555m) · [Test another board](TESTING-memory-ddr3.md#first-gf116-ddr3-run)

The offline analysis below uses NVIDIA recordings and their accompanying VBIOS images as of 15 December 2026.
No code from another reclocking project was used.

## What selects the path

The DDR3 generator in patch 0007 checks the chipset, enabled memory partitions and VBIOS tables.
A GF116 needs all three partitions, two slices per partition, compatible PLL entries and PLL-backed
memory levels including 324 MHz. A zero controller count in 0x02243c on this layout uses partition
addressing. The driver takes the memory levels, timings and PLL constraints from the card. The
subsystem vendor, PCI product, amount of memory and the particular 135/900 MHz endpoints are not selectors.

The existing single-partition paths use two groups of line registers on GF108 and one on GF119.
For GF116 the generator addresses three groups starting at 0x110000, 0x111000 and 0x112000.
At 135 and 324 MHz the Dell uses numeric timings (RAMMAP byte 4, bit 3 set). On each of six
entries to the high level, NVIDIA reads offsets 0x620, 0x628 and 0x630 in all three groups.
The relevant bits already match the target, so neither the trace nor the generator writes them.
Actual changes to those bits on this layout remain unverified.
A request uses one bit per group in 0x137370 and one bit per pair of bits in 0x1373f8.
The resulting masks are 7 and 0x15. The strobe is 0x13d834 + 0x40 × (active partitions − 1).
The three live words starting at 0x100760 are written back after a 1 µs delay.

On the GT 555M the reference PLL takes 405 MHz to 567 MHz. The memory PLL then generates
135000, 324000 and 902045 kHz. Patch 0002 reads both sets of coefficients for this clock source.
The generator verifies the selector, locks, coefficients and measured clock before completing the
host writes. When starting on the divider it first acquires the PLL at 324 MHz. A direct request
from above to below 324 also goes through that level. In the automatic run the governor normally
requests the two downward steps separately. Governor defaults are unchanged.

## Which parts generalise across the archive

We counted the enabled partitions from 0x022438 and the disable mask at 0x022554 independently
of the scripts. Of 69 Fermi recordings with memory scripts, 60 contain the strobe. The address
above matches every one of their 4,640 scripts. The remaining nine recordings (46 scripts on GF117
and GF119) do not use this strobe. Counts include repeats on the same board.

| Active partitions | Predicted address | Recordings with strobe | Matching scripts |
|---:|---|---:|---:|
| 1 | 0x13d834 | 12 | 114 |
| 2 | 0x13d874 | 4 | 50 |
| 3 | 0x13d8b4 | 5 | 40 |
| 4 | 0x13d8f4 | 28 | 4,374 |
| 5 | 0x13d934 | 6 | 38 |
| 6 | 0x13d974 | 5 | 24 |

Only the Dell uses DDR3 among the five recordings with three active partitions. The others
are GDDR5. The GF114 in nvce#3 has partition 1 disabled and addresses partitions 0, 2 and 3.
GF116 has partitions 0, 1 and 2. Both use 0x13d8b4. The number of active partitions predicts
the strobe address, but cannot select the physical register groups on its own.

The Dell and three of the four GDDR5 recordings rewrite 0x100760, 0x100764 and 0x100768
with the same three values. The fourth (nvcf#2) has no such writes or initial reads of those
registers. Whether all GF116 DDR3 boards require this step remains open.

## Why some cards write 0x10f324 six times

The GT 555M and GF108 trace nvc1#6 both contain an init subroutine just before the first VBIOS
init script. It tests a raw strap condition and issues six writes to 0x10f324.
The condition table is reached through BIT I. In the confirmed images the condition is
`(0x101000 & 0x3c) == 0x18`, where 0x101000 denotes the register contents.
A configuration index translated through the memory tables is a different input.

The generator recognises the 58-byte layout consisting of CONDITION, six ZM_REG instructions,
RESUME and DONE. It checks every register and value against the observed sequence
`3cb 6cb 1cb 3ca 6ca 1ca`, then uses the raw strap predicate. It never executes arbitrary firmware
commands. The sequence applies to a 324 MHz PLL target with the DLL enabled. Its electrical
purpose and other layouts remain open questions.

| Existing evidence | 324 MHz PLL entries | With all six writes |
|---|---:|---:|
| GF116 GT 555M | 8 | 8 |
| GF108 nvc1#6 | 4 | 4 |
| GF108 nvc1#9 and nvc1#10, same subroutine with inactive condition | 10 | 0 |
| GF108 nvc1#1, different init layout | 3 | 0 |

All 25 decisions agree with the captures. Two additional GF108 traces, nvc1#3 and nvc1#4,
show the same writes in five transitions and the same raw strap. They lack matching VBIOS
images and are excluded from the count. The GF119 recordings have no 324 MHz level.

## Scope of verification

* **GF116 DDR3** has one recorded board, the GT 555M with NVIDIA 390.157. All 18 generated
  buffers matched all 3,948 recorded words, including two entries from the divider, two raises from
  324, six descents from the top to 324, four descents to 135 and four direct raises from 135.
  The same trace was used to develop the path. Independent confirmation on another board is pending.
* The host comparison covers the memory setup and completion blocks. On eight runtime descents
  NVIDIA also repeated the same six range values. The generator omits that duplicate block.
  GPIO and surrounding power management are outside the comparison. The words are compared
  before translation to Nouveau MEMX. Both recorded starts had a running reference PLL.
  Cold reference PLL startup has only been simulated.
* **Three-partition GDDR5** has four other recordings with 22 scripts using 0x13d8b4.
  These support the address rule. They cannot validate the full DDR3 sequence.
* **GF108 DDR3** has 37 distinct baseline scripts from five boards. All 37 match after accounting
  for read-only PLL status bits in four cases. A separate older-format trace, nvc1#1, uses different
  wait commands and is outside this baseline. The GF119 and GDDR5 comparisons retain their prior results.

Run `bash lab/memgen-ddr3-ctest.sh` to check the GF108 baseline and the five distinct GF116
transitions. The GF116 cases contain the per-level inputs, PLL limits, relevant registers and expected
PMU words and host memory blocks. The fixture flag records the evaluated VBIOS condition.
Checking the raw condition itself requires the corresponding ROM.
