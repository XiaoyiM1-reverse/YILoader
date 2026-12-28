#include <stdint.h>

struct yl_snapshot {
    uint32_t magic, version, size, checksum, cpsr_at_entry;
    uint32_t tick_first, tick_second, tick_spin;
    uint32_t f2_state, f2_head, f2_count, f2_busy;
    uint32_t f2_polls, f2_fresh, f2_good, f2_bad, f2_plus;
    uint32_t pending_old_way, pending_new_way, mmio_count;
    uint32_t mmio[30], idx[128];
};
_Static_assert(sizeof(struct yl_snapshot) == 712u, "R0 capture layout");

static uint32_t read32(uint32_t address)
{
    return *(volatile const uint32_t *)(uintptr_t)address;
}

void yl_diff_capture_snapshot(struct yl_snapshot *s, uint32_t cpsr_at_entry)
{
    static const uint32_t mmio_addr[15] = {
        0x30150040u,0x301500C0u,0x30150028u,0x30150080u,0x30150020u,
        0x30150150u,0x30150154u,0x301900C0u,0x301903F0u,0x30100500u,
        0x21A00024u,0x301B00C4u,0x301B10C4u,0x30180000u,0x3018001Cu
    };
    volatile uint32_t spin;
    uint32_t i, sum = 0u;
    s->magic = 0x31534C59u;
    s->version = 1u;
    s->size = 712u;
    s->checksum = 0u;
    s->cpsr_at_entry = cpsr_at_entry;
    s->tick_first = read32(0x415CA5B4u);
    for (spin = 0u; spin < 1000000u; ++spin) { }
    s->tick_spin = 1000000u;
    s->tick_second = read32(0x415CA5B4u);
    s->f2_state = read32(0x415D8000u);
    s->f2_head = read32(0x415D8004u);
    s->f2_count = read32(0x415D8008u);
    s->f2_busy = read32(0x415D8020u);
    s->f2_polls = read32(0x415D8040u);
    s->f2_fresh = read32(0x415D8044u);
    s->f2_good = read32(0x415D8048u);
    s->f2_bad = read32(0x415D804Cu);
    s->f2_plus = read32(0x415D8070u);
    s->pending_old_way = read32(0x414098A0u);
    s->pending_new_way = read32(0x41513908u);
    s->mmio_count = 15u;
    for (i = 0u; i < 15u; ++i) {
        s->mmio[2u * i] = mmio_addr[i];
        s->mmio[2u * i + 1u] = read32(mmio_addr[i]);
    }
    for (i = 0u; i < 128u; ++i) s->idx[i] = read32(0x415D8800u + i * 4u);
    for (i = 0u; i < 178u; ++i) sum += ((const uint32_t *)(const void *)s)[i];
    s->checksum = 0u - sum;
}
