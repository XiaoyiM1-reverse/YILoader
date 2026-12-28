/*
 * On-target exercise of the Lab2-C journal and recovery helpers for 3.2-f2.
 *
 * This is a RAM-only SDK integration probe.  It contains no SDHCI port,
 * filesystem client, card read, or real M1 ownership backend.  Its completion
 * sound only means that this probe's report was saved and its checks passed.
 * It is NOT a Lab2-C acquisition or card-read result.
 */
#include <stdint.h>
#include "core/m1_lc2_journal.h"
#include "core/m1_lc2_recovery.h"

typedef uint32_t U;
enum {
    STACK_BYTES = 4096,
    REPORT_MAGIC = 0x324a434cu, /* "LCJ2" as stored bytes */
    PASS_MARK = 0x53504a4cu,    /* "LJPS" as stored bytes */
    FAIL_STAGE_SENTINEL = 3u           /* HANDOFF, used only as probe data */
};
#define RUN_FIRST 0x11a2b3c4u
#define RUN_BLOCKED 0x22223333u
#define RUN_SECOND 0x55667788u
#define RUN_AFTER_TRUNC 0x99aabbccu
#define FAIL_REASON_SENTINEL 0x51a7e001u
#define FAIL_DETAIL0_SENTINEL 0x1100u
#define GUARD 0x2c5afe31u
#define NOW ((U (*)(void))0x191bf0)
#define WAIT ((int (*)(U))0x1967ec)
#define POST ((int (*)(void (*)(U *), const U *, U))0x26c8c)
#define BEEP ((void (*)(U))0x14ebb4)
#define DELETE ((int (*)(U))0x3048)

struct report {
    U magic, version, start_ms, elapsed_ms, task;
    U initial_status, initial_count, initial_tail, initial_can_start;
    U begin_first;
    U first_armed_status, first_armed_count, first_armed_run_id, first_armed_can_start;
    U first_progress_result;
    U first_finish_result;
    U first_finished_status, first_finished_count, first_finished_tail;
    U first_finished_run_id, first_finished_can_start;
    U first_finished_failure_stage, first_finished_failure_reason;
    U first_finished_failure_detail0;
    U blocked_begin_result, blocked_begin_identical, blocked_begin_status, blocked_begin_count;
    U first_mark_result;
    U first_collected_status, first_collected_count, first_collected_tail;
    U first_collected_run_id, first_collected_can_start;
    U first_collected_last_stage, first_collected_last_flags;
    U first_collected_failure_stage, first_collected_failure_reason;
    U first_collected_failure_detail0;
    U repeat_mark_result, repeat_mark_identical, repeat_mark_count;
    U begin_second_result;
    U second_armed_status, second_armed_count, second_armed_run_id, second_armed_can_start;
    U second_progress_result, second_finish_result;
    U second_finished_status, second_finished_count, second_finished_tail;
    U second_finished_can_start;
    U truncated_status, truncated_count, truncated_tail, truncated_run_id;
    U truncated_can_start;
    U truncated_last_stage, truncated_last_flags;
    U truncated_failure_stage, truncated_failure_detail0;
    U truncated_mark_result, truncated_mark_identical;
    U truncated_mark_status, truncated_mark_count;
    U blocked_after_trunc_result, blocked_after_trunc_identical;
    U blocked_after_trunc_status, blocked_after_trunc_count;
    U null_inspect_result, null_can_start;
    U checks_passed, task_result, deleted, saved;
    /* Raw journal copies let the host independently verify records and CRC. */
    U first_journal[M1_LC2_JOURNAL_BYTES / sizeof(U)];
    U second_journal[M1_LC2_JOURNAL_BYTES / sizeof(U)];
    U checksum;
};

struct area {
    U low[8];
    U stack[STACK_BYTES / sizeof(U)];
    U high[8];
    struct m1_lc2_journal journal;
    struct report log;
};

_Static_assert(sizeof(struct report) == 4404u, "decoder/report size drift");
_Static_assert(sizeof(struct area) == 10612u, "slot/area size drift");

void *memset(void *dst, int value, unsigned long count)
{
    uint8_t *out = dst;
    while (count--) *out++ = (uint8_t)value;
    return dst;
}

static struct area slot __attribute__((section(".yldata.lab2c"), aligned(32), used)) = {0};
#define RAM ((volatile struct area *)((uintptr_t)&slot + 0x40000000u))

static U journal_sum(const volatile struct m1_lc2_journal *journal)
{
    const volatile U *word = (const volatile U *)journal;
    U sum = 0;
    for (U i = 0; i < M1_LC2_JOURNAL_BYTES / sizeof(U); ++i) sum += word[i];
    return sum;
}

static void copy_journal(volatile U *dst, const volatile struct m1_lc2_journal *src)
{
    const volatile U *word = (const volatile U *)src;
    for (U i = 0; i < M1_LC2_JOURNAL_BYTES / sizeof(U); ++i) dst[i] = word[i];
}

static void make_progress_event(struct m1_lc2_journal_event *event)
{
    memset(event, 0, sizeof(*event));
    event->stage = M1_LC2_STAGE_PRE_SNAPSHOT;
    /* Deliberately non-zero sentinel data: this verifies that the view keeps
       the first failure indication through FINISHED/COLLECTED.  No real
       handoff failed; this probe does not perform a handoff at all. */
    event->failure_stage = FAIL_STAGE_SENTINEL;
    event->failure_reason = FAIL_REASON_SENTINEL;
    for (U i = 0; i < 7u; ++i) event->detail[i] = FAIL_DETAIL0_SENTINEL + i;
}

static void make_finish_event(struct m1_lc2_journal_event *event)
{
    memset(event, 0, sizeof(*event));
    event->stage = M1_LC2_STAGE_REPORT;
    event->flags = M1_LC2_JOURNAL_FLAG_FINISHED;
}

static U probe_task(void)
{
    volatile struct report *r = &RAM->log;
    struct m1_lc2_journal *journal =
        (struct m1_lc2_journal *)(uintptr_t)&RAM->journal;
    struct m1_lc2_journal_event event;
    struct m1_lc2_recovery_view view;
    U before, after;
    U ok = 1;
    U start = NOW();

    memset(journal, 0, sizeof(*journal));

    r->initial_status = (U)m1_lc2_recovery_inspect(journal, &view);
    r->initial_count = view.valid_records;
    r->initial_tail = (U)view.tail;
    r->initial_can_start = (U)m1_lc2_recovery_can_start(&view);

    r->begin_first = (U)m1_lc2_recovery_begin_run(journal, RUN_FIRST);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->first_armed_status = (U)view.status;
    r->first_armed_count = view.valid_records;
    r->first_armed_run_id = view.run_id;
    r->first_armed_can_start = (U)m1_lc2_recovery_can_start(&view);

    make_progress_event(&event);
    r->first_progress_result = (U)m1_lc2_journal_append(journal, &event);
    make_finish_event(&event);
    r->first_finish_result = (U)m1_lc2_journal_append(journal, &event);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->first_finished_status = (U)view.status;
    r->first_finished_count = view.valid_records;
    r->first_finished_tail = (U)view.tail;
    r->first_finished_run_id = view.run_id;
    r->first_finished_can_start = (U)m1_lc2_recovery_can_start(&view);
    r->first_finished_failure_stage = view.first_failure_stage;
    r->first_finished_failure_reason = view.first_failure_reason;
    r->first_finished_failure_detail0 = view.first_failure_detail[0];

    before = journal_sum(journal);
    r->blocked_begin_result =
        (U)m1_lc2_recovery_begin_run(journal, RUN_BLOCKED);
    after = journal_sum(journal);
    r->blocked_begin_identical = (U)(before == after);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->blocked_begin_status = (U)view.status;
    r->blocked_begin_count = view.valid_records;

    r->first_mark_result = (U)m1_lc2_recovery_mark_collected(journal);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->first_collected_status = (U)view.status;
    r->first_collected_count = view.valid_records;
    r->first_collected_tail = (U)view.tail;
    r->first_collected_run_id = view.run_id;
    r->first_collected_can_start = (U)m1_lc2_recovery_can_start(&view);
    r->first_collected_last_stage = view.last_stage;
    r->first_collected_last_flags = view.last_flags;
    r->first_collected_failure_stage = view.first_failure_stage;
    r->first_collected_failure_reason = view.first_failure_reason;
    r->first_collected_failure_detail0 = view.first_failure_detail[0];
    copy_journal(r->first_journal, journal);

    before = journal_sum(journal);
    r->repeat_mark_result = (U)m1_lc2_recovery_mark_collected(journal);
    after = journal_sum(journal);
    r->repeat_mark_identical = (U)(before == after);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->repeat_mark_count = view.valid_records;

    r->begin_second_result = (U)m1_lc2_recovery_begin_run(journal, RUN_SECOND);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->second_armed_status = (U)view.status;
    r->second_armed_count = view.valid_records;
    r->second_armed_run_id = view.run_id;
    r->second_armed_can_start = (U)m1_lc2_recovery_can_start(&view);

    make_progress_event(&event);
    r->second_progress_result = (U)m1_lc2_journal_append(journal, &event);
    make_finish_event(&event);
    r->second_finish_result = (U)m1_lc2_journal_append(journal, &event);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->second_finished_status = (U)view.status;
    r->second_finished_count = view.valid_records;
    r->second_finished_tail = (U)view.tail;
    r->second_finished_can_start = (U)m1_lc2_recovery_can_start(&view);

    /* Simulate only the journal-side trace of a partial next write.  No record
       content at or before the committed prefix is modified. */
    ((volatile U *)journal)[3u * M1_LC2_JOURNAL_WORDS + 15u] = 1u;
    copy_journal(r->second_journal, journal);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->truncated_status = (U)view.status;
    r->truncated_count = view.valid_records;
    r->truncated_tail = (U)view.tail;
    r->truncated_run_id = view.run_id;
    r->truncated_can_start = (U)m1_lc2_recovery_can_start(&view);
    r->truncated_last_stage = view.last_stage;
    r->truncated_last_flags = view.last_flags;
    r->truncated_failure_stage = view.first_failure_stage;
    r->truncated_failure_detail0 = view.first_failure_detail[0];

    before = journal_sum(journal);
    r->truncated_mark_result = (U)m1_lc2_recovery_mark_collected(journal);
    after = journal_sum(journal);
    r->truncated_mark_identical = (U)(before == after);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->truncated_mark_status = (U)view.status;
    r->truncated_mark_count = view.valid_records;

    before = journal_sum(journal);
    r->blocked_after_trunc_result =
        (U)m1_lc2_recovery_begin_run(journal, RUN_AFTER_TRUNC);
    after = journal_sum(journal);
    r->blocked_after_trunc_identical = (U)(before == after);
    (void)m1_lc2_recovery_inspect(journal, &view);
    r->blocked_after_trunc_status = (U)view.status;
    r->blocked_after_trunc_count = view.valid_records;

    r->null_inspect_result = (U)m1_lc2_recovery_inspect(journal, (void *)0);
    r->null_can_start = (U)m1_lc2_recovery_can_start((void *)0);

    r->elapsed_ms = NOW() - start;
    r->start_ms = start;

    ok &= r->initial_status == M1_LC2_RECOVERY_EMPTY &&
          r->initial_count == 0u && r->initial_tail == M1_LC2_JOURNAL_TAIL_CLEAR &&
          r->initial_can_start == 1u;
    ok &= r->begin_first == M1_LC2_RECOVERY_BEGIN_OK &&
          r->first_armed_status == M1_LC2_RECOVERY_UNFINISHED &&
          r->first_armed_count == 1u && r->first_armed_run_id == RUN_FIRST &&
          r->first_armed_can_start == 0u;
    ok &= r->first_progress_result == M1_LC2_JOURNAL_APPEND_OK &&
          r->first_finish_result == M1_LC2_JOURNAL_APPEND_OK &&
          r->first_finished_status == M1_LC2_RECOVERY_NEEDS_COLLECTION &&
          r->first_finished_count == 3u &&
          r->first_finished_tail == M1_LC2_JOURNAL_TAIL_CLEAR &&
          r->first_finished_run_id == RUN_FIRST &&
          r->first_finished_can_start == 0u &&
          r->first_finished_failure_stage == FAIL_STAGE_SENTINEL &&
          r->first_finished_failure_reason == FAIL_REASON_SENTINEL &&
          r->first_finished_failure_detail0 == FAIL_DETAIL0_SENTINEL;
    ok &= r->blocked_begin_result == M1_LC2_RECOVERY_BEGIN_PRIOR_STATE &&
          r->blocked_begin_identical == 1u &&
          r->blocked_begin_status == M1_LC2_RECOVERY_NEEDS_COLLECTION &&
          r->blocked_begin_count == 3u;
    ok &= r->first_mark_result == M1_LC2_JOURNAL_APPEND_OK &&
          r->first_collected_status == M1_LC2_RECOVERY_COLLECTED &&
          r->first_collected_count == 4u &&
          r->first_collected_tail == M1_LC2_JOURNAL_TAIL_CLEAR &&
          r->first_collected_run_id == RUN_FIRST &&
          r->first_collected_can_start == 1u &&
          r->first_collected_last_stage == M1_LC2_STAGE_COMPLETE &&
          r->first_collected_last_flags ==
              (M1_LC2_JOURNAL_FLAG_FINISHED | M1_LC2_JOURNAL_FLAG_COLLECTED) &&
          r->first_collected_failure_stage == FAIL_STAGE_SENTINEL &&
          r->first_collected_failure_reason == FAIL_REASON_SENTINEL &&
          r->first_collected_failure_detail0 == FAIL_DETAIL0_SENTINEL;
    ok &= r->repeat_mark_result == M1_LC2_JOURNAL_APPEND_INVALID_EVENT &&
          r->repeat_mark_identical == 1u && r->repeat_mark_count == 4u;
    ok &= r->begin_second_result == M1_LC2_RECOVERY_BEGIN_OK &&
          r->second_armed_status == M1_LC2_RECOVERY_UNFINISHED &&
          r->second_armed_count == 1u && r->second_armed_run_id == RUN_SECOND &&
          r->second_armed_can_start == 0u;
    ok &= r->second_progress_result == M1_LC2_JOURNAL_APPEND_OK &&
          r->second_finish_result == M1_LC2_JOURNAL_APPEND_OK &&
          r->second_finished_status == M1_LC2_RECOVERY_NEEDS_COLLECTION &&
          r->second_finished_count == 3u &&
          r->second_finished_tail == M1_LC2_JOURNAL_TAIL_CLEAR &&
          r->second_finished_can_start == 0u;
    ok &= r->truncated_status == M1_LC2_RECOVERY_NEEDS_COLLECTION &&
          r->truncated_count == 3u &&
          r->truncated_tail == M1_LC2_JOURNAL_TAIL_INCOMPLETE &&
          r->truncated_run_id == RUN_SECOND &&
          r->truncated_can_start == 0u &&
          r->truncated_last_stage == M1_LC2_STAGE_REPORT &&
          r->truncated_last_flags == M1_LC2_JOURNAL_FLAG_FINISHED &&
          r->truncated_failure_stage == FAIL_STAGE_SENTINEL &&
          r->truncated_failure_detail0 == FAIL_DETAIL0_SENTINEL;
    ok &= r->truncated_mark_result == M1_LC2_JOURNAL_APPEND_TAIL_INCOMPLETE &&
          r->truncated_mark_identical == 1u &&
          r->truncated_mark_status == M1_LC2_RECOVERY_NEEDS_COLLECTION &&
          r->truncated_mark_count == 3u;
    ok &= r->blocked_after_trunc_result == M1_LC2_RECOVERY_BEGIN_PRIOR_STATE &&
          r->blocked_after_trunc_identical == 1u &&
          r->blocked_after_trunc_status == M1_LC2_RECOVERY_NEEDS_COLLECTION &&
          r->blocked_after_trunc_count == 3u;
    ok &= r->null_inspect_result == M1_LC2_RECOVERY_INVALID_ARGUMENT &&
          r->null_can_start == 0u;

    r->checks_passed = ok;
    r->task_result = ok ? PASS_MARK : 1u;
    return r->task_result;
}

static void finish(U *arg)
{
    volatile struct report *r = &RAM->log;
    volatile struct area *a = RAM;
    U id = *arg;
    if (id != r->task || !id || id > 500 ||
        r->magic != REPORT_MAGIC ||
        (r->task_result != PASS_MARK && r->task_result != 1u))
        return;
    U tcb = 0xc15bc2b0u + 0x74u * id;
    for (U i = 0; i < 30 && (*(volatile const uint8_t *)(uintptr_t)(tcb + 0x23u)) != 8; ++i)
        if (WAIT(1)) return;
    if (*(volatile const uint8_t *)(uintptr_t)(tcb + 0x23u) != 8) return;
    for (U i = 0; i < 8; ++i)
        if (a->low[i] != GUARD || a->high[i] != GUARD) return;
    r->deleted = DELETE(id) == 0;
    /* Saved, task and report checksum include the same bytes that are written. */
    r->saved = 1;
    U sum = 0;
    U count = sizeof(*r) / sizeof(U);
    for (U i = 0; i < count - 1u; ++i) sum += ((volatile U *)r)[i];
    r->checksum = 0u - sum;
    if (((U (*)(const char *, const void *, U))0x290d0)(
            "\\YILOG\\YLLC2J.BIN", (const void *)r, sizeof(*r)) != 1)
        r->saved = 0;
    BEEP(r->saved && r->deleted && r->checks_passed == 1u ? 2 : 4);
}

U main(void)
{
    volatile struct report *r = &RAM->log;
    U result = probe_task();
    r->task_result = result;
    U id = r->task;
    if (POST(finish, &id, sizeof(id))) {
        BEEP(4);
        ((void (*)(void))0x32a0)();
    }
    ((void (*)(void))0x32a0)(); /* ext_tsk: let the posted file worker run. */
    for (;;) WAIT(100);
}

U yl_entry(U cpsr)
{
    volatile struct area *a = RAM;
    volatile struct report *r = &a->log;
    if ((cpsr & 0x3fu) != 0x13u || r->magic) return 0;
    r->magic = REPORT_MAGIC;
    r->version = 1u;
    for (U i = 0; i < 8u; ++i) a->low[i] = a->high[i] = GUARD;
    U params[8] = {0, 0x21, (U)main, 0x13, STACK_BYTES, 0, 0, (U)a->stack};
    int id = ((int (*)(U *))0x2eac)(params);
    if (id <= 0 || id > 500) return 0;
    r->task = (U)id;
    if (((int (*)(U, U))0x312c)((U)id, 0)) {
        DELETE((U)id);
        r->deleted = 1;
        return 0;
    }
    return 1;
}
