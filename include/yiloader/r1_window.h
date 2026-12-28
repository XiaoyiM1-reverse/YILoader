#ifndef YILOADER_R1_WINDOW_H
#define YILOADER_R1_WINDOW_H

#include <stdint.h>

#include "yiloader/snapshot.h"

/*
 * BOOT-02 R1 is a reversible, time-bounded CPU interrupt-mask probe, not the
 * final loader.  While IRQ and FIQ are masked it runs only self-contained
 * code and read-only loads, then restores the exact CPSR it saved.  Reporting
 * uses the already validated 3.2-f2 host services only after that restore.
 *
 * Flat little-endian wire format.  Every field is a uint32_t; there is no
 * compiler padding.  The report embeds the R0 snapshot taken in this run.
 */

#define YL_R1_REPORT_MAGIC   0x31524C59u  /* memory bytes: "YLR1" */
#define YL_R1_REPORT_VERSION 1u

#define YL_R1_STATE_WORDS    11u
#define YL_R1_ENTRY_OFFSET_WORDS 44u
#define YL_R1_REPORT_WORDS   (YL_R1_ENTRY_OFFSET_WORDS + YL_SNAPSHOT_WORDS)
#define YL_R1_REPORT_SIZE    (YL_R1_REPORT_WORDS * 4u)  /* 888 bytes */

#define YL_R1_CHUNK_ITERATIONS 1000000u
#define YL_R1_TARGET_WAIT_TICKS 15000u
#define YL_R1_MIN_WAIT_TICKS 10000u
#define YL_R1_MAX_CHUNKS 600u
#define YL_R1_MAX_CAL_TICKS_PER_CHUNK 500u

/* Values are failure bits.  Zero is the only success value. */
#define YL_R1_ERR_ENTRY_SNAPSHOT      (1u << 0)
#define YL_R1_ERR_ENTRY_NOT_UNMASKED  (1u << 1)
#define YL_R1_ERR_BEFORE_MASK_UNSAFE  (1u << 2)
#define YL_R1_ERR_CALIBRATION         (1u << 3)
#define YL_R1_ERR_MASK_READBACK       (1u << 4)
#define YL_R1_ERR_TICK_MOVED          (1u << 5)
#define YL_R1_ERR_MASK_LOST           (1u << 6)
#define YL_R1_ERR_F2_CHANGED          (1u << 7)
#define YL_R1_ERR_RESTORE_FAILED      (1u << 8)
#define YL_R1_ERR_TICK_NOT_RESUMED    (1u << 9)
#define YL_R1_ERR_WAIT_TOO_SHORT      (1u << 10)

struct yl_r1_state {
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
};

struct yl_r1_report {
    uint32_t magic;
    uint32_t version;
    uint32_t size;
    uint32_t checksum;            /* two's-complement sum; all words total zero */

    uint32_t outcome_flags;       /* firmware's own verdict bits, not to be trusted alone */
    uint32_t cpsr_at_entry;
    uint32_t cpsr_before_mask;
    uint32_t cpsr_masked_readback;
    uint32_t cpsr_after_wait;
    uint32_t cpsr_after_restore;

    uint32_t cal_chunk_iterations;
    uint32_t cal_tick_before;
    uint32_t cal_tick_after;
    uint32_t cal_target_ticks;
    uint32_t planned_chunks;
    uint32_t planned_wait_ticks;
    uint32_t completed_chunks;

    uint32_t masked_tick_first;
    uint32_t masked_tick_after_first_chunk;
    uint32_t masked_tick_last;
    uint32_t resumed_tick_first;
    uint32_t resumed_tick_second;

    struct yl_r1_state f2_mask_start;
    struct yl_r1_state f2_mask_end;

    struct yl_snapshot entry_snapshot;
};

typedef uint32_t (*yl_r1_whole_file_fn)(
    const char *path, const void *data, uint32_t size);
typedef void (*yl_r1_gui_sound_fn)(uint32_t sound);

#endif
