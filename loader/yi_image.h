#ifndef YI_IMAGE_H
#define YI_IMAGE_H

#include "elf_loader.h"

/* Report word 26 otherwise follows enum yi_elf_result. */
#define YI_IMAGE_UNTRUSTED 10u

/* Call on a quiescent guest slot, before cache maintenance. r has at least
 * 30 words. Discard the slot on any error: 4 size, 5 trust/SDK, 6 layout/RAM.
 * On success plan.address uses the low physical view, vaddr the ELF view. */
int yi_image_load(const struct yi_elf_reader *reader, uint32_t *r,
                  struct yi_elf_plan *plan);

#endif
