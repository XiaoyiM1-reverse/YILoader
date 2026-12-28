#include "yiloader/r1_window.h"

#include <stddef.h>
#include <stdint.h>

_Static_assert(sizeof(struct yl_r1_state) == 44u, "R1 state wire size changed");
_Static_assert(sizeof(struct yl_r1_report) == YL_R1_REPORT_SIZE,
               "R1 report wire size changed");
_Static_assert(offsetof(struct yl_r1_report, outcome_flags) == 16u,
               "R1 outcome offset changed");
_Static_assert(offsetof(struct yl_r1_report, cal_chunk_iterations) == 40u,
               "R1 calibration offset changed");
_Static_assert(offsetof(struct yl_r1_report, f2_mask_start) == 88u,
               "R1 start-state offset changed");
_Static_assert(offsetof(struct yl_r1_report, f2_mask_end) == 132u,
               "R1 end-state offset changed");
_Static_assert(offsetof(struct yl_r1_report, entry_snapshot) == 176u,
               "R1 embedded snapshot offset changed");

/* The same immutable addresses as the R0 probe; see snapshot.c. */
#define YL_TICK_ADDR          0x415CA5B4u
#define YL_F2_STATE_BASE      0x415D8000u
#define YL_PENDING_OLD_WAY    0x414098A0u
#define YL_PENDING_NEW_WAY    0x41513908u

#define YL_WHOLE_FILE_ADDR    0x000290D0u  /* returns 1 after a successful write */
#define YL_GUI_SOUND_ADDR     0x0014EBB4u  /* GUI sound queue: 2 long, 4 short */
#define YL_RESULT_PATH        "\\YILOG\\R1WINDOW.BIN"
#define YL_SOUND_OK           2u
#define YL_SOUND_FAILED       4u
#define YL_UNCACHED_ALIAS     0x40000000u

/* Supplied by boot02_r1_cpu.S.  None of these calls the official firmware. */
uint32_t yl_r1_read_cpsr(void);
uint32_t yl_r1_mask_irq_fiq(void);
void yl_r1_restore_cpsr(uint32_t cpsr);

/*
 * File-backed, because plus_load copies the on-disk payload and does not
 * separately zero a NOBITS region.  It is accessed only through its 0x4...
 * non-cached alias, just like the successful R0.1 snapshot.
 */
static struct yl_r1_report g_r1_report
    __attribute__((section(".yldata.r1report"), used, aligned(4))) = {
        .magic = YL_R1_REPORT_MAGIC,
        .version = YL_R1_REPORT_VERSION,
        .size = YL_R1_REPORT_SIZE,
    };

static const char g_result_path[] = YL_RESULT_PATH;

static struct yl_r1_report *yl_r1_buffer(void)
{
    return (struct yl_r1_report *)((uintptr_t)&g_r1_report + YL_UNCACHED_ALIAS);
}

/*
 * Calibration/wait quantum.  Both the unmasked calibration and the masked
 * wait call this exact noinline function, so the measured cost per call does
 * not depend on timing an independently compiled loop.
 */
__attribute__((used, noinline))
void yl_r1_busy_chunk(void)
{
    volatile uint32_t spin;
    for (spin = 0u; spin < YL_R1_CHUNK_ITERATIONS; ++spin) {
        /* deliberately empty: the volatile read/write is the work */
    }
}

static uint32_t yl_r1_tick(void)
{
    return yl_snapshot_port_read32(YL_TICK_ADDR);
}

static void yl_r1_read_state(struct yl_r1_state *state)
{
    state->f2_state = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x00u);
    state->f2_head = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x04u);
    state->f2_count = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x08u);
    state->f2_busy = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x20u);
    state->f2_polls = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x40u);
    state->f2_fresh = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x44u);
    state->f2_good = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x48u);
    state->f2_bad = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x4Cu);
    state->f2_plus = yl_snapshot_port_read32(YL_F2_STATE_BASE + 0x70u);
    state->pending_old_way = yl_snapshot_port_read32(YL_PENDING_OLD_WAY);
    state->pending_new_way = yl_snapshot_port_read32(YL_PENDING_NEW_WAY);
}

static int yl_r1_state_equal(
    const struct yl_r1_state *left, const struct yl_r1_state *right)
{
    const uint32_t *a = (const uint32_t *)(const void *)left;
    const uint32_t *b = (const uint32_t *)(const void *)right;
    uint32_t i;

    for (i = 0u; i < YL_R1_STATE_WORDS; ++i) {
        if (a[i] != b[i]) {
            return 0;
        }
    }
    return 1;
}

static void yl_r1_seal(struct yl_r1_report *report)
{
    const uint32_t *words = (const uint32_t *)(const void *)report;
    uint32_t sum = 0u;
    uint32_t i;

    report->checksum = 0u;
    for (i = 0u; i < YL_R1_REPORT_WORDS; ++i) {
        sum += words[i];
    }
    report->checksum = 0u - sum;
}

static int yl_r1_verify(const struct yl_r1_report *report)
{
    const uint32_t *words = (const uint32_t *)(const void *)report;
    uint32_t sum = 0u;
    uint32_t i;

    if (report->magic != YL_R1_REPORT_MAGIC ||
        report->version != YL_R1_REPORT_VERSION ||
        report->size != YL_R1_REPORT_SIZE) {
        return 0;
    }
    for (i = 0u; i < YL_R1_REPORT_WORDS; ++i) {
        sum += words[i];
    }
    return sum == 0u;
}

/*
 * Called from boot02_entry.S as an AAPCS arm function after the cache-view
 * bridge, with r0 carrying the CPSR saved before any call.  The normal
 * return address to plus_load is still in LR.
 *
 * Only this function and its own helpers run while IRQ/FIQ are masked.
 * There are no calls to official firmware between mask and restore.  After
 * restoring the saved CPSR, the already working host file/sound services are
 * used to bring the bounded diagnostic report out.  This is not a silent
 * takeover and does not authorize any hardware write.
 */
__attribute__((used, noinline))
uint32_t yl_entry(uint32_t cpsr_at_entry)
{
    struct yl_r1_report *report;
    uint32_t flags = 0u;
    uint32_t before_mask = 0u;
    uint32_t saved_cpsr = 0u;
    uint32_t mask_attempted = 0u;
    uint32_t saved;
    yl_r1_whole_file_fn whole_file;
    yl_r1_gui_sound_fn gui_sound;

    report = yl_r1_buffer();
    report->magic = YL_R1_REPORT_MAGIC;
    report->version = YL_R1_REPORT_VERSION;
    report->size = YL_R1_REPORT_SIZE;
    report->checksum = 0u;
    report->outcome_flags = 0u;
    report->cpsr_at_entry = cpsr_at_entry;

    /* Same-run R0 evidence; this only reads memory. */
    yl_snapshot_capture(&report->entry_snapshot, cpsr_at_entry);
    if (!yl_snapshot_verify(&report->entry_snapshot)) {
        flags |= YL_R1_ERR_ENTRY_SNAPSHOT;
    }
    if ((cpsr_at_entry & 0xC0u) != 0u) {
        flags |= YL_R1_ERR_ENTRY_NOT_UNMASKED;
    }

    before_mask = yl_r1_read_cpsr();
    report->cpsr_before_mask = before_mask;
    if (((before_mask & 0xC0u) != 0u) ||
        ((before_mask ^ cpsr_at_entry) & 0xFFu) != 0u) {
        flags |= YL_R1_ERR_BEFORE_MASK_UNSAFE;
    }

    /* Calibrate only when entry conditions are still safe. */
    if (flags == 0u) {
        uint32_t tick0 = yl_r1_tick();
        uint32_t tick1;
        uint32_t delta;

        yl_r1_busy_chunk();
        tick1 = yl_r1_tick();
        report->cal_chunk_iterations = YL_R1_CHUNK_ITERATIONS;
        report->cal_tick_before = tick0;
        report->cal_tick_after = tick1;
        delta = tick1 - tick0;
        if (delta == 0u || delta > YL_R1_MAX_CAL_TICKS_PER_CHUNK) {
            flags |= YL_R1_ERR_CALIBRATION;
        } else {
            uint32_t planned = 0u;
            uint32_t total = 0u;

            while (total < YL_R1_TARGET_WAIT_TICKS &&
                   planned < YL_R1_MAX_CHUNKS) {
                total += delta;
                ++planned;
            }
            report->cal_target_ticks = YL_R1_TARGET_WAIT_TICKS;
            report->planned_chunks = planned;
            report->planned_wait_ticks = total;
            if (planned == 0u || total < YL_R1_TARGET_WAIT_TICKS) {
                flags |= YL_R1_ERR_CALIBRATION;
            } else if (total < YL_R1_MIN_WAIT_TICKS) {
                flags |= YL_R1_ERR_WAIT_TOO_SHORT;
            }
        }
    }

    if (flags == 0u) {
        saved_cpsr = yl_r1_mask_irq_fiq();
        mask_attempted = 1u;
        report->cpsr_masked_readback = yl_r1_read_cpsr();
        if ((report->cpsr_masked_readback & 0xC0u) != 0xC0u) {
            flags |= YL_R1_ERR_MASK_READBACK;
        }

        report->masked_tick_first = yl_r1_tick();
        yl_r1_read_state(&report->f2_mask_start);

        if (flags == 0u) {
            uint32_t completed = 0u;
            uint32_t i;

            for (i = 0u; i < report->planned_chunks; ++i) {
                uint32_t now;

                yl_r1_busy_chunk();
                ++completed;
                now = yl_r1_tick();
                if (i == 0u) {
                    report->masked_tick_after_first_chunk = now;
                }
                if (now != report->masked_tick_first) {
                    flags |= YL_R1_ERR_TICK_MOVED;
                    break;
                }
            }
            report->completed_chunks = completed;
            report->masked_tick_last = yl_r1_tick();
            report->cpsr_after_wait = yl_r1_read_cpsr();
            yl_r1_read_state(&report->f2_mask_end);

            if (report->masked_tick_last != report->masked_tick_first ||
                report->masked_tick_after_first_chunk != report->masked_tick_first) {
                flags |= YL_R1_ERR_TICK_MOVED;
            }
            if ((report->cpsr_after_wait & 0xC0u) != 0xC0u) {
                flags |= YL_R1_ERR_MASK_LOST;
            }
            if (!yl_r1_state_equal(&report->f2_mask_start,
                                   &report->f2_mask_end)) {
                flags |= YL_R1_ERR_F2_CHANGED;
            }
        }
    }

    /*
     * Always restore after a mask attempt, even if a criterion failed.  The
     * failure is recorded in the report; leaving the CPU masked could turn a
     * bounded diagnostic into a hang.  Nothing beyond read-only sampling has
     * occurred while masked.
     */
    if (mask_attempted != 0u) {
        yl_r1_restore_cpsr(saved_cpsr);
        report->cpsr_after_restore = yl_r1_read_cpsr();
        if (((report->cpsr_after_restore ^ before_mask) & 0xFFu) != 0u) {
            flags |= YL_R1_ERR_RESTORE_FAILED;
        }
    }

    /* Only after restoring do we run a chunk with the original IRQ state. */
    if (mask_attempted != 0u && flags == 0u) {
        report->resumed_tick_first = yl_r1_tick();
        yl_r1_busy_chunk();
        report->resumed_tick_second = yl_r1_tick();
        if (report->resumed_tick_second == report->resumed_tick_first) {
            flags |= YL_R1_ERR_TICK_NOT_RESUMED;
        }
    }

    report->outcome_flags = flags;
    yl_r1_seal(report);
    if (!yl_r1_verify(report)) {
        gui_sound = (yl_r1_gui_sound_fn)(uintptr_t)YL_GUI_SOUND_ADDR;
        gui_sound(YL_SOUND_FAILED);
        return 0u;
    }

    whole_file = (yl_r1_whole_file_fn)(uintptr_t)YL_WHOLE_FILE_ADDR;
    saved = whole_file(g_result_path, report, (uint32_t)sizeof(*report));
    gui_sound = (yl_r1_gui_sound_fn)(uintptr_t)YL_GUI_SOUND_ADDR;
    if (saved == 1u && flags == 0u) {
        gui_sound(YL_SOUND_OK);
        return 1u;
    }
    gui_sound(YL_SOUND_FAILED);
    return 0u;
}
