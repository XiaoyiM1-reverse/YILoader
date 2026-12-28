#include "lab2c_f2_timer.h"
#include "lab2c_flow.h"
#include "bsp/m1_mmio.h"

enum { PERIOD = 12000000u, TICKS_PER_US = 12u, MAX_POLLS = 2000000u };

uint32_t lc_f2_wait_us(uint32_t us)
{
    const volatile void *timer = (const volatile void *)0x22810050u;
    const uint32_t control = m1_mmio_read32(timer, 0);
    /* Do not start, reprogram or acknowledge an OEM timer. This timing is
       valid only in the channel configuration observed on 3.2-f2. */
    if (!us || us > 10000u) return LC_BAD_INPUT;
    if (control != 0xb71b0050u) return LC_NOT_PROVEN;
    uint32_t prev = m1_mmio_read32(timer, 4);
    if (prev >= PERIOD) return LC_NOT_PROVEN;
    uint32_t remaining = us * TICKS_PER_US;
    for (uint32_t i = 0; i < MAX_POLLS; ++i) {
        uint32_t now = m1_mmio_read32(timer, 4);
        if (now >= PERIOD) return LC_NOT_PROVEN;
        uint32_t delta = now >= prev ? now - prev : PERIOD - prev + now;
        /* This routine is for the isolated path: an implausible jump may
           mean a changed timer or a caller that is still being preempted. */
        if (delta > 120000u) return LC_NOT_PROVEN;
        if (delta >= remaining)
            return m1_mmio_read32(timer, 0) == control ? 0u : LC_NOT_PROVEN;
        remaining -= delta;
        prev = now;
    }
    return LC_NOT_PROVEN;
}
