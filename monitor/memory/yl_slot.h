#ifndef YL_SLOT_H
#define YL_SLOT_H

#include <stdbool.h>
#include <stdint.h>

#define YL_SLOT_REFERENCE "YILoader:fixed-development-data:v1"
#define YL_SLOT_SIZE ((uint32_t)(sizeof(YL_SLOT_REFERENCE) - 1u))
#ifndef YL_SLOT_CAPACITY
#define YL_SLOT_CAPACITY 8192u
#endif

/* Single foreground owner. The reference must remain immutable and live
 * until reset. Never take it or its length from a transport message. */
typedef struct {
    const uint8_t *trusted;
    uint32_t total, used;
    uint8_t state;
    uint8_t before[32];
    uint8_t data[YL_SLOT_CAPACITY];
    uint8_t after[32];
} yl_slot_t;

void yl_slot_reset(yl_slot_t *s);
bool yl_slot_begin(yl_slot_t *s, uint32_t total);
bool yl_slot_begin_ref(yl_slot_t *s, uint32_t total,
                       const uint8_t *trusted, uint32_t trusted_size);
bool yl_slot_put(yl_slot_t *s, uint32_t offset, const uint8_t *bytes, uint32_t len);
bool yl_slot_finish(yl_slot_t *s);
/* Offline HOSTED_ACTIVE geometry only, not a grant or linker allocation. */
bool yl_slot_layout_ok(uint32_t slot_va, uint32_t dma_va);

#endif
