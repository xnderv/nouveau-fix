/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef F13_BOARD_H
#define F13_BOARD_H
#include <linux/pci.h>
#define F13_LEN (640U * 480U * 4U)

/* Use the PCI allocations, never a physical address supplied by the caller.
 * Keep the original BOOTFB offset and aperture lengths. */
static inline resource_size_t boot_address(struct pci_dev *p)
{
	return pci_resource_start(p, 3) + 0x01000000;
}

static inline struct pci_dev *find_card(void)
{
	return pci_get_subsys(0x10de, 0x1200, 0x1458, 0x3515, NULL);
}
static inline bool exact_card(struct pci_dev *p)
{
	u16 cmd;
	int i;
	const unsigned int sizes[] = {0x2000000, 0x8000000, 0, 0x4000000};
	if (p->dev.driver || p->class != 0x030000 || p->current_state != PCI_D0 ||
	    p->vendor != 0x10de || p->device != 0x1200 || p->subsystem_vendor != 0x1458 ||
	    p->subsystem_device != 0x3515 || pci_read_config_word(p, PCI_COMMAND, &cmd) ||
	    !(cmd & PCI_COMMAND_MEMORY))
		return false;
	for (i = 0; i < ARRAY_SIZE(sizes); i++) {
		if (!sizes[i])
			continue;
		if (!(pci_resource_flags(p, i) & IORESOURCE_MEM) || !pci_resource_start(p, i) ||
		    pci_resource_len(p, i) != sizes[i])
			return false;
	}
	return true;
}

/* Called once under device_lock(), with the guard module pinned. */
bool gf114_f13_lab_guard_v1(struct pci_dev *);
#endif
