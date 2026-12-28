#include "lab2c_handoff.h"
#include "lab2c_f2_timer.h"
#include "lab2c_diag.h"
#include "bsp/m1_dma.h"
#include "bsp/m1_sd_config.h"
#include "bsp/sdhci.h"

#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define PCM(off) REG(0x30150000u+(off))
#define CODEC(reg) REG(0x30151000u+4u*(reg))

enum { WAIT_ROUNDS=50, WAIT_MS=10 };
static uint32_t sample(uint32_t *window, uint32_t *raw)
{
    uint32_t sys=REG(M1_SD_SYS_REG);
    *window=sys;
    *raw=sys;
    if (sys==UINT32_MAX || (sys&3u)==1u || (sys&3u)==2u) return M1_SD_CLOCK;
    uint32_t dma=REG(M1_SD_DMA_BASE+M1_DMA_STATUS);
    *raw=dma;
    if (!m1_dma1_available(dma)) return M1_SD_DMA_WAIT;
    if ((sys&3u)==3u) {
        uint32_t present=REG(M1_SD_BASE+SDH_PRESENT);
        *raw=present;
        if ((present&SDH_CARD_STABLE)!=SDH_CARD_STABLE) return M1_SD_NO_CARD;
        if ((present&SDH_BUSY) || !(present&(1u<<20))) return M1_SD_BUSY;
        *raw=REG(M1_SD_BASE+SDH_STATUS);
        if (*raw) return M1_SD_PENDING;
    }
    *raw=REG(M1_SD_SYS_REG);
    if (*raw!=sys) return M1_SD_CLOCK;
    return 0;
}

static uint32_t irq_state[2] __attribute__((section(".yldata.lab2c"))) = {0};
#define IRQ_STATE ((volatile uint32_t *)((uintptr_t)&irq_state + 0x40000000u))

/* Wait with the scheduler running. For a successful recheck, preserve the
 * entry CPSR so a later failure can return only before SD state is changed. */
static uint32_t freeze(void)
{
    uint32_t saved, masked, rc=LC_NOT_PROVEN, raw=0;
    __asm__ volatile("mrs %0,cpsr" : "=r"(saved));
    if (saved&0xc0u) return LC_NOT_PROVEN;
    for (unsigned n=0;n<WAIT_ROUNDS;++n) {
        uint32_t before, after;
        rc=sample(&before,&raw);
        if (!rc) {
            __asm__ volatile("mrs %0,cpsr\n\torr %1,%0,#0xc0\n\tmsr cpsr_c,%1"
                             : "=&r"(saved), "=&r"(masked) :: "memory", "cc");
            rc=sample(&after,&raw);
            if (!rc && before==after) {
                IRQ_STATE[0]=saved;
                IRQ_STATE[1]=1;
                return 0;
            }
            __asm__ volatile("msr cpsr_c,%0" :: "r"(saved) : "memory", "cc");
            if (!rc) rc=M1_SD_CLOCK;
        }
        if (n+1u<WAIT_ROUNDS && ((int (*)(uint32_t))0x1967ec)(WAIT_MS)) break;
    }
    lc_diag(D_WAIT_IDLE,raw,rc);
    return rc;
}

static uint32_t idle(void) { uint32_t sys,raw; return sample(&sys,&raw); }
static uint32_t settle(void) { return lc_f2_wait_us(10000); }
static const struct lc_platform platform={freeze,idle,idle,settle};
static struct lc_handoff handoff __attribute__((section(".yldata.lab2c")))={.platform=&platform};
int lc_f2_return_to_oem(uint32_t stage)
{
    const volatile struct lc_handoff *h =
        (const volatile struct lc_handoff *)((uintptr_t)&handoff+0x40000000u);
    uint32_t current;
    __asm__ volatile("mrs %0,cpsr" : "=r"(current));
    if (stage < LC_FENCE || stage > LC_CONFIGURE || h->hardware_touched)
        return 0;
    if (IRQ_STATE[1]==0)
        return stage==LC_FENCE && (current&0xffu)==0x13u;
    uint32_t saved=IRQ_STATE[0];
    if (h->completed!=UINT32_MAX || IRQ_STATE[1]!=1 ||
        (saved&0xffu)!=0x13u || (current&0xffu)!=0xd3u)
        return 0;
    IRQ_STATE[1]=0;
    __asm__ volatile("msr cpsr_c,%0" :: "r"(saved) : "memory", "cc");
    return 1;
}
static uint32_t step(void *ctx,uint32_t stage,struct lc_observation *obs)
{
    return lc_handoff_step((void *)((uintptr_t)ctx+0x40000000u),stage,obs);
}
static uint32_t prepare(void *ctx,struct sd_io *io,struct m1_sd_diag *diag)
{
    return lc_handoff_prepare((void *)((uintptr_t)ctx+0x40000000u),io,diag);
}
const struct lc_backend lc_f2_backend={&handoff,step,prepare};

/* Original 1 kHz status tone, generated in our own uncached DMA buffer.
 * Only register-only OEM helpers are used; no sound task or storage call. */
static uint32_t tone[480] __attribute__((section(".yldata.lab2c"),aligned(32)))={0};
static void success_tone(void)
{
    if (REG(0xc15b19ac)!=1 || REG(0xc15b19a0)!=48000 || (PCM(0xc0)&1u)) return;
    uint32_t *buffer=(uint32_t *)((uintptr_t)tone+0x40000000u);
    for (unsigned i=0, phase=0;i<480;++i) {
        uint32_t sample=phase<24 ? 0x0900u : 0xf700u;
        buffer[i]=sample|(sample<<16);
        if (++phase==48) phase=0;
    }
    uint32_t zero=0;
    __asm__ volatile("mcr p15,0,%0,c7,c10,4" :: "r"(zero) : "memory");
    ((void (*)(uint32_t))0x400a74)(1);
    ((void (*)(uint32_t,uint32_t))0x400768)(2,0);
    ((void (*)(uint32_t))0x400ccc)(16);
    ((void (*)(uint32_t))0x400b60)(0); /* repeating buffer; stopped below */
    CODEC(0x2b)=1; CODEC(0x2c)=1;
    CODEC(0x28)=1; CODEC(0x29)=0; CODEC(0x2a)=1; CODEC(0x31)=0;
    CODEC(0x2d)=0; CODEC(0x2e)=0; CODEC(0x2f)=0x7f; CODEC(0x30)=0x7f;
    CODEC(0x42)=0; CODEC(0x43)=0; CODEC(0x44)=0x39; CODEC(0x3d)=1;
    PCM(0x28)&=~1u;
    PCM(0x4c)=(uintptr_t)buffer>>2;
    PCM(0x50)=((uintptr_t)buffer+sizeof tone)>>2;
    PCM(0x54)=sizeof tone>>2;
    if (!lc_f2_wait_us(2000)) {
        PCM(0x124)|=1u;
        PCM(0x40)=1;
        PCM(0x20)&=~0x10u;
        REG(0x3000080c)|=0xa0u;
        CODEC(0x2b)=0; CODEC(0x2c)=0;
        for (unsigned i=0;i<20;++i) if (lc_f2_wait_us(10000)) break;
    }
    CODEC(0x2b)=1; CODEC(0x2c)=1;
    PCM(0x20)|=0x10u;
    PCM(0x40)=0;
}

void __attribute__((noreturn)) lc_f2_finish(uint32_t result,const struct lc_report *report)
{
    (void)report;
    lc_diag(D_FINISH,0,result);
    if (!result) {
        success_tone();
        lc_diag(D_TONE_DONE,0,0);
    }
    for (;;) {
        uint32_t zero=0;
        __asm__ volatile("mcr p15,0,%0,c7,c0,4" :: "r"(zero) : "memory");
    }
}
