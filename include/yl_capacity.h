#ifndef YL_CAPACITY_H
#define YL_CAPACITY_H
#include <stdint.h>

/* Historical D2 policy. These limits are independent, not a RAM grant. */
#define YL_SLOT_BYTES 20480u
#define YL_FILE_BYTES 65536u
#define YL_PACKAGE_BYTES 77488u

/* Resident budget includes header, alignment, stacks and guards, not the slot. */
int yl_fits(uint32_t resident, uint32_t slot, uint32_t file);
#endif
