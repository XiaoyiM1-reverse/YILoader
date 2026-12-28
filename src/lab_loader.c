#include <stdint.h>
#include "expected.inc"

typedef uint32_t u32;
typedef int (*Open)(u32 *, const char *, u32);
typedef u32 (*Size)(u32 *);
typedef int (*Read)(u32 *, void *, u32);
typedef int (*Close)(u32 *);
typedef void (*Drop)(u32, u32);
typedef void (*Flush)(void);
typedef u32 (*Main)(u32);
typedef u32 (*Save)(const char *, const void *, u32);
typedef void (*Sound)(u32);

struct area {
    u32 code[128];
    u32 report[8];
};
static struct area slot __attribute__((section(".yldata.lab"), aligned(32), used)) = {{0}, {0}};
_Static_assert(sizeof(expected) == sizeof(slot.code), "wrong test sector");

static u32 load(struct area *ram)
{
    u32 h[4];
    for (u32 i = 0; i < 4; ++i) ((volatile u32 *)h)[i] = 0;
    volatile u32 *r = ram->report;
    if (((Open)0xf06d0)(h, "\\YLMAIN.BIN", 0)) return 1;
    r[3] = ((Size)0x1ac74)(h);
    u32 result = 2;
    if (r[3] == sizeof(expected)) {
        int err = ((Read)0x1acac)(h, ram->code, sizeof(expected));
        r[4] = h[3];
        result = err || h[3] != sizeof(expected) ? 3 : 0;
    }
    ((Close)0x1ac3c)(h);
    if (result) return result;
    volatile const u32 *words = ram->code;
    for (u32 i = 0; i < 128; ++i)
        if (words[i] != expected[i]) return 4;

    /* Only the exact built-in test vector, at a fixed low-view address. */
    u32 entry = (uintptr_t)slot.code;
    ((Drop)0x2ce8)(entry, entry + sizeof(expected) - 1);
    ((Flush)0x2d40)();
    r[6] = ((Main)entry)(r[5]);
    return r[6] == 0x6d1f3523u ? 0 : 5;
}

u32 yl_entry(u32 cpsr)
{
    (void)cpsr;
    struct area *ram = (struct area *)((uintptr_t)&slot + 0x40000000u);
    volatile u32 *r = ram->report;
    r[0] = 0x31424c59; /* YLB1 */
    r[1] = 1;
    r[3] = r[4] = r[6] = 0;
    r[5] = 0x12345678;
    r[2] = load(ram);
    u32 sum = 0;
    for (u32 i = 0; i < 7; ++i) sum += r[i];
    r[7] = 0u - sum;
    u32 saved = ((Save)0x290d0)("\\YILOG\\YLLAB.BIN", ram->report, 32);
    u32 ok = saved == 1 && r[2] == 0;
    ((Sound)0x14ebb4)(ok ? 2 : 4);
    return ok;
}
