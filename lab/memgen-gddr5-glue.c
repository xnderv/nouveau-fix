/* DRIVER SIDE OF THE GDDR5 MEMORY SCRIPT GENERATOR (08.12.2026): what ties the core (lab/memgen-gddr5-core.c) to the lab
 * driver. This file is not compiled on its own: lab/memgen-gddr5-driver.py puts the text between the HEAD and TAIL
 * markers below into fb/ramgf100.c of the lab tree around the core and adds the calls. First round (08.12): a dry run
 * only. Second (09.12): where the built script is the recorded one word for word, the PMU gets the built words. Third
 * (09.12): the run by our rules - our host writes and the built script instead of the recorded ones. Fourth (09.12):
 * everything by the generator - the route, the one-time work after power-on and every step, nothing from a recording. */

/* LAB_G5_GLUE_HEAD */
/* =================== LAB 08.12: GDDR5 memory scripts built from the VBIOS and the register state ===================
 * (docs/2026-12-08/gddr5-generator.md) The GDDR5 counterpart of the DDR3 generator above. The core below builds the
 * script NVIDIA's driver would build for a memory transition, and the host writes around it, from the VBIOS tables and
 * the registers as they are at that moment. Checked offline (lab/memgen-gddr5-ctest.sh): this C text gives the same
 * output as the reference generator in every case tried, and the reference reproduces 130 of the 135 distinct scripts
 * of NVIDIA's 390 driver recorded on 13 GDDR5 boards word for word (the other five are one GF100 board).
 * First round on hardware: a DRY RUN. Nothing built is executed and no register is written by this code. On a board
 * with recorded scripts, at every recorded memory step the driver
 *   1) reads from the recorded script what it was built for (target level, level of the memory supply voltage, frame
 *      gap wait) and builds the same transition from the live registers;
 *   2) compares the built script with the recorded one token by token, twice: the script a run by our rules would
 *      execute here (built from the registers before the recorded host writes, with our own host writes applied in
 *      mind: those after the previous script and those before this one), and the script built from the registers
 *      right before the recorded one runs, that is after the recorded host writes;
 *   3) compares our host writes with the recorded ones by their result: after the recorded writes are made, the
 *      registers ours touch should hold our values. The recorded lists hold the host writes NVIDIA's driver made
 *      between two scripts, so what follows one script is often found in the list of the next step.
 * The switch itself stays with the recorded scripts exactly as before. Where the generator applies is decided from the
 * VBIOS alone: lab_g5_parse() refuses tables it does not know.
 * What to expect: a recorded step is the script NVIDIA built in the state its own driver was in at that moment. A built
 * script follows the registers as they are now, so it is the same only while the card is in that state. Our own card:
 * the recorded step "A 135->324" is NVIDIA's first script after boot (it raises the memory supply voltage, and its host
 * writes upload the training patterns); in later rounds NVIDIA's own driver builds a shorter script for the same
 * switch, and so does this code. lab/memgen-gddr5-gluetest.sh prints the log this code gives on a card emulated from
 * the recordings: the log of the real card is to be read against it.
 * lab_mem_g5: 2 dry run (default), 0 off; can be changed on the fly (it is read once per memory step).
 * 09.12, after the dry run on our own card (13 of 18 steps built word for word): lab_mem_g5 = 1 is the dry run plus the
 * first step of executing what is built. When a recorded step is put together for the PMU, the script a run by our
 * rules would execute there is built first; only if it is the recorded script word for word, the PMU script is put
 * together from the BUILT words instead of the recorded array. The PMU gets the same words either way: what the
 * experiment checks is the way from the generator's buffer to the PMU, nothing else. The host writes stay the recorded
 * ones; a step whose built script differs in a single word runs the recorded script exactly as before (lines
 * "LAB g5 run"). Nothing else in this code writes a register or touches the PMU.
 * 09.12, after that experiment ran clean on our card (13 of 18 steps from the built words): lab_mem_g5 = 3 is THE RUN BY
 * OUR RULES. A memory step is computed and executed by the generator: our host writes before the script, the script
 * built from the registers as they are after those writes, our host writes after it. The recorded host writes of the
 * step are not made and its recorded script is not executed. What the generator does not decide yet is still taken
 * from the recording: the order of the steps (the plan of the board) and what each step is for - target level, level
 * of the memory supply voltage, frame gap wait, wrapper of the voltage change - read from the recorded script by
 * lab_g5_classify().
 * Steps that stay recorded, exactly as with lab_mem_g5 = 2:
 *  - every step until a recorded step that uploads the training patterns has run since the module was loaded. That
 *    step is NVIDIA's first script after boot; its host writes carry the one-time work (patterns, PLL power,
 *    0x137360). The generator knows these writes (lab_g5_boot) and makes none of them: two of NVIDIA's one-time
 *    writes are not understood (0x10f440, 0x10f160) and the recorded replay has never made them either.
 *    That such a step has run is a note kept in software, and a note can go stale (a resume from suspend runs the
 *    VBIOS scripts again). So the card is asked as well, at every step: if a one-time write that follows a rule
 *    (lab_g5_boot: power of the memory PLL, the frequency range bit) would still change a register, the card is as
 *    the VBIOS leaves it, the note is dropped and the steps stay recorded until the recorded upload step has run;
 *  - every step after a step by our rules has failed after its script (the memory clock is not at the target, or
 *    our host writes after the script could not be built), until the recorded upload step has run again;
 *  - a step where something is not as expected: the recorded script cannot be read or waits on other partitions than
 *    the hardware shows; the build fails or carries a remark about a case outside the recordings; a host write goes
 *    to a register outside the known list; after our host writes a register does not hold what was written; the
 *    script built after the writes differs from the one predicted before them in more than the hardware's own
 *    readings; the interpreter refuses the script or it does not fit the PMU. Our host writes, if already made, are
 *    taken back in reverse order first.
 * Order inside a step by our rules. lab_replay_calc: read the recorded script; predict in mind (our host writes left
 * from a recorded step before, those before this script, the script); make the host writes; build the script again
 * from the live registers and hand THAT to the interpreter. lab_replay_prog: no recorded host writes; the PMU runs the
 * script; the memory clock must be at the target (else nothing more is written and the step fails); our host writes
 * after the script, built from the live registers. Lines "LAB g5 full"; every distinct executed script that is not
 * the recorded one word for word is printed in full once, with the registers it was built from.
 * lab_mem_g5_dump: how many more built scripts are printed in full together with the registers they were built from.
 * A script is printed when it differs from the recorded one in more than the hardware's own readings, once each.
 * 09.12, after the run by our rules went clean on our card (17 of 18 steps): lab_mem_g5 = 4 is EVERYTHING BY THE
 * GENERATOR. Nothing of a memory level change is taken from a recording. What the recorded steps still dictated with
 * lab_mem_g5 = 3, and who decides it now:
 *  - the one-time work of NVIDIA's driver between power-on and its first script (the recorded first step carried most
 *    of it in its host writes): made here before the first step, from lab_g5_boot() - the upload of the training
 *    patterns from the VBIOS tables, the writes that follow a rule, and the three that are only repeated without a
 *    rule or without understanding (0x137360 = 1; 0x10f440 and 0x10f160 - these two no recorded step has ever made on
 *    a card under this driver, lab_mem_g5_const = 0 leaves them out);
 *  - what a step is for and the route, that is how many scripts and to which levels: lab_g5_route() in the core. The
 *    memory voltage fields are those of the highest level in every script (INFERRED from our board, see there);
 *  - the fallback: there is no recorded step behind a generated one. A step that cannot be built, or where something
 *    is not as expected before the script runs, is refused with our host writes taken back, and the level change is
 *    left to the recorded steps of the board where it has them (lab_replay_calc goes on to the board's plan); a board
 *    without them keeps memory where it is. The one-time work is not taken back.
 * A step itself goes as with lab_mem_g5 = 3: everything in mind first, one line as the last thing before a write, the
 * host writes, the read-back, the script once more from the live registers (that one goes to the PMU if it is the
 * predicted one but for the hardware's own readings), after the script the clock check and our host writes. The caller
 * asks again until memory runs at the wanted level. Lines "LAB g5 auto"; every distinct executed script is printed in
 * full once with the registers it was built from. */
static uint lab_mem_g5 = 2;
module_param(lab_mem_g5, uint, 0644);
MODULE_PARM_DESC(lab_mem_g5, "LAB: GDDR5 memory script generator: 2 dry run - at every recorded memory step build the same transition from the VBIOS and the live registers and compare it with the recording in the log, the switch itself stays with the recorded scripts (default); 1 the same, and where the built script is the recorded one word for word the PMU gets the built words (the host writes stay the recorded ones); 3 the run by our rules - our host writes and the built script instead of the recorded ones at every step after the recorded step that uploads the training patterns has run (a step where anything is not as expected goes the recorded way); 4 everything by the generator - the route, every script with its host writes and the one-time work after power-on are built from the VBIOS and the live registers, nothing is taken from a recording (a refused step leaves the level change to the recorded steps of the board); 0 off");
static int lab_mem_g5_dump = 8;
module_param(lab_mem_g5_dump, int, 0644);
MODULE_PARM_DESC(lab_mem_g5_dump, "LAB: how many more built GDDR5 memory scripts are printed in full with the registers they were built from; printed are those that differ from the recorded ones in more than the readings of the hardware itself, each once (counts down, default 8)");
static uint lab_mem_g5_const = 1;
module_param(lab_mem_g5_const, uint, 0644);
MODULE_PARM_DESC(lab_mem_g5_const, "LAB: lab_mem_g5=4, the one-time work after power-on: 1 make the two constant writes of NVIDIA's driver whose meaning is not understood as well (0x10f440 = 0x22f84f10, bit 4 of 0x10f160; default), 0 leave these two out");

/* LAB_G5_GLUE_TAIL */
#define LAB_G5_IN_MAX	768
#define LAB_G5_SEEN_MAX	32
static struct lab_g5 lab_g5_gen;
static struct lab_g5_board lab_g5_brd;
static bool lab_g5_ok;			/* the VBIOS was read: the generator applies to this card (lab_g5_probe) */
static bool lab_g5_live;		/* the recorded step in work was read and built ahead: the later stages compare */
static u32 lab_g5_ascr[LAB_G5_SCR_MAX], lab_g5_nascr;		/* the script built ahead */
static u32 lab_g5_apre[2 * LAB_G5_HOST_MAX][2], lab_g5_napre;	/* our host writes between the scripts: those left
								 * from the previous step, then those before this script */
static u32 lab_g5_nleft;					/* ... how many of them are left from the previous step */
static u32 lab_g5_apost[LAB_G5_HOST_MAX][2], lab_g5_napost;	/* our host writes after it: built ahead ... */
static u32 lab_g5_spost[LAB_G5_HOST_MAX][2], lab_g5_nspost;	/* ... and built from the registers after the script ran */
static bool lab_g5_pend;		/* lab_g5_spost is of the step just done: a run by our rules would have made them */
static u32 lab_g5_in[LAB_G5_IN_MAX][2], lab_g5_nin;		/* registers the build in work read, in the order read */
static u32 lab_g5_seen[LAB_G5_SEEN_MAX], lab_g5_nseen;		/* built scripts already printed in full */
static char lab_g5_buf[640];
static u32 lab_g5_xscr[LAB_G5_SCR_MAX];	/* lab_mem_g5 = 1: the built words the PMU script is put together from */
static struct lab_step lab_g5_xstep;	/* ... the recorded step with these words in place of the recorded array */
static u32 lab_g5_xbuilt, lab_g5_xrec;	/* ... steps put together from the built words / from the recorded array */
static const char *lab_g5_tag = "dry";	/* what the lines of the comparison and of the full print are headed with */
/* lab_mem_g5 = 3, the run by our rules */
#define LAB_G5_FW_MAX	(2 * LAB_G5_HOST_MAX)
static bool lab_g5_booted;		/* a recorded step that uploads the training patterns has run since the module was
					 * loaded, and nothing since has said that the card is as after power-on again */
static bool lab_g5_full;		/* the step in work goes by our rules: our host writes before the script are made and
					 * the script built after them is the one handed to the interpreter */
static u32 lab_g5_fw[LAB_G5_FW_MAX][2], lab_g5_fold[LAB_G5_FW_MAX];	/* our host writes before the script (address, value)
									 * and what each register held before */
static u32 lab_g5_nfw, lab_g5_fleft;	/* ... their number, and how many of them are left from the recorded step before */
static u32 lab_g5_fpred[LAB_G5_SCR_MAX], lab_g5_nfpred;	/* the script predicted before the host writes */
static u32 lab_g5_fin[LAB_G5_IN_MAX][2], lab_g5_nfin;	/* registers the build of the executed script read */
static u32 lab_g5_fseen[LAB_G5_SEEN_MAX], lab_g5_nfseen;	/* executed scripts already printed in full */
static u32 lab_g5_fdiff, lab_g5_fmemx;	/* the executed script against the predicted one (lab_g5_dry_class); memx words */
static u32 lab_g5_cours, lab_g5_cearly, lab_g5_crefused;	/* steps by our rules / recorded: before the pattern
								 * upload / because something was not as expected */
/* lab_mem_g5 = 4, everything by the generator */
#define LAB_G5_AUTO_RECORDED	1	/* lab_g5_auto_calc(): the step was refused and no register differs from what it held
					 * (but for the one-time work, which stays): the recorded steps may take the change */
static bool lab_g5_auto_on;		/* the armed step is the generator's own: lab_g5_fw holds its host writes before the
					 * script, lab_g5_xscr the script handed to the interpreter */
static bool lab_g5_once;		/* the one-time work after power-on has been made here since this driver's init last
					 * loaded its own pattern table (lab_g5_reinit) */
static bool lab_g5_once_said;
static struct lab_step lab_g5_astep;	/* the generator's step the way the interpreter and the log lines take one */
static char lab_g5_aname[40];		/* "135(div)->324(div)": the step in the lines of this code ... */
static char lab_g5_asname[48];		/* ... and with "auto " before it in the lines of the interpreter */
static u32 lab_g5_awant;		/* the level asked for, MHz; the target of the step in work is lab_g5_gen.tgt */
static u32 lab_g5_areq;		/* the frequency asked for as the driver gave it, MHz: for the refusal line */
static u32 lab_g5_cauto, lab_g5_cauto_no, lab_g5_conce;	/* steps by the generator / refused / one-time work made */
#define LAB_G5_AUTO_STEPS	4	/* most scripts in one level change (a route has two at most) */
static bool lab_g5_amore;		/* the step done was not the last of its route: the caller asks again */
static u32 lab_g5_asteps;		/* scripts made in the level change in work */
static bool lab_g5_afail;		/* a generated step has failed after its script: no more of them until the module is
					 * loaded again */
#define LAB_G5_ONCE_PLAIN	8	/* one-time writes other than the pattern upload (most: 5) */
static u32 lab_g5_bw[LAB_G5_BOOT_MAX][2], lab_g5_nbw;	/* the one-time work to make, in order: address, value */
static u32 lab_g5_bplain[LAB_G5_ONCE_PLAIN][2], lab_g5_nbplain;	/* ... those of them that are not the pattern upload */
static u32 lab_g5_bold[LAB_G5_ONCE_PLAIN];		/* ... and what each of these registers held before */
static u8  lab_g5_bkind[LAB_G5_ONCE_PLAIN];		/* ... and its LAB_G5_BOOT_* */
static u32 lab_g5_bskip;				/* writes left out by lab_mem_g5_const = 0 */
static u32 lab_g5_mind[LAB_G5_FW_MAX + LAB_G5_ONCE_PLAIN][2];	/* what is written before the host writes of the step:
									 * for the route, which builds on trial */

/* the generator's register read; what it read is kept for the log */
static bool
lab_g5_rdreg(void *priv, u32 reg, u32 *val)
{
	struct nvkm_device *device = priv;

	*val = nvkm_rd32(device, reg);
	if (lab_g5_nin < LAB_G5_IN_MAX) {
		lab_g5_in[lab_g5_nin][0] = reg;
		lab_g5_in[lab_g5_nin][1] = *val;
	}
	lab_g5_nin++;
	return true;
}

/* Active memory partitions from the hardware. Their number: register 0x02243c where it reads non-zero (GF108: one
 * register block per memory controller), else 0x022438; a bit set in 0x022554 switches a partition off (upstream reads
 * the same registers, gf100_ram_ctor and gf108_ram_probe_fbp_amount). In the recordings the partitions a script waits
 * on are exactly these. */
static u32
lab_g5_hwparts(struct nvkm_device *device)
{
	u32 n = nvkm_rd32(device, 0x02243c), off = nvkm_rd32(device, 0x022554), i, m = 0;

	if (!n)
		n = nvkm_rd32(device, 0x022438);
	for (i = 0; i < n && i < LAB_G5_PARTS; i++)
		if (!(off & (1u << i)))
			m |= 1u << i;
	return m;
}

/* A built script in full, and the registers it was built from (address=value, in the order the generator read them):
 * with these two the build can be repeated and taken apart away from the card. */
static void
lab_g5_dump(struct nvkm_subdev *subdev, const char *name, const u32 *w, u32 n, u32 (*in)[2], u32 nread)
{
	char line[8 * 19 + 1];
	u32 i, k, nin = min_t(u32, nread, LAB_G5_IN_MAX);
	int p;

	for (i = 0; i < n; i += 8) {
		for (k = 0, p = 0; k < 8 && i + k < n; k++)
			p += scnprintf(line + p, sizeof(line) - p, " %08x", w[i + k]);
		nvkm_info(subdev, "LAB g5 %s %s: built %03u:%s\n", lab_g5_tag, name, i, line);
	}
	for (i = 0; i < nin; i += 8) {
		for (k = 0, p = 0; k < 8 && i + k < nin; k++)
			p += scnprintf(line + p, sizeof(line) - p, " %06x=%08x", in[i + k][0], in[i + k][1]);
		nvkm_info(subdev, "LAB g5 %s %s: read %03u:%s\n", lab_g5_tag, name, i, line);
	}
	if (nread > LAB_G5_IN_MAX)
		nvkm_info(subdev, "LAB g5 %s %s: read: %u more registers are not listed\n", lab_g5_tag, name, nread - LAB_G5_IN_MAX);
}

static void
lab_g5_notes(struct nvkm_subdev *subdev, const char *name, u32 notes)
{
	u32 i;

	for (i = 0; i < LAB_G5_N_COUNT; i++)
		if (notes & (1u << i))
			nvkm_info(subdev, "LAB g5 %s %s: generator's remark: %s\n", lab_g5_tag, name, lab_g5_note_text[i]);
}

/* bits of a register that the hardware sets itself, so that two reads a moment apart may differ: the two readings of a
 * PLL in its control register (bits 16-17); the level read back from the pin in a GPIO register (bit 2 of each line) */
static u32
lab_g5_own(u32 reg)
{
	if (reg == 0x132000 || reg == 0x10fe20)
		return 0x00030000;
	if (reg >= 0x00e100 && reg < 0x00e300)
		return 0x44444444;
	return 0;
}

/* The result of a list of host writes against the registers as they are now: of the registers the list touches (the
 * last value written to each one counts) how many hold another value; those are listed in lab_g5_buf. The bits the
 * hardware sets itself are not compared. */
static u32
lab_g5_dry_state(struct nvkm_device *device, u32 (*l)[2], u32 n, u32 *regs)
{
	u32 i, k, live, bad = 0;
	int p = 0;

	*regs = 0;
	lab_g5_buf[0] = 0;
	for (i = 0; i < n; i++) {
		for (k = i + 1; k < n && l[k][0] != l[i][0]; k++)
			;
		if (k < n)
			continue;		/* a later write goes to the same register */
		(*regs)++;
		live = nvkm_rd32(device, l[i][0]);
		if (!((live ^ l[i][1]) & ~lab_g5_own(l[i][0])))
			continue;
		bad++;
		p += scnprintf(lab_g5_buf + p, sizeof(lab_g5_buf) - p, " 0x%06x holds %08x, ours %08x;", l[i][0], live, l[i][1]);
	}
	return bad;
}

/* two lists of host writes: the same but for the bits the hardware sets itself */
static bool
lab_g5_dry_same(u32 (*a)[2], u32 na, u32 (*b)[2], u32 nb)
{
	u32 i;

	if (na != nb)
		return false;
	for (i = 0; i < na; i++)
		if (a[i][0] != b[i][0] || ((a[i][1] ^ b[i][1]) & ~lab_g5_own(a[i][0])))
			return false;
	return true;
}

/* How far a built script is from another one, after lab_g5_compare(). 0: the same, token for token. 1: the same steps,
 * and where a value differs, it differs only in what does not come from the rules: the PLL's own readings (bits 16-17
 * of its control register), and in a GPIO register everything but the output level of the memory line the script
 * drives (the other lines of the register are written as they are read, the read-back bits as well). 2: anything
 * else. */
static int
lab_g5_dry_class(const struct lab_g5_board *b, const struct lab_g5_cmp *c, bool same, u32 *npll, u32 *ngpio)
{
	u32 i, x, line;

	*npll = *ngpio = 0;
	if (same)
		return 0;
	for (i = 0; i < c->nd; i++) {
		if (c->d[i].kind != LAB_G5_D_VALUE)
			continue;
		x = c->d[i].ay ^ c->d[i].by;
		if ((c->d[i].ax == 0x132000 || c->d[i].ax == 0x10fe20) && !(x & ~0x00030000u)) {
			(*npll)++;
		} else if (c->d[i].ax >= 0x00e100 && c->d[i].ax < 0x00e300) {
			line = 0;
			if (b->vddq.have && b->vddq.reg == c->d[i].ax)
				line |= 1u << b->vddq.shift;
			if (b->vref.have && b->vref.reg == c->d[i].ax)
				line |= 1u << b->vref.shift;
			if (!(x & line))
				(*ngpio)++;
		}
	}
	/* every difference is a value difference, each one was looked at above and fell into one of the two kinds */
	if (c->bad || c->torn || c->nonly_a || c->nonly_b || c->noparg || *npll + *ngpio != c->nval)
		return 2;
	return 1;
}

static void
lab_g5_dry_tok(char *s, size_t n, bool wr, u32 x, u32 y)
{
	if (wr)
		scnprintf(s, n, "0x%06x=%08x", x, y);
	else
		scnprintf(s, n, "op %02x(%x)", x, y);
}

/* Compare a built script with the recorded one and print the result (lines: the differences one by one as well).
 * Returns what lab_g5_dry_class() says. */
static int
lab_g5_dry_cmp(struct nvkm_subdev *subdev, const char *what, const u32 *w, u32 n, const struct lab_step *st, bool lines)
{
	static const char * const kind[] = { "another value", "another op argument", "only ours", "only recorded", "part ways" };
	struct nvkm_device *device = subdev->device;
	struct lab_g5_cmp c;
	char a[32], b[32];
	u32 i, npll, ngpio, nrec = st->nscr;
	bool same = lab_g5_compare(w, n, st->scr, nrec, &c);
	int diff = lab_g5_dry_class(&lab_g5_brd, &c, same, &npll, &ngpio);

	if (!diff) {
		nvkm_info(subdev, "LAB g5 %s %s: %s: %u words, the same as the recorded script%s\n", lab_g5_tag, st->name, what, n,
			  (n == nrec && !memcmp(w, st->scr, sizeof(w[0]) * n)) ? " word for word" :
			  " token for token (the words are packed differently)");
		return 0;
	}
	nvkm_info(subdev, "LAB g5 %s %s: %s: %u words against %u recorded: %s. Same register, another value: %u; same op, another argument: %u; tokens only ours: %u; only recorded: %u. Of the first %u differences: PLL readings only (bits 16-17) %u, GPIO register with the same level of the memory line %u\n",
		  lab_g5_tag, st->name, what, n, nrec, c.bad ? "A SCRIPT DOES NOT PARSE" : c.torn ? "THE SCRIPTS PART WAYS" :
		  (c.nonly_a || c.nonly_b || c.noparg) ? "DIFFERENT STEPS" : diff == 1 ?
		  "the same steps, the values differ only in what the hardware sets itself" : "the same steps, OTHER VALUES",
		  c.nval, c.noparg, c.nonly_a, c.nonly_b, c.nd, npll, ngpio);
	for (i = 0; lines && i < c.nd; i++) {
		lab_g5_dry_tok(a, sizeof(a), c.d[i].awr, c.d[i].ax, c.d[i].ay);
		lab_g5_dry_tok(b, sizeof(b), c.d[i].bwr, c.d[i].bx, c.d[i].by);
		if (c.d[i].kind == LAB_G5_D_VALUE)
			nvkm_info(subdev, "LAB g5 %s %s:   token %u, %s: ours %s, recorded %08x (the register reads %08x now)\n",
				  lab_g5_tag, st->name, c.d[i].pos, kind[c.d[i].kind], a, c.d[i].by, nvkm_rd32(device, c.d[i].ax));
		else
			nvkm_info(subdev, "LAB g5 %s %s:   token %u, %s: ours %s, recorded %s\n", lab_g5_tag, st->name, c.d[i].pos,
				  kind[c.d[i].kind], c.d[i].kind == LAB_G5_D_ONLY_B ? "-" : a,
				  c.d[i].kind == LAB_G5_D_ONLY_A ? "-" : b);
	}
	return diff;
}

/* Was this built script printed in full already? The bits the hardware sets itself do not count. */
static bool
lab_g5_dry_known(const u32 *w, u32 n, u32 *seen, u32 *nseen)
{
	struct lab_g5_it t;
	u32 h = 0x811c9dc5, i, v;

	lab_g5_it_init(&t, w, n);
	while (lab_g5_it_next(&t)) {
		h = (h ^ (t.wr ? t.a0 : (0x80000000u | t.code))) * 0x01000193;
		if (t.wr) {
			h = (h ^ (t.a1 & ~lab_g5_own(t.a0))) * 0x01000193;
		} else {
			for (i = 0; i < t.na; i++) {
				v = t.arg[i];
				h = (h ^ v) * 0x01000193;
			}
		}
	}
	for (i = 0; i < *nseen; i++)
		if (seen[i] == h)
			return true;
	if (*nseen < LAB_G5_SEEN_MAX)
		seen[(*nseen)++] = h;
	return false;
}

static bool
lab_g5_dry_printed(const u32 *w, u32 n)
{
	return lab_g5_dry_known(w, n, lab_g5_seen, &lab_g5_nseen);
}

/* A register of the memory controller has one copy per partition (0x11pXXX) and the common address 0x10fXXX that writes
 * them all. NVIDIA's driver reads most of them by the common address and a few by a partition address; the generator
 * reads the common address and, to decide whether a write changes anything, the copies of the partitions as well.
 * NOT KNOWN: what a read by the common address returns when the copies differ. So say it: of the registers the build
 * in work read both ways, which ones read differently. */
static void
lab_g5_dry_copies(struct nvkm_subdev *subdev, const char *name)
{
	u32 i, k, both = 0, bad = 0, nin = min_t(u32, lab_g5_nin, LAB_G5_IN_MAX), a, own;
	bool had;
	int p = 0;

	lab_g5_buf[0] = 0;
	for (i = 0; i < nin; i++) {
		a = lab_g5_in[i][0];
		if (!lab_g5_is_common(a))
			continue;
		own = lab_g5_own(a);
		had = false;
		for (k = 0; k < nin; k++) {
			if (!lab_g5_is_part(lab_g5_in[k][0]) || (lab_g5_in[k][0] & 0xfff) != (a & 0xfff))
				continue;
			had = true;
			if (!((lab_g5_in[k][1] ^ lab_g5_in[i][1]) & ~own))
				continue;
			bad++;
			p += scnprintf(lab_g5_buf + p, sizeof(lab_g5_buf) - p, " 0x%06x=%08x but 0x%06x=%08x;", a,
				       lab_g5_in[i][1], lab_g5_in[k][0], lab_g5_in[k][1]);
		}
		if (had)
			both++;
	}
	nvkm_info(subdev, "LAB g5 dry %s: the build read %u registers, %u of them both by the common address and by a partition address; copies that read differently from the common address: %u%s%s\n",
		  name, lab_g5_nin, both, bad, bad ? ":" : "", lab_g5_buf);
}

/* ------------------------------ lab_mem_g5 = 3 (09.12): the run by our rules ------------------------------ */

/* registers our host writes go to (lab_g5_pre, lab_g5_post); anything else in a list is a fault of this code */
static bool
lab_g5_host_ok(u32 (*l)[2], u32 n)
{
	static const u32 ok[] = { 0x10f050, 0x10f468, 0x10f420, 0x10f430, 0x10f400, 0x10f410, 0x10f440, 0x10f444,
				  0x10f824, 0x10f808, 0x132000, 0x10fe20 };
	u32 i, k;

	for (i = 0; i < n; i++) {
		for (k = 0; k < ARRAY_SIZE(ok) && ok[k] != l[i][0]; k++)
			;
		if (k == ARRAY_SIZE(ok))
			return false;
	}
	return true;
}

/* Does the recorded step upload the training patterns: its host writes before the script go to the registers that
 * select a pattern (upstream gf100_ram_init loads its constant table through the same ones). */
static bool
lab_g5_uploads(const struct lab_step *st)
{
	int i;

	for (i = 0; i + 1 < st->npre; i += 2)
		if (st->pre[i] == 0x10f968 || st->pre[i] == 0x10f96c)
			return true;
	return false;
}

/* host writes made, for the log: address:before>written */
static void
lab_g5_full_list(u32 (*l)[2], const u32 *old, u32 n)
{
	u32 i;
	int p = 0;

	lab_g5_buf[0] = 0;
	for (i = 0; i < n; i++)
		p += scnprintf(lab_g5_buf + p, sizeof(lab_g5_buf) - p, " %06x:%08x>%08x", l[i][0], old[i], l[i][1]);
}

/* host writes about to be made, for the log: address=value */
static void
lab_g5_full_plan(u32 (*l)[2], u32 n)
{
	u32 i;
	int p = 0;

	lab_g5_buf[0] = 0;
	for (i = 0; i < n; i++)
		p += scnprintf(lab_g5_buf + p, sizeof(lab_g5_buf) - p, " %06x=%08x", l[i][0], l[i][1]);
}

/* Take our host writes before the script back, the last one first. Returns how many of the registers do not hold
 * again what they held (the bits the hardware sets itself are not compared). */
static u32
lab_g5_full_undo(struct nvkm_device *device)
{
	u32 i, k, bad = 0;

	for (i = lab_g5_nfw; i-- > 0; )
		nvkm_wr32(device, lab_g5_fw[i][0], lab_g5_fold[i]);
	for (i = 0; i < lab_g5_nfw; i++) {
		for (k = 0; k < i && lab_g5_fw[k][0] != lab_g5_fw[i][0]; k++)
			;
		if (k < i)
			continue;	/* the first write to a register has its value before all of ours */
		if ((nvkm_rd32(device, lab_g5_fw[i][0]) ^ lab_g5_fold[i]) & ~lab_g5_own(lab_g5_fw[i][0]))
			bad++;
	}
	return bad;
}

/* The step goes the recorded way: say why. made: our host writes before the script were made already. */
static const struct lab_step *
lab_g5_full_no(struct nvkm_subdev *subdev, const struct lab_step *st, bool made, const char *why, const char *more)
{
	u32 bad = made ? lab_g5_full_undo(subdev->device) : 0;

	lab_g5_crefused++;
	if (made)
		nvkm_warn(subdev, "LAB g5 full %s: RECORDED step, not ours: %s%s%s. Our %u host writes were taken back, the last one first (registers that do not hold again what they held: %u). So far: by our rules %u steps; recorded %u before the pattern upload, %u because something was not as expected\n",
			  st->name, why, more ? ": " : "", more ? more : "", lab_g5_nfw, bad, lab_g5_cours, lab_g5_cearly,
			  lab_g5_crefused);
	else
		nvkm_warn(subdev, "LAB g5 full %s: RECORDED step, not ours: %s%s%s. No register was written. So far: by our rules %u steps; recorded %u before the pattern upload, %u because something was not as expected\n",
			  st->name, why, more ? ": " : "", more ? more : "", lab_g5_cours, lab_g5_cearly, lab_g5_crefused);
	lab_g5_nfw = 0;
	return st;
}

/* the script built after our host writes against the one predicted before them, difference by difference */
static void
lab_g5_full_diff(struct nvkm_subdev *subdev, const char *name, const struct lab_g5_cmp *c)
{
	char a[32], b[32];
	u32 i;

	for (i = 0; i < c->nd; i++) {
		lab_g5_dry_tok(a, sizeof(a), c->d[i].awr, c->d[i].ax, c->d[i].ay);
		lab_g5_dry_tok(b, sizeof(b), c->d[i].bwr, c->d[i].bx, c->d[i].by);
		nvkm_warn(subdev, "LAB g5 full %s:   token %u: built after our host writes %s, predicted before them %s\n", name,
			  c->d[i].pos, c->d[i].kind == LAB_G5_D_ONLY_B ? "-" : a, c->d[i].kind == LAB_G5_D_ONLY_A ? "-" : b);
	}
}

/* lab_mem_g5 = 3. Called from lab_replay_calc() through lab_g5_run_pick(), before the PMU script buffer is taken.
 * Returns the step the interpreter is to read: a copy of the recorded step whose script is the one built by our rules
 * (then lab_g5_full is set and our host writes before the script are made), or the recorded step itself (then no
 * register differs from what it held when this was called, but for the bits the hardware sets itself). */
static const struct lab_step *
lab_g5_full_pick(struct nvkm_subdev *subdev, const struct lab_step *st)
{
	struct nvkm_device *device = subdev->device;
	struct lab_g5 *g = &lab_g5_gen;
	struct lab_g5_rec r;
	struct lab_g5_cmp c;
	const char *why;
	u32 i, own, parts, regs, npll, ngpio, words = 0;
	int diff;

	lab_g5_full = false;
	lab_g5_nfw = 0;
	if (!lab_g5_booted) {
		lab_g5_cearly++;
		nvkm_info(subdev, "LAB g5 full %s: RECORDED step: waiting for a recorded step that uploads the training patterns (none has run since the module was loaded, or the card was found as after power-on, or a step by our rules failed)%s\n",
			  st->name, lab_g5_uploads(st) ? " - this one does" : "");
		return st;
	}
	/* the note above is software; the card is asked too: is NVIDIA's one-time work that follows a rule done? */
	lab_g5_nin = 0;
	lab_g5_boot(g);
	for (i = 0; !g->err && i < g->nboot; i++) {
		if (g->bootk[i] != LAB_G5_BOOT_RULE)
			continue;
		lab_g5_booted = false;
		lab_g5_cearly++;
		nvkm_warn(subdev, "LAB g5 full %s: RECORDED step: the card is as the VBIOS leaves it after power-on (0x%06x reads %08x; NVIDIA's driver makes it %08x before its first script) - the steps stay recorded until the recorded step that uploads the training patterns has run\n",
			  st->name, g->boot[i][0], nvkm_rd32(device, g->boot[i][0]), g->boot[i][1]);
		return st;
	}
	if (g->err)
		return lab_g5_full_no(subdev, st, false, "the one-time writes could not be built", g->err);
	parts = lab_g5_hwparts(device);
	lab_g5_reset(g);
	g->err = NULL;
	lab_g5_nin = 0;
	why = lab_g5_classify(g, st->scr, st->nscr, &r);
	if (why)
		return lab_g5_full_no(subdev, st, false, "the recorded script could not be read", why);
	if (r.parts && r.parts != parts)
		return lab_g5_full_no(subdev, st, false, "the recorded script waits on other partitions than the hardware registers give", NULL);
	g->parts = parts;
	g->tgt = r.tgt;
	g->vsrc = r.vsrc;
	g->display = r.display;
	g->wrap_mode = r.wrap_mode;
	g->wrap_val = r.wrap_val;
	g->gen2 = -1;
	/* in mind: our host writes left from a recorded step before, those before this script, the script */
	lab_g5_nin = 0;
	lab_g5_start(g);
	for (i = 0; lab_g5_pend && !g->err && i < lab_g5_nspost && lab_g5_nfw < LAB_G5_FW_MAX; i++) {
		own = lab_g5_own(lab_g5_spost[i][0]);
		lab_g5_fw[lab_g5_nfw][0] = lab_g5_spost[i][0];
		lab_g5_fw[lab_g5_nfw][1] = (lab_g5_spost[i][1] & ~own) | (nvkm_rd32(device, lab_g5_spost[i][0]) & own);
		lab_g5_put(g, lab_g5_fw[lab_g5_nfw][0], lab_g5_fw[lab_g5_nfw][1]);
		lab_g5_nfw++;
	}
	lab_g5_fleft = lab_g5_nfw;
	lab_g5_pre(g);
	lab_g5_script(g);
	if (g->err)
		return lab_g5_full_no(subdev, st, false, "not built", g->err);
	if (g->notes) {
		lab_g5_tag = "full";
		lab_g5_notes(subdev, st->name, g->notes);
		lab_g5_tag = "dry";
		return lab_g5_full_no(subdev, st, false, "the build carries a remark about a case outside the recordings", NULL);
	}
	if (lab_g5_nfw + g->npre > LAB_G5_FW_MAX)
		return lab_g5_full_no(subdev, st, false, "more host writes than the list holds", NULL);
	memcpy(lab_g5_fw + lab_g5_nfw, g->pre, sizeof(g->pre[0]) * g->npre);
	lab_g5_nfw += g->npre;
	if (!lab_g5_host_ok(lab_g5_fw, lab_g5_nfw))
		return lab_g5_full_no(subdev, st, false, "a host write goes to a register outside the known list", NULL);
	lab_g5_nfpred = g->nscr;
	memcpy(lab_g5_fpred, g->scr, sizeof(g->scr[0]) * g->nscr);
	lab_g5_xstep = *st;
	lab_g5_xstep.scr = lab_g5_fpred;
	lab_g5_xstep.nscr = lab_g5_nfpred;
	if (lab_interp(subdev, NULL, &lab_g5_xstep, false, &words) || words > 480)
		return lab_g5_full_no(subdev, st, false, "the interpreter refuses the predicted script or it does not fit the PMU", NULL);
	/* the last line before a register is written: if the card stops in this step, the log says what was being done */
	lab_g5_full_plan(lab_g5_fw, lab_g5_nfw);
	nvkm_info(subdev, "LAB g5 full %s: going by our rules. Host writes before the script: %u (%u left from the recorded step before, %u before this script), address=value:%s; then the script built after them - predicted: %u words, %s\n",
		  st->name, lab_g5_nfw, lab_g5_fleft, lab_g5_nfw - lab_g5_fleft, lab_g5_buf, lab_g5_nfpred,
		  (st->nscr > 0 && lab_g5_nfpred == (u32)st->nscr &&
		   !memcmp(lab_g5_fpred, st->scr, sizeof(lab_g5_fpred[0]) * lab_g5_nfpred)) ?
		  "the recorded script word for word" : "NOT the recorded script");
	/* for real: the host writes, then the script once more, from the registers as they are now */
	for (i = 0; i < lab_g5_nfw; i++) {
		lab_g5_fold[i] = nvkm_rd32(device, lab_g5_fw[i][0]);
		nvkm_wr32(device, lab_g5_fw[i][0], lab_g5_fw[i][1]);
	}
	if (lab_g5_dry_state(device, lab_g5_fw, lab_g5_nfw, &regs))
		return lab_g5_full_no(subdev, st, true, "after our host writes a register does not hold what was written", lab_g5_buf);
	lab_g5_nin = 0;
	lab_g5_start(g);
	lab_g5_script(g);
	if (g->err)
		return lab_g5_full_no(subdev, st, true, "not built after our host writes", g->err);
	if (g->notes) {
		lab_g5_tag = "full";
		lab_g5_notes(subdev, st->name, g->notes);
		lab_g5_tag = "dry";
		return lab_g5_full_no(subdev, st, true, "the build after our host writes carries a remark about a case outside the recordings", NULL);
	}
	diff = lab_g5_dry_class(&lab_g5_brd, &c, lab_g5_compare(g->scr, g->nscr, lab_g5_fpred, lab_g5_nfpred, &c), &npll, &ngpio);
	if (diff == 2) {
		lab_g5_full_diff(subdev, st->name, &c);
		return lab_g5_full_no(subdev, st, true, "the script built after our host writes is not the one predicted before them", NULL);
	}
	memcpy(lab_g5_xscr, g->scr, sizeof(g->scr[0]) * g->nscr);
	lab_g5_xstep.scr = lab_g5_xscr;
	lab_g5_xstep.nscr = g->nscr;
	if (lab_interp(subdev, NULL, &lab_g5_xstep, false, &words) || words > 480)
		return lab_g5_full_no(subdev, st, true, "the interpreter refuses the script or it does not fit the PMU", NULL);
	lab_g5_nfin = lab_g5_nin;
	memcpy(lab_g5_fin, lab_g5_in, sizeof(lab_g5_in[0]) * min_t(u32, lab_g5_nin, LAB_G5_IN_MAX));
	lab_g5_fdiff = diff;
	lab_g5_fmemx = words;
	/* lab_g5_pend stays as it is: what was left from the recorded step before is made now, but if this step is
	 * dropped before its script runs, the writes are taken back and are owed again. lab_g5_dry_begin() clears the
	 * note when the step is executed. */
	lab_g5_full = true;
	return &lab_g5_xstep;
}

/* The step was to go by our rules, our host writes before the script are made, and the script will not run after all:
 * the PMU script could not be put together (lab_replay_calc) or the step was dropped (gf100_ram_tidy). Take the host
 * writes back. */
static void
lab_g5_full_cancel(struct nvkm_subdev *subdev)
{
	u32 bad;

	if (lab_g5_auto_on) {		/* lab_mem_g5 = 4: the generator's own step, the same way */
		lab_g5_auto_on = false;
		bad = lab_g5_full_undo(subdev->device);
		nvkm_warn(subdev, "LAB g5 auto %s: the step was dropped before its script ran. Our %u host writes were taken back, the last one first (registers that do not hold again what they held: %u)\n",
			  lab_g5_aname, lab_g5_nfw, bad);
		lab_g5_nfw = 0;
		return;
	}
	if (!lab_g5_full)
		return;
	lab_g5_full = false;
	bad = lab_g5_full_undo(subdev->device);
	nvkm_warn(subdev, "LAB g5 full: the step by our rules was dropped before its script ran. Our %u host writes were taken back, the last one first (registers that do not hold again what they held: %u)\n",
		  lab_g5_nfw, bad);
	lab_g5_nfw = 0;
}

/* lab_mem_g5 = 3. Called from lab_replay_prog() in place of the recorded host writes after the script, when the step
 * went by our rules. The built script has run (ret: what the PMU call gave). The memory clock must be where the script
 * should have left it; only then our host writes after the script are made - they assume it ran: a divider target, for
 * one, gets the enable bit of the memory PLL cleared. Then the log: what was written, the executed script against the
 * recorded one, and the script in full if it is new and not the recorded one word for word. */
static int
lab_g5_full_post(struct nvkm_subdev *subdev, const struct lab_step *st, int ret)
{
	struct nvkm_device *device = subdev->device;
	struct lab_g5 *g = &lab_g5_gen;
	u32 old[LAB_G5_HOST_MAX], i, khz, regs, bad, npost, n = lab_g5_xstep.nscr;
	bool pll, want, fresh;

	lab_g5_full = false;
	if (ret < 0) {
		lab_g5_booted = false;
		nvkm_error(subdev, "LAB g5 full %s: the PMU call failed (%d) - nothing more is written; the steps stay recorded until the recorded step that uploads the training patterns has run\n",
			   st->name, ret);
		return ret;
	}
	lab_g5_cours++;
	lab_g5_nin = 0;
	lab_g5_start(g);
	want = lab_g5_want_pll(g->b, g->tgt);
	pll = g->on_pll;
	khz = g->err ? 0 : (u32)LAB_G5_DIV64(g->cnum, g->cden ? g->cden : 1);
	if (g->err || pll != want || khz < g->tgt * 980 || khz > g->tgt * 1020) {
		nvkm_error(subdev, "LAB g5 full %s: after the built script the memory clock is NOT at the target: %u kHz on the %s (0x1373f0=%08x 0x137310=%08x 0x132000=%08x 0x132004=%08x), wanted %u MHz on the %s%s%s - our host writes after the script are not made; the steps stay recorded until the recorded step that uploads the training patterns has run\n",
			   st->name, khz, pll ? "PLL" : "divider", nvkm_rd32(device, 0x1373f0), nvkm_rd32(device, 0x137310),
			   nvkm_rd32(device, 0x132000), nvkm_rd32(device, 0x132004), g->tgt, want ? "PLL" : "divider",
			   g->err ? "; " : "", g->err ? g->err : "");
		lab_g5_booted = false;
		return -EIO;
	}
	lab_g5_post(g);
	if (g->err || !lab_g5_host_ok(g->post, g->npost)) {
		nvkm_error(subdev, "LAB g5 full %s: our host writes after the script not built (%s) - none is made; the steps stay recorded until the recorded step that uploads the training patterns has run\n",
			   st->name, g->err ? g->err : "a write goes to a register outside the known list");
		lab_g5_booted = false;
		return -EINVAL;
	}
	npost = g->npost;
	for (i = 0; i < npost; i++) {
		old[i] = nvkm_rd32(device, g->post[i][0]);
		nvkm_wr32(device, g->post[i][0], g->post[i][1]);
	}
	/* everything is written; the rest is the log */
	lab_g5_full_list(lab_g5_fw, lab_g5_fold, lab_g5_nfw);
	nvkm_info(subdev, "LAB g5 full %s: executed by our rules. Host writes before the script: %u (%u left from the recorded step before, %u before this script), address:before>written:%s\n",
		  st->name, lab_g5_nfw, lab_g5_fleft, lab_g5_nfw - lab_g5_fleft, lab_g5_buf);
	lab_g5_full_list(g->post, old, npost);
	nvkm_info(subdev, "LAB g5 full %s: host writes after the script: %u, address:before>written:%s\n", st->name, npost,
		  lab_g5_buf);
	bad = lab_g5_dry_state(device, g->post, npost, &regs);
	if (bad)
		nvkm_warn(subdev, "LAB g5 full %s: after our host writes that follow the script %u of %u registers do not hold what was written:%s\n",
			  st->name, bad, regs, lab_g5_buf);
	lab_g5_tag = "full";
	fresh = !lab_g5_dry_known(lab_g5_xscr, n, lab_g5_fseen, &lab_g5_nfseen);
	lab_g5_dry_cmp(subdev, "the executed script", lab_g5_xscr, n, st, fresh);
	if (fresh && !(st->nscr > 0 && n == (u32)st->nscr && !memcmp(lab_g5_xscr, st->scr, sizeof(lab_g5_xscr[0]) * n)))
		lab_g5_dump(subdev, st->name, lab_g5_xscr, n, lab_g5_fin, lab_g5_nfin);
	lab_g5_tag = "dry";
	nvkm_info(subdev, "LAB g5 full %s: memory now %u kHz on the %s. The script handed to the PMU: %u words, about %u memx words; against the one predicted before our host writes: %s. So far: by our rules %u steps; recorded %u before the pattern upload, %u because something was not as expected\n",
		  st->name, khz, pll ? "PLL" : "divider", n, lab_g5_fmemx,
		  lab_g5_fdiff ? "the same but for what the hardware sets itself" : "the same token for token",
		  lab_g5_cours, lab_g5_cearly, lab_g5_crefused);
	lab_g5_nfw = 0;
	return 0;
}

/* ------------------------------ lab_mem_g5 = 4 (09.12): everything by the generator ------------------------------ */

/* Called from gf100_ram_init(): the driver loads its own constant pattern table there, at load and at every resume
 * (after the VBIOS scripts have run again). So the one-time work is owed again, and what a recorded step left owed to
 * the next one is void. */
static void
lab_g5_reinit(void)
{
	lab_g5_once = false;
	lab_g5_once_said = false;
	lab_g5_pend = false;
}

/* registers the one-time work goes to (lab_g5_boot); anything else in the list is a fault of this code */
static bool
lab_g5_once_ok(u32 (*l)[2], u32 n)
{
	static const u32 ok[] = { 0x10f440, 0x10f160, 0x10f050, 0x137360, 0x132000,
				  0x10f968, 0x10f96c, 0x10f920, 0x10f924, 0x10f918, 0x10f91c };
	u32 i, k;

	for (i = 0; i < n; i++) {
		for (k = 0; k < ARRAY_SIZE(ok) && ok[k] != l[i][0]; k++)
			;
		if (k == ARRAY_SIZE(ok))
			return false;
	}
	return true;
}

/* The one-time work as it would be made now, into lab_g5_bw: lab_g5_boot() from the live registers, without the two
 * writes that are not understood if lab_mem_g5_const = 0. *rule: a write that follows a rule would still change a
 * register - the card is as the VBIOS leaves it. Returns NULL, or why the list could not be made. */
static const char *
lab_g5_once_list(struct lab_g5 *g, bool *rule)
{
	u32 i, cst = READ_ONCE(lab_mem_g5_const);

	*rule = false;
	lab_g5_nbw = lab_g5_nbplain = lab_g5_bskip = 0;
	lab_g5_boot(g);
	if (g->err)
		return g->err;
	for (i = 0; i < g->nboot; i++) {
		if (g->bootk[i] == LAB_G5_BOOT_RULE)
			*rule = true;
		if (g->bootk[i] == LAB_G5_BOOT_CONST && !cst) {
			lab_g5_bskip++;
			continue;
		}
		if (g->bootk[i] != LAB_G5_BOOT_PATTERN) {
			if (lab_g5_nbplain >= LAB_G5_ONCE_PLAIN)
				return "more one-time writes than the list holds";
			lab_g5_bplain[lab_g5_nbplain][0] = g->boot[i][0];
			lab_g5_bplain[lab_g5_nbplain][1] = g->boot[i][1];
			lab_g5_bkind[lab_g5_nbplain++] = g->bootk[i];
		}
		lab_g5_bw[lab_g5_nbw][0] = g->boot[i][0];
		lab_g5_bw[lab_g5_nbw][1] = g->boot[i][1];
		lab_g5_nbw++;
	}
	if (!lab_g5_once_ok(lab_g5_bw, lab_g5_nbw))
		return "a one-time write goes to a register outside the known list";
	return NULL;
}

/* The step is not made by the generator: say why. made: its host writes before the script were made already and are
 * taken back here; once: the one-time work was made in this step and stays. Returns LAB_G5_AUTO_RECORDED: but for the
 * one-time work no register differs from what it held, the level change is left to the recorded steps of the board. */
static int
lab_g5_auto_no(struct nvkm_subdev *subdev, bool made, bool once, const char *why, const char *more)
{
	u32 bad = made ? lab_g5_full_undo(subdev->device) : 0;

	lab_g5_cauto_no++;
	if (made)
		nvkm_warn(subdev, "LAB g5 auto %s: REFUSED, no script of ours runs: %s%s%s. Asked for %u MHz. Our %u host writes before the script were taken back, the last one first (registers that do not hold again what they held: %u)%s. The level change is left to the recorded steps of the board. So far: generated %u steps, refused %u\n",
			  lab_g5_aname, why, more ? ": " : "", more ? more : "", lab_g5_areq, lab_g5_nfw, bad,
			  once ? "; the one-time work made in this step stays" : "", lab_g5_cauto, lab_g5_cauto_no);
	else
		nvkm_warn(subdev, "LAB g5 auto %s: REFUSED, no script of ours runs: %s%s%s. Asked for %u MHz. %s. The level change is left to the recorded steps of the board. So far: generated %u steps, refused %u\n",
			  lab_g5_aname, why, more ? ": " : "", more ? more : "", lab_g5_areq,
			  once ? "The one-time work made in this step stays, no other register was written" : "No register was written",
			  lab_g5_cauto, lab_g5_cauto_no);
	lab_g5_nfw = 0;
	return LAB_G5_AUTO_RECORDED;
}

/* the script built after our writes against the one predicted before them, difference by difference */
static void
lab_g5_auto_diff(struct nvkm_subdev *subdev, const struct lab_g5_cmp *c)
{
	char a[32], b[32];
	u32 i;

	for (i = 0; i < c->nd; i++) {
		lab_g5_dry_tok(a, sizeof(a), c->d[i].awr, c->d[i].ax, c->d[i].ay);
		lab_g5_dry_tok(b, sizeof(b), c->d[i].bwr, c->d[i].bx, c->d[i].by);
		nvkm_warn(subdev, "LAB g5 auto %s:   token %u: built after our writes %s, predicted before them %s\n", lab_g5_aname,
			  c->d[i].pos, c->d[i].kind == LAB_G5_D_ONLY_B ? "-" : a, c->d[i].kind == LAB_G5_D_ONLY_A ? "-" : b);
	}
}

/* lab_mem_g5 = 4. Called from lab_replay_calc() when a level change starts (and again after every step of ours that
 * was not the last of its route), before the PMU script buffer is taken. Nothing is kept between two calls but the
 * notes on what was made: where memory runs is read from the registers every time.
 * Returns the step the interpreter is to read - then lab_g5_auto_on is set, our writes before the script are made and
 * the caller arms the step. Or NULL, and *ret says: 0 - memory runs at the wanted level, nothing to do;
 * LAB_G5_AUTO_RECORDED - refused, the recorded steps of the board may take the level change.
 * Order: (1) the wanted level, where memory runs, the one-time work if it is owed, the route - all in mind;
 * (2) the step in mind: what a recorded step before left owed, the one-time work, our host writes before the script,
 * the script; (3) one line, the last thing before a register is written; (4) the writes; (5) the script once more from
 * the live registers - it must be the predicted one but for what the hardware sets itself - and that one is handed
 * to the interpreter. */
static const struct lab_step *
lab_g5_auto_calc(struct gf100_ram *ram, u32 freq, int *ret)
{
	static const char * const kind[] = { "rule", "constant, not understood", "no rule", "pattern" };
	struct nvkm_subdev *subdev = &ram->base.fb->subdev;
	struct nvkm_device *device = subdev->device;
	const struct lab_g5_board *b = &lab_g5_brd;
	struct lab_g5 *g = &lab_g5_gen;
	struct lab_g5_cmp c;
	const char *why;
	u32 want = 0, mhz = freq / 1000, cur, tgt, parts, i, k, d, bd = 0, own, live, regs, npll, ngpio, words = 0, nmind = 0;
	u32 bad = 0;
	bool on_pll, rule, due, once = false, last;
	int r, diff, p = 0;

	lab_g5_full_cancel(subdev);	/* a step left armed: gf100_ram_tidy takes it down, so this does nothing */
	lab_g5_nfw = 0;
	if (!lab_g5_amore)
		lab_g5_asteps = 0;
	lab_g5_amore = false;
	scnprintf(lab_g5_aname, sizeof(lab_g5_aname), "to %u", mhz);
	lab_g5_areq = mhz;
	*ret = 0;
	if (lab_g5_afail) {
		*ret = lab_g5_auto_no(subdev, false, false, "a generated step has failed after its script - no more generated steps until the module is loaded again", NULL);
		return NULL;
	}
	if (lab_g5_asteps >= LAB_G5_AUTO_STEPS) {
		*ret = lab_g5_auto_no(subdev, false, false, "more scripts in one level change than any route has", NULL);
		return NULL;
	}
	/* the wanted frequency as a level of the VBIOS table */
	for (i = 0; i < b->nlv; i++) {
		if (!b->lv_mhz[i] || lab_g5_entry(b, b->lv_mhz[i]) < 0)
			continue;
		d = b->lv_mhz[i] > mhz ? b->lv_mhz[i] - mhz : mhz - b->lv_mhz[i];
		if (!want || d < bd) {
			want = b->lv_mhz[i];
			bd = d;
		}
	}
	if (!want || bd > 5) {
		*ret = lab_g5_auto_no(subdev, false, false, "the wanted frequency is not a level of the VBIOS table with memory tables", NULL);
		return NULL;
	}
	lab_g5_awant = want;
	parts = lab_g5_hwparts(device);
	if (!parts) {
		*ret = lab_g5_auto_no(subdev, false, false, "the hardware registers give no active memory partition", NULL);
		return NULL;
	}
	g->parts = parts;
	g->gen2 = -1;
	/* where memory runs now */
	g->tgt = want;
	lab_g5_nin = 0;
	lab_g5_start(g);
	if (g->err) {
		*ret = lab_g5_auto_no(subdev, false, false, "the memory clock could not be read", g->err);
		return NULL;
	}
	on_pll = g->on_pll;
	cur = lab_g5_snap(b, g->cnum, g->cden);
	/* the one-time work: owed until made here since the driver's init, and whenever the card says so itself */
	why = lab_g5_once_list(g, &rule);
	if (why) {
		*ret = lab_g5_auto_no(subdev, false, false, "the one-time work could not be put together", why);
		return NULL;
	}
	if (rule) {
		lab_g5_pend = false;	/* the card is as the VBIOS leaves it: what a recorded step left owed is void */
		if (lab_g5_once)
			nvkm_warn(subdev, "LAB g5 auto %s: the one-time work was made here, yet the card is as the VBIOS leaves it after power-on: it is owed again\n",
				  lab_g5_aname);
	}
	due = !lab_g5_once || rule;
	if (due && on_pll) {
		if (!lab_g5_once_said)
			nvkm_info(subdev, "LAB g5 auto %s: the one-time work is owed (not made here since the driver's init) and memory runs from the PLL: it is made before the first step that starts from the divider\n",
				  lab_g5_aname);
		lab_g5_once_said = true;
	}
	once = due && !on_pll;
	if (!once)
		lab_g5_nbw = lab_g5_nbplain = 0;
	/* host writes a recorded step before left to the next one: ours to make first, as with lab_mem_g5 = 3 */
	for (i = 0; lab_g5_pend && i < lab_g5_nspost && lab_g5_nfw < LAB_G5_FW_MAX; i++) {
		own = lab_g5_own(lab_g5_spost[i][0]);
		lab_g5_fw[lab_g5_nfw][0] = lab_g5_spost[i][0];
		lab_g5_fw[lab_g5_nfw][1] = (lab_g5_spost[i][1] & ~own) | (nvkm_rd32(device, lab_g5_spost[i][0]) & own);
		lab_g5_nfw++;
	}
	lab_g5_fleft = lab_g5_nfw;
	for (i = 0; i < lab_g5_fleft; i++, nmind++) {
		lab_g5_mind[nmind][0] = lab_g5_fw[i][0];
		lab_g5_mind[nmind][1] = lab_g5_fw[i][1];
	}
	for (i = 0; i < lab_g5_nbplain; i++, nmind++) {
		lab_g5_mind[nmind][0] = lab_g5_bplain[i][0];
		lab_g5_mind[nmind][1] = lab_g5_bplain[i][1];
	}
	/* the route: which level this step goes to */
	lab_g5_nin = 0;
	r = lab_g5_route(g, want, lab_g5_mind, nmind);
	if (r < 0) {
		*ret = lab_g5_auto_no(subdev, false, false, "no route", g->err);
		return NULL;
	}
	if (r == LAB_G5_ROUTE_THERE) {
		nvkm_info(subdev, "LAB g5 auto: memory runs at %u MHz on the %s already - nothing to do%s\n", want,
			  on_pll ? "PLL" : "divider", once ? " (the one-time work is owed: it is made with the first step)" : "");
		lab_g5_nfw = 0;
		return NULL;
	}
	tgt = g->tgt;
	last = tgt == want;
	scnprintf(lab_g5_aname, sizeof(lab_g5_aname), "%u(%s)->%u(%s)", cur, on_pll ? "PLL" : "div", tgt,
		  lab_g5_want_pll(b, tgt) ? "PLL" : "div");
	scnprintf(lab_g5_asname, sizeof(lab_g5_asname), "auto %s", lab_g5_aname);
	lab_g5_asteps++;
	/* the step in mind */
	lab_g5_nin = 0;
	lab_g5_start(g);
	for (i = 0; i < nmind && !g->err; i++)
		lab_g5_put(g, lab_g5_mind[i][0], lab_g5_mind[i][1]);
	lab_g5_pre(g);
	lab_g5_script(g);
	if (g->err) {
		*ret = lab_g5_auto_no(subdev, false, false, "not built", g->err);
		return NULL;
	}
	if (g->notes) {
		lab_g5_tag = "auto";
		lab_g5_notes(subdev, lab_g5_aname, g->notes);
		lab_g5_tag = "dry";
		*ret = lab_g5_auto_no(subdev, false, false, "the build carries a remark about a case outside the recordings", NULL);
		return NULL;
	}
	if (lab_g5_nfw + g->npre > LAB_G5_FW_MAX) {
		*ret = lab_g5_auto_no(subdev, false, false, "more host writes than the list holds", NULL);
		return NULL;
	}
	memcpy(lab_g5_fw + lab_g5_nfw, g->pre, sizeof(g->pre[0]) * g->npre);
	lab_g5_nfw += g->npre;
	if (!lab_g5_host_ok(lab_g5_fw, lab_g5_nfw)) {
		*ret = lab_g5_auto_no(subdev, false, false, "a host write goes to a register outside the known list", NULL);
		return NULL;
	}
	lab_g5_nfpred = g->nscr;
	memcpy(lab_g5_fpred, g->scr, sizeof(g->scr[0]) * g->nscr);
	lab_g5_astep = (struct lab_step){ .name = lab_g5_asname, .scr = lab_g5_fpred, .nscr = lab_g5_nfpred };
	if (lab_interp(subdev, NULL, &lab_g5_astep, false, &words) || words > 480) {
		*ret = lab_g5_auto_no(subdev, false, false, "the interpreter refuses the predicted script or it does not fit the PMU", NULL);
		return NULL;
	}
	/* the last lines before a register is written: if the card stops in this step, the log says what was being done */
	if (once) {
		lab_g5_buf[0] = 0;
		for (i = 0; i < lab_g5_nbplain; i++)
			p += scnprintf(lab_g5_buf + p, sizeof(lab_g5_buf) - p, " %06x=%08x (%s; reads %08x)", lab_g5_bplain[i][0],
				       lab_g5_bplain[i][1], kind[lab_g5_bkind[i] & 3], nvkm_rd32(device, lab_g5_bplain[i][0]));
		nvkm_info(subdev, "LAB g5 auto %s: the one-time work after power-on goes first (%s): %u writes - the upload of the 48 training patterns from %s (%u writes) and %u others, address=value:%s; left out by lab_mem_g5_const=0: %u\n",
			  lab_g5_aname, rule ? "the card is as the VBIOS leaves it" : "not made here since the driver's init",
			  lab_g5_nbw, b->pat_vbios ? "the VBIOS tables" : "the constant table", lab_g5_nbw - lab_g5_nbplain,
			  lab_g5_nbplain, lab_g5_buf, lab_g5_bskip);
	}
	lab_g5_full_plan(lab_g5_fw, lab_g5_nfw);
	nvkm_info(subdev, "LAB g5 auto %s: going by the generator. Asked for %u MHz; memory runs at %u kHz on the %s; this step goes to %u MHz on the %s, %s. Memory voltage fields of the level %u MHz, frame gap wait, partitions %x. Host writes before the script: %u (%u a recorded step before left owed, %u of this step), address=value:%s; then the script built after them - predicted: %u words, about %u memx words\n",
		  lab_g5_aname, want, (u32)LAB_G5_DIV64(g->cnum, g->cden ? g->cden : 1), on_pll ? "PLL" : "divider", tgt,
		  lab_g5_want_pll(b, tgt) ? "PLL" : "divider", last ? "the last step of the route" : "one more step follows",
		  g->vsrc, parts, lab_g5_nfw, lab_g5_fleft, lab_g5_nfw - lab_g5_fleft, lab_g5_buf, lab_g5_nfpred, words);
	/* for real. What a recorded step before left owed ... */
	for (i = 0; i < lab_g5_fleft; i++) {
		lab_g5_fold[i] = nvkm_rd32(device, lab_g5_fw[i][0]);
		nvkm_wr32(device, lab_g5_fw[i][0], lab_g5_fw[i][1]);
	}
	/* ... the one-time work: it is not taken back whatever follows ... */
	if (once) {
		for (i = 0; i < lab_g5_nbplain; i++)
			lab_g5_bold[i] = nvkm_rd32(device, lab_g5_bplain[i][0]);
		for (i = 0; i < lab_g5_nbw; i++)
			nvkm_wr32(device, lab_g5_bw[i][0], lab_g5_bw[i][1]);
		lab_g5_once = true;
		lab_g5_once_said = false;
		lab_g5_conce++;
		lab_g5_buf[0] = 0;
		for (i = 0, p = 0; i < lab_g5_nbplain; i++) {
			for (k = i + 1; k < lab_g5_nbplain && lab_g5_bplain[k][0] != lab_g5_bplain[i][0]; k++)
				;
			live = nvkm_rd32(device, lab_g5_bplain[i][0]);
			if (k == lab_g5_nbplain && ((live ^ lab_g5_bplain[i][1]) & ~lab_g5_own(lab_g5_bplain[i][0])))
				bad++;
			p += scnprintf(lab_g5_buf + p, sizeof(lab_g5_buf) - p, " %06x:%08x>%08x(reads %08x)", lab_g5_bplain[i][0],
				       lab_g5_bold[i], lab_g5_bplain[i][1], live);
		}
		if (bad)
			nvkm_warn(subdev, "LAB g5 auto %s: the one-time work is made (number %u since the module was loaded): %u pattern writes; the others, address:before>written:%s - %u of these registers do NOT hold what was written\n",
				  lab_g5_aname, lab_g5_conce, lab_g5_nbw - lab_g5_nbplain, lab_g5_buf, bad);
		else
			nvkm_info(subdev, "LAB g5 auto %s: the one-time work is made (number %u since the module was loaded): %u pattern writes; the others, address:before>written:%s - each of these registers holds what was written\n",
				  lab_g5_aname, lab_g5_conce, lab_g5_nbw - lab_g5_nbplain, lab_g5_buf);
	}
	/* ... the host writes of this step ... */
	for (i = lab_g5_fleft; i < lab_g5_nfw; i++) {
		lab_g5_fold[i] = nvkm_rd32(device, lab_g5_fw[i][0]);
		nvkm_wr32(device, lab_g5_fw[i][0], lab_g5_fw[i][1]);
	}
	if (lab_g5_dry_state(device, lab_g5_fw, lab_g5_nfw, &regs)) {
		*ret = lab_g5_auto_no(subdev, true, once, "after our host writes a register does not hold what was written", lab_g5_buf);
		return NULL;
	}
	/* ... and the script once more, from the registers as they are now */
	lab_g5_nin = 0;
	lab_g5_start(g);
	lab_g5_script(g);
	if (g->err) {
		*ret = lab_g5_auto_no(subdev, true, once, "not built after our writes", g->err);
		return NULL;
	}
	if (g->notes) {
		lab_g5_tag = "auto";
		lab_g5_notes(subdev, lab_g5_aname, g->notes);
		lab_g5_tag = "dry";
		*ret = lab_g5_auto_no(subdev, true, once, "the build after our writes carries a remark about a case outside the recordings", NULL);
		return NULL;
	}
	diff = lab_g5_dry_class(b, &c, lab_g5_compare(g->scr, g->nscr, lab_g5_fpred, lab_g5_nfpred, &c), &npll, &ngpio);
	if (diff == 2) {
		lab_g5_auto_diff(subdev, &c);
		*ret = lab_g5_auto_no(subdev, true, once, "the script built after our writes is not the one predicted before them", NULL);
		return NULL;
	}
	memcpy(lab_g5_xscr, g->scr, sizeof(g->scr[0]) * g->nscr);
	lab_g5_astep.scr = lab_g5_xscr;
	lab_g5_astep.nscr = g->nscr;
	if (lab_interp(subdev, NULL, &lab_g5_astep, false, &words) || words > 480) {
		*ret = lab_g5_auto_no(subdev, true, once, "the interpreter refuses the script or it does not fit the PMU", NULL);
		return NULL;
	}
	lab_g5_nfin = lab_g5_nin;
	memcpy(lab_g5_fin, lab_g5_in, sizeof(lab_g5_in[0]) * min_t(u32, lab_g5_nin, LAB_G5_IN_MAX));
	lab_g5_fdiff = diff;
	lab_g5_fmemx = words;
	/* lab_g5_pend stays as it is, as with lab_mem_g5 = 3: if this step is dropped before its script runs, what was left
	 * from the recorded step before is taken back and is owed again; lab_g5_dry_begin() clears the note when the step
	 * is executed. */
	lab_g5_auto_on = true;
	return &lab_g5_astep;
}

/* lab_mem_g5 = 4. Called from lab_replay_prog() after the PMU call of a generated step (ret: what it gave). The memory
 * clock must be where the script should have left it; only then our host writes after the script are made - they
 * assume it ran. Then the log, and the script in full with the registers it was built from if it is a new one.
 * Returns what lab_replay_prog() returns: below zero - the step failed (and no generated step follows until the module
 * is loaded again); 1 - one more step of the route, the caller asks again; 0 - memory runs at the level asked for. */
static int
lab_g5_auto_post(struct nvkm_subdev *subdev, int ret)
{
	struct nvkm_device *device = subdev->device;
	struct lab_g5 *g = &lab_g5_gen;
	u32 old[LAB_G5_HOST_MAX], i, khz, regs, bad, npost, n = lab_g5_astep.nscr;
	bool pll, want, more;

	lab_g5_auto_on = false;
	lab_plan_n = lab_plan_i = 0;
	if (lab_board && lab_board->after)
		lab_board->after(-1);	/* recorded plans that keep the memory state in software: it is not theirs any more */
	if (ret < 0) {
		lab_g5_afail = true;
		nvkm_error(subdev, "LAB g5 auto %s: the PMU call failed (%d) - nothing more is written; no generated step follows until the module is loaded again\n",
			   lab_g5_aname, ret);
		return ret;
	}
	lab_g5_cauto++;
	lab_g5_nin = 0;
	lab_g5_start(g);
	want = lab_g5_want_pll(g->b, g->tgt);
	pll = g->on_pll;
	khz = g->err ? 0 : (u32)LAB_G5_DIV64(g->cnum, g->cden ? g->cden : 1);
	if (g->err || pll != want || khz < g->tgt * 980 || khz > g->tgt * 1020) {
		lab_g5_afail = true;
		nvkm_error(subdev, "LAB g5 auto %s: after the built script the memory clock is NOT at the target: %u kHz on the %s (0x1373f0=%08x 0x137310=%08x 0x132000=%08x 0x132004=%08x), wanted %u MHz on the %s%s%s - our host writes after the script are not made; no generated step follows until the module is loaded again\n",
			   lab_g5_aname, khz, pll ? "PLL" : "divider", nvkm_rd32(device, 0x1373f0), nvkm_rd32(device, 0x137310),
			   nvkm_rd32(device, 0x132000), nvkm_rd32(device, 0x132004), g->tgt, want ? "PLL" : "divider",
			   g->err ? "; " : "", g->err ? g->err : "");
		return -EIO;
	}
	lab_g5_post(g);
	if (g->err || !lab_g5_host_ok(g->post, g->npost)) {
		lab_g5_afail = true;
		nvkm_error(subdev, "LAB g5 auto %s: our host writes after the script not built (%s) - none is made; no generated step follows until the module is loaded again\n",
			   lab_g5_aname, g->err ? g->err : "a write goes to a register outside the known list");
		return -EINVAL;
	}
	npost = g->npost;
	for (i = 0; i < npost; i++) {
		old[i] = nvkm_rd32(device, g->post[i][0]);
		nvkm_wr32(device, g->post[i][0], g->post[i][1]);
	}
	/* everything is written; the rest is the log */
	more = g->tgt != lab_g5_awant;
	lab_g5_amore = more;
	lab_g5_full_list(lab_g5_fw, lab_g5_fold, lab_g5_nfw);
	nvkm_info(subdev, "LAB g5 auto %s: executed. Host writes before the script: %u (%u a recorded step before left owed, %u of this step), address:before>written:%s\n",
		  lab_g5_aname, lab_g5_nfw, lab_g5_fleft, lab_g5_nfw - lab_g5_fleft, lab_g5_buf);
	lab_g5_full_list(g->post, old, npost);
	nvkm_info(subdev, "LAB g5 auto %s: host writes after the script: %u, address:before>written:%s\n", lab_g5_aname, npost,
		  lab_g5_buf);
	bad = lab_g5_dry_state(device, g->post, npost, &regs);
	if (bad)
		nvkm_warn(subdev, "LAB g5 auto %s: after our host writes that follow the script %u of %u registers do not hold what was written:%s\n",
			  lab_g5_aname, bad, regs, lab_g5_buf);
	if (!lab_g5_dry_known(lab_g5_xscr, n, lab_g5_fseen, &lab_g5_nfseen)) {
		lab_g5_tag = "auto";
		lab_g5_dump(subdev, lab_g5_aname, lab_g5_xscr, n, lab_g5_fin, lab_g5_nfin);
		lab_g5_tag = "dry";
	}
	nvkm_info(subdev, "LAB g5 auto %s: memory now %u kHz on the %s; asked for %u MHz: %s. The script handed to the PMU: %u words, about %u memx words; against the one predicted before our writes: %s. So far: generated %u steps, refused %u, the one-time work made %u times\n",
		  lab_g5_aname, khz, pll ? "PLL" : "divider", lab_g5_awant, more ? "one more step follows" : "there",
		  n, lab_g5_fmemx, lab_g5_fdiff ? "the same but for what the hardware sets itself" : "the same token for token",
		  lab_g5_cauto, lab_g5_cauto_no, lab_g5_conce);
	lab_g5_nfw = 0;
	return more ? 1 : 0;
}

/* lab_mem_g5 = 1 (09.12). Called from lab_replay_calc() when a recorded step is about to be put together for the PMU,
 * before the PMU script buffer is taken and before any host write of the step. Builds the script a run by our rules
 * would execute here - the same build as stage 1 below makes a moment later: our host writes left from the previous
 * step and those before this script applied in mind - and returns the step the interpreter is to read: the recorded
 * one, or, ONLY when the built script is the recorded one word for word (same length, memcmp), a copy of it whose
 * script is the built words. Everything else of the step (name, recorded host writes, the bit that allows it) is the
 * recorded step's. Reads registers, writes none; lab_g5_pend and the lists of stage 1 are left as they are.
 * lab_mem_g5 = 3 goes through here as well: lab_g5_full_pick() above. */
static const struct lab_step *
lab_g5_run_pick(struct nvkm_subdev *subdev, const struct lab_step *st)
{
	struct nvkm_device *device = subdev->device;
	struct lab_g5 *g = &lab_g5_gen;
	struct lab_g5_rec r;
	const char *why;
	u32 i, own, mode = READ_ONCE(lab_mem_g5);

	lab_g5_full_cancel(subdev);	/* a step by our rules left armed: gf100_ram_tidy takes it down, so this does nothing */
	if (!lab_g5_ok || st->gen)
		return st;
	if (mode == 3)
		return lab_g5_full_pick(subdev, st);
	if (mode != 1)
		return st;
	lab_g5_reset(g);
	g->err = NULL;
	lab_g5_nin = 0;
	why = lab_g5_classify(g, st->scr, st->nscr, &r);
	if (why) {
		lab_g5_xrec++;
		nvkm_info(subdev, "LAB g5 run %s: the PMU script is put together from the RECORDED array: the recorded script could not be read (%s)\n",
			  st->name, why);
		return st;
	}
	g->parts = lab_g5_hwparts(device);
	g->tgt = r.tgt;
	g->vsrc = r.vsrc;
	g->display = r.display;
	g->wrap_mode = r.wrap_mode;
	g->wrap_val = r.wrap_val;
	g->gen2 = -1;
	lab_g5_nin = 0;
	lab_g5_start(g);
	for (i = 0; lab_g5_pend && !g->err && i < lab_g5_nspost; i++) {
		own = lab_g5_own(lab_g5_spost[i][0]);
		lab_g5_put(g, lab_g5_spost[i][0], (lab_g5_spost[i][1] & ~own) | (nvkm_rd32(device, lab_g5_spost[i][0]) & own));
	}
	lab_g5_pre(g);
	lab_g5_script(g);
	if (g->err) {
		lab_g5_xrec++;
		nvkm_info(subdev, "LAB g5 run %s: the PMU script is put together from the RECORDED array: not built (%s)\n",
			  st->name, g->err);
		return st;
	}
	if (st->nscr <= 0 || g->nscr != (u32)st->nscr || g->nscr > LAB_G5_SCR_MAX ||
	    memcmp(g->scr, st->scr, sizeof(g->scr[0]) * g->nscr)) {
		lab_g5_xrec++;
		nvkm_info(subdev, "LAB g5 run %s: the PMU script is put together from the RECORDED array: the built script (%u words) is not the recorded one (%d words) word for word. So far: from built words %u steps, from the recorded array %u\n",
			  st->name, g->nscr, st->nscr, lab_g5_xbuilt, lab_g5_xrec);
		return st;
	}
	memcpy(lab_g5_xscr, g->scr, sizeof(g->scr[0]) * g->nscr);
	lab_g5_xstep = *st;
	lab_g5_xstep.scr = lab_g5_xscr;
	lab_g5_xstep.nscr = g->nscr;
	lab_g5_xbuilt++;
	nvkm_info(subdev, "LAB g5 run %s: the PMU script is put together from the BUILT words: %u words, the same as the recorded script word for word; the host writes stay the recorded ones. So far: from built words %u steps, from the recorded array %u\n",
		  st->name, g->nscr, lab_g5_xbuilt, lab_g5_xrec);
	return &lab_g5_xstep;
}

/* Stage 1, before the recorded host writes of the step: read the recorded script and build the whole transition the
 * way a run by our rules would go. Such a run would have made our host writes after the previous script; the recorded
 * steps often make theirs later, from the list of the next step, so ours are applied in mind first. */
static void
lab_g5_dry_begin(struct nvkm_subdev *subdev, const struct lab_step *st)
{
	struct nvkm_device *device = subdev->device;
	struct lab_g5 *g = &lab_g5_gen;
	struct lab_g5_rec r;
	const char *why;
	bool pend = lab_g5_pend;
	u32 parts, i, own, mode = READ_ONCE(lab_mem_g5);

	lab_g5_live = false;
	lab_g5_pend = false;	/* this step is executed: whatever was owed from the step before is made (a step by our
				 * rules made it for real in lab_g5_full_pick, a generated one in lab_g5_auto_calc) or is
				 * dropped (as in the dry run) */
	if (!lab_g5_ok || st->gen || lab_g5_full || lab_g5_auto_on || (mode != 2 && mode != 1 && mode != 3 && mode != 4))
		return;		/* a step by our rules makes none of the recorded host writes: nothing to compare with */
	parts = lab_g5_hwparts(device);
	lab_g5_reset(g);
	g->err = NULL;
	lab_g5_nin = 0;
	why = lab_g5_classify(g, st->scr, st->nscr, &r);
	if (why) {
		nvkm_info(subdev, "LAB g5 dry %s: the recorded script could not be read: %s\n", st->name, why);
		return;
	}
	g->parts = parts;
	g->tgt = r.tgt;
	g->vsrc = r.vsrc;
	g->display = r.display;
	g->wrap_mode = r.wrap_mode;
	g->wrap_val = r.wrap_val;
	g->gen2 = -1;
	lab_g5_nin = 0;
	(void)lab_g5_build;	/* the same four calls in one go; here our host writes of the previous step go in between */
	lab_g5_start(g);
	lab_g5_napre = lab_g5_nleft = 0;
	for (i = 0; pend && !g->err && i < lab_g5_nspost; i++) {
		own = lab_g5_own(lab_g5_spost[i][0]);
		lab_g5_apre[lab_g5_napre][0] = lab_g5_spost[i][0];
		lab_g5_apre[lab_g5_napre][1] = (lab_g5_spost[i][1] & ~own) | (nvkm_rd32(device, lab_g5_spost[i][0]) & own);
		lab_g5_put(g, lab_g5_apre[lab_g5_napre][0], lab_g5_apre[lab_g5_napre][1]);
		lab_g5_napre++;
	}
	lab_g5_nleft = lab_g5_napre;
	lab_g5_pre(g);
	lab_g5_script(g);
	lab_g5_post(g);
	if (g->err) {
		nvkm_info(subdev, "LAB g5 dry %s: not built: %s\n", st->name, g->err);
		return;
	}
	nvkm_info(subdev, "LAB g5 dry %s: the recorded script read as: target %u MHz; memory voltage fields of the level %u MHz (0: left as they are); %s; it waits on partitions %x, the hardware registers give partitions %x%s. Memory runs at %u kHz from the %s now, the target runs from the %s\n",
		  st->name, r.tgt, r.vsrc, r.display == LAB_G5_DISP_VBLANK ? "waits for the frame gap" :
		  r.display == LAB_G5_DISP_ON ? "pauses the display read without a frame gap wait" : "no display steps",
		  r.parts, parts, (r.parts && r.parts != parts) ? " - NOT THE SAME" : "",
		  (u32)LAB_G5_DIV64(g->cnum, g->cden ? g->cden : 1), g->on_pll ? "PLL" : "divider",
		  g->tgt_pll ? "PLL" : "divider");
	lab_g5_notes(subdev, st->name, g->notes);
	lab_g5_nascr = g->nscr;
	memcpy(lab_g5_ascr, g->scr, sizeof(g->scr[0]) * g->nscr);
	memcpy(lab_g5_apre + lab_g5_napre, g->pre, sizeof(g->pre[0]) * g->npre);
	lab_g5_napre += g->npre;
	lab_g5_napost = g->npost;
	memcpy(lab_g5_apost, g->post, sizeof(g->post[0]) * g->npost);
	lab_g5_dry_cmp(subdev, "what a run by our rules would execute here (registers before the recorded host writes, our host writes applied in mind)",
		       g->scr, g->nscr, st, false);
	lab_g5_live = true;
}

/* Stage 2, after the recorded host writes, right before the recorded script runs: did they leave what ours would, and
 * the script built from the registers as they are now. */
static void
lab_g5_dry_script(struct nvkm_subdev *subdev, const struct lab_step *st)
{
	struct nvkm_device *device = subdev->device;
	struct lab_g5 *g = &lab_g5_gen;
	struct lab_g5_cmp c;
	u32 regs, bad, npll, ngpio;
	int diff;

	if (!lab_g5_live)
		return;
	bad = lab_g5_dry_state(device, lab_g5_apre, lab_g5_napre, &regs);
	nvkm_info(subdev, "LAB g5 dry %s: host writes between the scripts by our rules: %u left from the previous step, %u before this script, to %u registers; after the recorded ones %u of these registers hold another value than ours would leave%s%s\n",
		  st->name, lab_g5_nleft, lab_g5_napre - lab_g5_nleft, regs, bad, bad ? ":" : "", lab_g5_buf);
	lab_g5_nin = 0;
	lab_g5_start(g);
	lab_g5_script(g);
	if (g->err) {
		nvkm_info(subdev, "LAB g5 dry %s: not built from the registers before the script: %s\n", st->name, g->err);
		lab_g5_live = false;
		return;
	}
	diff = lab_g5_dry_cmp(subdev, "built from the registers right before the script runs (after the recorded host writes)",
			      g->scr, g->nscr, st, true);
	lab_g5_dry_copies(subdev, st->name);
	if (lab_g5_dry_class(&lab_g5_brd, &c, lab_g5_compare(g->scr, g->nscr, lab_g5_ascr, lab_g5_nascr, &c), &npll, &ngpio) == 2) {
		nvkm_info(subdev, "LAB g5 dry %s: this build is not what a run by our rules would execute (%u words against %u): the recorded host writes left the registers in another state than ours would. That one against the recording:\n",
			  st->name, g->nscr, lab_g5_nascr);
		lab_g5_dry_cmp(subdev, "a run by our rules", lab_g5_ascr, lab_g5_nascr, st, true);
	}
	if (diff == 2 && lab_mem_g5_dump > 0 && !lab_g5_dry_printed(g->scr, g->nscr)) {
		lab_mem_g5_dump--;
		lab_g5_dump(subdev, st->name, g->scr, g->nscr, lab_g5_in, lab_g5_nin);
	}
}

/* Stage 3, the recorded script has run: our host writes after it, built from the registers as they are now. Called
 * after every script that ran without an error, in any mode: it also notes that the recorded step with the upload of
 * the training patterns has run (lab_mem_g5 = 3 waits for that). */
static void
lab_g5_dry_post(struct nvkm_subdev *subdev, const struct lab_step *st)
{
	struct nvkm_device *device = subdev->device;
	struct lab_g5 *g = &lab_g5_gen;
	u32 regs, bad;

	if (!lab_g5_full && !st->gen && lab_g5_uploads(st))
		lab_g5_booted = true;	/* NVIDIA's first script after boot has run here, with its host writes */
	if (!lab_g5_live)
		return;
	lab_g5_nin = 0;
	lab_g5_start(g);
	lab_g5_post(g);
	if (g->err) {
		nvkm_info(subdev, "LAB g5 dry %s: host writes after the script not built: %s\n", st->name, g->err);
		lab_g5_live = false;
		return;
	}
	lab_g5_nspost = g->npost;
	memcpy(lab_g5_spost, g->post, sizeof(g->post[0]) * g->npost);
	lab_g5_pend = true;
	bad = lab_g5_dry_state(device, lab_g5_spost, lab_g5_nspost, &regs);
	nvkm_info(subdev, "LAB g5 dry %s: host writes after the script by our rules: %u, to %u registers (%s as built ahead); %u of these registers would change now%s%s\n",
		  st->name, lab_g5_nspost, regs,
		  lab_g5_dry_same(lab_g5_spost, lab_g5_nspost, lab_g5_apost, lab_g5_napost) ? "the same" : "NOT the same",
		  bad, bad ? ":" : "", lab_g5_buf);
}

/* Stage 4, after the recorded host writes that follow the script (if the step has any). */
static void
lab_g5_dry_end(struct nvkm_subdev *subdev, const struct lab_step *st)
{
	struct nvkm_device *device = subdev->device;
	u32 regs, bad;

	if (!lab_g5_live)
		return;
	lab_g5_live = false;
	if (!st->npost) {
		nvkm_info(subdev, "LAB g5 dry %s: the recorded step has no host writes after the script (in the recording they come before the next script)\n",
			  st->name);
		return;
	}
	bad = lab_g5_dry_state(device, lab_g5_spost, lab_g5_nspost, &regs);
	nvkm_info(subdev, "LAB g5 dry %s: after the recorded host writes that follow the script %u of the %u registers ours touch hold another value than ours would leave%s%s\n",
		  st->name, bad, regs, bad ? ":" : "", lab_g5_buf);
}

/* At load: read the VBIOS; say what the generator sees and which one-time writes NVIDIA's driver would make before its
 * first script (none of them is made here; lab_mem_g5 = 4 makes them before its first step, lab_g5_auto_calc). */
static void
lab_g5_probe(struct gf100_ram *ram)
{
	static const char * const kind[] = { "rule", "constant, not understood", "no rule: NVIDIA does it on some chips only", "pattern" };
	struct nvkm_subdev *subdev = &ram->base.fb->subdev;
	struct nvkm_device *device = subdev->device;
	struct nvkm_bios *bios = device->bios;
	struct lab_g5_board *b = &lab_g5_brd;
	struct lab_g5 *g = &lab_g5_gen;
	u32 raw = (nvkm_rd32(device, 0x101000) >> 2) & 0xf, i, npat = 0, dpat = 0, a, d;
	const char *why;
	u8 *seen;
	int p = 0;

	lab_g5_ok = false;
	if (ram->base.type != NVKM_RAM_TYPE_GDDR5 || !bios || !bios->data || bios->size < 0x200)
		return;
	seen = kvzalloc((bios->size + 7) / 8, GFP_KERNEL);
	if (!seen)
		return;
	why = lab_g5_parse(bios->data, bios->size, raw, b, seen);
	kvfree(seen);
	if (why) {
		nvkm_info(subdev, "LAB g5: the GDDR5 memory script generator does not apply to this card: %s\n", why);
		return;
	}
	lab_g5_ok = true;
	g->b = b;
	g->rd = lab_g5_rdreg;
	g->priv = device;
	g->gen2 = -1;
	lab_g5_buf[0] = 0;
	for (i = 0; i < b->nlv; i++)
		p += scnprintf(lab_g5_buf + p, sizeof(lab_g5_buf) - p, "%s%u (%s)", i ? ", " : "", b->lv_mhz[i],
			       !b->lv_mhz[i] ? "-" : lab_g5_tabs(b, b->lv_mhz[i]) < 0 ? "no tables" :
			       lab_g5_want_pll(b, b->lv_mhz[i]) ? "PLL" : "divider");
	nvkm_info(subdev, "LAB g5: GDDR5 memory scripts can be built from the VBIOS and the register state here. Memory strap %u; levels, MHz: %s; rammap entries %u, table sets %u; partitions by the hardware registers %x (0x022438=%08x 0x02243c=%08x 0x022554=%08x); registers 0x10076x: %08x %08x %08x (non-zero: second chip generation); training patterns by NVIDIA's rule: %s. lab_mem_g5=%u (2: dry run - at every recorded memory step the built script is compared with the recorded one in the log, nothing built is executed; 1: the same, and the PMU gets the built words where they are the recorded ones; 3: the run by our rules after the recorded first step; 4: everything by the generator, nothing from a recording; 0: off)\n",
		  raw, lab_g5_buf, b->ncfg, b->nslot, lab_g5_hwparts(device), nvkm_rd32(device, 0x022438),
		  nvkm_rd32(device, 0x02243c), nvkm_rd32(device, 0x022554), nvkm_rd32(device, 0x100760),
		  nvkm_rd32(device, 0x100764), nvkm_rd32(device, 0x100768),
		  b->pat_vbios ? "from the VBIOS tables" : "the constant table", lab_mem_g5);
	lab_g5_boot(g);
	if (g->err) {
		nvkm_info(subdev, "LAB g5: one-time writes not built: %s\n", g->err);
		return;
	}
	for (i = 0; i < g->nboot; i++) {
		if (g->bootk[i] == LAB_G5_BOOT_PATTERN) {
			npat++;
			continue;
		}
		nvkm_info(subdev, "LAB g5: one-time write of NVIDIA's driver before its first script (made here only with lab_mem_g5=4, before the first step): 0x%06x %08x -> %08x (%s)\n",
			  g->boot[i][0], nvkm_rd32(device, g->boot[i][0]), g->boot[i][1], kind[g->bootk[i] & 3]);
	}
	/* how far the patterns NVIDIA would load are from the constant table this driver loads at init */
	for (i = 0; b->pat_vbios && i < LAB_G5_PATS; i++) {
		a = lab_g5_train0[i % 12];
		d = lab_g5_train1[i % 12];
		if ((b->pat[4][i] << 4 | b->pat[2][i]) != a || b->pat[0][i] != d ||
		    (b->pat[5][i] << 4 | b->pat[3][i]) != a || b->pat[1][i] != d)
			dpat++;
	}
	nvkm_info(subdev, "LAB g5: one-time upload of the training patterns by NVIDIA's rule: %u writes (made here only with lab_mem_g5=4, before the first step); %u of the %u patterns differ from the constant table this driver loads at init\n",
		  npat, dpat, LAB_G5_PATS);
}
/* =================== end of LAB: GDDR5 memory scripts built from the VBIOS =================== */
/* LAB_G5_GLUE_END */
