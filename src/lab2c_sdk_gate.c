/*
 * Lab2-C SDK evidence-gate firmware for 3.2-f2.
 *
 * This image exercises the new SDK evidence API through the existing harmless
 * module task.  It does not have an M1 owner backend: acquisition is explicitly
 * denied before any SDHCI callback.  Its only target-side claims are API
 * integration, fail-closed behaviour, report saving, and evidence copying.
 * It cannot read a card and is not a Lab2-C pass.
 */
#include <stdint.h>
#include "bsp/sd_probe.h"

typedef uint32_t U;
enum {
    STACK_BYTES = 4096,
    REPORT_MAGIC = 0x32434753u, /* SGC2 */
    PASS_MARK = 0x32534753u,    /* SGS2 */
    REPORT_COUNT = 34
};
#define GUARD 0x2c5afe31u
#define NOW ((U (*)(void))0x191bf0)
#define WAIT ((int (*)(U))0x1967ec)
#define POST ((int (*)(void (*)(U *), const U *, U))0x26c8c)
#define BEEP ((void (*)(U))0x14ebb4)
#define DELETE ((int (*)(U))0x3048)

struct report {
    U magic, version, start_ms, elapsed_ms, task;
    U result, recovery, transport, first_diff, differences;
    U invalid_result, invalid_transport, invalid_events;
    U invalid_acquire_calls, invalid_read_calls, invalid_write_calls;
    U invalid_reference_ok, invalid_sector_zero;
    U alias_result, alias_events, alias_acquire_calls, alias_canary_ok;
    U acquire_calls, read_calls, write_calls;
    U evidence_events, evidence_dropped;
    U evidence_reference_ok, evidence_sector_zero, passed;
    U task_result, deleted, saved, checksum;
};

struct area {
    U low[8];
    U stack[STACK_BYTES / sizeof(U)];
    U high[8];
    struct sd_probe_evidence evidence;
    struct report log;
};

void *memset(void *dst, int value, unsigned long count)
{
    uint8_t *out = dst;
    while (count--) *out++ = (uint8_t)value;
    return dst;
}

static struct area slot __attribute__((section(".yldata.lab2c"), aligned(32), used)) = {0};
#define RAM ((volatile struct area *)((uintptr_t)&slot + 0x40000000u))

static int deny_acquire(void *ctx)
{
    volatile struct report *r = ctx;
    r->acquire_calls++;
    return 1; /* Explicitly denied. No hardware ownership is claimed. */
}

static int restore_unused(void *ctx)
{
    (void)ctx;
    return 0;
}

static uint32_t no_device_read(void *ctx, uint32_t offset)
{
    volatile struct report *r = ctx;
    (void)offset;
    r->read_calls++;
    return UINT32_MAX;
}

static void no_device_write(void *ctx, uint32_t offset, uint32_t value)
{
    volatile struct report *r = ctx;
    (void)offset;
    (void)value;
    r->write_calls++;
}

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
    volatile struct report *r = &RAM->log;
    volatile struct sd_probe_evidence *ev = &RAM->evidence;
    uint8_t reference[512];
    for (U i = 0; i < 512; ++i) reference[i] = (uint8_t)(i * 73u + 0x31u);

    struct sd_probe_bus bus;
    bus.state = SD_PROBE_IDLE;
    bus.io.ctx = (void *)r;
    bus.io.read = no_device_read;
    bus.io.write = no_device_write;
    bus.acquire = deny_acquire;
    bus.restore = restore_unused;

    U start = NOW();
    U ok = 1;

    /* Invalid range: initializes evidence, does not call the bus. */
    struct sd_probe_report bad = sd_probe_sector_evidence(
        &bus, 2, 2, reference, 17, 4, (struct sd_probe_evidence *)ev);
    r->invalid_result = (U)bad.result;
    r->invalid_transport = (U)bad.transport;
    r->invalid_events = ev->event_count;
    r->invalid_acquire_calls = r->acquire_calls;
    r->invalid_read_calls = r->read_calls;
    r->invalid_write_calls = r->write_calls;
    r->invalid_reference_ok = reference_matches(ev, reference);
    r->invalid_sector_zero = sector_is_zero(ev);
    ok &= r->invalid_result == SD_PROBE_INVALID &&
          r->invalid_transport == SD_INVALID &&
          r->invalid_events == 0 && r->invalid_acquire_calls == 0 &&
          r->invalid_read_calls == 0 && r->invalid_write_calls == 0 &&
          r->invalid_reference_ok && r->invalid_sector_zero;

    /* A reference pointer inside evidence is rejected before erasing it. */
    ev->events[0].kind = 0x5a5a5a5au;
    struct sd_probe_report alias = sd_probe_sector_evidence(
        &bus, 2, 1, (const uint8_t *)ev->reference, 17, 4,
        (struct sd_probe_evidence *)ev);
    r->alias_result = (U)alias.result;
    r->alias_events = ev->event_count;
    r->alias_acquire_calls = r->acquire_calls;
    r->alias_canary_ok = ev->events[0].kind == 0x5a5a5a5au;
    ok &= r->alias_result == SD_PROBE_INVALID && r->alias_events == 0 &&
          r->alias_acquire_calls == 0 && r->alias_canary_ok;

    /* Valid arguments, explicit denial: evidence exists, but zero events and
       no raw bytes were received.  acquire_calls is the only proof offered. */
    struct sd_probe_report result = sd_probe_sector_evidence(
        &bus, 2, 1, reference, 17, 4, (struct sd_probe_evidence *)ev);
    r->elapsed_ms = NOW() - start;
    r->result = (U)result.result;
    r->recovery = (U)result.recovery;
    r->transport = (U)result.transport;
    r->first_diff = result.first_diff;
    r->differences = result.differences;
    r->evidence_events = ev->event_count;
    r->evidence_dropped = ev->events_dropped;
    r->evidence_reference_ok = reference_matches(ev, reference);
    r->evidence_sector_zero = sector_is_zero(ev);
    r->passed = (U)sd_probe_passed(&result);
    ok &= r->result == SD_PROBE_DENIED &&
          r->recovery == SD_NOT_ACQUIRED &&
          r->transport == SD_INVALID && r->first_diff == 512 &&
          r->differences == 0 && r->acquire_calls == 1 &&
          r->read_calls == 0 && r->write_calls == 0 &&
          r->evidence_events == 0 && r->evidence_dropped == 0 &&
          r->evidence_reference_ok && r->evidence_sector_zero &&
          r->passed == 0 && bus.state == SD_PROBE_IDLE;
    r->start_ms = start;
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
    /* Include saved in the on-card report and its checksum.  whole_file
       copies the caller buffer before it returns to the assignment. */
    r->saved = 1;
    U sum = 0;
    for (U i = 0; i < REPORT_COUNT - 1; ++i) sum += ((volatile U *)r)[i];
    r->checksum = 0u - sum;
    if (((U (*)(const char *, const void *, U))0x290d0)(
            "\\YILOG\\YLCSGATE.BIN", (const void *)r, sizeof(*r)) != 1)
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
