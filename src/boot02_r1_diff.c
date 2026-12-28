#include "yiloader/r1_diff.h"
#include <stddef.h>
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
_Static_assert(sizeof(struct yl_diff_sample) == 32u, "sample wire size");
_Static_assert(sizeof(struct yl_diff_report) == YL_DIFF_SIZE, "report wire size");
_Static_assert(offsetof(struct yl_diff_report, r0_pre) == 48u, "R0 pre offset");
_Static_assert(offsetof(struct yl_diff_report, r0_post) == 760u, "R0 post offset");
_Static_assert(offsetof(struct yl_diff_report, samples) == 1472u, "samples offset");
void yl_diff_capture_snapshot(struct yl_snapshot *snapshot, uint32_t cpsr_at_entry);

static volatile struct yl_diff_report g_diff_report
    __attribute__((section(".yldata.diff"), used, aligned(4))) = {
        .magic = YL_DIFF_MAGIC, .version = YL_DIFF_VERSION, .size = YL_DIFF_SIZE,
    };
static const char g_diff_path[] = "\\YILOG\\R1DIFF.BIN";

static uint32_t read_tick(void)
{
    return *(volatile const uint32_t *)(uintptr_t)YL_DIFF_TICK_ADDR;
}

static uint32_t report_crc(volatile const struct yl_diff_report *r)
{
    volatile const uint8_t *p = (volatile const uint8_t *)r;
    uint32_t crc = 0xFFFFFFFFu, i, bit;
    for (i = 0u; i < YL_DIFF_SIZE; ++i) {
        crc ^= (i >= 12u && i < 16u) ? 0u : p[i];
        for (bit = 0u; bit < 8u; ++bit)
            crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0xEDB88320u);
    }
    return crc ^ 0xFFFFFFFFu;
}

static uint32_t loop_count(uint32_t index)
{
    if (index < 6u) return 1000000u;
    if (index < 12u) return 4000000u;
    return 16000000u;
}

static void run_sample(volatile struct yl_diff_report *r, uint32_t index,
                       uint32_t phase, uint32_t cpsr_at_entry)
{
    volatile struct yl_diff_sample *s = &r->samples[index];
    uint32_t cpsr;
    s->stage_id = index + 1u;
    s->phase = phase;
    s->iterations = loop_count(index % 9u);
    s->status = YL_DIFF_RUNNING;
    r->attempted_count = index + 1u;
    cpsr = yl_diff_read_cpsr();
    s->cpsr_before = cpsr;
    if (((cpsr ^ cpsr_at_entry) & 0xFFu) != 0u) {
        s->status = YL_DIFF_FAILED;
        r->outcome_flags = 2u;
        return;
    }
    s->tick_before = read_tick();
    yl_diff_busy(s->iterations);
    s->tick_after = read_tick();
    cpsr = yl_diff_read_cpsr();
    s->cpsr_after = cpsr;
    if (((cpsr ^ cpsr_at_entry) & 0xFFu) != 0u) {
        s->status = YL_DIFF_FAILED;
        r->outcome_flags = 2u;
        return;
    }
    s->status = YL_DIFF_DONE;
    r->completed_count = index + 1u;
}

static void take_r0(volatile struct yl_diff_report *r, uint32_t post,
                    uint32_t cpsr_at_entry)
{
    struct yl_snapshot *dst = post ? (struct yl_snapshot *)(void *)r->r0_post
                                   : (struct yl_snapshot *)(void *)r->r0_pre;
    uint32_t i, sum = 0u;
    yl_diff_capture_snapshot(dst, cpsr_at_entry);
    dst->checksum = 0u;
    for (i = 0u; i < YL_DIFF_R0_SIZE / 4u; ++i)
        sum += ((const uint32_t *)(const void *)dst)[i];
    dst->checksum = 0u - sum;
}

__attribute__((used, noinline))
uint32_t yl_entry(uint32_t cpsr_at_entry)
{
    volatile struct yl_diff_report *r = (volatile struct yl_diff_report *)
        ((uintptr_t)&g_diff_report + 0x40000000u);
    volatile uint32_t *words = (volatile uint32_t *)(void *)r;
    typedef uint32_t (*whole_file_fn)(const char *, const volatile void *, uint32_t);
    typedef void (*sound_fn)(uint32_t);
    whole_file_fn whole_file = (whole_file_fn)(uintptr_t)0x000290D0u;
    sound_fn sound = (sound_fn)(uintptr_t)0x0014EBB4u;
    uint32_t i, saved;

    for (i = 0u; i < YL_DIFF_SIZE / 4u; ++i) words[i] = 0u;
    r->magic = YL_DIFF_MAGIC;
    r->version = YL_DIFF_VERSION;
    r->size = YL_DIFF_SIZE;
    r->build_id = YL_DIFF_BUILD_ID;
    r->cpsr_at_entry = cpsr_at_entry;
    r->sample_capacity = YL_DIFF_SAMPLE_CAPACITY;
    r->tick_addr = YL_DIFF_TICK_ADDR;

    if ((cpsr_at_entry & 0xC0u) != 0u) {
        r->outcome_flags = 1u;
    } else {
        for (i = 0u; i < 9u; ++i) run_sample(r, i, YL_DIFF_PRE, cpsr_at_entry);
        if (r->outcome_flags == 0u) {
            take_r0(r, 0u, cpsr_at_entry);
            for (i = 9u; i < 18u; ++i) run_sample(r, i, YL_DIFF_POST, cpsr_at_entry);
            if (r->outcome_flags == 0u) take_r0(r, 1u, cpsr_at_entry);
        }
    }

    if (r->outcome_flags != 0u) {
        uint32_t attempted = r->attempted_count;
        for (i = attempted; i < YL_DIFF_SAMPLE_CAPACITY; ++i) {
            volatile struct yl_diff_sample *s = &r->samples[i];
            s->stage_id = i + 1u;
            s->phase = i < 9u ? YL_DIFF_PRE : YL_DIFF_POST;
            s->iterations = loop_count(i % 9u);
        }
    }
    r->crc32 = report_crc(r);
    if (report_crc(r) != r->crc32) return 0u;
    {
        uint32_t current = yl_diff_read_cpsr();
        if ((current & 0xC0u) != 0u || ((current ^ cpsr_at_entry) & 0xFFu) != 0u) return 0u;
    }
    saved = whole_file(g_diff_path, r, YL_DIFF_SIZE);
    sound(saved == 1u && r->outcome_flags == 0u ? 2u : 4u);
    return saved == 1u && r->outcome_flags == 0u;
}
