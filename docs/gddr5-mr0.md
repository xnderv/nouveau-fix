# Fermi GDDR5 MR0 on the first memory switch

[Issue #7](https://github.com/xnderv/nouveau-fix/issues/7) exposed a problem on
a Palit GTX 550 Ti. Before the first 324 → 135 MHz transition, the common
register `0x10f300` and partition 0 held `0x00e00020`. Partitions 1 and 2
held `0x0000011d`. Applying the target timing mask `0x0f78` to the common
word carried the high command bits and a zero write latency (WL) code into
the script.

## Rule in patch 0007

* Only the exact common value `0x00e00020` triggers recovery. All other
  values follow the original read, mask and write path.
* Use the mapped RAM configuration column of VBIOS init opcode `0x8f`.
  Accept timing words with a nonzero WL code in bits 2–0 and no bits
  outside `0x0f7f`. Ignore commands. All candidate common words must agree.
  If a timing word exists for partition 0 at `0x110300`, it must agree too.
  A missing common word or a conflict stops script generation for this
  input. Other live values do not require a seed.
* Apply the target timing fields to that base and then use the existing
  per-partition calculation. This keeps the normal PMU command sequence
  and adds no register writes. The board ID, memory size and WL code
  are independent of the trigger.

## Evidence on 16 December 2026

After removing one duplicate, 53 NVIDIA captures covered 29 VBIOS and
configuration combinations across GF100, GF104, GF106, GF108, GF110, GF114
and GF116. The C calculation matched 4,574 common MR0 writes and three
partition 0 overrides. Recorded WL codes were 2, 3 and 5. One GF114
configuration accounted for 4,298 of the common writes. These counts
measure register values. They do not measure how often a card boots with
the triggering value.

The C and Python parsers agreed on 4,137 accepted GDDR5 configurations
from 714 images. All had a usable common timing word. In 1,380 of those
configurations partition 0 had a matching timing word. Both parsers rejected
the other 686 configurations in the input set.

On the Palit board, the diagnostic build completed 15 switches. Replaying
the 50 input register reads from its first downclock through the general
fix reproduced all 205 words of the tested script. The other boards were
checked offline. This does not isolate the effect of WL from the effect of
clearing the high bits or establish the cause of any rendering artifacts.

## Regression tests

Run `bash lab/memgen-gddr5-ctest.sh` for the bundled cases and focused
MR0 checks. With the local archive, `SAN=1 bash lab/memgen-gddr5-ctest.sh --full`
also replays each of the 229 reference transitions with the common MR0
forced to the observed init value. The generated script must match its
normal counterpart. The full-script comparison with NVIDIA 390 retains
five pre-existing structural differences and three PLL readback differences.
