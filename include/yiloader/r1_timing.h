#ifndef YILOADER_R1_TIMING_H
#define YILOADER_R1_TIMING_H
#include <stdint.h>
#define YL_TIMING_MAGIC 0x44543152u
#define YL_TIMING_VERSION 1u
#define YL_TIMING_CAPACITY 24u
#define YL_TIMING_SIZE 720u
#define YL_TIMING_TICK_ADDR 0x415CA5B4u
#define YL_TIMING_ERR_ENTRY 1u
#define YL_TIMING_ERR_CONTROL 2u
#ifndef YL_TIMING_BUILD_ID
#define YL_TIMING_BUILD_ID 0u
#endif
enum yl_timing_status { YL_TIMING_NOT_RUN, YL_TIMING_RUNNING,
                        YL_TIMING_DONE, YL_TIMING_FAILED };
struct yl_timing_sample {
    uint32_t stage_id, status, iterations, tick_before, tick_after;
    uint32_t cpsr_before, cpsr_after;
};
struct yl_timing_report {
    uint32_t magic, version, size, crc32, build_id, cpsr_at_entry;
    uint32_t sample_capacity, attempted_count, completed_count, outcome_flags;
    uint32_t tick_addr, busy_fn_addr;
    struct yl_timing_sample samples[YL_TIMING_CAPACITY];
};
uint32_t yl_timing_read_cpsr(void);
void yl_timing_busy(uint32_t iterations);
#endif
