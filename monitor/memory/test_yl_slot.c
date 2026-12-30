#include "yl_slot.h"
#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "%d: %s\n", __LINE__, #x); return 1; } } while (0)
#define REJECT(x) CHECK(!(x) && !memcmp(&s, zero, sizeof s))

int main(void)
{
    static yl_slot_t s;
    static const unsigned char zero[sizeof s] = {0};
    static const uint8_t ref[] = YL_SLOT_REFERENCE;
    static const uint8_t full[YL_SLOT_CAPACITY] = {1, 2, 0, 4};
    uint8_t bad[YL_SLOT_SIZE];
    const uint32_t n = YL_SLOT_SIZE;
    const uint32_t base = 0x415ee1c0u, dma = 0x415f1de0u;
    CHECK(yl_slot_layout_ok(base, dma));
    CHECK(!yl_slot_layout_ok(base - 32u, dma));
    CHECK(!yl_slot_layout_ok(base + 1u, dma));
    CHECK(!yl_slot_layout_ok(base, dma + 32u));
    CHECK(!yl_slot_layout_ok(base, base + 32u));
    CHECK(!yl_slot_layout_ok(base, base - 0x40000000u));
    CHECK(!yl_slot_layout_ok(base, base + 0x80000000u));
    CHECK(!yl_slot_layout_ok(0x415e2000u, dma));
    CHECK(!yl_slot_layout_ok(base, 0xffffffe0u));

    CHECK(!yl_slot_begin(NULL, n) && !yl_slot_finish(NULL));
    REJECT(yl_slot_begin(&s, 0));
    REJECT(yl_slot_begin(&s, n + 1));
    REJECT(yl_slot_begin_ref(&s, n, NULL, n));
    REJECT(yl_slot_begin_ref(&s, n, s.data, n));
    REJECT(yl_slot_begin_ref(&s, UINT32_MAX, full, UINT32_MAX));
    REJECT(yl_slot_put(&s, 0, ref, n));
    for (uint32_t cut = 1; cut < n; ++cut) {
        CHECK(yl_slot_begin(&s, n));
        CHECK(yl_slot_put(&s, 0, ref, cut));
        CHECK(yl_slot_put(&s, cut, ref + cut, n - cut));
        CHECK(yl_slot_finish(&s) && !memcmp(s.data, ref, n));
    }
    REJECT(yl_slot_finish(&s));
    for (uint32_t i = 0; i < n; ++i) {
        memcpy(bad, ref, n);
        bad[i] ^= 1u;
        CHECK(yl_slot_begin(&s, n));
        REJECT(yl_slot_put(&s, 0, bad, n));
    }
    CHECK(yl_slot_begin(&s, n));
    REJECT(yl_slot_put(&s, 1, ref, 1));
    CHECK(yl_slot_begin(&s, n));
    REJECT(yl_slot_put(&s, 0, NULL, 1));
    CHECK(yl_slot_begin(&s, n));
    REJECT(yl_slot_put(&s, 0, ref, 0));
    CHECK(yl_slot_begin(&s, n));
    REJECT(yl_slot_put(&s, 0, ref, UINT32_MAX));
    CHECK(yl_slot_begin(&s, n));
    REJECT(yl_slot_put(&s, 0, s.data, 1));
    CHECK(yl_slot_begin(&s, n) && yl_slot_put(&s, 0, ref, 1));
    REJECT(yl_slot_put(&s, 0, ref, 1));
    CHECK(yl_slot_begin(&s, n) && yl_slot_put(&s, 0, ref, 1));
    REJECT(yl_slot_finish(&s));
    CHECK(yl_slot_begin(&s, n) && yl_slot_put(&s, 0, ref, n));
    s.data[n - 1] ^= 1;
    REJECT(yl_slot_finish(&s));
    CHECK(yl_slot_begin(&s, n));
    s.before[31] = 0;
    REJECT(yl_slot_put(&s, 0, ref, n));
    CHECK(yl_slot_begin(&s, n) && yl_slot_put(&s, 0, ref, n));
    s.after[0] = 0;
    REJECT(yl_slot_finish(&s));
    CHECK(yl_slot_begin_ref(&s, sizeof full, full, sizeof full));
    CHECK(yl_slot_put(&s, 0, full, sizeof full) && yl_slot_finish(&s));
    CHECK(yl_slot_begin(&s, n) && !memcmp(s.data, zero, sizeof s.data));
    CHECK(yl_slot_put(&s, 0, ref, 1));
    yl_slot_reset(&s);
    CHECK(!memcmp(&s, zero, sizeof s));
    REJECT(yl_slot_put(&s, 1, ref + 1, n - 1));
    printf("slot verified; object=%zu data=%zu\n", sizeof s, sizeof s.data);
    return 0;
}
