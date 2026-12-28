/* 3.2-f2 host probe. Collect both frames before any filesystem operation. */
#include <stdint.h>
#include "bsp/m1_sd_config.h"
#include "bsp/m1_dma.h"
#include "bsp/sdhci.h"

typedef uint32_t u32;
typedef u32 (*Save)(const char *, const void *, u32);
typedef void (*Sound)(u32);
static const u32 addresses[] = {
    0xc09d92b0u, 0xc09d92b4u, /* host descriptor, not a BSP dependency */
    M1_SD_MUX_REG, M1_SD_PAD_REG, M1_SD_GROUP_REG, M1_SD_SOURCE_REG,
    M1_SD_SYS_REG, M1_SD_DMA_BASE + M1_DMA_STATUS,
    M1_SD_BASE + SDH_PRESENT, M1_SD_BASE + SDH_HOST,
    M1_SD_BASE + SDH_CLOCK, M1_SD_BASE + SDH_CAPS
};
enum { N = sizeof(addresses)/sizeof(addresses[0]), WORDS = 4 + 2*N + 1 };
static u32 slot[WORDS] __attribute__((section(".yldata.b4"), aligned(32), used)) = {0};
_Static_assert(sizeof(slot)==116, "update B4 decoder");

u32 yl_entry(u32 cpsr)
{
    uintptr_t alias = (uintptr_t)slot + 0x40000000u;
    volatile u32 *r = (volatile u32 *)alias;
    r[0] = 0x34534259u; /* YBS4 */
    r[1] = 1;
    r[2] = cpsr;
    r[3] = N;
    for (u32 frame=0; frame<2; ++frame)
        for (u32 i=0; i<N; ++i)
            r[4+frame*N+i] = *(const volatile u32 *)(uintptr_t)addresses[i];
    u32 sum = 0;
    for (u32 i=0; i<WORDS-1; ++i) sum += r[i];
    r[WORDS-1] = 0u-sum;
    u32 ok = ((Save)0x290d0)("\\YILOG\\YLB4.BIN", (const void *)alias, sizeof(slot)) == 1;
    ((Sound)0x14ebb4)(ok ? 2 : 4);
    return ok;
}
