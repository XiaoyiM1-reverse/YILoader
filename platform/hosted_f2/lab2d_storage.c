/* 3.2-f2 hosted task. The OEM owns the card. No reset, DMA, or global IRQ mask.
 * Each batch independently checks out and restores the RW5 window. */
#include "bsp/blockdev.h"
#include "bsp/sdhci.h"
#include "bsp/m1_sd_config.h"
#include "bsp/m1_dma.h"
#include "bsp/m1_sd_pio.h"
#include "../../transport/sd/loader.h"

#if defined(D_WRITE) || !BETTERM1_FATFS_READONLY
#error Hosted f2 requires read-only storage
#endif
#ifndef YL_SD_SNAPSHOT
_Static_assert(LC_RUN_TAG == 0x50314101u, "P1-A tag");
#endif
#define R(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define H(o) R(M1_SD_BASE+(o))
#define SYS R(M1_SD_SYS_REG)
#define TIMER R(0x22810054u)
#define CONTROL R(0x22810050u)
#define KEY R(0xc09d929cu)
#define CAP R(0xc1594cb8u)
#define ID R(0xc1594cd0u)
#define CALL0(a) ((int (*)(void))(a))()
#define TAKE ((int (*)(uint32_t,uint32_t,uint32_t))0x198eccu)
#define GIVE ((int (*)(uint32_t,uint32_t))0x198d44u)
#define POST ((int (*)(void (*)(uint32_t *),const uint32_t *,uint32_t))0x26c8cu)
#define SAVE ((uint32_t (*)(const char *,const void *,uint32_t))0x290d0u)

enum { PERIOD=12000000u, LIMIT=1200000u, POLLS=280000u, OWN=0x007f8033u, BATCH=4 };
enum { E_LOCK=0x102,E_DISPATCH,E_STATE,E_GATE,E_HOST,E_CLOCK,E_CARD,E_BIND,E_DIRTY,
       E_COMPARE,E_RESTORE,E_RELEASE,E_RANGE,E_TIMEOUT };
struct arena {
    uint32_t stack[2048], report[128];
    volatile uint32_t started;
};
static struct arena state __attribute__((section(".yldata.lab2d"),aligned(32)))={0};
#define A ((struct arena *)((uintptr_t)&state+0x40000000u))
extern const char __image_end[];
struct port { uint32_t sys, start, control, expired; };
static uint32_t elapsed(uint32_t start,uint32_t now)
{ return now>=start ? now-start : PERIOD-start+now; }
static int expired(struct port *p)
{
    uint32_t t=TIMER;
    if (t>=PERIOD || elapsed(p->start,t)>=LIMIT || SYS!=p->sys || CONTROL!=p->control)
        p->expired=1;
    return p->expired;
}
static uint32_t io_read(void *ctx,uint32_t off)
{
    struct port *p=ctx;
    if (SYS!=p->sys) { p->expired=1; return 0; }
    if (off==SDH_STATUS && expired(p)) return 0x10000u;
    return H(off);
}
static void io_write(void *ctx,uint32_t off,uint32_t v)
{
    struct port *p=ctx;
    if (SYS!=p->sys) { p->expired=1; return; }
    if (off==SDH_ISSUE && expired(p)) return;
    /* The generic SD vtable contains a writer even in a read build. Enforce
     * the permitted command set at the final point of issue as well. */
    if (off==SDH_ISSUE && v!=0x0d1a0000u && v!=0x113a0010u) {
        p->expired=1; return;
    }
    H(off)=v;
}
static int lines_idle(uint32_t s)
{ return (s & (SDH_CARD_STABLE|SDH_BUSY|0x100000u)) == (SDH_CARD_STABLE|0x100000u); }
static int can_borrow(uint32_t key)
{
    int (*pending)(uint32_t)=(int (*)(uint32_t))0x5e4cu;
    uint32_t mounted=R(0xc1594c4cu);
    return KEY==key && ID==A->report[6] && CAP==A->report[5] && mounted && mounted<=CAP &&
           !R(0xc1594c48u) && B(0xc1594cb5u)==1 &&
           R(0xc14010d0u)==1 && !R(0xc146184cu) && !R(0xc1513908u) && !R(0xc14098a0u) &&
           !B(0xc1594ca3u) && !R(0xc1574808u) && !R(0xc15747d4u) &&
           m1_dma1_available(R(M1_SD_DMA_BASE+M1_DMA_STATUS)) &&
           !pending(45) && !pending(53) && !pending(43);
}
static int settled(uint32_t start)
{
    for (unsigned i=0;i<20000;++i) {
        uint32_t t=TIMER;
        if (t>=PERIOD) return 0;
        uint32_t dt=elapsed(start,t);
        if (dt>=1200) return dt<48000;
    }
    return 0;
}
static int ready(const struct sd_io *io,uint32_t rca)
{
    if (io->read(io->ctx,SDH_STATUS) || !lines_idle(io->read(io->ctx,SDH_PRESENT))) return 0;
    io->write(io->ctx,SDH_ARG,rca);
    io->write(io->ctx,SDH_ISSUE,0x0d1a0000u);
    for (unsigned i=0;i<POLLS;++i) {
        uint32_t s=io->read(io->ctx,SDH_STATUS);
        if (s & ~1u) return 0;
        if (s & 1u) {
            io->write(io->ctx,SDH_STATUS,1);
            return (io->read(io->ctx,SDH_RESP)&0xfff9ff08u)==0x900u;
        }
    }
    return 0;
}

/* Only bounded reads reach this helper.
 * No work or OEM report follows an unverified restore. */
static int batch(uint32_t lba,uint32_t n,uint8_t *dst)
{
    uint32_t *r=A->report;
    if (r[3] || r[10]) return E_RESTORE;
    uint32_t key=KEY, base=0, enable=0, signal=0, block=0, arg=0, clock=0;
    int rc=E_LOCK, locked=0, dispatch=0, configured=0, commands=0, safe=1;
    struct port p;
    const struct sd_io io={&p,io_read,io_write};
    uint32_t events=M1_PIO_READ_EVENTS;
    uint32_t rca=r[6]<<16;
    r[11]=lba; r[12]=n;
    if (!key || key==UINT32_MAX || TAKE(key,1,0)) goto done;
    locked=1;
    rc=E_DISPATCH;
    if (CALL0(0x5118u)) goto done;
    dispatch=1;
    rc=E_STATE;
    base=SYS;
    if ((base&3u) || !r[6] || r[6]>0xffffu || !can_borrow(key)) goto done;
    rc=E_CLOCK;
    uint32_t cpsr;
    __asm__ volatile("mrs %0,cpsr" : "=r"(cpsr));
    p.control=CONTROL; p.start=TIMER; p.sys=base|3u; p.expired=0;
    if ((cpsr&0xffu)!=0x13u || (p.control!=0xb71b0010u && p.control!=0xb71b0050u) ||
        p.start>=PERIOD || !settled(p.start) || CONTROL!=p.control) goto done;
    rc=E_STATE;
    if (SYS!=base || !can_borrow(key)) goto done;
    rc=E_GATE;
    SYS=base|2u;
    if (SYS!=(base|2u)) goto restore;
    SYS=p.sys;
    if (SYS!=p.sys) goto restore;
    rc=E_HOST;
    signal=H(SDH_SIGNAL); enable=H(SDH_ENABLE); clock=H(SDH_CLOCK);
    if (H(SDH_STATUS) || !lines_idle(H(SDH_PRESENT)) || (clock&~4u)!=0x000c0003u ||
        !(H(SDH_HOST)&0x100u) || !can_borrow(key)) goto restore;
    block=H(SDH_BLOCK); arg=H(SDH_ARG);
    configured=1;
    m1_pio_arm(&io,enable,events);
    if (H(SDH_SIGNAL) || (H(SDH_ENABLE)&events)!=events || H(SDH_STATUS)) goto restore;
    rc=E_CLOCK;
    if (!lines_idle(H(SDH_PRESENT)) || m1_pio_start_clock(&io,clock)) goto restore;
    uint32_t begin=TIMER;
    if (begin>=PERIOD || !settled(begin) || expired(&p) || H(SDH_CLOCK)!=(clock|4u) ||
        !can_borrow(key)) goto restore;
    commands=1;
    rc=E_CARD;
    if (!ready(&io,rca)) goto restore;
    struct sd_card card={&io,r[5],rca};
    blockdev_t dev;
    rc=blockdev_init_sd(&dev,&card,POLLS);
    if (rc) goto restore;
    rc=blockdev_read(&dev,lba,n,dst);
    r[8]+=dev.completed;
    if (!rc && expired(&p)) rc=E_TIMEOUT;
restore:
    if (configured) {
        if (SYS!=p.sys) { safe=0; goto done; }
        uint32_t s=H(SDH_STATUS);
        if (commands && (s&OWN)) H(SDH_STATUS)=s&OWN;
        /* A fresh deadline allows a final TRAN check even on timeout. */
        struct port check={p.sys,TIMER,p.control,0};
        const struct sd_io check_io={&check,io_read,io_write};
        int idle=lines_idle(H(SDH_PRESENT)) && (commands ?
            check.start<PERIOD && !(s&~OWN) && ready(&check_io,rca) : !s);
        if (SYS!=p.sys) { safe=0; goto done; }
        s=H(SDH_STATUS);
        if (commands && (s&OWN)) H(SDH_STATUS)=s&OWN;
        if (!idle || !lines_idle(H(SDH_PRESENT)) || m1_pio_restore_clock(&io,clock)) safe=0;
        H(SDH_BLOCK)=block; H(SDH_ARG)=arg; H(SDH_ENABLE)=enable; H(SDH_SIGNAL)=signal;
        if (SYS!=p.sys || H(SDH_BLOCK)!=block || H(SDH_ARG)!=arg || H(SDH_CLOCK)!=clock ||
            H(SDH_ENABLE)!=enable || H(SDH_SIGNAL)!=signal || H(SDH_STATUS)) safe=0;
    }
    if (SYS==p.sys) SYS=base|2u;
    if (SYS==(base|2u)) SYS=base;
    if (SYS!=base) safe=0;
    uint32_t end=TIMER;
    if (end>=PERIOD || CONTROL!=p.control) safe=0;
    uint32_t ticks=elapsed(p.start,end);
    r[9]+=ticks;
    if (ticks>r[13]) r[13]=ticks;
    if (!rc && (!ticks || ticks>=LIMIT)) rc=E_TIMEOUT;
done:
    if (locked && GIVE(key,1)) { safe=0; rc=E_RELEASE; }
    if (dispatch && CALL0(0x515cu)) { safe=0; rc=E_RELEASE; }
    if (!safe) { r[3]=1; rc=E_RESTORE; }
    if (rc) r[10]=(uint32_t)rc;
    else ++r[7];
    return rc;
}
uint32_t d_host_count(void) { return A->report[5]; }
int d_host_read(uint32_t lba,uint32_t count,uint8_t *dst)
{
    uint32_t cap=d_host_count();
    if (!dst || !count || count>128 || lba>=cap || count>cap-lba) return E_RANGE;
    while (count) {
        uint32_t n=count>BATCH ? BATCH : count;
        int rc=batch(lba,n,dst);
        if (rc) return rc;
        lba+=n; count-=n; dst+=n*512;
    }
    return 0;
}
#ifdef YL_SD_SNAPSHOT
extern int run_fixed(void);
extern void snapshot_read(uint32_t *);
static void task(void)
{
    uint32_t *r=A->report;
    r[5]=CAP; r[6]=ID;
    snapshot_read(r);
    if (!r[3]) (void)run_fixed();
    (void)CALL0(0x32a0u);
}
#else
#define REPORT "\\LCDFAT.BIN"
#define MAGIC 0x54414644u
static void post_report(uint32_t *unused)
{
    (void)unused;
    if (*(volatile const uint32_t *)0xc146184cu != 0u) return;
    if (R(0xc14010d0u)!=1 || !R(0xc1594c4cu) || R(0xc1594c48u) ||
        B(0xc1594cb5u)!=1 || B(0xc1594ca3u) || ID!=A->report[6] || CAP!=A->report[5] ||
        R(0xc1513908u) || R(0xc14098a0u) || R(0xc1574808u) || R(0xc15747d4u)) return;
    (void)SAVE(REPORT,A->report,512);
}
static void task(void)
{
    uint32_t *r=A->report, msg=LC_RUN_TAG;
    r[0]=MAGIC; r[1]=1; r[4]=msg; r[5]=CAP; r[6]=ID;
    r[2]=(uint32_t)d_fat_run(r);
    uint32_t sum=0;
    for (unsigned i=0;i<127;++i) sum+=r[i];
    r[127]=0u-sum;
    if (!r[3]) (void)POST(post_report,&msg,sizeof msg);
    (void)CALL0(0x32a0u);
}
#endif
uint32_t yl_entry(uint32_t cpsr)
{
    struct arena *a=A;
    if ((cpsr&0xffu)!=0x13u || a->started) return 0;
    uint32_t size=(uintptr_t)__image_end-0x015da000u, sum=0;
    if (R(0x415da008u)!=size) return 0;
    for (uint32_t i=0;i<size;i+=4) sum+=R(0x415da000u+i);
    if (sum) return 0;
    a->started=1;
    uint32_t params[8]={0,0x21,(uintptr_t)task,0x13,sizeof a->stack,0,0,(uintptr_t)a->stack};
    int id=((int (*)(uint32_t *))0x2eacu)(params);
    if (id<=0 || id>500) return 0;
    if (((int (*)(uint32_t,uint32_t))0x312cu)((uint32_t)id,0)) {
        (void)((int (*)(uint32_t))0x3048u)((uint32_t)id);
        return 0;
    }
    return 1;
}
