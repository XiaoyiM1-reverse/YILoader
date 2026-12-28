#include <stdint.h>

/*
 * BOOT-02 R0 target accessor. The addresses handed to this function come only
 * from snapshot.c; callers must never derive them from captured data.
 */
uint32_t yl_snapshot_port_read32(uint32_t address)
{
    return *(const volatile uint32_t *)(uintptr_t)address;
}
