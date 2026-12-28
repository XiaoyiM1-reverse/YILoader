#include "lab2c_handoff.h"
#include "bsp/m1_dma.h"
#include "bsp/m1_mmio.h"
#include "bsp/m1_sd_config.h"
#include "bsp/sdhci.h"

#define HOST ((void *)M1_SD_BASE)
#define GET(reg) m1_mmio_read32(HOST, (reg))
#define PUT(reg, value) m1_mmio_write32(HOST, (reg), (value))

enum { POLLS = 100000, CLAIMS = M1_SD_EXCLUSIVE | M1_SD_DMA_STOPPED |
                                M1_SD_DEVICE_MAPPING | M1_SD_IDENT_BUS,
       DAT0_HIGH = 1u << 20, SYS_WINDOW = 3u };

static uint32_t system_state(void)
{
    return m1_mmio_read32((void *)M1_SD_SYS_REG, 0);
}

/* 3.2-f2 SD window enable (0x2348e4–0x234910). Caller already owns
   the system gate; closed is not evidence of ownership or idle DMA. */
static uint32_t open_window(struct lc_handoff *h)
{
    volatile void *reg = (volatile void *)M1_SD_SYS_REG;
    uint32_t sys = system_state();
    if (sys == UINT32_MAX || (sys & SYS_WINDOW) == SYS_WINDOW) return sys;
    if (sys & SYS_WINDOW) return UINT32_MAX;
    h->hardware_touched = 1;
    __asm__ volatile("" ::: "memory");
    m1_mmio_write32(reg, 0, sys | 2u);
    if (system_state() != (sys | 2u)) return UINT32_MAX;
    m1_mmio_write32(reg, 0, sys | SYS_WINDOW);
    return system_state() == (sys | SYS_WINDOW) ? sys | SYS_WINDOW : UINT32_MAX;
}

/* SDHCI timeout clock is expressed in kHz or MHz; use a one-second
   data timeout, matching the firmware's exponent selection. */
static uint32_t timeout_code(uint32_t caps, uint32_t source_hz)
{
    uint32_t khz = caps & SDH_TIMEOUT_CAP;
    if (!khz) khz = source_hz == 50000000u ? 25000u : 12000u;
    else if (caps & 0x80u) khz *= 1000u;
    uint32_t code = 0;
    while (code < 14u && (8192u << code) < khz * 1000u) ++code;
    return code;
}

static uint32_t configure(struct lc_handoff *h, struct lc_observation *o)
{
    const uint32_t sys = open_window(h);
    o->status = sys;
    if (sys == UINT32_MAX || (sys & SYS_WINDOW) != SYS_WINDOW) return M1_SD_CLOCK;
    /* Keep the existing board pin routing and source; compute the host divisor. */
    uint32_t caps = GET(SDH_CAPS);
    uint32_t source = m1_mmio_read32((void *)M1_SD_SOURCE_REG, 0);
    uint32_t hz = m1_sd_source_hz(caps, source);
    uint32_t divisor = hz == 24000000u ? 32u : hz == 50000000u ? 128u : 0u;
    if (!(caps & SDH_CAP_33) || !divisor)
        return M1_SD_RATE;
    uint32_t present = GET(SDH_PRESENT);
    uint32_t dma = m1_mmio_read32((void *)M1_SD_DMA_BASE, M1_DMA_STATUS);
    if (!m1_dma1_available(dma)) return M1_SD_DMA_WAIT;
    if ((present & SDH_CARD_STABLE) != SDH_CARD_STABLE) return M1_SD_NO_CARD;
    /* A clear host-inhibit bit does not mean the card has released busy. */
    if ((present & SDH_BUSY) || !(present & DAT0_HIGH)) return M1_SD_BUSY;
    uint32_t status = GET(SDH_STATUS);
    if (system_state() != sys) return M1_SD_CLOCK;
    if (status) return M1_SD_PENDING;

    h->hardware_touched = 1;
    __asm__ volatile("" ::: "memory");
    PUT(SDH_SIGNAL, 0);
    PUT(SDH_CLOCK, SDH_RESET_ALL);
    while ((o->status = GET(SDH_CLOCK)) & SDH_RESET) {
        if (++o->samples == POLLS) return M1_SD_RESET_WAIT;
    }
    uint32_t clock = (divisor << SDH_DIV_SHIFT) |
        (timeout_code(caps, hz) << SDH_TIMEOUT_SHIFT) | SDH_INTERNAL;
    PUT(SDH_CLOCK, clock);
    while (((o->status = GET(SDH_CLOCK)) & (SDH_RESET | SDH_INTERNAL | SDH_LOCK))
           != (SDH_INTERNAL | SDH_LOCK)) {
        if (++o->samples == POLLS) return M1_SD_CLOCK;
    }
    if (GET(SDH_HOST2) & SDH_NON_IDENT2) return M1_SD_BUS;
    PUT(SDH_HOST, SDH_POWER_33);
    uint32_t rc = h->platform->settle_power();
    if (rc) return rc;
    if ((GET(SDH_HOST) & (SDH_POWER_MASK | SDH_NON_IDENT)) != SDH_POWER_33)
        return M1_SD_BUS;
    PUT(SDH_ENABLE, M1_SD_REQUIRED_EVENTS | 0x10u); /* Buffer Write Ready */
    PUT(SDH_CLOCK, clock | 4u);
    o->response = GET(SDH_ENABLE);
    o->status = GET(SDH_CLOCK);
    if (system_state() != sys) return M1_SD_CLOCK;
    h->source_hz = hz;
    return (o->response & (M1_SD_REQUIRED_EVENTS | 0x10u)) ==
            (M1_SD_REQUIRED_EVENTS | 0x10u) ? 0u : M1_SD_MASKED;
}

uint32_t lc_handoff_step(void *ctx, uint32_t stage, struct lc_observation *o)
{
    struct lc_handoff *h = ctx;
    if (!h || !h->platform || !o || stage < LC_FENCE || stage > LC_CONFIGURE ||
        h->completed != stage - 1u) return LC_NOT_PROVEN;
    const struct lc_platform *p = h->platform;
    if (!p->fence || !p->drain || !p->isolate || !p->settle_power) return LC_NOT_PROVEN;
    h->completed = UINT32_MAX; /* Any partially completed step is terminal. */
    uint32_t rc = stage == LC_FENCE ? p->fence() : stage == LC_DRAIN ? p->drain() :
                  stage == LC_ISOLATE ? p->isolate() : configure(h, o);
    if (!rc) {
        h->completed = stage;
        o->proof = 1u << (stage - 1);
    }
    return rc;
}

uint32_t lc_handoff_prepare(void *ctx, struct sd_io *io, struct m1_sd_diag *diag)
{
    struct lc_handoff *h = ctx;
    if (!io) return LC_BAD_INPUT;
    io->ctx = 0;
    io->read = 0;
    io->write = 0;
    if (!h || h->completed != LC_CONFIGURE) return LC_NOT_PROVEN;
    uint32_t sys = system_state();
    if (sys == UINT32_MAX || (sys & SYS_WINDOW) != SYS_WINDOW) return M1_SD_CLOCK;
    struct sd_io prepared;
    uint32_t rc = m1_sd_prepare(&prepared, CLAIMS, h->source_hz, POLLS, diag);
    if (system_state() != sys) return M1_SD_CLOCK;
    if (!rc) *io = prepared;
    return rc;
}
