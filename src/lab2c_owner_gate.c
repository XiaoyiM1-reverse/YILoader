/*
 * Lab2-C SDK-owned admission gate for 3.2-f2.
 *
 * This image runs the public m1_sd_owner API through the harmless module task.
 * It checks that the SDK object, rather than a caller-supplied callback, holds
 * the admission state.  This build deliberately denies every acquisition: a
 * successful report proves the deny path and untouched evidence only.  It is
 * not a Lab2-C SD read and cannot be promoted to one without a verified M1
 * handoff/restore backend.
 */
#include <stdint.h>
#include "bsp/m1_sd_owner.h"

typedef uint32_t U;
enum {
    STACK_BYTES = 4096,
    REPORT_MAGIC = 0x324f4759u, /* "YGO2" in memory */
    PASS_MARK = 0x32504759u,    /* "YGP2" in memory */
    REPORT_COUNT = 53,
    OWNER_CLAIMS = M1_SD_EXCLUSIVE | M1_SD_DMA_STOPPED |
                   M1_SD_IDENT_BUS | M1_SD_DEVICE_MAPPING
};
#define GUARD 0x2c5afe31u
#define NOW ((U (*)(void))0x191bf0)
#define WAIT ((int (*)(U))0x1967ec)
#define POST ((int (*)(void (*)(U *), const U *, U))0x26c8c)
#define BEEP ((void (*)(U))0x14ebb4)
#define DELETE ((int (*)(U))0x3048)

struct report {
    U magic, version, start_ms, elapsed_ms, task;
    U init_ok, init_state, init_reason;
    U init_attempts, init_refusals, init_restore_calls;
    U invalid_init, invalid_init_state;
    U overlap_result, overlap_recovery, overlap_transport;
    U overlap_state, overlap_attempts, overlap_refusals, overlap_restore_calls;
    U overlap_canary_ok;
    U invalid_args_result, invalid_args_recovery, invalid_args_transport;
    U invalid_args_events, invalid_args_attempts, invalid_args_refusals;
    U denied_result, denied_recovery, denied_transport;
    U denied_first_diff, denied_differences;
    U denied_events, denied_dropped, denied_reference_ok, denied_sector_zero;
    U denied_passed;
    U second_result, second_recovery, second_transport, second_events;
    U second_reference_ok, second_sector_zero, second_passed;
    U final_state, final_reason;
    U final_attempts, final_refusals, final_restore_calls;
    U task_result, deleted, saved, checksum;
};

_Static_assert(sizeof(struct report) == REPORT_COUNT * sizeof(U),
               "report field count must match REPORT_COUNT");
_Static_assert(sizeof(struct m1_sd_owner) == 100,
               "owner gate layout assumes the documented ARM ABI");

struct area {
    U low[8];
    U stack[STACK_BYTES / sizeof(U)];
    U high[8];
    struct sd_probe_evidence evidence;
    struct m1_sd_owner owner;
    struct report log;
};

void *memset(void *dst, int value, unsigned long count)
{
    uint8_t *out = dst;
    while (count--) *out++ = (uint8_t)value;
    return dst;
}

static struct area slot __attribute__((section(".yldata.lab2c_owner"), aligned(32), used)) = {0};
#define RAM ((volatile struct area *)((uintptr_t)&slot + 0x40000000u))

static U reference_matches(const volatile struct sd_probe_evidence *ev,
                           const uint8_t *reference)
{
    for (U i = 0; i < 512; ++i)
        if (ev->reference[i] != reference[i]) return 0;
    return 1;
}

static U sector_is_zero(const volatile struct sd_probe_evidence *ev)
{
    for (U i = 0; i < 512; ++i)
        if (ev->sector[i]) return 0;
    return 1;
}

static U probe_task(void)
{
    volatile struct area *a = RAM;
    volatile struct report *r = &a->log;
    volatile struct sd_probe_evidence *ev = &a->evidence;
    struct m1_sd_owner bad_owner;
    uint8_t reference[512];
    for (U i = 0; i < 512; ++i) reference[i] = (uint8_t)(i * 73u + 0x31u);

    U start = NOW();
    U ok = 1;

    int rc = m1_sd_owner_init((struct m1_sd_owner *)&a->owner, OWNER_CLAIMS,
                              24000000u, 8u);
    r->init_ok = rc == 0;
    r->init_state = (U)a->owner.state;
    r->init_reason = (U)a->owner.reason;
    r->init_attempts = a->owner.acquire_attempts;
    r->init_refusals = a->owner.refusals;
    r->init_restore_calls = a->owner.unexpected_restore_calls;
    ok &= r->init_ok == 1 && r->init_state == M1_SD_OWNER_BLOCKED &&
          r->init_reason == M1_SD_OWNER_REASON_NONE &&
          r->init_attempts == 0 && r->init_refusals == 0 &&
          r->init_restore_calls == 0;

    int bad = m1_sd_owner_init(&bad_owner, M1_SD_EXCLUSIVE, 24000000u, 8u);
    r->invalid_init = (U)bad;
    r->invalid_init_state = (U)bad_owner.state;
    ok &= bad == -1 && r->invalid_init_state == M1_SD_OWNER_INVALID;

    /* Evidence overlapping any byte of the owner object is rejected before
       touching either object.  This is also checked by host tests. */
    a->owner.unexpected_restore_calls = 0x5a5a5a5au;
    struct sd_probe_report alias = m1_sd_owner_probe_evidence(
        (struct m1_sd_owner *)&a->owner, 2, 1, reference, 17, 4,
        (struct sd_probe_evidence *)&a->owner);
    r->overlap_result = (U)alias.result;
    r->overlap_recovery = (U)alias.recovery;
    r->overlap_transport = (U)alias.transport;
    r->overlap_state = (U)a->owner.state;
    r->overlap_attempts = a->owner.acquire_attempts;
    r->overlap_refusals = a->owner.refusals;
    r->overlap_restore_calls = a->owner.unexpected_restore_calls;
    r->overlap_canary_ok = a->owner.unexpected_restore_calls == 0x5a5a5a5au;
    a->owner.unexpected_restore_calls = 0;
    ok &= r->overlap_result == SD_PROBE_INVALID &&
          r->overlap_recovery == SD_NOT_ACQUIRED &&
          r->overlap_transport == SD_INVALID &&
          r->overlap_state == M1_SD_OWNER_BLOCKED &&
          r->overlap_attempts == 0 && r->overlap_refusals == 0 &&
          r->overlap_canary_ok == 1;

    struct sd_probe_report args = m1_sd_owner_probe_evidence(
        (struct m1_sd_owner *)&a->owner, 2, 2, reference, 17, 4,
        (struct sd_probe_evidence *)ev);
    r->invalid_args_result = (U)args.result;
    r->invalid_args_recovery = (U)args.recovery;
    r->invalid_args_transport = (U)args.transport;
    r->invalid_args_events = ev->event_count;
    r->invalid_args_attempts = a->owner.acquire_attempts;
    r->invalid_args_refusals = a->owner.refusals;
    ok &= r->invalid_args_result == SD_PROBE_INVALID &&
          r->invalid_args_recovery == SD_NOT_ACQUIRED &&
          r->invalid_args_transport == SD_INVALID &&
          r->invalid_args_events == 0 &&
          r->invalid_args_attempts == 0 && r->invalid_args_refusals == 0;

    struct sd_probe_report denied = m1_sd_owner_probe_evidence(
        (struct m1_sd_owner *)&a->owner, 2, 1, reference, 17, 4,
        (struct sd_probe_evidence *)ev);
    r->denied_result = (U)denied.result;
    r->denied_recovery = (U)denied.recovery;
    r->denied_transport = (U)denied.transport;
    r->denied_first_diff = denied.first_diff;
    r->denied_differences = denied.differences;
    r->denied_events = ev->event_count;
    r->denied_dropped = ev->events_dropped;
    r->denied_reference_ok = reference_matches(ev, reference);
    r->denied_sector_zero = sector_is_zero(ev);
    r->denied_passed = (U)sd_probe_passed(&denied);
    ok &= r->denied_result == SD_PROBE_DENIED &&
          r->denied_recovery == SD_NOT_ACQUIRED &&
          r->denied_transport == SD_INVALID &&
          r->denied_first_diff == 512 && r->denied_differences == 0 &&
          r->denied_events == 0 && r->denied_dropped == 0 &&
          r->denied_reference_ok == 1 && r->denied_sector_zero == 1 &&
          r->denied_passed == 0 && a->owner.acquire_attempts == 1 &&
          a->owner.refusals == 1 && a->owner.unexpected_restore_calls == 0 &&
          a->owner.state == M1_SD_OWNER_BLOCKED &&
          a->owner.reason == M1_SD_OWNER_REASON_M1_HANDOFF_UNPROVEN;

    /* A second call remains refused; a refusal never arms ownership. */
    struct sd_probe_report again = m1_sd_owner_probe_evidence(
        (struct m1_sd_owner *)&a->owner, 2, 1, reference, 17, 4,
        (struct sd_probe_evidence *)ev);
    r->second_result = (U)again.result;
    r->second_recovery = (U)again.recovery;
    r->second_transport = (U)again.transport;
    r->second_events = ev->event_count;
    r->second_reference_ok = reference_matches(ev, reference);
    r->second_sector_zero = sector_is_zero(ev);
    r->second_passed = (U)sd_probe_passed(&again);
    r->final_state = (U)a->owner.state;
    r->final_reason = (U)a->owner.reason;
    r->final_attempts = a->owner.acquire_attempts;
    r->final_refusals = a->owner.refusals;
    r->final_restore_calls = a->owner.unexpected_restore_calls;
    ok &= r->second_result == SD_PROBE_DENIED &&
          r->second_recovery == SD_NOT_ACQUIRED &&
          r->second_transport == SD_INVALID &&
          r->second_events == 0 && r->second_reference_ok == 1 &&
          r->second_sector_zero == 1 && r->second_passed == 0 &&
          r->final_state == M1_SD_OWNER_BLOCKED &&
          r->final_reason == M1_SD_OWNER_REASON_M1_HANDOFF_UNPROVEN &&
          r->final_attempts == 2 && r->final_refusals == 2 &&
          r->final_restore_calls == 0;

    r->start_ms = start;
    r->elapsed_ms = NOW() - start;
    r->task_result = ok ? PASS_MARK : 1u;
    return r->task_result;
}

static void finish(U *arg)
{
    volatile struct report *r = &RAM->log;
    volatile struct area *a = RAM;
    U id = *arg;
    if (id != r->task || !id || id > 500 ||
        r->magic != REPORT_MAGIC || r->task_result != PASS_MARK) return;
    U tcb = 0xc15bc2b0u + 0x74u * id;
    for (U i = 0; i < 30 && (*(volatile const uint8_t *)(uintptr_t)(tcb + 0x23u)) != 8; ++i)
        if (WAIT(1)) return;
    if (*(volatile const uint8_t *)(uintptr_t)(tcb + 0x23u) != 8) return;
    for (U i = 0; i < 8; ++i)
        if (a->low[i] != GUARD || a->high[i] != GUARD) return;
    r->deleted = DELETE(id) == 0;
    /* The saved flag is part of the report and checksum.  Claim success
       before the copy; whole_file reads the caller's buffer synchronously. */
    r->saved = 1;
    U sum = 0;
    for (U i = 0; i < REPORT_COUNT - 1; ++i) sum += ((volatile U *)r)[i];
    r->checksum = 0u - sum;
    if (((U (*)(const char *, const void *, U))0x290d0)(
            "\\YILOG\\YLOWGATE.BIN", (const void *)r, sizeof(*r)) != 1)
        r->saved = 0;
    BEEP(r->saved && r->deleted ? 2 : 4);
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
    r->version = 1;
    for (U i = 0; i < 8; ++i) a->low[i] = a->high[i] = GUARD;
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
