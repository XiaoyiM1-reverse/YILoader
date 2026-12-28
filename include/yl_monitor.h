#ifndef YL_MONITOR_H
#define YL_MONITOR_H
#include "elf_loader.h"

/* Caller supplies disjoint storage and stable reader per SDK contract.
 * Logical addresses start at zero. Discard the entire slot on failure.
 * Does not call the entry point. Logging is best effort, caller initialized. */
enum yi_elf_result yl_stage(const struct yi_elf_reader *reader, uint32_t crc,
                            uint32_t resident, uint8_t *slot, uint32_t bytes,
                            struct yi_elf_plan *plan);
#endif
