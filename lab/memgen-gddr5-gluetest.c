// РЕПЕТИЦИЯ ГЕНЕРАТОРА GDDR5 В ДРАЙВЕРЕ БЕЗ ЖЕЛЕЗА (08.12.2026; 09.12 — на настоящем тексте функций драйвера).
// Здесь собирается ТОТ ЖЕ текст, что работает в лабораторном драйвере: блок генератора (ключи модуля + ядро + связка,
// файлы lab/memgen-gddr5-core.c и lab/memgen-gddr5-glue.c) и — с 09.12 — сами функции драйвера, в которые блок вставлен:
// lab_replay_calc (подготовка шага), lab_replay_prog (исполнение шага), lab_interp (толкователь скрипта NVIDIA в команды
// PMU), lab_cur_mhz. Их текст вырезается из файла драйвера ПОСЛЕ вставки блока и вызовов (lab/memgen-gddr5-driver.py),
// то есть репетиция исполняет вызовы генератора там, где они стоят в драйвере, а не их пересказ.
// Вместо ядра Linux — заглушки, вместо карты — «карта из записи»: регистры берутся из состояния записи драйвера NVIDIA на
// плате, образ VBIOS — её же, шаги — записанные шаги этой платы из драйвера; порядок шагов задаётся номерами (план платы
// заменён заглушкой, которая отдаёт очередной номер). Команды PMU «выполняются» занесением значений в регистры (запись
// по общему адресу 0x10fXXX попадает и во все активные разделы), ожидания и паузы пропускаются. То, что меняет само
// железо (показания PLL, результат тренировки, считанные уровни линий GPIO), не изображается: это покажет только карта.
// Линии напряжения ядра в записях хоста в регистры GPIO драйвер бережёт (lab_vid_keep) — здесь этого нет: генератор из
// регистров GPIO берёт только уровень своей линии памяти, остальное переписывает как прочёл.
// Назначение: (1) поймать ошибки связки до запуска на карте; (2) получить журнал, какого ждать на карте, — журнал
// настоящей карты читается против этого; (3) показать, чем собранный скрипт является на самом деле: он ищется среди
// собственных скриптов драйвера NVIDIA на этой плате (все записи из файла случаев).
// Режимы (переменная G5_MODE = ключ lab_mem_g5; в списке шагов слово mN меняет ключ на ходу):
//   2 — сухой прогон; 1 — где собранный скрипт равен записанному слово в слово, PMU получает собранные слова;
//   3 — исполнение по нашим правилам: наши записи хоста и собранный скрипт вместо записанных;
//   4 — всё делает генератор (09.12): шаг задаётся не номером записанного шага, а уровнем — слово LЧАСТОТА в списке
//       («L2004» — драйвер просит память 2004 МГц); репетиция ведёт его как clk/base.c: подготовка, исполнение, и снова,
//       пока исполнение просит ещё шаг. Слово I — «драйвер заново прошёл своё начало» (gf100_ram_init: разовая работа
//       после включения снова не сделана). Отказ генератора отдаёт смену уровня записанным шагам платы: у нашей платы
//       (gf114) здесь стоит её настоящий план из драйвера, у остальных плана в репетиции нет — память остаётся на месте.
// Что репетиция проверяет сама (иначе «ОШИБКА СВЯЗКИ» и код возврата 3):
//   - в режимах 2 и 1 блок генератора не пишет ни в один регистр, а команды PMU шага те же, что у записанного скрипта;
//   - в режиме 3: шаг, оставленный записанным, не оставил в регистрах следа (кроме того, что пишет сам записанный шаг);
//     у шага по нашим правилам записанные записи хоста не делались; записи идут только в отведённых местах;
//   - в режиме 4: в PMU ушли команды именно собранного скрипта; у шага генератора записанные записи хоста не делались;
//     отказ не оставил в регистрах следа, кроме разовой работы после включения (она назад не берётся); «память уже на
//     месте» не пишет ничего.
// Для независимой сверки с эталоном на Python (lab/memgen-gddr5-fullcheck.py) в файл G5_TRACE пишется след: состояние
// регистров перед шагом и после скрипта, что блок записал в регистры, какие слова ушли толкователю.
// Нарочные отказы «железа» (переменная G5_FAULT, через запятую; N — порядковый номер шага с 1, 0 — каждый шаг):
//   stuck:АДРЕС:МАСКА — биты регистра не принимают записи; side:АДРЕС:ДРУГОЙ:МАСКА — запись в АДРЕС ставит биты
//   регистра ДРУГОЙ; init:N — отказ взять буфер PMU; noexec:N — PMU «выполнил» скрипт, ничего не записав;
//   once:АДРЕС:МАСКА:N — на шаге N первая запись в АДРЕС не меняет биты МАСКА (следующие записи проходят);
//   poke:АДРЕС:ЗНАЧЕНИЕ:N — перед шагом N регистр сам становится равен ЗНАЧЕНИЮ (карта вернулась к состоянию после
//   включения, а драйвер этого не заметил);
//   nopost:N — записанные записи хоста после скрипта на шаге N не делаются (как если бы в таблице шагов они стояли
//   в списке следующего шага): тогда шагу по нашим правилам за ним достаются записи, которые регистры меняют.
// Регистры, которых в записи до первого шага нет (карта из записи отдаёт по ним 0), можно задать: G5_SEED, через
// запятую АДРЕС=ЗНАЧЕНИЕ (шестнадцатеричные); регистр, который в состоянии записи есть, не меняется.
// Собирает и запускает lab/memgen-gddr5-gluetest.sh.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdarg.h>
#include <errno.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int8_t s8;
typedef int32_t s32;
typedef long long s64;
typedef unsigned int uint;
typedef long long ktime_t;
#define LAB_G5_DIV64(a, b) ((a) / (b))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define GFP_KERNEL 0
#define kvzalloc(n, f) calloc(1, (n))
#define kvfree(p) free(p)
#define READ_ONCE(x) (x)
#define min_t(t, a, b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define module_param(a, b, c)
#define MODULE_PARM_DESC(a, b)
#define NVKM_RAM_TYPE_DDR3 3
#define NVKM_RAM_TYPE_GDDR5 5
#define ktime_get() 0
#define ktime_us_delta(a, b) ((s64)((a) - (b)))

struct nvkm_bios { u8 *data; u32 size; };
struct nvkm_device { struct nvkm_bios *bios; u32 chipset; };
struct nvkm_subdev { struct nvkm_device *device; };
struct nvkm_fb { struct nvkm_subdev subdev; };
struct nvkm_ram { int type; struct nvkm_fb *fb; };
struct nvkm_memx { int unused; };
struct gf100_ram { struct nvkm_ram base; struct { struct { struct nvkm_memx *memx; } base; } fuc; };

static int nlines, nsame, nsoft, ndiff, nother;
static int nrun_built, nrun_rec, nrun_bad;	/* lab_mem_g5 = 1: скрипт для PMU из собранных слов / из записанного массива */
static int nfull_ours, nfull_early, nfull_refused, nfull_err;	/* lab_mem_g5 = 3 */
static int nauto_ours, nauto_refused, nauto_err, nauto_once, nauto_there;	/* lab_mem_g5 = 4 */
static int quiet_replay = 1;	/* строки «LAB replay» самого драйвера (их печатают вырезанные функции) не показывать */

/* строки журнала драйвера: печать и подсчёт исходов сравнения */
static void
logline(const char *line)
{
	if (!strncmp(line, "LAB replay", 10) && quiet_replay && !strstr(line, "не годится") && !strstr(line, "сбой разбора") &&
	    !strstr(line, "неизвестная операция") && !strstr(line, "не снимает") && !strstr(line, "не разрешён"))
		return;
	fputs(line, stdout);
	nlines++;
	if (!strncmp(line, "LAB g5 run ", 11)) {	/* строки выбора скрипта для PMU в счёт сравнений не идут */
		if (strstr(line, "from the BUILT words"))
			nrun_built++;
		else if (strstr(line, "from the RECORDED array"))
			nrun_rec++;
		return;
	}
	if (!strncmp(line, "LAB g5 auto", 11)) {
		if (strstr(line, ": executed. "))
			nauto_ours++;
		else if (strstr(line, ": REFUSED, "))
			nauto_refused++;
		else if (strstr(line, "the one-time work is made"))
			nauto_once++;
		else if (strstr(line, "nothing to do"))
			nauto_there++;
		else if (strstr(line, "NOT at the target") || strstr(line, "the PMU call failed") || strstr(line, "not built ("))
			nauto_err++;
		return;
	}
	if (!strncmp(line, "LAB g5 full", 11)) {
		if (strstr(line, ": executed by our rules"))
			nfull_ours++;
		else if (strstr(line, "RECORDED step: "))
			nfull_early++;
		else if (strstr(line, "RECORDED step, not ours"))
			nfull_refused++;
		else if (strstr(line, "NOT at the target") || strstr(line, "the PMU call failed") || strstr(line, "not built ("))
			nfull_err++;
		return;
	}
	if (strstr(line, "the same as the recorded script"))
		nsame++;
	else if (strstr(line, "only in what the hardware sets itself"))
		nsoft++;
	else if (strstr(line, " words against "))
		ndiff++;
	if (strstr(line, "hold another value") && !strstr(line, " 0 of "))
		nother++;
}

#define LOGFN(name)							\
static void								\
name(struct nvkm_subdev *sd, const char *fmt, ...)			\
{									\
	char line[2048];						\
	va_list ap;							\
									\
	(void)sd;							\
	va_start(ap, fmt);						\
	vsnprintf(line, sizeof(line), fmt, ap);				\
	va_end(ap);							\
	logline(line);							\
}
LOGFN(nvkm_info)
LOGFN(nvkm_warn)
LOGFN(nvkm_error)

static int
scnprintf(char *buf, size_t size, const char *fmt, ...)
{
	va_list ap;
	int n;

	if (!size)
		return 0;
	va_start(ap, fmt);
	n = vsnprintf(buf, size, fmt, ap);
	va_end(ap);
	return n < 0 ? 0 : (size_t)n >= size ? (int)size - 1 : n;
}

/* «карта»: регистры */
#define NREG 8192
static u32 r_addr[NREG], r_val[NREG];
static int r_n;
static u32 parts_mask;

static int
r_find(u32 reg)
{
	int i;

	for (i = 0; i < r_n; i++)
		if (r_addr[i] == reg)
			return i;
	return -1;
}

static void
r_set(u32 reg, u32 val)
{
	int i = r_find(reg);

	if (i < 0) {
		if (r_n >= NREG) {
			fprintf(stderr, "регистров больше, чем держит репетиция\n");
			exit(2);
		}
		i = r_n++;
		r_addr[i] = reg;
	}
	r_val[i] = val;
}

/* регистры, которые читались, а в записи до этого места не встречались ни под каким адресом: карта из записи отдаёт 0,
 * настоящая карта отдаст своё значение — отличия из-за них принадлежат репетиции, а не генератору */
static u32 unk[64];
static int nunk;

/* чтение. Общий адрес 0x10fXXX и адреса разделов 0x11pXXX — одни и те же регистры: драйвер NVIDIA часть из них читает
 * только по адресу одного раздела, поэтому чего нет под адресом раздела — берётся под общим адресом, затем у другого
 * раздела; общий адрес — из первого активного раздела, где значение есть */
static u32 seen_rd[4096];	/* все адреса, которые читались (для файла G5_READS) */
static int nseen_rd;

static u32
nvkm_rd32(struct nvkm_device *device, u32 reg)
{
	int i, p;

	(void)device;
	for (i = 0; i < nseen_rd && seen_rd[i] != reg; i++)
		;
	if (i == nseen_rd && nseen_rd < (int)ARRAY_SIZE(seen_rd))
		seen_rd[nseen_rd++] = reg;
	i = r_find(reg);
	if (i >= 0)
		return r_val[i];
	if (reg >= 0x110000 && reg < 0x120000) {
		i = r_find(0x10f000 | (reg & 0xfff));
		if (i >= 0)
			return r_val[i];
	}
	if (reg >= 0x10f000 && reg < 0x120000) {
		for (p = 0; p < 16; p++) {
			if (!(parts_mask & (1u << p)))
				continue;
			i = r_find(0x110000 + p * 0x1000 + (reg & 0xfff));
			if (i >= 0)
				return r_val[i];
		}
	}
	for (i = 0; i < nunk; i++)
		if (unk[i] == reg)
			return 0;
	if (nunk < (int)ARRAY_SIZE(unk))
		unk[nunk++] = reg;
	return 0;
}

/* после шага: что читалось впервые и чего в записи не было */
static void
unk_report(void)
{
	static int told;
	int i;

	if (nunk == told)
		return;
	printf("    [репетиция] читались регистры, которых в записи до этого места нет (карта из записи отдаёт 0, настоящая — своё):");
	for (i = told; i < nunk; i++)
		printf(" 0x%06x", unk[i]);
	printf("\n");
	told = nunk;
}

/* нарочные отказы «железа» */
#define NFAULT 16
static struct { char kind; u32 a, b, m; int n; bool used; } fault[NFAULT];
static int nfault, stepno;
static u32 side_reg[8];		/* регистры, которые в этом шаге изменило побочное действие нарочного отказа */
static int nside;

/* запись: по общему адресу — во все активные разделы; по адресу раздела — только в него, и тогда значение под общим
 * адресом, если оно другое, больше не действует (общий адрес читается из первого активного раздела) */
static void
wr32(u32 reg, u32 val)
{
	int p, i, k;

	for (k = 0; k < nfault; k++) {
		if ((fault[k].kind == 's' && fault[k].a == reg) ||	/* биты не принимают записи */
		    (fault[k].kind == 'o' && fault[k].a == reg && fault[k].n == stepno && !fault[k].used)) {
			u32 old = nvkm_rd32(NULL, reg);

			val = (val & ~fault[k].m) | (old & fault[k].m);
			fault[k].used = true;
		}
	}
	r_set(reg, val);
	if (reg >= 0x10f000 && reg < 0x110000) {
		for (p = 0; p < 16; p++)
			if (parts_mask & (1u << p))
				r_set(0x110000 + p * 0x1000 + (reg & 0xfff), val);
	} else if (reg >= 0x110000 && reg < 0x120000) {
		i = r_find(0x10f000 | (reg & 0xfff));
		if (i >= 0 && r_val[i] != val) {
			r_addr[i] = r_addr[r_n - 1];
			r_val[i] = r_val[r_n - 1];
			r_n--;
		}
	}
	for (k = 0; k < nfault; k++)
		if (fault[k].kind == 'd' && fault[k].a == reg) {	/* побочное действие записи: ставит биты другого регистра */
			u32 old = nvkm_rd32(NULL, fault[k].b);

			if ((old | fault[k].m) != old && nside < 8)
				side_reg[nside++] = fault[k].b;
			r_set(fault[k].b, old | fault[k].m);
		}
}

/* снимок регистров: чтобы убедиться, что шаг, оставленный записанным, не оставил следа */
static u32 s_addr[NREG], s_val[NREG];
static int s_n;

static void
snap_take(void)
{
	memcpy(s_addr, r_addr, sizeof(u32) * r_n);
	memcpy(s_val, r_val, sizeof(u32) * r_n);
	s_n = r_n;
}

/* что по этому адресу читалось в момент снимка (те же правила, что у nvkm_rd32) */
static u32
snap_get(u32 reg)
{
	int k, p;

	for (k = 0; k < s_n; k++)
		if (s_addr[k] == reg)
			return s_val[k];
	if (reg >= 0x110000 && reg < 0x120000)
		for (k = 0; k < s_n; k++)
			if (s_addr[k] == (0x10f000 | (reg & 0xfff)))
				return s_val[k];
	if (reg >= 0x10f000 && reg < 0x120000) {
		for (p = 0; p < 16; p++) {
			if (!(parts_mask & (1u << p)))
				continue;
			for (k = 0; k < s_n; k++)
				if (s_addr[k] == 0x110000 + p * 0x1000 + (reg & 0xfff))
					return s_val[k];
		}
	}
	return 0;
}

/* регистры разовой работы после включения (lab_mem_g5 = 4): отказ шага генератора их назад не берёт */
static bool snap_once;		/* снимок сравнивается без них */

static bool
once_reg(u32 reg)
{
	static const u32 l[] = { 0x10f440, 0x10f160, 0x10f050, 0x137360, 0x132000,
				 0x10f968, 0x10f96c, 0x10f920, 0x10f924, 0x10f918, 0x10f91c };
	u32 c = (reg >= 0x110000 && reg < 0x120000) ? (0x10f000 | (reg & 0xfff)) : reg;
	size_t i;

	for (i = 0; i < ARRAY_SIZE(l); i++)
		if (l[i] == c)
			return true;
	return false;
}

/* сколько регистров читаются иначе, чем в момент снимка: по всем адресам, известным тогда или теперь */
static int
snap_diff(bool show)
{
	int i, bad = 0;
	u32 now, was;

	for (i = 0; i < r_n + s_n; i++) {
		u32 reg = i < r_n ? r_addr[i] : s_addr[i - r_n];
		int k;

		if (i >= r_n && r_find(reg) >= 0)
			continue;	/* уже сравнён */
		if (snap_once && once_reg(reg))
			continue;
		now = nvkm_rd32(NULL, reg);
		was = snap_get(reg);
		if (now == was)
			continue;
		for (k = 0; k < nside && side_reg[k] != reg; k++)
			;
		if (k < nside) {	/* этот регистр изменила не связка, а нарочное побочное действие: его связке не вернуть */
			if (show)
				printf("    [репетиция] 0x%06x изменён побочным действием нарочного отказа (читалось %08x, теперь %08x) — связка его не писала и вернуть не может\n", reg, was, now);
			continue;
		}
		bad++;
		if (show && bad <= 8)
			printf("        0x%06x: читалось %08x, теперь %08x\n", reg, was, now);
	}
	return bad;
}

/* записи в регистры, которые делает текст драйвера сам (nvkm_wr32): где они допустимы */
enum { PH_NONE, PH_CALC, PH_POST };
static int phase;
/* все записи блока за прогон: разовая работа после включения — до 496 записей за шаг, обычный шаг — около 14; ночной
 * прогон под регулятором — больше тысячи шагов (09.12.2026), отсюда запас на десятки тысяч шагов */
#define NGLUE 262144
static u32 glue_w[NGLUE][2];
static int nglue_calc, nglue_post, nglue_all;
static uint lab_mem_g5;		/* определён в блоке ниже; здесь — чтобы заглушка записи знала режим */

static void
nvkm_wr32(struct nvkm_device *device, u32 reg, u32 val)
{
	(void)device;
	if (phase == PH_NONE || (lab_mem_g5 != 3 && lab_mem_g5 != 4)) {
		printf("ОШИБКА СВЯЗКИ: запись в регистр 0x%06x = %08x вне отведённого места (ключ lab_mem_g5=%u)\n", reg, val, lab_mem_g5);
		nrun_bad++;
	}
	if (nglue_all < NGLUE) {
		glue_w[nglue_all][0] = reg;
		glue_w[nglue_all][1] = val;
	} else if (nglue_all == NGLUE) {	/* молча терять записи нельзя: сверка с эталоном читает их все */
		printf("ОШИБКА СВЯЗКИ: записей блока за прогон больше %d (NGLUE) - дальше они не запоминаются, сверка с эталоном неполна\n", NGLUE);
		nrun_bad++;
	}
	nglue_all++;
	if (phase == PH_CALC)
		nglue_calc++;
	else if (phase == PH_POST)
		nglue_post++;
	wr32(reg, val);
}

struct lab_step {
	const char *name;
	const u32 *pre; int npre;
	const u32 *scr; int nscr;
	const u32 *post; int npost;
	u32 need;
	bool gen;
};

/* команды PMU, в которые толкователь переводит скрипт */
enum { MX_WR, MX_WAIT, MX_NSEC, MX_VBLANK, MX_BLOCK, MX_UNBLOCK };
struct mxop { u8 k; u32 a, b, c, d; };
#define NMX 2048
static struct mxop mx_main[NMX], mx_ref[NMX], *mx = mx_main;
static int nmx_main, nmx_ref, *nmx = &nmx_main;

static void
mx_add(u8 k, u32 a, u32 b, u32 c, u32 d)
{
	if (*nmx < NMX) {
		mx[*nmx].k = k;
		mx[*nmx].a = a;
		mx[*nmx].b = b;
		mx[*nmx].c = c;
		mx[*nmx].d = d;
	}
	(*nmx)++;
}

static void nvkm_memx_wr32(struct nvkm_memx *m, u32 addr, u32 data) { (void)m; mx_add(MX_WR, addr, data, 0, 0); }
static void nvkm_memx_wait(struct nvkm_memx *m, u32 addr, u32 mask, u32 data, u32 ns) { (void)m; mx_add(MX_WAIT, addr, mask, data, ns); }
static void nvkm_memx_nsec(struct nvkm_memx *m, u32 ns) { (void)m; mx_add(MX_NSEC, ns, 0, 0, 0); }
static void nvkm_memx_wait_vblank(struct nvkm_memx *m) { (void)m; mx_add(MX_VBLANK, 0, 0, 0, 0); }
static void nvkm_memx_block(struct nvkm_memx *m) { (void)m; mx_add(MX_BLOCK, 0, 0, 0, 0); }
static void nvkm_memx_unblock(struct nvkm_memx *m) { (void)m; mx_add(MX_UNBLOCK, 0, 0, 0, 0); }

/* то, от чего зависят вырезанные функции драйвера и чего на «карте из записи» нет */
static struct nvkm_device *lab_gen_device;
static bool lab_gen_used, lab_gen_cur, lab_gen_more;
static uint lab_mem_gen;
static struct lab_step lab_gen_step;
static int lab_memx_head = -1;
static u32 lab_memx_ns, lab_memx_in;
static int lab_gen_calc(struct gf100_ram *ram, u32 freq, bool dry) { (void)ram; (void)freq; (void)dry; return -ENODEV; }
static int lab_gen_done(struct nvkm_subdev *sd) { (void)sd; return 0; }
static bool lab_line750_wanted(struct nvkm_device *device, const struct lab_step *st) { (void)device; (void)st; return false; }
static int lab_line750_list(struct nvkm_device *device, u32 *addr, u32 *val) { (void)device; (void)addr; (void)val; return 0; }

static int emu_ram_init(struct gf100_ram *ram);
static int emu_ram_exec(bool exec);
#define ram_init(s, p) emu_ram_init(ram)
#define ram_exec(s, e) emu_ram_exec(e)

/* записанные записи хоста шага (в драйвере — lab_host_writes: она ещё бережёт линии напряжения ядра в регистрах GPIO) */
static int nrec_pre, nrec_post;
static bool has_fault(char kind);
static void
lab_host_writes(struct nvkm_subdev *sd, const char *what, const u32 *l, int n)
{
	int i;

	(void)sd;
	if (strcmp(what, "до скрипта") && n && has_fault('p')) {
		printf("    [репетиция] нарочный отказ: записанные записи хоста после скрипта не сделаны\n");
		nrec_post += n / 2;
		return;
	}
	for (i = 0; i + 1 < n; i += 2)
		wr32(l[i], l[i + 1]);
	if (!strcmp(what, "до скрипта"))
		nrec_pre += n / 2;
	else
		nrec_post += n / 2;
}

#include "g5-drv1.inc"		/* из файла драйвера: ключи и переменные повтора, struct lab_board, lab_interp, lab_cur_mhz */
#include "g5-block.inc"		/* блок генератора — как он вставляется в драйвер */
#include "g5-steps.inc"		/* записанные шаги платы — из файла драйвера */
#include "g5-drv2.inc"		/* из файла драйвера, уже с вызовами генератора: lab_replay_calc, lab_replay_prog */

/* собственные скрипты драйвера NVIDIA на этой плате (из файла случаев): номер случая, метка записи, слова и состояние
 * регистров перед скриптом — то, что драйвер NVIDIA к этому месту прочёл или записал */
struct nvs { int id; char tag[48]; u32 n; u32 *w; u32 ns; u32 *sa, *sv; };
static struct nvs *nvs;
static int nnvs, nfound, nlost, nfound_full, nlost_full;

static bool
nvs_state(const struct nvs *k, u32 reg, u32 *val)
{
	u32 i;

	for (i = 0; i < k->ns; i++) {
		if (k->sa[i] == reg) {
			*val = k->sv[i];
			return true;
		}
	}
	return false;
}

/* Собранный скрипт среди скриптов NVIDIA не нашёлся: из регистров, прочитанных при сборке, назвать те, что на карте из
 * записи держат не то, что было в записи NVIDIA перед ближайшим её скриптом. Это и есть причина отличия: либо карта к
 * этому шагу пришла другим путём, чем когда-либо приходил драйвер NVIDIA (тогда скрипт — применение правил к состоянию,
 * которого в записях нет), либо регистр между скриптами поменяло само железо (тогда отличие принадлежит репетиции). */
static void
why_not(const struct nvs *k)
{
	u32 i, j, a, v, nin = lab_g5_nin < LAB_G5_IN_MAX ? lab_g5_nin : LAB_G5_IN_MAX, shown = 0;
	int p;

	for (i = 0; i < nin; i++) {
		a = lab_g5_in[i][0];
		if (!nvs_state(k, a, &v)) {
			/* то же под другим адресом: общий ↔ раздел */
			bool got = false;

			if (a >= 0x110000 && a < 0x120000)
				got = nvs_state(k, 0x10f000 | (a & 0xfff), &v);
			for (p = 0; !got && a >= 0x10f000 && a < 0x120000 && p < 16; p++)
				if (parts_mask & (1u << p))
					got = nvs_state(k, 0x110000 + p * 0x1000 + (a & 0xfff), &v);
			if (!got)
				continue;
		}
		if (!((v ^ lab_g5_in[i][1]) & ~lab_g5_own(a)))
			continue;
		for (j = 0; j < i; j++)
			if (lab_g5_in[j][0] == a)
				break;
		if (j < i)
			continue;
		if (!shown)
			printf("        регистры, прочитанные при сборке, которые на карте из записи держат не то, что было в записи NVIDIA перед её скриптом (случай %d):\n", k->id);
		printf("          0x%06x: карта из записи %08x, запись NVIDIA %08x\n", a, lab_g5_in[i][1], v);
		if (++shown >= 24) {
			printf("          … и другие\n");
			break;
		}
	}
	if (!shown)
		printf("        все регистры, прочитанные при сборке, держат то же, что в записи NVIDIA перед её скриптом (случай %d) — причина отличия не в состоянии!\n", k->id);
}

/* чем является собранный скрипт: есть ли он среди скриптов, которые NVIDIA сама собирала на этой плате */
static bool
lookup(const char *what, const u32 *w, u32 n, bool inputs)
{
	struct lab_g5_cmp c;
	char list[256];
	u32 npll, ngpio;
	int i, d, cost, best = -1, bestc = 1 << 30, neq = 0, nsoft = 0, p = 0;

	list[0] = 0;
	for (i = 0; i < nnvs; i++) {
		d = lab_g5_dry_class(&lab_g5_brd, &c, lab_g5_compare(w, n, nvs[i].w, nvs[i].n, &c), &npll, &ngpio);
		if (d < 2) {
			if (d)
				nsoft++;
			else
				neq++;
			if (neq + nsoft <= 6)
				p += scnprintf(list + p, sizeof(list) - p, " %d (%s)", nvs[i].id, nvs[i].tag);
			continue;
		}
		cost = c.torn ? 100000 - (int)c.ntok : (int)(c.nval + c.noparg + 3 * (c.nonly_a + c.nonly_b));
		if (cost < bestc) {
			bestc = cost;
			best = i;
		}
	}
	if (neq + nsoft) {
		printf("    [репетиция] %s — это собственный скрипт NVIDIA на этой плате: случаев %d (слово в слово по шагам %d, с точностью до показаний железа %d):%s%s\n",
		       what, neq + nsoft, neq, nsoft, list, neq + nsoft > 6 ? " …" : "");
		return true;
	}
	if (best < 0) {
		printf("    [репетиция] %s: скриптов NVIDIA этой платы для сравнения нет\n", what);
		return false;
	}
	lab_g5_compare(w, n, nvs[best].w, nvs[best].n, &c);
	printf("    [репетиция] %s: среди %d скриптов NVIDIA на этой плате ТАКОГО НЕТ; ближайший — случай %d (%s): другое значение %u, другой аргумент %u, шагов только у нас %u, только у NVIDIA %u%s\n",
	       what, nnvs, nvs[best].id, nvs[best].tag, c.nval, c.noparg, c.nonly_a, c.nonly_b,
	       c.torn ? ", дальше расходятся" : "");
	for (i = 0; i < (int)c.nd; i++) {
		if (c.d[i].kind == LAB_G5_D_VALUE)
			printf("        шаг %u: регистр 0x%06x — у нас %08x, у NVIDIA %08x\n", c.d[i].pos, c.d[i].ax, c.d[i].ay, c.d[i].by);
		else if (c.d[i].kind == LAB_G5_D_ONLY_A || c.d[i].kind == LAB_G5_D_TORN)
			printf("        шаг %u: %s у нас %s 0x%06x (%08x)%s\n", c.d[i].pos, c.d[i].kind == LAB_G5_D_TORN ?
			       "расходятся:" : "только", c.d[i].awr ? "запись" : "операция", c.d[i].ax, c.d[i].ay,
			       c.d[i].kind == LAB_G5_D_TORN ? (c.d[i].bwr ? ", у NVIDIA запись" : ", у NVIDIA операция") : "");
		else
			printf("        шаг %u: %s у NVIDIA %s 0x%06x (%08x)\n", c.d[i].pos, c.d[i].kind == LAB_G5_D_OPARG ?
			       "другой аргумент," : "только", c.d[i].bwr ? "запись" : "операция", c.d[i].bx, c.d[i].by);
	}
	if (inputs)
		why_not(&nvs[best]);
	return false;
}

/* ------------------------------------------------------------------ шаг: настоящие lab_replay_calc и lab_replay_prog */
static struct nvkm_bios bios;
static struct nvkm_device device;
static struct nvkm_fb fb;
static struct gf100_ram ram_obj;
static struct nvkm_memx memx_obj;
static struct lab_board board_obj;
static int next_step;			/* какой шаг отдаёт заглушка плана */
static const struct lab_step *cur_st;	/* записанный шаг, который сейчас в работе */
static bool was_full;			/* шаг пошёл по нашим правилам (к моменту запуска скрипта) */
static bool was_auto;			/* шаг генератора, lab_mem_g5 = 4 (к моменту запуска скрипта) */
static int nfound_auto, nlost_auto;
static bool executed;			/* PMU «выполнил» скрипт */
static FILE *trace;

static int
emu_plan(struct nvkm_subdev *sd, const struct lab_board *b, int cur, int tgt, int *p)
{
	(void)sd; (void)b; (void)cur; (void)tgt;
	p[0] = next_step;
	return 1;
}

/* шаг задан уровнем (lab_mem_g5 = 4), генератор отказался, а настоящего плана платы в репетиции нет */
static int
emu_plan_none(struct nvkm_subdev *sd, const struct lab_board *b, int cur, int tgt, int *p)
{
	(void)sd; (void)b; (void)p;
	printf("    [репетиция] записанного плана этой платы в репетиции нет (%d -> %d МГц) — память остаётся на месте\n", cur, tgt);
	return -EINVAL;
}

static void
trace_state(const char *name)
{
	int i;

	if (!trace)
		return;
	fprintf(trace, "%s %d\n", name, r_n);
	for (i = 0; i < r_n; i++)
		fprintf(trace, "%x %x\n", r_addr[i], r_val[i]);
}

static bool
has_fault(char kind)
{
	int k;

	for (k = 0; k < nfault; k++)
		if (fault[k].kind == kind && (fault[k].n == 0 || fault[k].n == stepno))
			return true;
	return false;
}

static int
emu_ram_init(struct gf100_ram *ram)
{
	nmx_main = 0;
	if (has_fault('i')) {
		printf("    [репетиция] нарочный отказ: буфер скрипта PMU не получен\n");
		return -EBUSY;
	}
	ram->fuc.base.memx = &memx_obj;
	return 0;
}

/* запуск скрипта PMU (или отказ от него): сюда lab_replay_prog приходит сразу после записей хоста перед скриптом */
static int
emu_ram_exec(bool exec)
{
	u32 words = 0;
	int i, k;

	if (!exec) {
		nmx_main = 0;
		return 0;
	}
	was_full = lab_g5_full;
	was_auto = lab_g5_auto_on;
	if (was_auto) {		/* шаг генератора: чем является скрипт, который сейчас уйдёт в PMU, и он ли уходит */
		if (lookup("скрипт, исполняемый генератором,", lab_g5_xscr, lab_g5_astep.nscr, true))
			nfound_auto++;
		else
			nlost_auto++;
		mx = mx_ref;
		nmx = &nmx_ref;
		nmx_ref = 0;
		quiet_replay = 2;
		lab_interp(&fb.subdev, &memx_obj, &lab_g5_astep, true, &words);
		quiet_replay = 1;
		mx = mx_main;
		nmx = &nmx_main;
		if (lab_g5_astep.scr != lab_g5_xscr || nmx_main != nmx_ref || nmx_main > NMX ||
		    memcmp(mx_main, mx_ref, sizeof(mx_main[0]) * nmx_main)) {
			printf("ОШИБКА СВЯЗКИ: шаг генератора, а команды PMU — не команды собранного скрипта (%d против %d)\n", nmx_main, nmx_ref);
			nrun_bad++;
		}
		printf("    [репетиция] команды PMU этого шага: %d\n", nmx_main);
		goto launch;
	}
	if (lab_g5_live) {	/* сухой прогон: чем являются собранные им скрипты */
		struct lab_g5_cmp c;
		u32 npll, ngpio;

		if (lookup("скрипт, собранный перед запуском записанного", lab_g5_gen.scr, lab_g5_gen.nscr, true))
			nfound++;
		else
			nlost++;
		if (lab_g5_dry_class(&lab_g5_brd, &c, lab_g5_compare(lab_g5_gen.scr, lab_g5_gen.nscr, lab_g5_ascr, lab_g5_nascr, &c),
				     &npll, &ngpio) == 2) {
			if (lookup("скрипт, какой выполнил бы прогон по нашим правилам", lab_g5_ascr, lab_g5_nascr, false))
				nfound++;
			else
				nlost++;
		}
	}
	if (was_full) {		/* исполнение по нашим правилам: чем является скрипт, который сейчас уйдёт в PMU */
		if (lookup("скрипт, исполняемый по нашим правилам,", lab_g5_xscr, lab_g5_xstep.nscr, true))
			nfound_full++;
		else
			nlost_full++;
	}
	/* команды PMU записанного скрипта этого шага — для сравнения с тем, что уходит в PMU */
	mx = mx_ref;
	nmx = &nmx_ref;
	nmx_ref = 0;
	quiet_replay = 2;
	lab_interp(&fb.subdev, &memx_obj, cur_st, true, &words);
	quiet_replay = 1;
	mx = mx_main;
	nmx = &nmx_main;
	k = nmx_main == nmx_ref && nmx_main <= NMX && !memcmp(mx_main, mx_ref, sizeof(mx_main[0]) * nmx_main);
	if (!was_full && !k) {
		printf("ОШИБКА СВЯЗКИ: шаг идёт записанным, а команды PMU не те, что у записанного скрипта (%d против %d)\n", nmx_main, nmx_ref);
		nrun_bad++;
	}
	if (was_full) {
		printf("    [репетиция] команды PMU этого шага: %d; у записанного скрипта: %d — %s\n", nmx_main, nmx_ref,
		       k ? "те же" : "другие");
		/* в PMU должен уйти именно собранный скрипт: его команды строятся здесь ещё раз, из буфера связки */
		nmx_ref = 0;
		mx = mx_ref;
		nmx = &nmx_ref;
		quiet_replay = 2;
		lab_interp(&fb.subdev, &memx_obj, &lab_g5_xstep, true, &words);
		quiet_replay = 1;
		mx = mx_main;
		nmx = &nmx_main;
		if (nmx_main != nmx_ref || nmx_main > NMX || memcmp(mx_main, mx_ref, sizeof(mx_main[0]) * nmx_main)) {
			printf("ОШИБКА СВЯЗКИ: шаг идёт по нашим правилам, а команды PMU — не команды собранного скрипта (%d против %d)\n", nmx_main, nmx_ref);
			nrun_bad++;
		}
	}
launch:
	if (nmx_main > NMX) {
		printf("ОШИБКА СВЯЗКИ: команд PMU больше, чем держит репетиция\n");
		nrun_bad++;
		nmx_main = NMX;
	}
	if (has_fault('n')) {
		printf("    [репетиция] нарочный отказ: PMU ничего не записал\n");
	} else {
		for (i = 0; i < nmx_main; i++)
			if (mx_main[i].k == MX_WR)
				wr32(mx_main[i].a, mx_main[i].b);
	}
	executed = true;
	if (trace) {
		fprintf(trace, "ran %d %d\n", was_auto ? 2 : was_full ? 1 : 0, lab_g5_live ? 1 : 0);
		fprintf(trace, "in %u %u %u %x %d %u %x\n", lab_g5_gen.tgt, lab_g5_gen.vsrc, lab_g5_gen.wrap_mode,
			lab_g5_gen.wrap_val, lab_g5_gen.gen2, lab_g5_gen.display, lab_g5_gen.parts);
		if (was_full || was_auto) {
			int nw = was_auto ? lab_g5_astep.nscr : lab_g5_xstep.nscr;

			fprintf(trace, "scr %d", nw);
			for (i = 0; i < nw; i++)
				fprintf(trace, " %x", lab_g5_xscr[i]);
			fprintf(trace, "\n");
		}
		trace_state("state1");
	}
	phase = PH_POST;	/* дальше в lab_replay_prog — только записи после скрипта */
	return 0;
}

static void
run_step(const struct lab_step *st)
{
	struct nvkm_subdev *sd = &fb.subdev;
	int ret, i, n0 = nglue_all, bad;
	bool full;

	stepno++;
	cur_st = st;
	board_obj.plan = emu_plan;
	printf("--- шаг %s\n", st->name);
	nside = 0;
	for (i = 0; i < nfault; i++) {
		if (fault[i].kind == 'k' && fault[i].n == stepno) {
			printf("    [репетиция] нарочный отказ: 0x%06x сам стал %08x (читалось %08x)\n", fault[i].a, fault[i].b,
			       nvkm_rd32(NULL, fault[i].a));
			r_set(fault[i].a, fault[i].b);
		}
	}
	snap_take();
	nglue_calc = nglue_post = 0;
	nrec_pre = nrec_post = 0;
	was_full = was_auto = executed = false;
	if (trace) {
		fprintf(trace, "step %d %s\n", stepno, st->name);
		fprintf(trace, "mode %u\npend %d\n", lab_mem_g5, lab_g5_pend ? 1 : 0);
		trace_state("state0");
	}
	/* как clk/base.c, lab_pstate_mem: calc, при успехе prog, затем tidy */
	lab_plan_n = lab_plan_i = 0;
	phase = PH_CALC;
	ret = lab_replay_calc(&ram_obj, (u32)board_obj.lo * 1000,
			      lab_ram_select_path(&ram_obj.base) == LAB_RAM_GENERATE);
	full = lab_g5_full;
	if (trace) {
		fprintf(trace, "calc %d %d %u %d\n", ret, full ? 1 : 0, full ? lab_g5_fleft : 0, nglue_all - n0);
		for (i = n0; i < nglue_all && i < NGLUE; i++)
			fprintf(trace, "w %x %x\n", glue_w[i][0], glue_w[i][1]);
	}
	if (!full && (bad = snap_diff(false)) != 0) {
		printf("ОШИБКА СВЯЗКИ: шаг оставлен записанным, а подготовка шага изменила регистров: %d\n", bad);
		snap_diff(true);
		nrun_bad++;
	} else if (!full && nside) {
		snap_diff(true);
	}
	if (full && lab_mem_g5 != 3) {
		printf("ОШИБКА СВЯЗКИ: шаг пошёл по нашим правилам при ключе lab_mem_g5=%u\n", lab_mem_g5);
		nrun_bad++;
	}
	phase = PH_NONE;
	if (ret == 0) {
		n0 = nglue_all;
		ret = lab_replay_prog(&ram_obj);	/* phase = PH_POST ставит запуск скрипта */
		phase = PH_NONE;
		if (trace) {
			fprintf(trace, "prog %d %d\n", ret, nglue_all - n0);
			for (i = n0; i < nglue_all && i < NGLUE; i++)
				fprintf(trace, "w %x %x\n", glue_w[i][0], glue_w[i][1]);
		}
		if (!executed) {
			printf("ОШИБКА СВЯЗКИ: шаг подготовлен, а скрипт не запущен\n");
			nrun_bad++;
		}
		if (was_full && (nrec_pre || nrec_post)) {
			printf("ОШИБКА СВЯЗКИ: шаг шёл по нашим правилам, а записанные записи хоста сделаны (до %d, после %d)\n", nrec_pre, nrec_post);
			nrun_bad++;
		}
		if (!was_full && (nrec_pre != st->npre / 2 || nrec_post != st->npost / 2 || nglue_all != n0)) {
			printf("ОШИБКА СВЯЗКИ: шаг шёл записанным, а записи хоста не те: записанных до %d из %d, после %d из %d, записей блока %d\n",
			       nrec_pre, st->npre / 2, nrec_post, st->npost / 2, nglue_all - n0);
			nrun_bad++;
		}
		if (ret < 0)
			printf("    [репетиция] шаг завершился ошибкой %d\n", ret);
	} else {
		printf("    [репетиция] подготовка шага вернула %d — скрипт не запускался\n", ret);
		if ((bad = snap_diff(false)) != 0) {
			printf("ОШИБКА СВЯЗКИ: подготовка шага не удалась, а регистров изменено: %d\n", bad);
			snap_diff(true);
			nrun_bad++;
		}
	}
	/* как gf100_ram_tidy */
	if (lab_armed) {
		lab_armed = false;
		phase = PH_CALC;
		lab_g5_full_cancel(sd);
		phase = PH_NONE;
		lab_plan_n = lab_plan_i = 0;
		printf("ОШИБКА СВЯЗКИ: после шага скрипт остался взведённым\n");
		nrun_bad++;
	}
	emu_ram_exec(false);
	if (lab_g5_full) {
		printf("ОШИБКА СВЯЗКИ: после шага остался признак шага по нашим правилам\n");
		nrun_bad++;
		lab_g5_full = false;
	}
	if (trace)
		fprintf(trace, "end\n");
	unk_report();
}

/* ------------------------------------------------------------------ lab_mem_g5 = 4: драйвер просит уровень памяти */
/* Как clk/base.c, lab_pstate_mem: подготовка шага, при успехе исполнение, и снова, пока исполнение просит ещё шаг;
 * затем уборка. Каждый вызов подготовки — отдельный «шаг» для нарочных отказов и для следа. */
static void
run_level(int mhz)
{
	struct nvkm_subdev *sd = &fb.subdev;
	int ret, i, n0, bad, iter = 0, kind;
	u32 conce0;
	enum lab_ram_path path = lab_ram_select_path(&ram_obj.base);

#ifdef G5_PLAN
	board_obj.plan = G5_PLAN;
#else
	board_obj.plan = emu_plan_none;
#endif
	do {
		stepno++;
		iter++;
		printf("--- уровень %d МГц, вызов %d\n", mhz, iter);
		nside = 0;
		for (i = 0; i < nfault; i++) {
			if (fault[i].kind == 'k' && fault[i].n == stepno) {
				printf("    [репетиция] нарочный отказ: 0x%06x сам стал %08x (читалось %08x)\n", fault[i].a, fault[i].b,
				       nvkm_rd32(NULL, fault[i].a));
				r_set(fault[i].a, fault[i].b);
			}
		}
		snap_take();
		nglue_calc = nglue_post = 0;
		nrec_pre = nrec_post = 0;
		was_full = was_auto = executed = false;
		cur_st = NULL;
		n0 = nglue_all;
		conce0 = lab_g5_conce;
		if (trace) {
			fprintf(trace, "step %d level %d call %d\n", stepno, mhz, iter);
			fprintf(trace, "mode %u\npend %d\nonce %d %u\n", lab_mem_g5, lab_g5_pend ? 1 : 0, lab_g5_once ? 1 : 0,
				lab_mem_g5_const);
			trace_state("state0");
		}
		phase = PH_CALC;
		ret = lab_replay_calc(&ram_obj, (u32)mhz * 1000, path == LAB_RAM_GENERATE);
		phase = PH_NONE;
		kind = lab_g5_auto_on ? 2 : lab_g5_full ? 1 : 0;
		if (lab_armed && !lab_g5_auto_on)
			cur_st = &lab_board->steps[lab_plan[lab_plan_i]];
		if (trace) {
			fprintf(trace, "calc %d %d %u %d\n", ret, kind, kind ? lab_g5_fleft : 0, nglue_all - n0);
			for (i = n0; i < nglue_all && i < NGLUE; i++)
				fprintf(trace, "w %x %x\n", glue_w[i][0], glue_w[i][1]);
			fprintf(trace, "auto %d %u %u %u\n", lab_armed ? 1 : 0, lab_g5_awant, lab_g5_conce - conce0,
				lab_g5_conce != conce0 ? lab_g5_nbw : 0);
		}
		snap_once = lab_g5_conce != conce0;
		if (ret == 0 && !lab_armed) {
			printf("    [репетиция] память уже на нужном уровне — шага нет\n");
			if ((bad = snap_diff(false)) != 0 || snap_once) {
				printf("ОШИБКА СВЯЗКИ: шага нет, а регистров изменено: %d (разовая работа: %s)\n", bad, snap_once ? "сделана" : "нет");
				snap_diff(true);
				nrun_bad++;
			}
		} else if (ret != 0) {
			printf("    [репетиция] подготовка шага вернула %d — скрипт не запускался\n", ret);
			if ((bad = snap_diff(false)) != 0) {
				printf("ОШИБКА СВЯЗКИ: подготовка шага не удалась, а регистров изменено: %d\n", bad);
				snap_diff(true);
				nrun_bad++;
			}
		} else if (kind == 0) {
			printf("    [репетиция] взведён записанный шаг %s%s\n", cur_st->name,
			       snap_once ? " (разовая работа после включения сделана и оставлена)" : "");
			if ((bad = snap_diff(false)) != 0) {
				printf("ОШИБКА СВЯЗКИ: взведён записанный шаг, а подготовка шага изменила регистров: %d\n", bad);
				snap_diff(true);
				nrun_bad++;
			} else if (nside) {
				snap_diff(true);
			}
		}
		snap_once = false;
		if ((kind == 1 && lab_mem_g5 != 3) || (kind == 2 && lab_mem_g5 != 4)) {
			printf("ОШИБКА СВЯЗКИ: шаг вида %d при ключе lab_mem_g5=%u\n", kind, lab_mem_g5);
			nrun_bad++;
		}
		if (ret == 0 && lab_armed) {
			n0 = nglue_all;
			ret = lab_replay_prog(&ram_obj);	/* phase = PH_POST ставит запуск скрипта */
			phase = PH_NONE;
			if (trace) {
				fprintf(trace, "prog %d %d\n", ret, nglue_all - n0);
				for (i = n0; i < nglue_all && i < NGLUE; i++)
					fprintf(trace, "w %x %x\n", glue_w[i][0], glue_w[i][1]);
			}
			if (!executed) {
				printf("ОШИБКА СВЯЗКИ: шаг подготовлен, а скрипт не запущен\n");
				nrun_bad++;
			}
			if ((was_full || was_auto) && (nrec_pre || nrec_post)) {
				printf("ОШИБКА СВЯЗКИ: шаг шёл не записанным, а записанные записи хоста сделаны (до %d, после %d)\n", nrec_pre, nrec_post);
				nrun_bad++;
			}
			if (!was_full && !was_auto && cur_st &&
			    (nrec_pre != cur_st->npre / 2 || nrec_post != cur_st->npost / 2 || nglue_all != n0)) {
				printf("ОШИБКА СВЯЗКИ: шаг шёл записанным, а записи хоста не те: записанных до %d из %d, после %d из %d, записей блока %d\n",
				       nrec_pre, cur_st->npre / 2, nrec_post, cur_st->npost / 2, nglue_all - n0);
				nrun_bad++;
			}
			if (ret < 0)
				printf("    [репетиция] шаг завершился ошибкой %d\n", ret);
			else if (ret > 0)
				printf("    [репетиция] исполнение просит ещё шаг\n");
		} else if (ret > 0) {
			printf("ОШИБКА СВЯЗКИ: подготовка шага вернула %d\n", ret);
			nrun_bad++;
			ret = -1;
		}
		if (trace)
			fprintf(trace, "end\n");
		unk_report();
	} while (ret > 0 && iter < 8);
	if (ret > 0) {
		printf("ОШИБКА СВЯЗКИ: после %d вызовов исполнение всё ещё просит шаг\n", iter);
		nrun_bad++;
	}
	/* как gf100_ram_tidy */
	if (lab_armed) {
		lab_armed = false;
		phase = PH_CALC;
		lab_g5_full_cancel(sd);
		phase = PH_NONE;
		lab_plan_n = lab_plan_i = 0;
		printf("ОШИБКА СВЯЗКИ: после шага скрипт остался взведённым\n");
		nrun_bad++;
	}
	emu_ram_exec(false);
	if (lab_g5_full || lab_g5_auto_on) {
		printf("ОШИБКА СВЯЗКИ: после шага остался признак шага по нашим правилам или шага генератора\n");
		nrun_bad++;
		lab_g5_full = lab_g5_auto_on = false;
	}
	printf("    [репетиция] память теперь %d МГц\n", lab_cur_mhz(&device));
}

static bool
check_generator_selection(void)
{
	struct nvkm_ram base = { .type = NVKM_RAM_TYPE_DDR3 };
	int saved_board = lab_mem_board;
	uint saved_ddr3 = lab_mem_gen, saved_g5 = lab_mem_g5, saved_replay = lab_mem_replay;
	bool ok = true;

	lab_mem_replay = 0;
	for (lab_mem_board = 0; lab_mem_board <= 2; lab_mem_board++) {
		lab_mem_gen = 1;
		lab_mem_g5 = 4;
		base.type = NVKM_RAM_TYPE_DDR3;
		ok &= lab_ram_select_path(&base) == LAB_RAM_GENERATE;
		base.type = NVKM_RAM_TYPE_GDDR5;
		ok &= lab_ram_select_path(&base) == LAB_RAM_GENERATE;
		lab_mem_g5 = 2;
		ok &= lab_ram_select_path(&base) == (lab_mem_board == 1 ? LAB_RAM_NATIVE : LAB_RAM_SKIP);
	}
	lab_mem_board = saved_board;
	lab_mem_gen = saved_ddr3;
	lab_mem_g5 = saved_g5;
	lab_mem_replay = saved_replay;
	return ok;
}

int
main(int argc, char **argv)
{
	unsigned a, v, m;
	const char *e;
	FILE *f;
	long n;
	int i, steps = 0;

	if (!check_generator_selection()) {
		fprintf(stderr, "generator selection depends on the replay path\n");
		return 3;
	}
	if (argc < 8) {
		fprintf(stderr, "вызов: gluetest ОБРАЗ_VBIOS СОСТОЯНИЕ СКРИПТЫ_NVIDIA НИЗ СРЕДНИЙ ВЕРХ ШАГ [ШАГ ...]   (уровни платы в МГц; шаги — номера в таблице шагов платы, mN — ключ lab_mem_g5, LЧАСТОТА — запрос уровня, I — начало драйвера заново, cN — ключ lab_mem_g5_const)\n");
		return 2;
	}
	f = fopen(argv[1], "rb");
	if (!f) {
		fprintf(stderr, "не открыть образ VBIOS\n");
		return 2;
	}
	fseek(f, 0, SEEK_END);
	n = ftell(f);
	fseek(f, 0, SEEK_SET);
	bios.data = malloc(n);
	bios.size = n;
	if (fread(bios.data, 1, n, f) != (size_t)n)
		return 2;
	fclose(f);
	f = fopen(argv[2], "r");
	if (!f) {
		fprintf(stderr, "не открыть состояние\n");
		return 2;
	}
	while (fscanf(f, "%x %x", &a, &v) == 2)
		r_set(a, v);
	fclose(f);
	f = fopen(argv[3], "r");
	if (!f) {
		fprintf(stderr, "не открыть скрипты NVIDIA\n");
		return 2;
	}
	{
		int id, cnt, k;
		char tag[48];

		while (fscanf(f, "%d %47s %d", &id, tag, &cnt) == 3) {
			nvs = realloc(nvs, sizeof(*nvs) * (nnvs + 1));
			nvs[nnvs].id = id;
			strcpy(nvs[nnvs].tag, tag);
			nvs[nnvs].n = cnt;
			nvs[nnvs].w = malloc(sizeof(u32) * (cnt ? cnt : 1));
			for (k = 0; k < cnt; k++) {
				if (fscanf(f, "%x", &v) != 1)
					return 2;
				nvs[nnvs].w[k] = v;
			}
			if (fscanf(f, "%d", &cnt) != 1)
				return 2;
			nvs[nnvs].ns = cnt;
			nvs[nnvs].sa = malloc(sizeof(u32) * (cnt ? cnt : 1));
			nvs[nnvs].sv = malloc(sizeof(u32) * (cnt ? cnt : 1));
			for (k = 0; k < cnt; k++) {
				if (fscanf(f, "%x %x", &a, &v) != 2)
					return 2;
				nvs[nnvs].sa[k] = a;
				nvs[nnvs].sv[k] = v;
			}
			nnvs++;
		}
	}
	fclose(f);
	device.bios = &bios;
	fb.subdev.device = &device;
	ram_obj.base.type = NVKM_RAM_TYPE_GDDR5;
	ram_obj.base.fb = &fb;
	board_obj.name = "карта из записи";
	board_obj.lo = atoi(argv[4]);
	board_obj.mid = atoi(argv[5]);
	board_obj.hi = atoi(argv[6]);
	board_obj.steps = G5_STEPS;
	board_obj.plan = emu_plan;
	board_obj.tested = 1;
	if (getenv("G5_NO_RECORDING") && (!getenv("G5_MODE") || atoi(getenv("G5_MODE")) != 4)) {
		fprintf(stderr, "G5_NO_RECORDING requires G5_MODE=4 and level requests\n");
		return 2;
	}
	lab_board = getenv("G5_NO_RECORDING") ? NULL : &board_obj;
	lab_mem_board = lab_board ? 1 : 0;
	if (getenv("G5_MODE"))
		lab_mem_g5 = atoi(getenv("G5_MODE"));
	if (getenv("G5_CONST"))
		lab_mem_g5_const = atoi(getenv("G5_CONST"));
	e = getenv("G5_FAULT");
	while (e && *e && nfault < NFAULT) {
		if (sscanf(e, "stuck:%x:%x", &a, &m) == 2) {
			fault[nfault].kind = 's'; fault[nfault].a = a; fault[nfault].m = m; nfault++;
		} else if (sscanf(e, "side:%x:%x:%x", &a, &v, &m) == 3) {
			fault[nfault].kind = 'd'; fault[nfault].a = a; fault[nfault].b = v; fault[nfault].m = m; nfault++;
		} else if (sscanf(e, "once:%x:%x:%d", &a, &m, &i) == 3) {
			fault[nfault].kind = 'o'; fault[nfault].a = a; fault[nfault].m = m; fault[nfault].n = i; nfault++;
		} else if (sscanf(e, "poke:%x:%x:%d", &a, &v, &i) == 3) {
			fault[nfault].kind = 'k'; fault[nfault].a = a; fault[nfault].b = v; fault[nfault].n = i; nfault++;
		} else if (sscanf(e, "nopost:%d", &i) == 1) {
			fault[nfault].kind = 'p'; fault[nfault].n = i; nfault++;
		} else if (sscanf(e, "init:%d", &i) == 1) {
			fault[nfault].kind = 'i'; fault[nfault].n = i; nfault++;
		} else if (sscanf(e, "noexec:%d", &i) == 1) {
			fault[nfault].kind = 'n'; fault[nfault].n = i; nfault++;
		} else {
			fprintf(stderr, "непонятный отказ в G5_FAULT: %s\n", e);
			return 2;
		}
		e = strchr(e, ',');
		if (e)
			e++;
	}
	if (e && *e) {
		fprintf(stderr, "в G5_FAULT отказов больше %d: лишние не были бы учтены\n", NFAULT);
		return 2;
	}
	e = getenv("G5_SEED");
	while (e && *e) {
		if (sscanf(e, "%x=%x", &a, &v) != 2) {
			fprintf(stderr, "непонятная запись в G5_SEED: %s\n", e);
			return 2;
		}
		if (r_find(a) < 0)
			r_set(a, v);
		e = strchr(e, ',');
		if (e)
			e++;
	}
	if (getenv("G5_TRACE")) {
		trace = fopen(getenv("G5_TRACE"), "w");
		if (!trace) {
			fprintf(stderr, "не открыть файл следа\n");
			return 2;
		}
	}
	parts_mask = lab_g5_hwparts(&device);
	printf("--- загрузка модуля (регистров в состоянии записи: %d, активные разделы %x)\n", r_n, parts_mask);
	lab_g5_probe(&ram_obj);
	unk_report();
	if (!lab_g5_ok) {
		printf("ИТОГ репетиции: генератор к плате не применён\n");
		return 1;
	}
	if (trace)
		fprintf(trace, "parts %x\n", parts_mask);
	for (i = 7; i < argc; i++) {
		int k = atoi(argv[i]);

		if (argv[i][0] == 'm') {	/* ключ lab_mem_g5 на ходу */
			lab_mem_g5 = atoi(argv[i] + 1);
			printf("--- ключ lab_mem_g5 = %u\n", lab_mem_g5);
			continue;
		}
		if (argv[i][0] == 'c') {	/* ключ lab_mem_g5_const на ходу */
			lab_mem_g5_const = atoi(argv[i] + 1);
			printf("--- ключ lab_mem_g5_const = %u\n", lab_mem_g5_const);
			continue;
		}
		if (argv[i][0] == 'I') {	/* драйвер заново прошёл своё начало: gf100_ram_init загрузил свою таблицу образцов */
			printf("--- драйвер заново прошёл своё начало (gf100_ram_init)\n");
			lab_g5_reinit();
			continue;
		}
		if (argv[i][0] == 'L') {	/* драйвер просит уровень памяти, МГц */
			run_level(atoi(argv[i] + 1));
			steps++;
			continue;
		}
		if (k < 0 || k >= (int)ARRAY_SIZE(G5_STEPS)) {
			fprintf(stderr, "нет шага %d\n", k);
			return 2;
		}
		next_step = k;
		if (!lab_board) {
			fprintf(stderr, "a recorded step needs a recording\n");
			return 2;
		}
		run_step(&G5_STEPS[k]);
		steps++;
	}
	if (trace)
		fclose(trace);
	if (getenv("G5_READS")) {	/* все адреса регистров, которые прочитал прогон: по одному в строке */
		f = fopen(getenv("G5_READS"), "w");
		if (f) {
			for (i = 0; i < nseen_rd; i++)
				fprintf(f, "%06x\n", seen_rd[i]);
			fclose(f);
		}
	}
	printf("ИТОГ репетиции: шагов %d, строк журнала %d; сравнений скриптов с записанным шагом драйвера: тот же %d, только показания железа %d, другой %d; сравнений записей хоста с отличиями: %d; собранных скриптов найдено среди собственных скриптов NVIDIA на этой плате: %d, не найдено: %d\n",
	       steps, nlines, nsame, nsoft, ndiff, nother, nfound, nlost);
	if (nrun_built || nrun_rec)
		printf("ИТОГ исполнения (lab_mem_g5=1): скрипт для PMU из собранных слов — %d шагов, из записанного массива — %d; ошибок связки: %d\n",
		       nrun_built, nrun_rec, nrun_bad);
	if (nfull_ours || nfull_early || nfull_refused || nfull_err || (nrun_bad && !nrun_built && !nrun_rec))
		printf("ИТОГ исполнения по нашим правилам (lab_mem_g5=3): шагов по нашим правилам %d, записанных до загрузки шаблонов %d, записанных из-за отказа %d, шагов с ошибкой после скрипта %d; исполненных скриптов найдено среди собственных скриптов NVIDIA на этой плате: %d, не найдено: %d; ошибок связки: %d\n",
		       nfull_ours, nfull_early, nfull_refused, nfull_err, nfound_full, nlost_full, nrun_bad);
	if (nauto_ours || nauto_refused || nauto_err || nauto_once || nauto_there)
		printf("ИТОГ «всё делает генератор» (lab_mem_g5=4): шагов генератора %d, отказов %d, шагов с ошибкой после скрипта %d, разовая работа после включения сделана %d раз, «память уже на месте» %d; исполненных скриптов найдено среди собственных скриптов NVIDIA на этой плате: %d, не найдено: %d; ошибок связки: %d\n",
		       nauto_ours, nauto_refused, nauto_err, nauto_once, nauto_there, nfound_auto, nlost_auto, nrun_bad);
	if (nrun_bad)
		return 3;
	return (nlost || nlost_full || nlost_auto) ? 1 : 0;
}
