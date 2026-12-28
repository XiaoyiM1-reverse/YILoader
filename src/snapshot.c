#include "yiloader/snapshot.h"

#include <stddef.h>

_Static_assert(sizeof(struct yl_snapshot) == YL_SNAPSHOT_SIZE,
               "snapshot wire size changed");
_Static_assert(offsetof(struct yl_snapshot, cpsr_at_entry) == 16u,
               "snapshot header layout changed");
_Static_assert(offsetof(struct yl_snapshot, mmio) == 80u,
               "snapshot MMIO layout changed");
_Static_assert(offsetof(struct yl_snapshot, idx) == 200u,
               "snapshot IDX layout changed");

#define YL_TICK_ADDR          0x415CA5B4u
#define YL_F2_STATE_BASE      0x415D8000u
#define YL_F2_IDX_ADDR        0x415D8800u
#define YL_PENDING_OLD_WAY    0x414098A0u
#define YL_PENDING_NEW_WAY    0x41513908u

#define YL_TICK_SPIN_ITERATIONS 1000000u

/*
 * Order matters only for the report: tick is first, then the fields that
 * describe the entry window, then the optional observations. These reads are
 * all ordinary 32-bit loads from the uncached alias (or documented MMIO).
 * No register is written by this file.
 */
static const uint32_t g_mmio_addresses[YL_SNAPSHOT_MMIO_COUNT] = {
    0x30150040u, 0x301500C0u, 0x30150028u, 0x30150080u,
    0x30150020u, 0x30150150u, 0x30150154u,
    0x301900C0u, 0x301903F0u, 0x30100500u,
    0x21A00024u,
    0x301B00C4u, 0x301B10C4u,
    0x30180000u, 0x3018001Cu,
};

void yl_snapshot_capture(struct yl_snapshot *snapshot, uint32_t cpsr_at_entry)
{
    uint32_t i;

    snapshot->magic = YL_SNAPSHOT_MAGIC;
    snapshot->version = YL_SNAPSHOT_VERSION;
    snapshot->size = YL_SNAPSHOT_SIZE;
    snapshot->checksum = 0u;

    /* Captured in entry.S with mrs before the cache-maintenance call. */
    snapshot->cpsr_at_entry = cpsr_at_entry;

    /*
     * Tick may already be frozen at entry. Record both samples and the loop
     * count; only after the run can the observer decide what the pair means.
     * The volatile counter is a real delay and is never optimized away.
     */
    snapshot->tick_first = yl_snapshot_port_read32(YL_TICK_ADDR);
    {
        volatile uint32_t spin;
        for (spin = 0u; spin < YL_TICK_SPIN_ITERATIONS; ++spin) {
            /* deliberately empty: the volatile accesses are the work */
        }
    }
    snapshot->tick_spin = YL_TICK_SPIN_ITERATIONS;
    snapshot->tick_second = yl_snapshot_port_read32(YL_TICK_ADDR);

    snapshot->f2_state = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x00u);
    snapshot->f2_head = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x04u);
    snapshot->f2_count = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x08u);
    snapshot->f2_busy = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x20u);
    snapshot->f2_polls = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x40u);
    snapshot->f2_fresh = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x44u);
    snapshot->f2_good = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x48u);
    snapshot->f2_bad = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x4Cu);
    snapshot->f2_plus = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x70u);
    snapshot->pending_old_way = yl_snapshot_port_read32(YL_PENDING_OLD_WAY);
    snapshot->pending_new_way = yl_snapshot_port_read32(YL_PENDING_NEW_WAY);

    snapshot->mmio_count = YL_SNAPSHOT_MMIO_COUNT;
    for (i = 0u; i < YL_SNAPSHOT_MMIO_COUNT; ++i) {
        uint32_t address = g_mmio_addresses[i];
        snapshot->mmio[i * 2u] = address;
        snapshot->mmio[i * 2u + 1u] = yl_snapshot_port_read32(address);
    }

    for (i = 0u; i < YL_SNAPSHOT_IDX_WORDS; ++i) {
        snapshot->idx[i] = yl_snapshot_port_read32(YL_F2_IDX_ADDR + i * 4u);
    }

    {
        const uint32_t *words = (const uint32_t *)(const void *)snapshot;
        uint32_t sum = 0u;
        for (i = 0u; i < YL_SNAPSHOT_WORDS; ++i) {
            sum += words[i];
        }
        snapshot->checksum = 0u - sum;
    }
}

int yl_snapshot_verify(const struct yl_snapshot *snapshot)
{
    const uint32_t *words = (const uint32_t *)(const void *)snapshot;
    uint32_t sum = 0u;
    uint32_t i;

    if (snapshot->magic != YL_SNAPSHOT_MAGIC ||
        snapshot->version != YL_SNAPSHOT_VERSION ||
        snapshot->size != YL_SNAPSHOT_SIZE) {
        return 0;
    }
    for (i = 0u; i < YL_SNAPSHOT_WORDS; ++i) {
        sum += words[i];
    }
    return sum == 0u;
}
