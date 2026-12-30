#ifndef YI_SD_LOADER_H
#define YI_SD_LOADER_H

#include <stdint.h>

/* Single hosted task, initialized MON01 report (128 words). The result is
 * loader status; report[34] is meaningful only when report[33] is set. */
int d_fat_run(uint32_t *report);

#endif
