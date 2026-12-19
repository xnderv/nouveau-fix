// СТЕНД ДЛЯ ЯДРА ГЕНЕРАТОРА СКРИПТОВ ПАМЯТИ GDDR5 НА C (08.12.2026).
// Ядро — файл lab/memgen-gddr5-core.c (текст между LAB_G5_CORE_BEGIN и LAB_G5_CORE_END; тот же текст потом вставляется
// в лабораторный драйвер); скрипт lab/memgen-gddr5-ctest.sh вырезает его в g5-core.inc и собирает здесь обычным
// компилятором, без ядра Linux. Два режима:
//   cases ФАЙЛ [-v]            — случаи от «memgen-gddr5.py cases»: плата глазами генератора, состояние регистров и
//        ожидаемый результат эталона на Python. Сверки на каждый случай: записи хоста «до», слова скрипта, записи хоста
//        «после», замечания, список регистров без состояния — C против эталона (должно совпасть всегда); слова скрипта —
//        C против записи драйвера NVIDIA 390 (в словах 0x132000 биты 16–17 — показания самой PLL — не сравниваются).
//        Отдельно — часть «до первого скрипта» (разовые записи хоста и шаблоны тренировки).
//        Для сухого прогона в драйвере: чтение записанного скрипта (lab_g5_classify — цель, уровень напряжения, экран,
//        обвязка, разделы) — C против эталона; сравнение скриптов по шагам (lab_g5_compare) — против сравнения слов.
//   boards СПИСОК ВЫХОД        — разбор VBIOS: по списку «путь, ремешок, метка» (от «memgen-gddr5.py boards») печатает
//        плату так же, как эталон; файлы сравниваются снаружи.
// Ничего не меняет, железо не трогает.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int8_t s8;
typedef int32_t s32;
#define LAB_G5_DIV64(a, b) ((a) / (b))

#include "g5-core.inc"

struct state { int n; u32 *reg, *val; };

static struct lab_g5 G, G2;
static int verbose;

static bool
rd(void *priv, u32 reg, u32 *val)
{
	struct state *s = priv;
	int lo = 0, hi = s->n - 1, mid;

	while (lo <= hi) {
		mid = (lo + hi) / 2;
		if (s->reg[mid] == reg) {
			*val = s->val[mid];
			return true;
		}
		if (s->reg[mid] < reg)
			lo = mid + 1;
		else
			hi = mid - 1;
	}
	return false;
}

static void
hexbytes(const char *p, u8 *dst, int n)
{
	int i;
	unsigned v;

	while (*p == ' ')
		p++;
	for (i = 0; i < n; i++) {
		if (sscanf(p + 2 * i, "%2x", &v) != 1) {
			fprintf(stderr, "плохая строка байтов: %s\n", p);
			exit(2);
		}
		dst[i] = v;
	}
}

static u32 *
nums(char **p, int n, int base)
{
	u32 *a = calloc(n ? n : 1, sizeof(*a));
	int i;

	for (i = 0; i < n; i++)
		a[i] = strtoul(*p, p, base);
	return a;
}

/* печать платы в том же виде, что board_lines() эталона */
static void
board_print(FILE *f, const struct lab_g5_board *b)
{
	const struct lab_g5_pll *q;
	const struct lab_g5_gpio *gq;
	int i, j, k;

	fprintf(f, "dims %u %u %u %u %u %u", b->rs, b->ncfg, b->nslot, b->ntiming, b->raw, b->init_col);
	for (i = 0; i < b->nslot; i++)
		fprintf(f, " %u", b->col[i]);
	fprintf(f, "\n");
	fprintf(f, "partslot");
	for (i = 0; i < 16; i++)
		fprintf(f, " %u", b->part_slot[i]);
	fprintf(f, "\nlv %u ", b->nlv);
	for (i = 0; i < b->nlv; i++)
		fprintf(f, "%s%u %u", i ? " " : "", b->lv_mhz[i], b->lv_flag[i]);
	fprintf(f, "\n");
	for (i = 0; i < b->ncfg; i++) {
		fprintf(f, "M ");
		for (k = 0; k < 16; k++)
			fprintf(f, "%02x", b->cfg[i].M[k]);
		fprintf(f, "\n");
		for (j = 0; j < b->nslot; j++) {
			fprintf(f, "R ");
			for (k = 0; k < 16; k++)
				fprintf(f, "%02x", b->cfg[i].R[j][k]);
			fprintf(f, "\nT ");
			for (k = 0; k < 32; k++)
				fprintf(f, "%02x", b->cfg[i].T[j][k]);
			fprintf(f, "\n");
		}
	}
	for (i = 0; i < 2; i++) {
		q = i ? &b->rpll : &b->mpll;
		if (!q->have)
			fprintf(f, "pll 0 0 0 0 0 0 0 0 0 0 0 0\n");
		else
			fprintf(f, "pll 1 %u %u %u %u %u %u %u %u %u %u %u\n", q->min_vco, q->max_vco, q->min_in, q->max_in,
				q->min_m, q->max_m, q->min_n, q->max_n, q->min_p, q->max_p, q->ref);
	}
	for (i = 0; i < 2; i++) {
		gq = i ? &b->vref : &b->vddq;
		if (!gq->have)
			fprintf(f, "gpio 0 0 0 0 0\n");
		else
			fprintf(f, "gpio 1 %x %u %u %u\n", gq->reg, gq->shift, gq->log0, gq->log1);
	}
	fprintf(f, "hdr %u %u %u %x\n", b->have_settle, b->settle, b->have_pwrd, b->pwrd);
	fprintf(f, "flags %u %u %u %u %x %x\n", b->big, b->split_train, b->varies13, b->dev440,
		b->init_mr0[0], b->init_mr0[1]);
	fprintf(f, "delay %x", b->d644_have);
	for (i = 0; i < 16; i++)
		fprintf(f, " %x", b->d644[i]);
	fprintf(f, "\ndelay %x", b->d640_have);
	for (i = 0; i < 16; i++)
		fprintf(f, " %x", b->d640[i]);
	fprintf(f, "\npat %u\n", b->pat_vbios);
	if (b->pat_vbios) {
		for (j = 0; j < 6; j++) {
			fprintf(f, "p");
			for (i = 0; i < LAB_G5_PATS; i++)
				fprintf(f, " %x", b->pat[j][i]);
			fprintf(f, "\n");
		}
	}
}

static int
boards_main(const char *list, const char *outp)
{
	FILE *f = fopen(list, "r"), *o = fopen(outp, "w"), *rf;
	char *line = NULL, *path, *tag, *p;
	size_t cap = 0;
	static struct lab_g5_board b;
	int n = 0, ok = 0;

	if (!f || !o) {
		fprintf(stderr, "не открыть список или выходной файл\n");
		return 2;
	}
	while (getline(&line, &cap, f) > 0) {
		long len;
		u8 *rom, *seen;
		const char *err;
		u32 raw;

		path = line;
		p = strchr(line, '\t');
		if (!p)
			continue;
		*p++ = 0;
		raw = strtoul(p, &p, 10);
		tag = p + 1;
		tag[strcspn(tag, "\n")] = 0;
		rf = fopen(path, "rb");
		if (!rf) {
			fprintf(stderr, "образ из списка не открыть (метка %s)\n", tag);
			return 2;
		}
		fseek(rf, 0, SEEK_END);
		len = ftell(rf);
		fseek(rf, 0, SEEK_SET);
		rom = malloc(len ? len : 1);
		seen = calloc(len / 8 + 1, 1);
		if (fread(rom, 1, len, rf) != (size_t)len) {
			fprintf(stderr, "образ не прочитан (метка %s)\n", tag);
			return 2;
		}
		fclose(rf);
		err = lab_g5_parse(rom, len, raw, &b, seen);
		fprintf(o, "board %s\n", tag);
		if (err) {
			fprintf(o, "fail\n");
			if (verbose)
				printf("%s: %s\n", tag, err);
		} else {
			board_print(o, &b);
			ok++;
		}
		n++;
		free(rom);
		free(seen);
	}
	fclose(o);
	printf("разбор VBIOS на C: вариантов «образ + ремешок» %d, разобрано %d, отказов %d\n", n, ok, n - ok);
	return 0;
}

/* слова скрипта равны с точностью до показаний PLL в слове 0x132000 (биты 16–17) */
static bool
words_eq(const u32 *a, int na, const u32 *b, int nb)
{
	int i = 0, k, ln;

	if (na != nb)
		return false;
	while (i < na) {
		if (a[i] != b[i])
			return false;
		ln = a[i] >> 16;
		if (ln < 1 || i + ln > na)
			return false;
		if ((a[i] & 0xffff) == 0x21) {
			for (k = i + 1; k + 1 < i + ln; k += 2) {
				if (a[k] != b[k])
					return false;
				if ((a[k + 1] ^ b[k + 1]) & (a[k] == 0x132000 ? ~0x00030000u : ~0u))
					return false;
			}
		} else {
			for (k = i + 1; k < i + ln; k++)
				if (a[k] != b[k])
					return false;
		}
		i += ln;
	}
	return true;
}

static void
show_words(const char *what, const u32 *a, int n, const u32 *b, int nb)
{
	int i, first = -1;

	for (i = 0; i < n || i < nb; i++) {
		if (i >= n || i >= nb || a[i] != b[i]) {
			first = i;
			break;
		}
	}
	printf("      %s: длины %d и %d, первое отличие в слове %d", what, n, nb, first);
	printf("\n        C     :");
	for (i = first < 3 ? 0 : first - 3; first >= 0 && i < first + 8 && i < n; i++)
		printf(" %08x", a[i]);
	printf("\n        эталон:");
	for (i = first < 3 ? 0 : first - 3; first >= 0 && i < first + 8 && i < nb; i++)
		printf(" %08x", b[i]);
	printf("\n");
}

/* причины отказа ядра на C: сколько раз какая встретилась */
static const char *why_text[64];
static int why_cnt[64], why_n;

static void
why_add(const char *w)
{
	int i;

	for (i = 0; i < why_n; i++) {
		if (why_text[i] == w) {
			why_cnt[i]++;
			return;
		}
	}
	if (why_n < 64) {
		why_text[why_n] = w;
		why_cnt[why_n++] = 1;
	}
}

static int
cmp_u32(const void *a, const void *b)
{
	u32 x = *(const u32 *)a, y = *(const u32 *)b;

	return x < y ? -1 : x > y;
}

static struct lab_g5_board *boards;
static char (*board_name)[48];
static int board_cap;

static int
cases_main(const char *path)
{
	FILE *f = fopen(path, "r");
	char *line = NULL, *p, tag[160] = "";
	size_t cap = 0;
	struct state *states = NULL;
	int nstates = 0, cs = 0;
	struct lab_g5_board *b = NULL;
	int nb = 0, cfg = 0, slot_r = 0, slot_t = 0, npl = 0, ngp = 0, ndl = 0, npat = 0;
	/* текущий случай */
	int c_board = 0, c_state = 0, have_case = 0;
	u32 *xpre = NULL, *xscr = NULL, *xpost = NULL, *xnv = NULL, *xmiss = NULL;
	int npre = 0, nscr = 0, npost = 0, nnv = 0, nmiss = 0, xerr = 0;
	u32 xnotes = 0;
	/* итоги */
	int total = 0, ok = 0, bad_err = 0, bad_pre = 0, bad_scr = 0, bad_post = 0, bad_notes = 0, bad_miss = 0, errs = 0;
	int nv_new = 0, nv_new_eq = 0, nv_new_exact = 0, nv_old = 0, nv_old_eq = 0, synth = 0;
	int boots = 0, boots_ok = 0, max_scr = 0, max_slots = 0;
	int b_board = 0, b_state = 0, b_gen2 = 0, b_err = 0;
	char b_lab[64] = "";
	int cl_n = 0, cl_ok = 0, cm_n = 0, cm_same = 0, cm_val = 0, cm_val132 = 0, cm_struct = 0, cm_bad = 0;
	int i, n;

	if (!f) {
		fprintf(stderr, "не открыть файл случаев\n");
		return 2;
	}
	while (getline(&line, &cap, f) > 0) {
		p = line;
		if (!strncmp(p, "board ", 6)) {
			if (nb >= board_cap) {
				board_cap = board_cap ? board_cap * 2 : 64;
				boards = realloc(boards, board_cap * sizeof(*boards));
				board_name = realloc(board_name, board_cap * sizeof(*board_name));
				if (!boards || !board_name)
					return 2;
			}
			b = &boards[nb];
			memset(b, 0, sizeof(*b));
			line[strcspn(line, "\n")] = 0;
			snprintf(board_name[nb], sizeof(board_name[nb]), "%s", line + 6);
			nb++;
			cfg = -1; npl = ngp = ndl = npat = 0;
		} else if (!strncmp(p, "dims ", 5)) {
			p += 5;
			b->rs = strtoul(p, &p, 10);
			b->ncfg = strtoul(p, &p, 10);
			b->nslot = strtoul(p, &p, 10);
			b->ntiming = strtoul(p, &p, 10);
			b->raw = strtoul(p, &p, 10);
			b->init_col = strtoul(p, &p, 10);
			if (b->nslot > LAB_G5_SLOTS)
				return 2;
			for (i = 0; i < b->nslot; i++)
				b->col[i] = strtoul(p, &p, 10);
		} else if (!strncmp(p, "partslot ", 9)) {
			p += 9;
			for (i = 0; i < 16; i++)
				b->part_slot[i] = strtoul(p, &p, 10);
		} else if (!strncmp(p, "lv ", 3)) {
			p += 3;
			b->nlv = strtoul(p, &p, 10);
			for (i = 0; i < b->nlv; i++) {
				b->lv_mhz[i] = strtoul(p, &p, 10);
				b->lv_flag[i] = strtoul(p, &p, 10);
			}
		} else if (!strncmp(p, "M ", 2)) {
			cfg++; slot_r = slot_t = 0;
			hexbytes(p + 2, b->cfg[cfg].M, 16);
		} else if (!strncmp(p, "R ", 2)) {
			hexbytes(p + 2, b->cfg[cfg].R[slot_r++], 16);
		} else if (!strncmp(p, "T ", 2)) {
			hexbytes(p + 2, b->cfg[cfg].T[slot_t++], 32);
		} else if (!strncmp(p, "pll ", 4)) {
			struct lab_g5_pll *q = npl++ ? &b->rpll : &b->mpll;
			unsigned v[12];
			sscanf(p + 4, "%u %u %u %u %u %u %u %u %u %u %u %u", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5], &v[6],
			       &v[7], &v[8], &v[9], &v[10], &v[11]);
			q->have = v[0]; q->min_vco = v[1]; q->max_vco = v[2]; q->min_in = v[3]; q->max_in = v[4];
			q->min_m = v[5]; q->max_m = v[6]; q->min_n = v[7]; q->max_n = v[8]; q->min_p = v[9]; q->max_p = v[10];
			q->ref = v[11];
		} else if (!strncmp(p, "gpio ", 5)) {
			struct lab_g5_gpio *q = ngp++ ? &b->vref : &b->vddq;
			unsigned v[5];
			sscanf(p + 5, "%u %x %u %u %u", &v[0], &v[1], &v[2], &v[3], &v[4]);
			q->have = v[0]; q->reg = v[1]; q->shift = v[2]; q->log0 = v[3]; q->log1 = v[4];
		} else if (!strncmp(p, "hdr ", 4)) {
			unsigned v[4];
			sscanf(p + 4, "%u %u %u %x", &v[0], &v[1], &v[2], &v[3]);
			b->have_settle = v[0]; b->settle = v[1]; b->have_pwrd = v[2]; b->pwrd = v[3];
		} else if (!strncmp(p, "flags ", 6)) {
			unsigned v[4];
			if (sscanf(p + 6, "%u %u %u %u %x %x", &v[0], &v[1], &v[2], &v[3],
				   &b->init_mr0[0], &b->init_mr0[1]) != 6)
				return 2;
			b->big = v[0]; b->split_train = v[1]; b->varies13 = v[2]; b->dev440 = v[3];
		} else if (!strncmp(p, "delay ", 6)) {
			u32 *dst = ndl ? b->d640 : b->d644;
			p += 6;
			if (ndl++)
				b->d640_have = strtoul(p, &p, 16);
			else
				b->d644_have = strtoul(p, &p, 16);
			for (i = 0; i < 16; i++)
				dst[i] = strtoul(p, &p, 16);
		} else if (!strncmp(p, "pat ", 4)) {
			b->pat_vbios = atoi(p + 4);
		} else if (!strncmp(p, "p ", 2)) {
			p += 2;
			for (i = 0; i < LAB_G5_PATS; i++)
				b->pat[npat][i] = strtoul(p, &p, 16);
			npat++;
		} else if (!strncmp(p, "state ", 6)) {
			int sid, cnt;
			sscanf(p + 6, "%d %d", &sid, &cnt);
			if (sid > cs) {
				cs = sid * 2 + 16;
				states = realloc(states, (cs + 1) * sizeof(*states));
			}
			if (sid > nstates)
				nstates = sid;
			states[sid].n = cnt;
			states[sid].reg = calloc(cnt ? cnt : 1, sizeof(u32));
			states[sid].val = calloc(cnt ? cnt : 1, sizeof(u32));
			for (i = 0; i < cnt; i++) {
				if (getline(&line, &cap, f) <= 0)
					return 2;
				p = line;
				states[sid].reg[i] = strtoul(p, &p, 16);
				states[sid].val[i] = strtoul(p, &p, 16);
			}
		} else if (!strncmp(p, "case ", 5)) {
			int cid;
			sscanf(p + 5, "%d %d %d %159s", &cid, &c_board, &c_state, tag);
			have_case = 1;
		} else if (!strncmp(p, "in ", 3)) {
			int tgt, vsrc, wm, g2, disp;
			unsigned wv, parts;
			sscanf(p + 3, "%d %d %d %x %d %d %x", &tgt, &vsrc, &wm, &wv, &g2, &disp, &parts);
			G.b = &boards[c_board - 1];
			G.rd = rd;
			G.priv = &states[c_state];
			G.tgt = tgt; G.vsrc = vsrc; G.wrap_mode = wm; G.wrap_val = wv; G.gen2 = g2; G.display = disp;
			G.parts = parts;
		} else if (!strncmp(p, "pre ", 4)) {
			p += 4; npre = strtoul(p, &p, 10); free(xpre); xpre = nums(&p, 2 * npre, 16);
		} else if (!strncmp(p, "scr ", 4)) {
			p += 4; nscr = strtoul(p, &p, 10); free(xscr); xscr = nums(&p, nscr, 16);
		} else if (!strncmp(p, "post ", 5)) {
			p += 5; npost = strtoul(p, &p, 10); free(xpost); xpost = nums(&p, 2 * npost, 16);
		} else if (!strncmp(p, "res ", 4)) {
			p += 4;
			xnotes = strtoul(p, &p, 16); xerr = strtoul(p, &p, 10); nmiss = strtoul(p, &p, 10);
			free(xmiss); xmiss = nums(&p, nmiss, 16);
		} else if (!strncmp(p, "nv ", 3) && have_case) {
			u32 miss[LAB_G5_ST_SIZE];
			int nm = 0, good = 1, e_pre = 0, e_scr = 0, e_post = 0, e_notes = 0, e_miss = 0, e_err = 0;

			p += 3; nnv = strtoul(p, &p, 10); free(xnv); xnv = nums(&p, nnv, 16);
			have_case = 0;
			lab_g5_build(&G);
			total++;
			if ((int)G.sused > max_slots)
				max_slots = G.sused;
			if (!!G.err != !!xerr) {
				e_err = 1;
			} else if (!G.err) {
				if ((int)G.nscr > max_scr)
					max_scr = G.nscr;
				e_pre = (int)G.npre != npre || memcmp(G.pre, xpre, 8 * npre);
				e_scr = (int)G.nscr != nscr || memcmp(G.scr, xscr, 4 * nscr);
				e_post = (int)G.npost != npost || memcmp(G.post, xpost, 8 * npost);
				e_notes = G.notes != xnotes;
				for (i = 0; i < (int)LAB_G5_ST_SIZE; i++)
					if (G.sfl[i] & LAB_G5_S_MISS)
						miss[nm++] = G.sreg[i];
				qsort(miss, nm, sizeof(u32), cmp_u32);
				e_miss = nm != nmiss || memcmp(miss, xmiss, 4 * nm);
			} else {
				errs++;
				why_add(G.err);
			}
			good = !(e_err | e_pre | e_scr | e_post | e_notes | e_miss);
			ok += good; bad_err += e_err; bad_pre += e_pre; bad_scr += e_scr; bad_post += e_post;
			bad_notes += e_notes; bad_miss += e_miss;
			if (!good || verbose > 1) {
				printf("  %s случай %d (%s; плата %s; цель %u МГц, напряжение по %u, экран %u, разделы %x):%s%s%s%s%s%s%s\n",
				       good ? "совпал" : "РАЗЛИЧИЕ", total, tag, board_name[c_board - 1], G.tgt, G.vsrc, G.display,
				       G.parts, e_err ? " сбой/успех" : "", e_pre ? " записи «до»" : "", e_scr ? " скрипт" : "",
				       e_post ? " записи «после»" : "", e_notes ? " замечания" : "", e_miss ? " регистры без состояния" : "",
				       good ? " всё" : "");
				if (e_err)
					printf("      C: %s; эталон: %s\n", G.err ? G.err : "собрал", xerr ? "сбой" : "собрал");
				if (e_scr && verbose)
					show_words("скрипт", G.scr, G.nscr, xscr, nscr);
				if (e_pre && verbose)
					show_words("записи «до»", (u32 *)G.pre, 2 * G.npre, xpre, 2 * npre);
				if (e_post && verbose)
					show_words("записи «после»", (u32 *)G.post, 2 * G.npost, xpost, 2 * npost);
				if (e_notes)
					printf("      замечания: C %05x, эталон %05x\n", G.notes, xnotes);
				if (e_miss && verbose) {
					printf("      без состояния: C");
					for (i = 0; i < nm; i++)
						printf(" %06x", miss[i]);
					printf("; эталон");
					for (i = 0; i < nmiss; i++)
						printf(" %06x", xmiss[i]);
					printf("\n");
				}
			}
			n = strlen(tag);
			if (n > 4 && !strcmp(tag + n - 4, ":new")) {
				nv_new++;
				if (!G.err && words_eq(G.scr, G.nscr, xnv, nnv))
					nv_new_eq++;
				if (!G.err && (int)G.nscr == nnv && !memcmp(G.scr, xnv, 4 * nnv))
					nv_new_exact++;
			} else if (n > 4 && !strcmp(tag + n - 4, ":old")) {
				nv_old++;
				if (!G.err && words_eq(G.scr, G.nscr, xnv, nnv))
					nv_old_eq++;
			} else {
				synth++;
			}
			if (nnv) {
				/* чтение записанного скрипта: входы генератора, как их определил эталон (строка in), — по словам NVIDIA */
				struct lab_g5_rec rec;
				struct lab_g5_cmp cmp;
				const char *why;
				bool same, exact, only132 = true;

				G2.b = G.b; G2.rd = rd; G2.priv = G.priv;
				lab_g5_reset(&G2);
				G2.err = NULL;
				why = lab_g5_classify(&G2, xnv, nnv, &rec);
				cl_n++;
				if (!why && rec.tgt == G.tgt && rec.vsrc == G.vsrc && rec.display == G.display && rec.parts == G.parts &&
				    rec.wrap_mode == G.wrap_mode && rec.wrap_val == G.wrap_val) {
					cl_ok++;
				} else {
					printf("  РАЗЛИЧИЕ чтения скрипта, случай %d (%s; плата %s): C %s цель %u напряжение %u экран %u обвязка %u/%x разделы %x; эталон цель %u напряжение %u экран %u обвязка %u/%x разделы %x\n",
					       total, tag, board_name[c_board - 1], why ? why : "", rec.tgt, rec.vsrc, rec.display, rec.wrap_mode,
					       rec.wrap_val, rec.parts, G.tgt, G.vsrc, G.display, G.wrap_mode, G.wrap_val, G.parts);
				}
				/* сравнение по шагам: собранный скрипт против записанного */
				if (!G.err) {
					exact = (int)G.nscr == nnv && !memcmp(G.scr, xnv, 4 * nnv);
					same = lab_g5_compare(G.scr, G.nscr, xnv, nnv, &cmp);
					cm_n++;
					for (i = 0; i < (int)cmp.nd; i++)
						if (cmp.d[i].kind != LAB_G5_D_VALUE || cmp.d[i].ax != 0x132000 ||
						    ((cmp.d[i].ay ^ cmp.d[i].by) & ~0x00030000u))
							only132 = false;
					if (exact && !same) {		/* равные слова обязаны дать «одинаковы» */
						cm_bad++;
						printf("  РАЗЛИЧИЕ сравнения по шагам, случай %d (%s): слова равны, а сравнение нашло отличия\n", total, tag);
					} else if (same && !exact && !words_eq(G.scr, G.nscr, xnv, nnv)) {
						cm_bad++;	/* шаги равны, а слова нет — так бывает только при другой упаковке записей */
						printf("  РАЗЛИЧИЕ сравнения по шагам, случай %d (%s): шаги равны, а слова нет\n", total, tag);
					} else if (!same && !cmp.torn && !cmp.nonly_a && !cmp.nonly_b && !cmp.noparg && !cmp.bad && only132 &&
						   cmp.nval <= LAB_G5_CMP_MAX && !words_eq(G.scr, G.nscr, xnv, nnv)) {
						cm_bad++;	/* отличия только в показаниях PLL обязаны совпасть со сверкой слов с маской */
						printf("  РАЗЛИЧИЕ сравнения по шагам, случай %d (%s): отличия только в показаниях PLL, а слова с маской не равны\n", total, tag);
					}
					if (n > 4 && !strcmp(tag + n - 4, ":new")) {
						if (same)
							cm_same++;
						else if (!cmp.torn && !cmp.nonly_a && !cmp.nonly_b && !cmp.noparg && !cmp.bad) {
							cm_val++;
							cm_val132 += only132 && cmp.nval <= LAB_G5_CMP_MAX;
						} else {
							cm_struct++;
						}
						if (!same && verbose) {
							printf("    шаги, случай %d (%s; плата %s): значений %u, аргументов оп. %u, лишних у C %u, лишних у NVIDIA %u%s\n",
							       total, tag, board_name[c_board - 1], cmp.nval, cmp.noparg, cmp.nonly_a, cmp.nonly_b,
							       cmp.torn ? ", дальше разошлись" : "");
							for (i = 0; i < (int)cmp.nd; i++)
								printf("      шаг %u: вид %u; C %s %06x %08x; NVIDIA %s %06x %08x\n", cmp.d[i].pos, cmp.d[i].kind,
								       cmp.d[i].awr ? "запись" : "оп.", cmp.d[i].ax, cmp.d[i].ay,
								       cmp.d[i].bwr ? "запись" : "оп.", cmp.d[i].bx, cmp.d[i].by);
						}
					}
				}
			}
		} else if (!strncmp(p, "boot ", 5)) {
			sscanf(p + 5, "%63s %d %d %d %d", b_lab, &b_board, &b_state, &b_gen2, &b_err);
		} else if (!strncmp(p, "out ", 4)) {
			u32 *x;
			int good = 1;

			p += 4; n = strtoul(p, &p, 10); x = nums(&p, 3 * n, 16);
			G.b = &boards[b_board - 1];
			G.rd = rd;
			G.priv = &states[b_state];
			G.gen2 = b_gen2;
			G.parts = 0;
			lab_g5_boot(&G);
			boots++;
			if (!!G.err != !!b_err) {
				good = 0;
			} else if (!G.err) {
				if ((int)G.nboot != n)
					good = 0;
				for (i = 0; good && i < n; i++)
					if (G.boot[i][0] != x[3 * i] || G.boot[i][1] != x[3 * i + 1] || G.bootk[i] != x[3 * i + 2])
						good = 0;
			}
			boots_ok += good;
			if (!good)
				printf("  РАЗЛИЧИЕ «до первого скрипта»: %s (плата %s): записей C %u, эталон %d%s\n", b_lab,
				       board_name[b_board - 1], G.nboot, n, G.err ? G.err : "");
			free(x);
		}
	}
	printf("Boards: %d, states: %d\n", nb, nstates);
	printf("Transitions: %d, C vs reference: %d matches", total, ok);
	if (ok != total)
		printf("  (mismatches: result %d, pre %d, script %d, post %d, notes %d, missing register state %d)",
		       bad_err, bad_pre, bad_scr, bad_post, bad_notes, bad_miss);
	printf("\nRejected by both: %d, synthetic cases without a trace: %d\n", errs, synth);
	printf("Longest script: %d/%d words, peak state occupancy: %d/%u slots\n", max_scr, LAB_G5_SCR_MAX, max_slots,
	       LAB_G5_ST_SIZE);
	printf("NVIDIA 390-style scripts: %d, exact: %d, including PLL status differences: %d (0x132000 bits 16-17)\n",
	       nv_new, nv_new_exact, nv_new_eq);
	printf("Older NVIDIA scripts: %d, matching buffers: %d (different write order)\n",
	       nv_old, nv_old_eq);
	printf("Before first script: %d cases, C vs reference: %d matches\n", boots, boots_ok);
	if (cl_n) {
		printf("Decoded scripts: %d, C vs reference: %d matches\n", cl_n, cl_ok);
		printf("390-style steps: %d exact, %d value differences (%d PLL only), %d structural differences.\n"
		       "Step vs word comparison disagreements: %d/%d\n",
		       cm_same, cm_val, cm_val132, cm_struct, cm_bad, cm_n);
	}
	if (verbose)
		for (i = 0; i < why_n; i++)
			printf("  Generator rejected %d: %s\n", why_cnt[i], why_text[i]);
	return ok == total && boots_ok == boots && cl_ok == cl_n && !cm_bad ? 0 : 1;
}

static bool
mr0_read(void *priv, u32 reg, u32 *val)
{
	*val = *(const u32 *)priv;
	return reg == 0x10f300;
}

static int
mr0_test(void)
{
	static const struct { u32 live, common, p0, expected; } cases[] = {
		{ 0xe00020, 0x11d, 0x11d, 0x11d }, /* first downclock */
		{ 0xe00020, 0x112, 0,     0x11a }, /* WL from ROM, other fields from target */
		{ 0xe00020, 0x003, 0,     0x11b },
		{ 0x000115, 0x112, 0x112, 0x11d }, /* normal live WL wins */
		{ 0xe00000, 0x115, 0,     0xe00118 }, /* no broader match */
		{ 0xe00020, 0,     0x115, 0 },
		{ 0xe00020, 0x115, 0x112, 0 },
		{ 0xe00020, ~0u,   0,     0 },
	};
	static struct lab_g5_board b;
	static struct lab_g5 g;
	const u8 timing[] = { 5, 0, 8 };
	static u32 live;
	u32 i, val;

	lab_g5_init_mr0(&b, 0x10f300, 0x115);
	lab_g5_init_mr0(&b, 0x10f300, 0xe00020);
	lab_g5_init_mr0(&b, 0x10f300, 0x110);
	lab_g5_init_mr0(&b, 0x110300, 0x115);
	if (b.init_mr0[0] != 0x115 || b.init_mr0[1] != 0x115)
		return 1;
	lab_g5_init_mr0(&b, 0x10f300, 0x112);
	lab_g5_init_mr0(&b, 0x10f300, 0x115);
	if (b.init_mr0[0] != ~0u)
		return 1;

	g.b = &b;
	g.rd = mr0_read;
	g.priv = &live;
	for (i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		lab_g5_reset(&g);
		g.err = NULL;
		live = cases[i].live;
		b.init_mr0[0] = cases[i].common;
		b.init_mr0[1] = cases[i].p0;
		val = lab_g5_fv(&g, 0x10f300, timing, NULL);
		if (val != cases[i].expected || !!g.err != !cases[i].expected) {
			fprintf(stderr, "MR0 case %u: got %08x, %s\n", i, val, g.err ? g.err : "ok");
			return 1;
		}
	}
	return 0;
}

/* A tiny synthetic BIT image. Strap 0 translates to init column 0.
 * A secondary row precedes the primary. RAMCFG column 1 is the primary
 * and its reference is exactly one past TIMING. Put a distinct byte
 * there so a parser checking only the ROM length cannot pass. */
static int
timing_test(void)
{
	static struct lab_g5_board b;
	u8 rom[1024] = {
		[0x40] = 0xff, 0xb8, 'B', 'I', 'T', [0x49] = 6, 3,
		[0x4c] = 'P', 2, 32, 0, 0x80, 0,
		         'M', 2, 17, 0, 0xa0, 0,
		         'C', 2, 4, 0, 0xc0, 0,
		[0x80] = 0xd0, 0, 0, 0, 0, 1, 0, 0, 0, 2, 0, 0,
		[0x9c] = 0x40, 2,
		[0xa0] = 2, 0xe0, 0, 0, 3,
		[0xc0] = 0xf0, 0,
		[0x100] = 0x10, 6, 14, 14, 2, 1,
		[0x106] = 1, 0, 0xff, 0,
		[0x115] = 0, [0x123] = 1,
		[0x200] = 0x10, 4, 1, 25, 0x42,
		[0x21d] = 0xa5,
		[0x240] = 0x8f, 0x44, 0x06, 0x11, 0, 4, 1, 0x12, 0, 0, 0, 0x34,
		[0x300] = 0x10, 5, 5, 2, 0,
		[0x305] = 3, 0x10, 0, 0, 1,
		[0x30a] = 3, 0x11, 0, 0, 0,
	};
	u8 seen[sizeof(rom) / 8] = { 0 };
	const char *why;

#define CHECK_G5(cond) do { if (!(cond)) { fprintf(stderr, "RAMCFG test failed: %s\n", #cond); return 1; } } while (0)
	why = lab_g5_parse(rom, sizeof(rom), 0, &b, seen);
	CHECK_G5(!why && !b.init_col && b.col[0] == 1 && b.col[1] == 0 && b.nslot == 2);
	CHECK_G5(b.d644[0] == 0x12 && b.ntiming == 1);
	CHECK_G5(b.cfg[0].T[0][0] == 0 && b.cfg[0].T[1][0] == 0x42);
	G.b = &b;
	G.parts = 1;
	G.tgt = 135;
	G.vsrc = 0;
	G.err = NULL;
	lab_g5_script(&G);
	CHECK_G5(G.err && !G.nscr && G.bad_mhz == 135 && !G.bad_slot);
	G.err = NULL;
	CHECK_G5(!lab_g5_timing(&G, 135, true));
	b.cfg[0].R[0][1] = 0xff;
	G.err = NULL;
	CHECK_G5(lab_g5_timing(&G, 135, true)); /* voltage only, no PERF level */
	CHECK_G5(!lab_g5_timing(&G, 135, false));
	b.nlv = 1;
	b.lv_mhz[0] = 135;
	G.err = NULL;
	CHECK_G5(!lab_g5_timing(&G, 135, true));
	b.cfg[0].R[0][1] = 0;
	b.part_slot[1] = 1;
	b.cfg[0].R[1][1] = 0xff;
	G.err = NULL;
	CHECK_G5(lab_g5_timing(&G, 135, false));
	G.parts = 3;
	CHECK_G5(!lab_g5_timing(&G, 135, false) && G.bad_slot == 1);
	b.part_slot[1] = 0xff;
	G.err = NULL;
	CHECK_G5(!lab_g5_timing(&G, 135, false));
	rom[0x303] = 1;
	CHECK_G5(lab_g5_parse(rom, sizeof(rom), 0, &b, seen)); /* secondary only */
	rom[0x304] = 3; /* another header format, no strap table lookup */
	CHECK_G5(!lab_g5_parse(rom, sizeof(rom), 0, &b, seen) && !b.col[0]);
	memset(&G, 0, sizeof(G));
#undef CHECK_G5
	return 0;
}

int
main(int argc, char **argv)
{
	int i;

	if (mr0_test() || timing_test())
		return 1;

	for (i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "-v"))
			verbose++;
	}
	if (argc >= 3 && !strcmp(argv[1], "cases"))
		return cases_main(argv[2]);
	if (argc >= 4 && !strcmp(argv[1], "boards"))
		return boards_main(argv[2], argv[3]);
	fprintf(stderr, "вызов: ctest cases ФАЙЛ [-v] | ctest boards СПИСОК ВЫХОД [-v]\n");
	return 2;
}
