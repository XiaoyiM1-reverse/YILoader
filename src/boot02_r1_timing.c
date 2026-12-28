#include "yiloader/r1_timing.h"
#include <stddef.h>
#include <stdint.h>

_Static_assert(sizeof(struct yl_timing_sample) == 28u, "sample wire size");
_Static_assert(sizeof(struct yl_timing_report) == YL_TIMING_SIZE, "report wire size");
_Static_assert(offsetof(struct yl_timing_report, crc32) == 12u, "CRC offset");
_Static_assert(offsetof(struct yl_timing_report, samples) == 48u, "samples offset");

/* File-backed, never accessed through the read-only low data alias. */
static volatile struct yl_timing_report g_timing_report
    __attribute__((section(".yldata.timing"), used, aligned(4))) = {
        .magic = YL_TIMING_MAGIC,
        .version = YL_TIMING_VERSION,
        .size = YL_TIMING_SIZE,
    };
static const char g_timing_path[] = "\\YILOG\\R1TIMING.BIN";

static uint32_t read_tick(void)
{
    return *(volatile const uint32_t *)(uintptr_t)YL_TIMING_TICK_ADDR;
}

/* IEEE CRC-32, initial/final xor; CRC field is treated as four zero bytes. */
static uint32_t report_crc(volatile const struct yl_timing_report *report)
{
    volatile const uint8_t *p = (volatile const uint8_t *)report;
    uint32_t crc = 0xFFFFFFFFu;
    uint32_t i, bit;
    for (i = 0u; i < YL_TIMING_SIZE; ++i) {
        crc ^= (i >= 12u && i < 16u) ? 0u : p[i];
        for (bit = 0u; bit < 8u; ++bit) {
            crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0xEDB88320u);
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

static uint32_t planned_iterations(uint32_t index)
{
    if (index < 6u) return 100000u;
    if (index < 12u) return 1000000u;
    if (index < 18u) return 4000000u;
    return 16000000u;
}

/* Borrowed host glue only AFTER measurements: this is not a takeover. */
__attribute__((used, noinline))
uint32_t yl_entry(uint32_t cpsr_at_entry)
{
    volatile struct yl_timing_report *r = (volatile struct yl_timing_report *)
        ((uintptr_t)&g_timing_report + 0x40000000u);
    volatile uint32_t *words = (volatile uint32_t *)(void *)r;
    uint32_t i;
    typedef uint32_t (*whole_file_fn)(const char *, const volatile void *, uint32_t);
    typedef void (*sound_fn)(uint32_t);
    whole_file_fn whole_file = (whole_file_fn)(uintptr_t)0x000290D0u;
    sound_fn sound = (sound_fn)(uintptr_t)0x0014EBB4u;
    uint32_t saved;

    for (i = 0u; i < YL_TIMING_SIZE / 4u; ++i) words[i] = 0u;
    r->magic = YL_TIMING_MAGIC;
    r->version = YL_TIMING_VERSION;
    r->size = YL_TIMING_SIZE;
    r->build_id = YL_TIMING_BUILD_ID;
    r->cpsr_at_entry = cpsr_at_entry;
    r->sample_capacity = YL_TIMING_CAPACITY;
    r->tick_addr = YL_TIMING_TICK_ADDR;
    r->busy_fn_addr = (uint32_t)(uintptr_t)&yl_timing_busy;
    for (i = 0u; i < YL_TIMING_CAPACITY; ++i) {
        r->samples[i].stage_id = i + 1u;
        r->samples[i].iterations = planned_iterations(i);
    }
    if ((cpsr_at_entry & 0xC0u) != 0u) {
        r->outcome_flags = YL_TIMING_ERR_ENTRY;
    } else {
        for (i = 0u; i < YL_TIMING_CAPACITY; ++i) {
            volatile struct yl_timing_sample *s = &r->samples[i];
            s->status = YL_TIMING_RUNNING;
            r->attempted_count = i + 1u;
            s->cpsr_before = yl_timing_read_cpsr();
            if (((s->cpsr_before ^ cpsr_at_entry) & 0xFFu) != 0u) {
                s->status = YL_TIMING_FAILED;
                r->outcome_flags = YL_TIMING_ERR_CONTROL;
                break;
            }
            s->tick_before = read_tick();
            yl_timing_busy(s->iterations);
            s->tick_after = read_tick();
            s->cpsr_after = yl_timing_read_cpsr();
            if (((s->cpsr_after ^ cpsr_at_entry) & 0xFFu) != 0u) {
                s->status = YL_TIMING_FAILED;
                r->outcome_flags = YL_TIMING_ERR_CONTROL;
                break;
            }
            s->status = YL_TIMING_DONE;
            r->completed_count = i + 1u;
        }
    }
    r->crc32 = report_crc(r);
    if (report_crc(r) != r->crc32) return 0u;
    /* If entry was already masked, avoid OS services that may block. */
    {
        uint32_t current = yl_timing_read_cpsr();
        if ((current & 0xC0u) != 0u || ((current ^ cpsr_at_entry) & 0xFFu) != 0u)
            return 0u;
    }
    saved = whole_file(g_timing_path, r, YL_TIMING_SIZE);
    sound(saved == 1u && r->outcome_flags == 0u ? 2u : 4u);
    return saved == 1u && r->outcome_flags == 0u;
}
