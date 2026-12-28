// SPDX-License-Identifier: GPL-2.0-only
/* No GPU writes, no driver bind, no VRAM access. Own the PCI memory
 * resources for one experiment. The platform BOOTFB resource can be
 * nested inside the PCI BAR and remains after simpledrm unbinds. */
#include <linux/module.h>
#include <linux/pci.h>
#include "board.h"
#include <linux/ioport.h>

#define TAG "f13quiet"
static char bdf[20];
module_param_string(bdf, bdf, sizeof(bdf), 0400);
static bool taken;
static unsigned int test;
static unsigned long long fbstart, fbend;
module_param(test, uint, 0400);
module_param(fbstart, ullong, 0400);
module_param(fbend, ullong, 0400);
static struct pci_dev *card;
static void __iomem *ctrl;
static struct {
	resource_size_t start, size;
} held[5];
static unsigned int nr;
static int claim(resource_size_t a, resource_size_t b)
{
	if (b < a || nr >= ARRAY_SIZE(held))
		return -EINVAL;
	if (!request_mem_region_exclusive(a, b - a + 1, TAG))
		return -EBUSY;
	held[nr].start = a;
	held[nr++].size = b - a + 1;
	return 0;
}
static void release_all(void)
{
	while (nr) {
		nr--;
		release_mem_region(held[nr].start, held[nr].size);
	}
}
static int reserve(int bar)
{
	resource_size_t a = pci_resource_start(card, bar), b = pci_resource_end(card, bar);
	int ret;
	if (!(pci_resource_flags(card, bar) & IORESOURCE_MEM) || !a || b < a)
		return -EINVAL;
	if (fbstart < a || fbend > b)
		return claim(a, b);
	if (fbstart > a && (ret = claim(a, fbstart - 1)))
		return ret;
	ret = claim(fbstart, fbend);
	if (ret)
		return ret;
	if (fbend < b)
		return claim(fbend + 1, b);
	return 0;
}
/* There is no background polling during the resets. The direct cold start
 * module pins this module and checks its reservations under device_lock. */
bool gf114_f13_lab_guard_v1(struct pci_dev *p)
{
	device_lock_assert(&p->dev);
	if (taken || test != 1 || p != card || !ctrl || nr != 5 || !exact_card(p) ||
	    fbstart != boot_address(p) || fbend != fbstart + F13_LEN - 1)
		return false;
	taken = true;
	return true;
}
EXPORT_SYMBOL_GPL(gf114_f13_lab_guard_v1);
static int baseline(void)
{
	u32 req = readl(ctrl + 0x611200), in = readl(ctrl + 0x10a7c4), out = readl(ctrl + 0x10a7c0);
	pr_info("F13QUIET before req=%08x input=%08x output=%08x\n", req, in, out);
	return (req == 0x31 && !((in | out) & 4)) ? 0 : -EBUSY;
}
static void drop(void)
{
	if (ctrl) {
		iounmap(ctrl);
		ctrl = NULL;
	}
	release_all();
	pci_dev_put(card);
	card = NULL;
}
static int __init quiet_init(void)
{
	int ret = -ENODEV;
	bool vm = test == 9;
	if (!vm && test != 1)
		return -EINVAL;
	if (!fbstart || fbend <= fbstart || (fbstart & 4095) || (fbend & 4095) != 4095)
		return -EINVAL;
	card = vm ? pci_get_domain_bus_and_slot(0, 0, PCI_DEVFN(1, 0)) : find_card();
	if (!card)
		return ret;
	device_lock(&card->dev);
	if (card->dev.driver || card->class != 0x030000 || card->current_state != PCI_D0)
		goto out;
	if (vm) {
		if (card->vendor != 0x1234 || card->device != 0x1111 ||
		    pci_resource_start(card, 0) > fbstart || pci_resource_end(card, 0) < fbend)
			goto out;
		ret = reserve(0);
		if (!ret) {
			void __iomem *m = ioremap(fbstart, 4096);
			if (!m)
				ret = -ENOMEM;
			else
				iounmap(m);
		}
	} else {
		if (strcmp(bdf, pci_name(card)) || !exact_card(card) ||
		    fbstart != boot_address(card) || fbend != fbstart + F13_LEN - 1)
			goto out;
		ret = reserve(0);
		if (!ret)
			ret = reserve(1);
		if (!ret)
			ret = reserve(3);
		if (ret)
			goto out;
		ctrl = ioremap(pci_resource_start(card, 0), 0x61d000);
		if (!ctrl) {
			ret = -ENOMEM;
			goto out;
		}
		if (readl(ctrl) != 0x0ce000a1 || readl(ctrl + 0x22548) != 0 ||
		    readl(ctrl + 0x22554) != 0 || readl(ctrl + 0x121c74) != 4 ||
		    readl(ctrl + 0x61000c) != 0x150 || readl(ctrl + 0x610000) != 0x857d0150 ||
		    readl(ctrl + 0x616308) != 0) {
			ret = -ENODEV;
			goto out;
		}
		ret = baseline();
	}
out:
	device_unlock(&card->dev);
	if (ret)
		drop();
	pr_info("F13QUIET guard test=%u spans=%u rc=%d\n", test, nr, ret);
	return ret;
}
static void __exit quiet_exit(void)
{
	drop();
	pr_info("F13QUIET released spans=%u\n", nr);
}
module_init(quiet_init);
module_exit(quiet_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("GF114 exclusive aperture guard for one cold start");
