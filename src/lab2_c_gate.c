/*
 * Lab2-C fail-closed owner-gate firmware for 3.2-f2.
 *
 * The checked-in build deliberately has no board owner implementation and
 * refuses acquisition before any SDHCI callback can run. It validates task,
 * reporting and the protocol probe's refusal path only. It cannot read a card.
 */
#include <stdint.h>
#include "bsp/sd_probe.h"

typedef uint32_t U;
enum { STACK_BYTES = 4096, MAGIC = 0x3043474cu };
#define GUARD 0x2c5afe31u
#define NOW ((U (*)(void))0x191bf0)
#define WAIT ((int (*)(U))0x1967ec)
#define POST ((int (*)(void (*)(U *), const U *, U))0x26c8c)
#define BEEP ((void (*)(U))0x14ebb4)
#define DELETE ((int (*)(U))0x3048)

struct report {
    U magic, version, start_ms, elapsed_ms, task, result, recovery;
    U transport, first_diff, differences, acquire_calls, read_calls, write_calls;
    U task_result;
    U deleted, saved, checksum;
};

struct area {
    U low[8];
    U stack[STACK_BYTES / sizeof(U)];
    U high[8];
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

static U probe_task(void)
{
    volatile struct report *r = &RAM->log;
    struct sd_probe_bus bus;
    uint8_t reference[512] = {0};
    bus.state = SD_PROBE_IDLE;
    bus.io.ctx = (void *)r;
    bus.io.read = no_device_read;
    bus.io.write = no_device_write;
    bus.acquire = deny_acquire;
    bus.restore = restore_unused;

    U start = NOW();
    struct sd_probe_report result = sd_probe_sector(&bus, 1, 0, reference, 17, 4);
    r->start_ms = start;
    r->elapsed_ms = NOW() - start;
    r->result = (U)result.result;
    r->recovery = (U)result.recovery;
    r->transport = (U)result.transport;
    r->first_diff = result.first_diff;
    r->differences = result.differences;
    return result.result == SD_PROBE_DENIED &&
           result.recovery == SD_NOT_ACQUIRED &&
           result.transport == SD_INVALID &&
           r->acquire_calls == 1 && !r->read_calls && !r->write_calls &&
           bus.state == SD_PROBE_IDLE ? 0x3243474cu : 1u;
}

static void finish(U *arg)
{
    volatile struct report *r = &RAM->log;
    volatile struct area *a = RAM;
    U id = *arg;
    if (id != r->task || !id || id > 500 || r->task_result != 0x3243474cu) return;
    U tcb = 0xc15bc2b0u + 0x74u * id;
    for (U i = 0; i < 30 && (*(volatile const uint8_t *)(uintptr_t)(tcb + 0x23u)) != 8; ++i)
        if (WAIT(1)) return;
    if (*(volatile const uint8_t *)(uintptr_t)(tcb + 0x23u) != 8) return;
    for (U i = 0; i < 8; ++i)
        if (a->low[i] != GUARD || a->high[i] != GUARD) return;
    r->deleted = DELETE(id) == 0;
    U sum = 0;
    for (U i = 0; i < sizeof(*r) / sizeof(U) - 1; ++i) sum += ((volatile U *)r)[i];
    r->checksum = 0u - sum;
    r->saved = ((U (*)(const char *, const void *, U))0x290d0)(
        "\\YILOG\\YLCGATE.BIN", (const void *)r, sizeof(*r)) == 1;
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
    r->magic = MAGIC;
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
