// SPDX-License-Identifier: GPL-2.0-only
/* Single GF114 / F13 / 640x480 BOOTFB experiment. Never bind a PCI
 * driver, load PMU code, run POST, write flash, or reprogram clocks.
 * The worker pins the BAR reservations held by f13quiet. Only
 * resume the display with original topology before attempting the masks,
 * or after full verification of the F13 3-partition result. */
#include <linux/module.h>
#include <linux/pci.h>
#include "board.h"
#include <linux/delay.h>
#include <linux/ktime.h>
#include <linux/sched/signal.h>

#define REQ 0x611200
#define UF 0x616308
static resource_size_t frame_addr;
static char omit[8];
module_param_string(omit, omit, sizeof(omit), 0400);
MODULE_PARM_DESC(omit, "baseline (all four) or exactly one of A B C D");
static unsigned int retired;
static u32 disable_bit, operand, bad_words, xor_bits;
/* Four observed F13 operands, never an arbitrary user-supplied mask. */
static const u32 overrides[] = {0xff000001, 0xfe000002, 0xfc000004, 0xf8000008};
static int select_partition(const char *name)
{
	if (!strcmp(name, "baseline")) {
		retired = 4;
		disable_bit = operand = 0;
		return 0;
	}
	if (name[0] < 'A' || name[0] > 'D' || name[1])
		return -EINVAL;
	retired = name[0] - 'A';
	disable_bit = BIT(retired);
	operand = overrides[retired];
	return 0;
}
#define TAG "F13DIRECT "
static bool example, sampled, wrote;
static u32 seen;
#define say(...)                                                                                   \
	do {                                                                                       \
		if (!mock)                                                                         \
			pr_info(TAG __VA_ARGS__);                                                  \
		else if (example)                                                                  \
			pr_info("F13SIM " __VA_ARGS__);                                            \
	} while (0)
static unsigned int test;
module_param(test, uint, 0400);
static bool pulsed, mock, touched, displayed, gated, ring, frame_done, can_bind;
static void __iomem *bar;
static u32 *line;
static u32 writes, phase, original;
struct reg {
	u32 addr, val;
};
static const struct reg video[] = {{0, 0x0ce000a1},
				   {0x200, 0xe011313d},
				   {0x2240c, 2},
				   {0x22438, 4},
				   {0x610000, 0x857d0150},
				   {0x61000c, 0x150},
				   {0x614004, 0x7f61296d},
				   {0x610184, 0x7f61296d},
				   {0x610798, 0},
				   {0x6107a0, 0x101},
				   {0x6107b0, 0},
				   {0x61c804, 1},
				   {0x61c830, 0x48800},
				   {0x610aec, 0x00280167},
				   {0x610af4, 0x04280667},
				   {0x610afc, 0x042a0698},
				   {0x610b04, 0x0002006f},
				   {0x610ad4, 0x0281a5e0},
				   {UF, 0}};
/* Synthetic values are used only with test=9. The machine is never
 * touched in that case, even if it is the target. */
static struct {
	unsigned int pmc, early_probe, fault, gate, masks, lt, fb, gr, count, step, req, seen, n;
	u32 data, reads, data_writes, fb_reads;
	u64 ns, start;
	struct reg trace[20];
} m;
static u64 now(void)
{
	return mock ? m.ns : ktime_get_ns();
}
static void nap(u32 us)
{
	if (mock)
		m.ns += (u64)us * 1000;
	else if (us <= 8)
		udelay(us);
	else
		usleep_range(us, us + 12);
}
static u32 rd(u32 a)
{
	int i;
	if (!mock)
		return readl(bar + a);
	m.ns += 1000;
	if (pulsed && m.step != 1 && a != 0x200 && a != 0x2240c && a != 0x22400 && a != 0x22548 &&
	    a != 0x22554 && (a < 0x121c00 || a > 0x121c7c))
		m.early_probe++;
	if (a == 0x200)
		return m.pmc ^ (m.fault == 101);
	if (a == 0x121c70)
		return m.step && m.fault == 24 ? 0 : 1;
	if (a == 0x121c78)
		return m.step && m.fault == 25 ? 0 : 2;
	if (a == 0x121c58)
		return (m.fault == 26 || (m.step && m.fault == 27)) ? 2 : 0;
	if (a == 0x121c5c)
		return m.step && m.fault == 28 ? 1 : 0;
	if (a == 0x121c4c && m.fault == 29 && m.masks)
		return ~0U;
	if (a == 0x121c4c && m.fault == 30 && m.step == 3)
		return ~0U;
	if (a == 0x121c4c && m.fault == 31 && m.step == 1)
		return ~0U;
	if (a == 0x121c4c && m.fault == 32 && !m.masks)
		return 3;
	if (a == 0x121c4c && m.fault == 14 && m.step == 3 && m.seen++ < 450)
		return 3;
	if (a == 0x121c74 && m.step && m.fault == 33)
		return ~0U;
	if (a == 0x4188ac && m.step && m.fault == 34)
		return ~0U;
	if (a == 0x17e8d8 && m.step && m.fault == 35)
		return 0x01081006;
	if (a == 0x100800 && m.step && m.fault == 36)
		return ~0U;
	if (a == 0x22400 && pulsed && m.fault == 37)
		return ~0U;
	if (a == 0x121c4c && m.fault == 38 && m.step == 3)
		return 2;
	if (a == 0x121c4c && m.fault == 39 && m.step == 1)
		return 2;
	if (a == 0x616340)
		return (m.ns / 15625) % 1066;
	if (a == 0x616344)
		return 100;
	if (a == REQ) {
		if (!m.req)
			return m.fault == 1 ? 0x331 : 0x31;
		if (m.req == 0x3330)
			return m.fault == 15 ? 0x330 : 0x331;
		if (m.fault == 2 || m.ns - m.start < 16600000ULL)
			return 0x301;
		if (m.fault == 3 && m.ns - m.start > 27000000ULL)
			return 0x301;
		if (m.fault == 16 && m.masks)
			return 0x301;
		return 0x300;
	}
	if (a == 0x22400)
		return (m.fault == 4 || (m.fault == 40 && phase == 9)) ? 0x800 : m.gate;
	if (a == 0x121c48) {
		if (phase != 6 || writes != 8 || m.step != 3 || ++m.reads != 1 || sampled)
			m.early_probe++;
		if (m.fault == 41)
			return ~0U;
		if (m.fault == 42)
			return 0xbadf1000;
		if (m.fault == 43)
			return 0xdeadbeef;
		return m.data;
	}
	if (a == 0x22548)
		return m.fault == 5 ? 0 : ((m.masks & 1) ? disable_bit : 0);
	if (a == 0x22554)
		return m.fault == 6 ? 0 : ((m.masks & 2) ? disable_bit : 0);
	if (a == 0x121c74)
		return m.count;
	if (a == 0x121c4c)
		return (m.fault == 7 && m.step == 3) ? 3 : (m.fault == 17 && m.step == 1 ? 1 : 0);
	if (a == 0x17e8d8)
		return m.lt;
	if (a == 0x100800) {
		if (phase == 8 && ++m.fb_reads == (m.fault == 44 ? 1 : m.fault == 45 ? 2 : 99))
			return ~0U;
		return m.fb;
	}
	if (a == 0x4188ac)
		return m.gr;
	if (a == 0x17e8dc)
		return (m.lt == 3 && m.fault != 9) ? 0x2136002a : 0x21360038;
	if (a == 0x10a7c0 || a == 0x10a7c4)
		return m.fault == 18 ? 4 : 0;
	if (a == 0x11020c || a == 0x11120c || a == 0x11220c || a == 0x11320c) {
		if (m.masks && a == 0x11020c + 0x1000 * retired)
			m.early_probe++;
		return (m.fault == 10 && m.masks) ? 128 : 256;
	}
	if (a == UF && m.masks && m.fault == 11)
		return 16;
	for (i = 0; i < ARRAY_SIZE(video); i++)
		if (a == video[i].addr)
			return video[i].val ^ (m.fault == 100 + i);
	return ~0U;
}
static void put(u32 a, u32 v)
{
	writes++;
	if (!mock) {
		writel(v, bar + a);
		return;
	}
	if (m.n < ARRAY_SIZE(m.trace))
		m.trace[m.n++] = (struct reg){a, v};
	switch (a) {
	case 0x200:
		if (m.fault == 22 && !(v & 0x20))
			break;
		if (m.fault == 23 && (v & 0x20))
			break;
		m.pmc = v;
		break;
	case REQ:
		m.req = v;
		m.start = m.ns;
		break;
	case 0x22400:
		m.gate = v;
		break;
	case 0x225c8:
		m.masks |= 1;
		break;
	case 0x225d4:
		m.masks |= 2;
		break;
	case 0x121c48:
		if (!sampled || !wrote || m.step != 3 || ++m.data_writes != 1 || writes != 9)
			m.early_probe++;
		m.data = v;
		break;
	case 0x121c4c:
		if (v == 1 && (m.data != 0x503b4b49 || !sampled || m.reads != 1))
			m.early_probe++;
		m.step = v;
		if (v == 3 && m.fault != 8)
			m.count = 3;
		break;
	case 0x17e8d8:
		if (m.fault != 19)
			m.lt = v;
		break;
	case 0x100800:
		if (m.fault != 20)
			m.fb = v;
		break;
	case 0x4188ac:
		if (m.fault != 21)
			m.gr = v;
		break;
	}
}
static u32 row(void)
{
	u32 a = rd(0x616340), b = rd(0x616344);
	return a == ~0U || b == ~0U ? ~0U : a & 0xffff;
}
static bool screen(u32 req)
{
	int i;
	for (i = 0; i < ARRAY_SIZE(video); i++)
		if (rd(video[i].addr) != video[i].val)
			return false;
	return !(rd(0x10a7c0) & 4) && !(rd(0x10a7c4) & 4) && rd(REQ) == req;
}
static bool layout(u32 n)
{
	u32 mask = n == 4 ? 0 : disable_bit;
	unsigned int i;
	if (rd(0x22548) != mask || rd(0x22554) != mask || rd(0x121c74) != n || rd(0x17e8d8) != n ||
	    rd(0x100800) != n || rd(0x4188ac) != n ||
	    rd(0x17e8dc) != (n == 4 ? 0x21360038 : 0x2136002a))
		return false;
	for (i = 0; i < 4; i++)
		if (!(mask & BIT(i)) && rd(0x11020c + 0x1000 * i) != 256)
			return false;
	return true;
}
static void snapshot(const char *stage)
{
	u32 x = rd(0x22548), y = rd(0x22554), n = rd(0x121c74);
	u32 l = rd(0x17e8d8), f = rd(0x100800), g = rd(0x4188ac), z = rd(0x17e8dc);
	u32 r = rd(REQ), h = rd(0x61000c), u = rd(UF);
	say("%s part=%08x mc=%08x count=%08x ltc=%08x fb=%08x gr=%08x cfg=%08x req=%08x head=%08x "
	    "uf=%08x\n",
	    stage, x, y, n, l, f, g, z, r, h, u);
}
static bool edge(void)
{
	unsigned int i;
	u64 start = now();
	bool near_end = false;
	for (i = 0; i < 4000 && now() - start < 75000000ULL; i++) {
		u32 v = row();
		if (v >= 1066 || rd(REQ) != (displayed ? 0x331 : 0x31))
			return false;
		if (v > 950 && v < 1064)
			near_end = true;
		if (near_end && v >= 1 && v <= 8)
			return true;
		nap(v > 1050 || (near_end && v < 8) ? 3 : 45);
	}
	return false;
}
static bool wait_req(u32 normal, u32 moving, u64 span)
{
	u64 t = now(), first = 0;
	int i;
	for (i = 0; i < 1100 && now() - t < 125000000ULL; i++) {
		u32 v = rd(REQ);
		if (v == normal) {
			if (!first)
				first = now();
			if (now() - first >= span)
				return true;
		} else if (first || v != moving)
			return false;
		nap(150);
	}
	return false;
}
static bool ring_idle(void)
{
	unsigned int i;
	for (i = 0; i < 1000; i++) {
		u32 cmd = rd(0x121c4c);
		if (cmd == ~0U)
			return false;
		if (!(cmd & 0x3f))
			return true;
		nap(8);
	}
	return false;
}
/* 0x200[5] only. Restore its original value immediately. Do not access
 * the ring while the bit is clear. No further experiment on mismatch. */
#define PMC 0x200
#define PIBUS 0x20U
#define EXPECT 0xe011313dU
static bool pulse_pibus(void)
{
	u32 before, off, on;
	before = rd(PMC);
	if (before != EXPECT || rd(REQ) != 0x300 || rd(UF) || rd(0x121c4c) != 0)
		return false;
	pulsed = true;
	if (!mock)
		preempt_disable();
	put(PMC, before & ~PIBUS);
	off = rd(PMC);
	if (mock)
		nap(20);
	else
		udelay(20);
	/* Don't rewrite an unreadable or unrelated PMC value. */
	if (off == (before & ~PIBUS))
		put(PMC, before);
	on = rd(PMC);
	if (!mock)
		preempt_enable();
	say("pmc before=%08x low=%08x restored=%08x\n", before, off, on);
	return off == (before & ~PIBUS) && on == before;
}
static bool ring_cmd_done(u32 op)
{
	unsigned int i;
	u32 v = ~0U;
	u64 t = now();
	for (i = 0; i < 1000; i++) {
		v = rd(0x121c4c);
		if (v == ~0U || (v & 63) != op)
			break;
		nap(8);
	}
	say("cmd=%u last=%08x us=%llu\n", op, v, (now() - t) / 1000);
	if (!(v & 63))
		return true;
	if (v != ~0U) {
		u32 a = rd(0x121c58), b = rd(0x121c5c);
		say("busy op=%u intr=%08x/%08x\n", op, a, b);
	}
	return false;
}
static bool stations(u32 n)
{
	u32 h = rd(0x121c70), c = rd(0x121c74), g = rd(0x121c78);
	u32 a = rd(0x121c58), b = rd(0x121c5c);
	say("stations hub=%08x fbp=%08x gpc=%08x intr=%08x/%08x\n", h, c, g, a, b);
	return h == 1 && c == n && g == 2 && !a && !b;
}
/* F13 6d45 / 6d7a / 6d83 / 702a..7064. Do NOT probe display,
 * memory or GR stations after resetting PIBUS until CMD 1 has cleared.
 * After resetting a ring, it must be started even if count already reads 3. */
static int switch_one(void)
{
	u32 count, val, gate, x, y;
	int ret = -EIO;
	phase = 3;
	gate = rd(0x22400);
	if (gate != original || !screen(0x300) || !layout(4) || !stations(4) || !pulse_pibus())
		return ret;
	nap(50);
	if (rd(PMC) != EXPECT || rd(0x22400) != gate || rd(0x2240c) != 2)
		return ret;
	/* FOUR: leave bit 11 at zero on the direct 4->3 path. */
	if (gate || writes != 3 || rd(0x22400) != 0 || rd(0x2240c) != 2 || rd(PMC) != EXPECT)
		goto finish;
	phase = 4;
	touched = true;
	put(0x225c8, operand);
	put(0x225d4, operand);
	nap(50);
	x = rd(0x22548);
	y = rd(0x22554);
	say("masks part=%08x mc=%08x\n", x, y);
	if (x != disable_bit || y != disable_bit || rd(PMC) != EXPECT)
		goto finish;
	nap(800);
	if (rd(0x22548) != disable_bit || rd(0x22554) != disable_bit)
		goto finish;
	phase = 5;
	ring = true;
	put(0x122204, 1);
	put(0x121c60, 0);
	val = rd(0x121c4c);
	if (val & 63) {
		say("not idle before command 3: %08x\n", val);
		goto finish;
	}
	put(0x121c4c, 3);
	if (!ring_cmd_done(3))
		goto finish;
	phase = 6;
	if (writes != 8 || sampled)
		goto finish;
	seen = rd(0x121c48);
	if (seen == ~0U || (seen >> 16) == 0xbadf || seen == 0xdeadbeef) {
		say("invalid word=%08x\n", seen);
		goto finish;
	}
	sampled = true;
	wrote = seen != 0x503b4b49;
	if (wrote)
		put(0x121c48, 0x503b4b49);
	put(0x121c4c, 1);
	put(0x122204, 2);
	nap(6);
	if (!ring_cmd_done(1))
		goto finish;
	nap(800);
	phase = 7;
	if (!stations(3) || rd(PMC) != EXPECT)
		goto finish;
	count = rd(0x121c74);
	if (count != 3 || rd(0x22548) != disable_bit || rd(0x22554) != disable_bit ||
	    !screen(0x300))
		goto finish;
	/* Do not write to stations that still give invalid answers. */
	x = rd(0x17e8d8);
	y = rd(0x100800);
	val = rd(0x4188ac);
	say("before distribution ltc=%08x fb=%08x gr=%08x\n", x, y, val);
	if ((x != 4 && x != 3) || (y != 4 && y != 3) || (val != 4 && val != 3))
		goto finish;
	for (x = 0; x < 4; x++)
		if (x != retired && rd(0x11020c + 0x1000 * x) != 256)
			goto finish;
	if (rd(0x121c74) != count || !screen(0x300))
		goto finish;
	/* F13 73e3..7402. Do not read the retired partition. */
	phase = 8;
	put(0x17e8d8, count);
	if (rd(0x17e8d8) != count || rd(0x121c74) != count)
		goto finish;
	put(0x100800, count);
	val = rd(0x100800);
	if (val != count)
		goto finish;
	/* MIN17. Omit only the write-back at F13 offset 73f5. */
	val = rd(0x100800);
	if (val != count)
		goto finish;
	put(0x4188ac, val);
	nap(150);
	phase = 9;
	snapshot("copies");
	if (layout(3) && screen(0x300))
		ret = 0;
finish:
	val = rd(0x22400);
	say("probe observed=%08x wrote=%u gate_end=%08x\n", seen, wrote, val);
	if (!sampled || val || rd(0x22400) != 0 || writes != 13 + (u32)wrote)
		return -EIO;
	return ret;
}
/* Nine passes from the lab memory test, on the one
 * exclusively reserved firmware frame, followed by a clear. This does
 * not access the private POST trials' five PRAMIN windows. */
static u32 pattern(unsigned int pass, u32 i)
{
	switch (pass) {
	case 0:
	case 8:
		return 0x00948f00;
	case 1:
		return 0x00cccccc;
	case 2:
		return 0x00de382b;
	case 3:
		return 0x00940000 | (((i / 64) % 256) << 8);
	case 4:
		return 0xaaaaaaaa;
	case 5:
		return 0x55555555;
	case 6:
		return i * 0x9e3779b1U;
	case 7:
		return ~(i * 0x9e3779b1U);
	default:
		return 0;
	}
}

static void compare_word(u32 want, u32 got)
{
	u32 diff = got ^ want;
	if (diff) {
		bad_words++;
		xor_bits |= diff;
	}
}

/* In the sample series use ordinary RAM for a full pattern pass. */
static u32 *sim_fb;
static int frame(u32 n)
{
	void __iomem *fb = NULL;
	u32 x, y, pass;
	int rc = -EIO;
	if (!screen(0x300) || !layout(n))
		return -EIO;
	if (mock && !sim_fb) {
		if (m.fault == 12 || m.fault == 13)
			return -EIO;
		if (m.fault == 46)
			compare_word(0xcccccc, 0xcceccc);
		frame_done = true;
		return bad_words && n == 3 ? -EILSEQ : 0;
	}
	if (!mock) {
		fb = ioremap_wc(frame_addr, F13_LEN);
		if (!fb)
			return -ENOMEM;
	}
	for (pass = 0; pass < 10; pass++) {
		u32 prev = bad_words;
		if (!screen(0x300) || !layout(n))
			goto out;
		for (y = 0; y < 480; y++) {
			for (x = 0; x < 640; x++)
				line[x] = pattern(pass, 640 * y + x);
			if (mock)
				memcpy(sim_fb + 640 * y, line, 2560);
			else
				memcpy_toio(fb + 2560 * y, line, 2560);
			if (!(y & 31))
				cond_resched();
		}
		mb();
		for (y = 0; y < 480; y++) {
			if (mock) {
				memcpy(line, sim_fb + 640 * y, 2560);
				if (m.fault == 46 && pass == 1)
					for (x = 0; x < 640; x += 8)
						line[x] ^= 0x2000;
			} else
				memcpy_fromio(line, fb + 2560 * y, 2560);
			for (x = 0; x < 640; x++)
				compare_word(pattern(pass, 640 * y + x), line[x]);
			if (!(y & 31))
				cond_resched();
		}
		say("frame pass=%u words=307200 bad=%u\n", pass, bad_words - prev);
	}
	if (!screen(0x300) || !layout(n))
		goto out;
	frame_done = true;
	/* A baseline measures an existing fault. Never resume on a bad
	 * post-switch sample, even if the final all-zero clear passed. */
	rc = bad_words && n == 3 ? -EILSEQ : 0;
out:
	if (fb)
		iounmap(fb);
	return rc;
}
static int perform(void)
{
	int ret;
	u32 target = 4, v;
	u64 t;
	phase = 1;
	original = rd(0x22400);
	snapshot("before");
	say("baseline gate=%08x\n", original);
	if (original != 0 || !screen(0x31) || !layout(4) || !ring_idle() || !edge())
		return -ENODEV;
	nap(600);
	if (!screen(0x31) || !layout(4) || !edge())
		return -ENODEV;
	if (!mock)
		preempt_disable();
	v = row();
	if (v > 11 || rd(REQ) != 0x31 || rd(UF)) {
		if (!mock)
			preempt_enable();
		return -EAGAIN;
	}
	phase = 2;
	can_bind = false;
	t = now();
	put(REQ, 0x3300);
	(void)rd(REQ);
	if (!mock)
		preempt_enable();
	ret = -ETIMEDOUT;
	if (wait_req(0x300, 0x301, 32000000ULL) && screen(0x300) && layout(4) &&
	    (mock || !signal_pending(current))) {
		say("paused line=%u verified_us=%llu\n", v, (now() - t) / 1000);
		if (!disable_bit) {
			phase = 11;
			ret = frame(4);
			if (ret || !frame_done || !screen(0x300) || !layout(4))
				return -EIO;
			phase = 12;
			goto resume;
		}
		ret = switch_one();
	}
	if (pulsed && ret)
		return ret;
	if (!touched) {
		/* No mask command. Only here is returning to four valid. */
		if (gated || !layout(4) || rd(0x22400) != original)
			return -EIO;
		goto resume;
	}
	if (ret)
		return ret;
	phase = 10;
	nap(10000);
	if (!layout(3) || !screen(0x300) || rd(0x22400) || rd(0x121c4c) || !stations(3))
		return -EIO;
	say("excluded=%c active=%x total=768 MiB\n", (int)(retired + 'A'), 15U ^ disable_bit);
	phase = 11;
	ret = frame(3);
	if (ret)
		return ret;
	phase = 12;
	if (!layout(3) || !screen(0x300) || !frame_done)
		return -EIO;
	target = 3;
resume:
	put(REQ, 0x3330);
	displayed = true;
	if (!wait_req(0x331, 0x330, 1000000ULL) || !screen(0x331) || !layout(target) || !edge())
		return -EIO;
	if (!mock)
		msleep(2300);
	if (!screen(0x331) || !edge() || !layout(target) || rd(0x22400) != original)
		return -EIO;
	if (target == 3 && (!sampled || writes != 14 + (u32)wrote || !stations(3) || rd(0x121c4c)))
		return -EIO;
	snapshot("restored");
	can_bind = true;
	if (!ret && frame_done)
		phase = 13;
	return ret;
}
static void init_state(void)
{
	can_bind = true;
	pulsed = touched = displayed = gated = ring = frame_done = false;
	sampled = wrote = false;
	seen = ~0U;
	bad_words = xor_bits = 0;
	writes = phase = 0;
}
static const struct reg success[] = {
    {REQ, 0x3300}, {PMC, 0xe011311d}, {PMC, 0xe011313d}, {0x225c8, 0},		 {0x225d4, 0},
    {0x122204, 1}, {0x121c60, 0},     {0x121c4c, 3},	 {0x121c48, 0x503b4b49}, {0x121c4c, 1},
    {0x122204, 2}, {0x17e8d8, 3},     {0x100800, 3},	 {0x4188ac, 3},		 {REQ, 0x3330}};
static int simulate_one(void)
{
	unsigned int id, good = 0, stop = 0, locked = 0;
	mock = true;
	static const u32 inputs[] = {0x503b4b49, 0, 0x503b4b48};
	int j;
	for (j = 0; j < ARRAY_SIZE(inputs); j++)
		for (id = 0; id <= 45 + ARRAY_SIZE(video); id++) {
			int rc, i;
			u32 masks = 0;
			init_state();
			memset(&m, 0, sizeof(m));
			m.pmc = EXPECT;
			m.count = m.lt = m.fb = m.gr = 4;
			m.data = inputs[j];
			m.fault = id <= 45 ? id : 100 + id - 46;
			example = id == 0;
			rc = perform();
			if (example) {
				say("end rc=%d phase=%u writes=%u pulse=%u touched=%u ring=%u "
				    "frame=%u resume=%u bind=%u\n",
				    rc, phase, writes, pulsed, touched, ring, frame_done, displayed,
				    can_bind);
				example = false;
				pr_info(TAG "mock-start word=%08x writes=%u\n", inputs[j], writes);
			}
			if ((rc == 0) != (id == 0 || id == 14) || writes != m.n ||
			    (rc == 0 &&
			     (!can_bind || !displayed || !frame_done || !touched || phase != 13 ||
			      !ring || !pulsed || writes != 14 + (u32)wrote || !sampled ||
			      seen != inputs[j] || wrote != (j != 0) || m.reads != 1 ||
			      m.data_writes != wrote || m.fb_reads != 2)) ||
			    m.early_probe || (rc && pulsed && can_bind) ||
			    (rc && !pulsed && !can_bind) ||
			    (pulsed && rc && displayed &&
			     (phase != 12 || !frame_done || can_bind)) ||
			    (touched && !pulsed) || (displayed && touched && !frame_done)) {
				pr_err(TAG "bad model id=%u rc=%d phase=%u writes=%u\n", id, rc,
				       phase, writes);
				return -EINVAL;
			}
			for (i = 0; i < m.n; i++) {
				u32 a = m.trace[i].addr, v = m.trace[i].val;
				int k = i + (i >= 8 && !j);
				if (rc == 0 &&
				    (k >= ARRAY_SIZE(success) || a != success[k].addr ||
				     v != ((k == 3 || k == 4) ? operand : success[k].val)))
					return -EINVAL;
				if (id == 0)
					pr_info(TAG "mock-write %u %06x %08x\n", i + 1, a, v);
				switch (a) {
				case PMC:
					if ((i != 1 && i != 2) ||
					    v != (i == 1 ? (EXPECT & ~PIBUS) : EXPECT))
						return -EINVAL;
					break;
				case REQ:
					if (v != 0x3300 && v != 0x3330)
						return -EINVAL;
					break;
				case 0x22400:
					return -EINVAL;
				case 0x225c8:
				case 0x225d4:
					if (v != operand)
						return -EINVAL;
					masks++;
					break;
				case 0x122204:
				case 0x121c60:
				case 0x121c48:
				case 0x121c4c:
					break;
				case 0x17e8d8:
				case 0x100800:
				case 0x4188ac:
					if (v != 3 || m.count != 3 || masks != 2 || m.step != 1)
						return -EINVAL;
					break;
				default:
					return -EINVAL;
				}
			}
			if (masks != (touched ? 2 : 0))
				return -EINVAL;
			if ((id == 7 || id == 30 || id == 38) &&
			    (phase != 5 || m.step != 3 || writes != 8))
				return -EINVAL;
			if ((id == 17 || id == 31 || id == 39) &&
			    (phase != 6 || m.step != 1 || writes != 10 + (u32)wrote))
				return -EINVAL;
			if ((id == 22 || id == 23 || id == 37) && touched)
				return -EINVAL;
			if (id >= 41 && id <= 43 &&
			    (sampled || m.step != 3 || writes != 8 || m.reads != 1 || can_bind))
				return -EINVAL;
			if (rc)
				stop++;
			else
				good++;
			if (!can_bind)
				locked++;
		}
	pr_info(TAG "model PASS success=%u stopped=%u held=%u\n", good, stop, locked);
	return 0;
}
static int simulate(void)
{
	static const char *const names[] = {"A", "B", "C", "D", "baseline"};
	unsigned int j, fault;
	mock = true;
	if (!select_partition("") || !select_partition("AB") || !select_partition("E"))
		return -EINVAL;
	for (j = 0; j < ARRAY_SIZE(names); j++) {
		if (select_partition(names[j]))
			return -EINVAL;
		if (j < 4 && (disable_bit != BIT(j) || (operand & 0xff) != disable_bit ||
			      (operand >> 24) != 256 - disable_bit || simulate_one()))
			return -EINVAL;
		for (fault = 0; fault <= 1; fault++) {
			int rc;
			example = false;
			init_state();
			memset(&m, 0, sizeof(m));
			m.pmc = EXPECT;
			m.count = m.lt = m.fb = m.gr = 4;
			m.data = 0x503b4b49;
			m.fault = fault ? 46 : 0;
			rc = perform();
			if (!frame_done || bad_words != fault || xor_bits != fault * 0x2000 ||
			    m.early_probe)
				return -EINVAL;
			if (j == 4) {
				if (rc || touched || ring || pulsed || writes != 2 || !can_bind ||
				    !displayed || m.count != 4)
					return -EINVAL;
			} else if (fault) {
				if (rc != -EILSEQ || can_bind || displayed)
					return -EINVAL;
			} else if (rc || !can_bind || !displayed || m.count != 3)
				return -EINVAL;
		}
	}
	pr_info(TAG "PASS baseline, A/B/C/D and mismatch stop\n");
	return 0;
}
static void report_result(int ret, const char *choice)
{
	say("result omit=%s words=%u bad=%u xor=%08x\n", choice, frame_done ? 3072000U : 0U,
	    bad_words, xor_bits);
	say("end rc=%d phase=%u writes=%u pulse=%u touched=%u ring=%u frame=%u resume=%u bind=%u\n",
	    ret, phase, writes, pulsed, touched, ring, frame_done, displayed, can_bind);
}
static int simulate_frames(void)
{
	int rc = -EINVAL;
	int j;
	static const char *const cases[] = {"baseline", "A", "B", "C", "D", "baseline", "A"};
	line = kmalloc(2560, GFP_KERNEL);
	sim_fb = kvzalloc(F13_LEN, GFP_KERNEL);
	if (!line || !sim_fb) {
		rc = -ENOMEM;
		goto out;
	}
	for (j = 0; j < ARRAY_SIZE(cases); j++) {
		int result;
		bool inject = j >= 5, fail = j == 6;
		if (select_partition(cases[j]))
			goto out;
		init_state();
		memset(&m, 0, sizeof(m));
		m.pmc = EXPECT;
		m.count = m.lt = m.fb = m.gr = 4;
		m.fault = inject ? 46 : 0;
		m.data = j == 4 ? 0 : 0x503b4b49;
		example = true;
		pr_info(TAG "sample begin %s\n", cases[j]);
		result = perform();
		report_result(result, cases[j]);
		pr_info(TAG "sample end\n");
		if (!frame_done || bad_words != (inject ? 38400 : 0) ||
		    xor_bits != (inject ? 0x2000 : 0) || can_bind == fail || displayed == fail ||
		    result != (fail ? -EILSEQ : 0))
			goto out;
	}
	pr_info(TAG "PASS frame 3072000 comparisons bad=38400 xor=00002000\n");
	rc = 0;
out:
	kvfree(sim_fb);
	sim_fb = NULL;
	kfree(line);
	line = NULL;
	return rc;
}
static int __init live_init(void)
{
	struct pci_dev *p;
	typeof(&gf114_f13_lab_guard_v1) guard_ready;
	int ret = -ENODEV;
	if (test == 9) {
		ret = simulate();
		return ret ?: simulate_frames();
	}
	if (test != 1415 || select_partition(omit))
		return -EINVAL;
	init_state();
	p = find_card();
	if (!p)
		return ret;
	guard_ready = symbol_get(gf114_f13_lab_guard_v1);
	if (!guard_ready) {
		pci_dev_put(p);
		return -EPERM;
	}
	device_lock(&p->dev);
	if (!guard_ready(p))
		goto out;
	if (!exact_card(p))
		goto out;
	frame_addr = boot_address(p);
	bar = ioremap(pci_resource_start(p, 0), 0x61d000);
	if (!bar)
		goto out;
	line = kmalloc(2560, GFP_KERNEL);
	if (!line) {
		iounmap(bar);
		goto out;
	}
	ret = perform();
	report_result(ret, omit);
	kfree(line);
	iounmap(bar);
out:
	device_unlock(&p->dev);
	/* Keep a reference on an uncertain state. A failed module_init does
	 * not keep this worker loaded. The guard must survive that failure. */
	if (can_bind)
		symbol_put(gf114_f13_lab_guard_v1);
	else
		pr_err(TAG "HOLD guard pinned until shutdown\n");
	pci_dev_put(p);
	return ret;
}
static void __exit live_exit(void)
{
}
module_init(live_init);
module_exit(live_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("GF114 F13 guarded single partition experiment");
