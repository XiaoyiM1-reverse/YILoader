#ifndef YILOADER_R1_DIFF_H
#define YILOADER_R1_DIFF_H
#include <stdint.h>
#define YL_DIFF_MAGIC 0x46443152u /* R1DF */
#define YL_DIFF_VERSION 1u
#define YL_DIFF_SAMPLE_CAPACITY 18u
#define YL_DIFF_R0_SIZE 712u
#define YL_DIFF_SIZE 2048u
#define YL_DIFF_TICK_ADDR 0x415CA5B4u
#ifndef YL_DIFF_BUILD_ID
#define YL_DIFF_BUILD_ID 0u
#endif
enum yl_diff_status { YL_DIFF_NOT_RUN, YL_DIFF_RUNNING, YL_DIFF_DONE, YL_DIFF_FAILED };
enum yl_diff_phase { YL_DIFF_PRE, YL_DIFF_POST };
struct yl_diff_sample {
    uint32_t stage_id, phase, status, iterations, tick_before, tick_after;
    uint32_t cpsr_before, cpsr_after;
};
struct yl_diff_report {
    uint32_t magic, version, size, crc32, build_id, cpsr_at_entry;
    uint32_t sample_capacity, attempted_count, completed_count, outcome_flags;
    uint32_t tick_addr, reserved;
    uint32_t r0_pre[YL_DIFF_R0_SIZE / 4u];
    uint32_t r0_post[YL_DIFF_R0_SIZE / 4u];
    struct yl_diff_sample samples[YL_DIFF_SAMPLE_CAPACITY];
};
uint32_t yl_diff_read_cpsr(void);
void yl_diff_busy(uint32_t iterations);
#endif
