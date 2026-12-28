#ifndef YILOADER_SNAPSHOT_H
#define YILOADER_SNAPSHOT_H

#include <stdint.h>

/*
 * BOOT-02 R0, the first YILoader diagnostic.
 *
 * This is deliberately a fixed, flat wire format: all fields are 32-bit,
 * little-endian on the target, with no compiler-generated padding between
 * fields. The host decoder and tests use the same layout. Add a new format
 * version instead of reordering or reusing a field.
 */

#define YL_SNAPSHOT_MAGIC       0x31534C59u  /* memory bytes: "YLS1" */
#define YL_SNAPSHOT_VERSION     1u
#define YL_SNAPSHOT_MMIO_COUNT  15u
#define YL_SNAPSHOT_MMIO_WORDS  (YL_SNAPSHOT_MMIO_COUNT * 2u)
#define YL_SNAPSHOT_IDX_WORDS   128u        /* first 512 bytes of f2 IDX */
#define YL_SNAPSHOT_WORDS       178u
#define YL_SNAPSHOT_SIZE        (YL_SNAPSHOT_WORDS * 4u)  /* 712 bytes */

struct yl_snapshot {
    uint32_t magic;
    uint32_t version;
    uint32_t size;
    uint32_t checksum;       /* two's-complement sum of all words; total is 0 */

    uint32_t cpsr_at_entry;  /* captured with mrs before any call from _start */

    uint32_t tick_first;
    uint32_t tick_second;
    uint32_t tick_spin;      /* volatile loop iterations between the two reads */

    uint32_t f2_state;
    uint32_t f2_head;
    uint32_t f2_count;
    uint32_t f2_busy;
    uint32_t f2_polls;
    uint32_t f2_fresh;
    uint32_t f2_good;
    uint32_t f2_bad;
    uint32_t f2_plus;
    uint32_t pending_old_way;
    uint32_t pending_new_way;

    uint32_t mmio_count;
    uint32_t mmio[YL_SNAPSHOT_MMIO_WORDS];  /* address, value, address, ... */
    uint32_t idx[YL_SNAPSHOT_IDX_WORDS];    /* raw f2 diagnostic words */
};

/*
 * Supplied by the target adapter (or by a host-side test). This is the only
 * platform read primitive snapshot.c uses. It must not write the address.
 */
uint32_t yl_snapshot_port_read32(uint32_t address);

/* Read the bounded R0 set, fill *snapshot completely, then seal its checksum. */
void yl_snapshot_capture(struct yl_snapshot *snapshot, uint32_t cpsr_at_entry);

/* Return 1 only when magic, version, size and the whole-word checksum match. */
int yl_snapshot_verify(const struct yl_snapshot *snapshot);

#endif
