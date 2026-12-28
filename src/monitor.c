#include "yl_monitor.h"
#include "yl_capacity.h"
#include "betterm1/log.h"

enum yi_elf_result yl_stage(const struct yi_elf_reader *reader, uint32_t crc,
                            uint32_t resident, uint8_t *slot, uint32_t bytes,
                            struct yi_elf_plan *plan)
{
    const struct yi_elf_ram ram = {slot, {0, bytes}};
    const struct yi_elf_map map = {&ram.range, 1, 0, 0, 0, 0};
    enum yi_elf_result result;
    if (!plan) return YI_ELF_ARGUMENT;
    plan->count = 0;
    if (!reader || !slot) return YI_ELF_ARGUMENT;
    if (!yl_fits(resident, bytes, reader->size)) return YI_ELF_BOUNDS;
    result = yi_elf_load(reader, crc, &map, &ram, plan);
    if (result == YI_ELF_OK)
        (void)betterm1_log_write("staged\n", 7);
    else
        (void)betterm1_log_write("discard\n", 8);
    return result;
}
