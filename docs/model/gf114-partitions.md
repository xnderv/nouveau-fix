# GF114 F13 memory partitions before Nouveau probe

[VRAM Recovery guide](../../vram-recovery/) · [Board report](../gf114-recovery.md) ·
[Pattern results](gf114-patterns.tsv) ·
[Run index](gf114-runs.tsv) · [Event log](gf114-events.txt) ·
[Offline check](../../tools/check-gf114-partitions.py)

On 26–27 December 2026 we tested one Gigabyte GV-N560OC-1GI, PCI
`10de:1200`, subsystem `1458:3515`, four equal 256 MiB GDDR5 partitions.
The host ran Linux `7.0.0-48-generic` with a 640 × 480 × 32 firmware
framebuffer exposed by simpledrm. A separate helper changed the layout
before the driver took ownership of VRAM. Flash still contained factory F13.

**Scope.** We disabled A, brought it back briefly and disabled it again
during a single pause. We checked the configuration at four partitions.
We tested data and resumed display only on the final three. A live driver
can have outstanding work and buffers tied to the old layout. Replaying
these writes on a running desktop can corrupt data or hang the host.
See the [guard](../../vram-recovery/lab/f13quiet.c),
[switch](../../vram-recovery/lab/f13cold14.c) and
[boot and test guide](../../vram-recovery/lab/). The public experiment
implements a single cold 4 → 3 change. The reversal and omission trials
below are historical results. Never replay a register list by hand.

## Why A?

Early trials ran a second POST from separate in-memory F13 variants.
Across five 256 KiB windows and nine passes we saw 356,030 mismatches
in 2,949,120 word comparisons with B disabled. With A disabled we found
zero in two runs of the same patterns. Pattern 4 alone missed the fault
in both configurations. This localizes a faulty path through A. It
does not identify a specific chip, solder joint or memory controller.

[GpuZelenograd expert mode](https://gpuzelenograd.github.io/EXPERT)
produced the following variants from this board's F13 image. Each variant
changed the same two ZM_REG operands at the commands starting at file
offsets `0x6d7a` and `0x6d83`. Both factory operands were zero.

| Excluded | Both operands, hex | Disabled bit | Evidence |
|---|---|---|---|
| A | `ff000001` | `1` | POST from RAM, switching both ways without POST, desktop on B/C/D |
| B | `fe000002` | `2` | POST from RAM, errors persisted on A/C/D |
| C | `fc000004` | `4` | File comparison only |
| D | `f8000008` | `8` | File comparison only |

No experiment tested combined exclusions or re-enabling a partition
while the driver held buffers. The high byte balances the byte sum of
these specific operands. Its hardware function is unknown.

## Original 18 control writes

The step numbers stay fixed when a write is omitted. Registers, values and
F13 command offsets are hexadecimal. Steps 1 and 18 bracket the whole pause.
The 3 → 4 column describes an intermediate leg, with the display still paused.
The 4 → 3 column shows the original sequence. The last column explains which
writes we omitted in the shorter path. Counts exclude reads, delays, client
isolation and framebuffer traffic.

| Step | Register or field | 4 → 3 | 3 → 4 | Purpose and evidence on this board |
|---:|---|---|---|---|
| 1 | `611200` | `3300` | — | Pause scanout. Check for a stable `300` response after client isolation. |
| 2 | `000200[5]` | 0 | 0 | Start the PIBUS pulse. Preserve the other PMC bits. |
| 3 | `000200[5]` | 1 | 1 | Restore the saved PMC value after 20 µs. Minimum duration unknown. |
| 4 | `022400[11]` | 1 | 1 | F13 `6d45`. With initial zero, CHAIN4 skipped setting the bit. Later trials omitted both 4 and 17 on 4 → 3. |
| 5 | `0225c8` | `ff000001` | 0 | F13 `6d7a`. PART override. CHAIN5 read effective mask `022548 = 0` before the write and 1 after the pair. |
| 6 | `0225d4` | `ff000001` | 0 | F13 `6d83`. MC override. In CHAIN6 `022554` still read 0 after step 5 and read 1 after the pair. |
| 7 | `122204` | 1 | 1 | F13 `702a`. CHAIN7 read 0 beforehand. The matching GK20A mode can discard accesses while the ring is down. Its meaning here remains tentative. |
| 8 | `121c60` | 0 | 0 | F13 `7033`. RING8 read 1 beforehand. Possibly releases ring reset. We retained the write. |
| 9 | `121c4c[5:0]` | 3 | 3 | F13 `703c`. Likely enumerates ring stations. CHAIN9 already saw FBP count 3 when the command cleared. LIVEA stalled here. |
| 10 | `121c48` | `503b4b49` | `503b4b49` | F13 `7049`. Likely command data. The short forward path skips the write only on an exact match between commands 3 and 1. |
| 11 | `121c4c[5:0]` | 1 | 1 | F13 `7052`. Likely starts the ring. Check for completion after step 12. An updated count alone cannot show station readiness. |
| 12 | `122204` | 2 | 2 | F13 `705b`. CHAIN12 read 1 immediately before the write and 2 after command 1 completed. |
| 13 | `17e8d8` | 3 | 4 | F13 `73e3`. L2 controller (LTC) copy of `121c74`. On 4 → 3 the ring had changed while LTC still read 4. |
| 14 | `100800` | 3 | 4 | F13 `73ec`. Framebuffer (FB) copy. FB14 read 4 despite LTC already reading 3. Both subsequent FB reads returned 3. |
| 15 | `100800` | 3 | 4 | F13 `73f5`. Mask `ffffffff`, addend 0. Skip only the repeated FB write on the short forward path. Keep both reads. |
| 16 | `4188ac` | 3 | 4 | F13 `7402`. Graphics (GR) copy of FB. GR16 still saw 4 after both FB reads returned 3. |
| 17 | `022400[11]` | 0 | 0 | F13 `8ac7`. CHAIN4 wrote zero back to a clear bit. CHAIN17 omitted this after skipping step 4. Both writes stayed in the reverse path. |
| 18 | `611200` | `3330` | — | Resume once on three partitions. Actual response `331`, even when the initial response was `31`. |

The values come from direct hardware observations and our F13 tables.
The [GF100 privileged ring](https://codebrowser.dev/linux/linux/drivers/gpu/drm/nouveau/nvkm/subdev/privring/gf100.c.html#64),
[LTC](https://codebrowser.dev/linux/linux/drivers/gpu/drm/nouveau/nvkm/subdev/ltc/gf100.c.html#211)
and [GR](https://codebrowser.dev/linux/linux/drivers/gpu/drm/nouveau/nvkm/engine/gr/gf100.c.html#2284)
in Nouveau provide context. The mask hypothesis came from GpuZelenograd.
Only A and B have hardware observations here.

## What we know about the ring

Steps 7–12 appeared in the same order with the same values in F13 and in
five Fermi captures containing command 3. The captured disable masks were
all zero. In [NVIDIA L4T 28.4](https://developer.nvidia.com/embedded/linux-tegra-r284),
see `hw_pri_ringmaster_gk20a.h`, `hw_pri_ringstation_sys_gk20a.h` and
`priv_ring_gk20a.c`. GK20A brackets reset and start with modes 1 and 2
at `122204`, but uses a different command register base. Applying the
GK20A names to GF114 remains a hypothesis.

RING8 and RING10 each added one read relative to SKIP15. Logging took
place after both commands completed. We did not test leaving `121c60`
at 1. We sampled `121c48` after command 3. Its earlier value is unknown.
The conditional skip substitutes a read for a write. No speedup was measured.

The count seen by CHAIN9 suggests that command 3 had already enumerated
the stations. We retained command 1. The probes for steps 13, 14 and 16
showed stale values immediately before each write on separate legs. We
did not measure whether those copies would eventually have updated by
themselves.

## Distinguishing a complete change from a partial one

1. Confirm client isolation and absence of conflicting PCI BAR mappings.
   Verify the display pause separately. These checks cover known clients.
2. Compare the effective masks. After the ring commands, verify idle
   `121c4c`, zero status at `121c58` and `121c5c`, and HUB/FBP/GPC counts
   of 1/N/2 at `121c70`, `121c74` and `121c78`. Here N is 3 or 4.
   The number of positions at `022438` stays 4 in either configuration.
3. Check all three copies against N after distribution and after restoring
   the gate. We observed `17e8dc = 2136002a` at three and `21360038` at
   four. Read only enabled sizes at `11020c + i × 1000`. During the return
   to four, `10f4b4` still read zero without a write to that register.
4. Only after reaching the final B/C/D layout did we overwrite the firmware
   framebuffer with two patterns of 307,200 words each. We required zero
   mismatches, matching counts and a clear underflow flag before handoff.
   Confirm console switching separately. This check cannot predict flicker
   during later memory clock changes.

## Experiment history

The following IDs match the [run index](gf114-runs.tsv). LIVEA and PIBUS
ran on 26 December. The rest ran on 27 December. Each row describes an
observation from one board.

| Record | Change and result |
|---|---|
| LIVEA | No PIBUS pulse. Both masks became 1 while the count stayed 4. Command 3 remained busy. Display and clients stayed isolated. |
| PIBUS | Pulse and additional checks. Reached 768 MiB in 18 writes and recovered the console. Several conditions changed together. |
| KEEP31 | The alternative pause from `31` timed out before the pulse or mask changes. The card still reported four partitions. |
| ROUND | One pause for 4 → 3 → 4 → 3. Before distribution, LTC/FB/GR read 4/4/4, 4/3/3, 4/4/4 respectively. Each leg ended with all copies matching. |
| SKIP15 | Compared with the last two legs of ROUND. Omitted step 15 only on 4 → 3. Total 1 + 16 + 15 + 1 = 33 writes. |
| GR16 | After two matching FB reads, GR still read 4. Retained step 16. |
| LTC13 | After the ring reported 3, LTC still read 4. Retained step 13. |
| FB14 | After LTC read 3, FB still read 4. Retained step 14. |
| RING8 | Read 1 at `121c60`, then wrote 0. Total 33 writes. A preliminary log check had stopped before any hardware change. |
| RING10 | Found the expected command word. Skipped steps 10 and 15 on the return to three. Total 32 writes. |
| CHAIN7 | Read 0 at `122204` and wrote 1. |
| CHAIN12 | Read 1 at `122204` after issuing command 1, then wrote 2. |
| CHAIN9 | Read three FBP stations after command 3 and before step 10. |
| CHAIN5 | Effective PART mask was zero before step 5. Retained both overrides. |
| CHAIN6 | Effective MC mask was still zero immediately after step 5. |
| CHAIN4 | First return without steps 4 and 15. Step 17 still executed. Total 32 writes. |
| CHAIN17 | Omitted 4, 15 and 17. Total 31 writes including 13 on the return. |
| FOUR | Combined all four omissions on the return to three. Total 30 writes. |
| COLD14 | First change after power-on. 14 writes. Lab reached the desktop at 1920 × 1080 with visible flicker. |
| HDMI297 | Repeated the 14-write cold start. Explicit HDMI limit restored 2560 × 1440 at 59.951 Hz. Opening the browser still caused flicker. |

## Counting the writes

| Leg | ROUND | FOUR | COLD14 and HDMI297, each |
|---|---:|---:|---:|
| Pause | 1 | 1 | 1 |
| First 4 → 3 | 16 | — | 12 |
| Temporary 3 → 4 | 16 | 16 | — |
| Return 4 → 3 | 16 | 12 | — |
| Resume | 1 | 1 | 1 |
| Total | **50** | **30** | **14** |

FOUR kept steps 2, 3, 5, 6, 7, 8, 9, 11, 12, 13, 14 and 16 on the return.
The log field `wrote=0` refers to step 10. Field `omitted=3` counts steps
4, 10 and 17 beyond the SKIP15 baseline. Fourteen returns in the same
boot succeeded without step 15. Every reverse leg used all 16 internal writes.

In both cold trials, `611200` started at `31` and `022400` stayed zero.
After command 3, `121c48` already contained `503b4b49`. A different valid
word would trigger step 10 for 15 total writes. That branch passed only
in a model. Fourteen remains the shortest observed path on this board.
Neither minimality nor the short path after a warm reboot was established.

## From the firmware console to the desktop

After the helper released the guards and restored simpledrm we loaded the
[public Lab series at c293b02](https://github.com/xnderv/nouveau-fix/commit/c293b02e088db85868868f38bcc2ef2744600b26).
`NvBios` pointed at F13-A in RAM. We compared the driver copy in debugfs
with that file and checked that the driver did not rerun initialization.
Supplying tables alone was never tested as a way to disable A.

In [lab_g5_hwparts()](../../lab/0007-LAB-fermi-memory-reclock.patch#L7781),
`02243c` was zero, so the generator took four positions from `022438`
and excluded the bit in `022554`. That left mask `0xe`, physical indices
1, 2 and 3. The function discovers the active positions. Neither it nor
the normal DKMS installation changes the topology.

Two NVCE contexts produced four successful 4,096-byte comparisons.
Automatic core, memory and fan control were enabled. PCIe speed changes
were disabled. COLD14 reached GNOME on Wayland but the logs contained
a copy-engine fallback to M2MF, HDMI error −22, missing video firmware
and graphics faults in gst-plugin-scan and Xwayland. A desktop marked
PASS only confirms that the checks described above passed.

## Display timing and clock transitions

The 241.5 MHz pixel clock exceeded the 225 MHz limit observed with the
module default. The kernel command line included `nouveau.hdmimhz=297`,
but the direct module load did not pick it up. We reproduced the option
readback in QEMU. Supplying `hdmimhz=297` explicitly to the module on the
next cold start restored the native mode. Both trials generated the same
228 words on the rise and 200 on the descent.

| Active head 0, same HDMI297 boot | Memory MHz | op34 | Memory stop, µs | End-of-script PMU bit 3 | Underflow |
|---|---|---:|---:|---:|---|
| 540.952 s | 324 → 135 | 1 | 81.792 | 0 | `0x10` |
| 814.374 s | 135 → 2004 | 1 | 163.264 | 0 | `0x10` |
| 2016.532 s | 135 → 2004 | 1 | 163.360 | 0 | `0x10` |
| 2110.720 s | 135 → 324 | 0 | 78.592 | 1 | 0 |
| 2158.841 s | 324 → 135 | 0 | 81.984 | 1 | 0 |

UF1440 enabled `lab_disp_uf` at 466.34 s. GAP1440 changed
`lab_mem_op34` at 2097.04 s. The table excludes transitions without
an active output. All five returned zero. On the comparable descent
both scripts ended at `611200 = 331`, with 58 writes and 10 pauses.
Waits dropped from four to three. The PMU bit describes the end of the
script, as checked against [scan timing](../2026-11-26/two-monitors.md#L237).
It does not measure when memory stopped. No observer timestamps accompanied
these five events. With four partitions, the bit was set in 26 of 26
earlier head-0 observations, but we had no simultaneous underflow counter.
Display state and memory width were not varied independently.

The installed AUTO service used a different, 18-write sequence and the
diagnostic f13clk module. See the [board report](../gf114-recovery.md)
for its warm reboot, boot timing, automatic transitions at 1440p,
the hour-long browser workload and the remaining graphics errors.

## Reading the evidence

In the TSV, `baseline` identifies the comparison run. `boot_group` groups
records from the same boot. Each `events_sha256` hashes module lines
between headings, with one LF per line. The module and report digests
identify private artifacts. The [event file](gf114-events.txt) contains
591 topology events. Separate guard events are outside these hashes.

The seven CHAIN records share one report. Each cycle had 35 topology
events plus three guard events, for 266 kernel events in total.
`WORKER_PASS` and `tty1-bound` indicate software checks for the first six.
`PASS` and `VT-ok` on the last one include visual confirmation at the
monitor. The seven cycles compared 4,300,800 framebuffer words without
a mismatch. These were repeated checks of the same framebuffer.

Use the [offline checker](../../tools/check-gf114-partitions.py) to verify
the data without hardware. The outstanding questions include other boards,
warm reboots with the short path, suspend and resume, and how to recover
after a partially completed change. There is no tested general rollback.
