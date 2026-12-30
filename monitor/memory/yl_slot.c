#include "yl_slot.h"
#include "bsp/m1_memory.h"

_Static_assert(YL_SLOT_CAPACITY >= YL_SLOT_SIZE && YL_SLOT_CAPACITY <= 8192u,
               "slot capacity outside development profile");
enum { RECEIVING = 1, VERIFIED = 2, GUARD = 0xa5 };

bool yl_slot_layout_ok(uint32_t slot_va, uint32_t dma_va)
{
    /* HOSTED_ACTIVE: reserve the report, stack and guard. */
    const uint32_t start = 0x415ee000u + 424u, end = 0x415f1fe0u;
    return (slot_va & 31u) == 0 && (dma_va & 31u) == 0 &&
           !m1_mem_overlaps(slot_va, sizeof(yl_slot_t), dma_va, 512u) &&
           slot_va >= start && slot_va <= end - sizeof(yl_slot_t) &&
           dma_va >= start && dma_va <= end - 512u;
}

void yl_slot_reset(yl_slot_t *s)
{
    if (s) {
        volatile unsigned char *p = (volatile unsigned char *)s;
        for (uint32_t i = 0; i < sizeof(*s); ++i) p[i] = 0;
    }
}

static bool fail(yl_slot_t *s)
{
    yl_slot_reset(s);
    return false;
}

static bool separate(const yl_slot_t *s, const uint8_t *src, uint32_t n)
{
    const uintptr_t a = (uintptr_t)s, b = (uintptr_t)src;
    if (!src || !n || n - 1u > UINTPTR_MAX - b) return false;
#if defined(__arm__) || defined(_M_ARM)
    return !m1_mem_overlaps(a, sizeof(*s), b, n);
#else
    return a <= b ? b - a >= sizeof(*s) : a - b >= n;
#endif
}

bool yl_slot_begin_ref(yl_slot_t *s, uint32_t total,
                       const uint8_t *trusted, uint32_t trusted_size)
{
    if (!s) return false;
    yl_slot_reset(s);
    if (total != trusted_size || total > sizeof(s->data) ||
        !separate(s, trusted, total)) return false;
    s->trusted = trusted;
    s->total = total;
    for (uint32_t i = 0; i < sizeof(s->before); ++i) {
        s->before[i] = s->after[i] = GUARD;
    }
    s->state = RECEIVING;
    return true;
}

bool yl_slot_begin(yl_slot_t *s, uint32_t total)
{
    static const uint8_t reference[] = YL_SLOT_REFERENCE;
    return yl_slot_begin_ref(s, total, reference, YL_SLOT_SIZE);
}

static bool receiving(const yl_slot_t *s)
{
    if (!s || s->state != RECEIVING || s->used > s->total ||
        s->total > sizeof(s->data) || !separate(s, s->trusted, s->total))
        return false;
    for (uint32_t i = 0; i < sizeof(s->before); ++i) {
        if (s->before[i] != GUARD || s->after[i] != GUARD) return false;
    }
    return true;
}

bool yl_slot_put(yl_slot_t *s, uint32_t offset, const uint8_t *bytes, uint32_t len)
{
    if (!receiving(s) || offset != s->used || len > s->total - offset ||
        !separate(s, bytes, len)) return fail(s);
    for (uint32_t i = 0; i < len; ++i) {
        const uint8_t value = bytes[i];
        if (value != s->trusted[offset + i]) return fail(s);
        s->data[offset + i] = value;
    }
    s->used += len;
    return true;
}

bool yl_slot_finish(yl_slot_t *s)
{
    if (!receiving(s) || s->used != s->total) return fail(s);
    for (uint32_t i = 0; i < s->total; ++i) {
        if (s->data[i] != s->trusted[i]) return fail(s);
    }
    s->state = VERIFIED;
    return true;
}
