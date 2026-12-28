/* 3.2-f2, one-shot SDHC PIO on the OEM port. No card/host reset. */
#include "bsp/sdhci.h"
#include "bsp/sd_poll.h"
#include "bsp/m1_sd_config.h"
#include "bsp/m1_dma.h"
#include "lab2c_rtos_binding.h"
#ifdef LC_RW5
#include "bsp/m1_sd_pio.h"
#endif
#ifdef LC_RW4
#define LC_READ 1 /* reuse hardware timer and no-preflight task */
_Static_assert(LC_LOG_LBA==1619905u && LC_REF_LBA==1619904u,"unexpected card binding");
#endif

#define R(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define B(a) (*(volatile uint8_t *)(uintptr_t)(a))
#define H(o) R(M1_SD_BASE+(o))
#define SYS R(M1_SD_SYS_REG)
#define CALL0(a) ((int (*)(void))(a))()
#define TAKE ((int (*)(uint32_t,uint32_t,uint32_t))0x198eccu)
#define GIVE ((int (*)(uint32_t,uint32_t))0x198d44u)
#define POST ((int (*)(void (*)(uint32_t *),const uint32_t *,uint32_t))0x26c8cu)
#define SAVE ((uint32_t (*)(const char *,const void *,uint32_t))0x290d0u)

enum { P_ENTRY=1, P_DENY, P_HELD, P_MATCH, P_WRITE, P_BACK, P_RETURN, P_UNPROVEN };
enum { REF_OK=1, WRITE_OK=2, BACK_OK=4, RETURN_OK=8 };
enum { E_WORKER=0x101,E_LOCK,E_DISPATCH,E_STATE,E_GATE,E_HOST,E_CLOCK,E_CARD,
       E_REFERENCE,E_LOG_NOT_EMPTY,E_READBACK,E_RESTORE,E_RELEASE };
enum { PERIOD=12000000u, LIMIT=1200000u, POLLS=280000u,
       OWN_STATUS=0x007f8033u, CARD_EVENTS=0x1c0u,
#ifdef LC_RW5
       NEED_ENABLE=M1_PIO_RW_EVENTS };
#else
       NEED_ENABLE=0x007f8033u };
#endif
#if defined(LC_WINDOW) || defined(LC_PROBE) || defined(LC_READ)
enum { WINDOW_POLLS=20000u };
static int timer_control_ok(uint32_t v) { return v==0xb71b0010u || v==0xb71b0050u; }
#endif
#define OEM_TICK R(0x415ca5b4u)

struct arena {
    uint32_t stack[1536], report[128], log[128], pre[128];
    uint8_t data[512];
    volatile uint32_t started, worker;
};
static struct arena state __attribute__((section(".yldata.lab2c"),aligned(32)))={0};
#define A ((struct arena *)((uintptr_t)&state+0x40000000u))
extern const char __image_end[];

struct port { uint32_t sys, start; unsigned expired; uint32_t tick; };
static void seal(uint32_t *r)
{
    uint32_t s=0;
    for (unsigned i=0;i<127;++i) s+=r[i];
    r[127]=0u-s;
}
static uint32_t elapsed(uint32_t start,uint32_t now)
{ return now>=start ? now-start : PERIOD-start+now; }
static int expired(struct port *p)
{
    uint32_t t=R(0x22810054u);
    if (t>=PERIOD || elapsed(p->start,t)>=LIMIT || SYS!=p->sys)
        p->expired=1;
    return p->expired;
}
static uint32_t io_read(void *ctx,uint32_t off)
{
    struct port *p=ctx;
    if (SYS!=p->sys) { p->expired=1; return 0; }
    if (off==SDH_STATUS && expired(p)) return 0x10000u; /* synthetic timeout */
    return H(off);
}
static void io_write(void *ctx,uint32_t off,uint32_t v)
{
    struct port *p=ctx;
    if (SYS!=p->sys) { p->expired=1; return; }
    if (off==SDH_ISSUE && expired(p)) return;
    H(off)=v;
}
static int lines_idle(uint32_t s)
{
    return (s & (SDH_CARD_STABLE|SDH_BUSY|0x100000u)) == (SDH_CARD_STABLE|0x100000u);
}
static int can_borrow(void)
{
    int (*pending)(uint32_t)=(int (*)(uint32_t))0x5e4cu;
    return R(0xc14010d0u)==1 && !R(0xc146184cu) && !R(0xc1513908u) && !R(0xc14098a0u) &&
           !B(0xc1594ca3u) && !R(0xc1574808u) && !R(0xc15747d4u) &&
           m1_dma1_available(R(M1_SD_DMA_BASE+M1_DMA_STATUS)) &&
           !pending(45) && !pending(53) && !pending(43);
}
static int compare(const volatile uint8_t *p,const volatile uint8_t *q)
{
    for (unsigned i=0;i<512;++i) if (p[i]!=q[i]) return 0;
    return 1;
}
static int card_ready(const struct sd_io *io,uint32_t rca)
{
    uint32_t s=io->read(io->ctx,SDH_STATUS);
    if (s || !lines_idle(io->read(io->ctx,SDH_PRESENT))) return 0;
    io->write(io->ctx,SDH_ARG,rca);
    io->write(io->ctx,SDH_ISSUE,0x0d1a0000u);
    for (unsigned i=0;i<POLLS;++i) {
        s=io->read(io->ctx,SDH_STATUS);
        if (s & ~1u) return 0;
        if (s & 1u) {
            io->write(io->ctx,SDH_STATUS,1);
            return (io->read(io->ctx,SDH_RESP)&0xfff9ff08u)==0x900u;
        }
    }
    return 0;
}

#ifndef LC_READ
static void marker(uint32_t *unused)
{
    (void)unused;
#if defined(LC_WINDOW)
    if (SAVE("\\LC2WPRE.BIN",A->pre,512)==1) A->worker=1;
#elif defined(LC_PROBE)
    if (SAVE("\\LC2HPRE.BIN",A->pre,512)==1) A->worker=1;
#elif defined(LC_TIMER_DIAG)
    if (SAVE("\\LC2TPRE.BIN",A->pre,512)==1) A->worker=1;
#else
    if (SAVE("\\LC2PRE.BIN",A->pre,512)==1) A->worker=1;
#endif
}
#endif
static void post_report(uint32_t *unused)
{
    (void)unused;
#if defined(LC_WINDOW)
    (void)SAVE("\\LC2WIN.BIN",A->report,512);
#elif defined(LC_PROBE)
    (void)SAVE("\\LC2HOST.BIN",A->report,512);
#elif defined(LC_READ)
#ifdef LC_RW5
    (void)SAVE("\\LC2RW5.BIN",A->report,512);
#elif defined(LC_RW4)
    (void)SAVE("\\LC2RW4.BIN",A->report,512);
#else
    (void)SAVE("\\LC2RD3.BIN",A->report,512);
#endif
#elif defined(LC_TIMER_DIAG)
    (void)SAVE("\\LC2TMR.BIN",A->report,512);
#else
    (void)SAVE("\\LC2POST.BIN",A->report,512);
#endif
}
#if defined(LC_TIMER_DIAG) || defined(LC_WINDOW)
static void timer_sample(uint32_t *out)
{
    out[0]=R(0x22810050u);
    out[1]=R(0x22810054u);
    out[2]=OEM_TICK;
}
#endif
static void task(void)
{
    struct arena *a=A;
    uint32_t *r=a->report, msg=LC_RUN_TAG;
    uint32_t rc=E_WORKER, key=0, base=0, enable=0, signal=0, block=0, arg=0;
    uint32_t locked=0, dispatch=0, gate=0, configured=0, commands=0, safe_post=1, rca=0;
    struct port port;
    const struct sd_io io={&port,io_read,io_write};
    r[0]=0x3252434cu; r[1]=1; r[2]=LC_RUN_TAG; r[3]=P_ENTRY;
    r[5]=LC_REF_LBA; r[6]=LC_LOG_LBA;
#ifdef LC_TIMER_DIAG
    r[26]=0x31524d54u; /* TMR1 */
#elif defined(LC_WINDOW)
    r[26]=0x314e4957u; /* WIN1 */
#elif defined(LC_PROBE)
    r[26]=0x31545348u; /* HST1 */
#elif defined(LC_RW5)
    r[26]=0x35435752u;
#elif defined(LC_RW4)
    r[26]=0x34435752u;
#elif defined(LC_READ)
    r[26]=0x33444152u; /* RAD3: no preflight Worker job */
#endif
#ifndef LC_READ
    seal(r);
    for (unsigned i=0;i<128;++i) ((volatile uint32_t *)a->pre)[i]=r[i];
    if (POST(marker,&msg,sizeof msg)) goto done;
    for (unsigned i=0;i<100 && !a->worker;++i)
        if (((int (*)(uint32_t))0x1967ecu)(10)) break;
    if (!a->worker) goto done;
#endif
#ifdef LC_WINDOW
    timer_sample(r+27);
    r[39]=1;
#endif
#ifdef LC_TIMER_DIAG
    timer_sample(r+27);
    r[33]=(uint32_t)((int (*)(uint32_t))0x1967ecu)(20);
    timer_sample(r+30);
    r[39]|=1u;
#endif
    rc=E_LOCK;
    key=R(0xc09d929cu);
    if (!key || key==UINT32_MAX || TAKE(key,1,0)) goto done;
    locked=1;
    rc=E_DISPATCH;
    if (CALL0(0x5118u)) goto done;
    dispatch=1;
    rc=E_STATE;
    base=SYS; r[7]=base; r[15]=R(0xc1594c4cu); r[16]=B(0xc1594cb5u);
    r[24]=R(0xc1594cb8u); r[25]=R(0xc1594c48u);
    uint32_t id=R(0xc1594cd0u);
    if (base==UINT32_MAX || (base&3u)!=0 || !can_borrow() || key!=R(0xc09d929cu) ||
        r[24]!=LC_SECTORS || r[15]<=LC_LOG_LBA || r[15]>LC_SECTORS || r[25] ||
        r[16]!=1 || !id || id>0xffffu) goto done;
    r[12]=rca=id<<16;
    rc=E_CLOCK;
#ifdef LC_TIMER_DIAG
    timer_sample(r+34);
    r[37]=(r[34]!=0xb71b0050u) | ((uint32_t)(r[35]>=PERIOD)<<1);
    r[38]=r[32]-r[29];
    r[39]|=2u;
    rc=r[37] ? E_CLOCK : 0u;
    goto done; /* This build never opens the SD window. */
#endif
#if defined(LC_WINDOW) || defined(LC_PROBE) || defined(LC_READ)
    uint32_t cpsr;
    __asm__ volatile("mrs %0,cpsr" : "=r"(cpsr));
    r[40]=cpsr;
    if ((cpsr&0xffu)!=0x13u) goto done;
    r[34]=R(0x22810050u); r[35]=R(0x22810054u); r[36]=OEM_TICK;
    r[39]=3;
    if (!timer_control_ok(r[34]) || r[35]>=PERIOD) goto done;
    uint32_t t0=r[35];
#ifdef LC_READ
    /* No RTOS tick dependency while dispatch is disabled. */
    for (unsigned i=0;i<WINDOW_POLLS;++i) {
        r[41]=R(0x22810054u); r[43]=i+1;
        if (r[41]>=PERIOD || elapsed(t0,r[41])>=1200u) break;
    }
    r[42]=OEM_TICK;
    if (r[41]>=PERIOD || elapsed(t0,r[41])<1200u || elapsed(t0,r[41])>=48000u ||
        R(0x22810050u)!=r[34]) goto done;
    rc=E_STATE;
    if (SYS!=base || !can_borrow() || key!=R(0xc09d929cu)) goto done;
    rc=E_CLOCK;
#else
    uint32_t tick0=r[36];
    for (unsigned i=0;i<WINDOW_POLLS;++i) {
        r[41]=R(0x22810054u); r[42]=OEM_TICK; r[43]=i+1;
        if (r[41]>=PERIOD || (uint32_t)(r[42]-tick0)>=4u || elapsed(t0,r[41])>=48000u ||
            (r[41]!=t0 && r[42]!=tick0)) break;
    }
    if (r[41]>=PERIOD || r[41]==t0 || r[42]==tick0 || !timer_control_ok(R(0x22810050u))) goto done;
#endif
    r[39]=7;
#ifdef LC_WINDOW
    rc=0;
    goto done;
#endif
#else
    if (R(0x22810050u)!=0xb71b0050u || R(0x22810054u)>=PERIOD) goto done;
#endif
    port.start=R(0x22810054u);
    if (port.start>=PERIOD) goto done;
    port.tick=OEM_TICK;
    port.expired=0;
    rc=E_GATE;
    gate=1;
    SYS=base|2u;
    r[47]=SYS;
    if (r[47]!=(base|2u)) goto restore;
    SYS=base|3u;
    r[48]=SYS;
    if (r[48]!=(base|3u)) goto restore;
    port.sys=base|3u;
    rc=E_HOST;
    r[8]=H(SDH_PRESENT); r[9]=H(SDH_STATUS); r[10]=signal=H(SDH_SIGNAL);
    r[11]=enable=H(SDH_ENABLE); r[17]=H(SDH_CLOCK); r[18]=H(SDH_HOST);
#ifdef LC_RW4
    if (r[9] || !lines_idle(r[8]) || (r[17]&~4u)!=0x000c0003u ||
#else
    if (r[9] || !lines_idle(r[8]) || (r[17]&(SDH_CLOCK_ON|SDH_RESET))!=SDH_CLOCK_ON ||
#endif
        !(r[18]&0x100u) || !can_borrow()) goto restore;
#ifdef LC_PROBE
    rc=0;
    goto restore; /* SYS gate only; no Host register writes or commands. */
#endif
    block=H(SDH_BLOCK); arg=H(SDH_ARG);
    configured=1;
    /* Only this host's IRQ delivery is blocked. RTOS IRQ/FIQ remain enabled. */
#ifdef LC_RW5
    m1_pio_arm(&io,enable,NEED_ENABLE);
    r[60]=H(SDH_SIGNAL); r[61]=H(SDH_ENABLE); r[62]=H(SDH_STATUS);
    r[63]=NEED_ENABLE & ~r[61];
    if (r[60]) { rc=0x112; goto restore; }
    if (r[63]) { rc=0x113; goto restore; }
    if (r[62]) { rc=0x114; goto restore; }
#else
    H(SDH_SIGNAL)=0;
    H(SDH_ENABLE)=enable|NEED_ENABLE;
    if (H(SDH_SIGNAL) || (H(SDH_ENABLE)&NEED_ENABLE)!=NEED_ENABLE || H(SDH_STATUS)) goto restore;
#endif
#ifdef LC_RW4
    rc=0x110;
    if (H(SDH_CLOCK)!=r[17] || !lines_idle(H(SDH_PRESENT))) goto restore;
#ifdef LC_RW5
    if (m1_pio_start_clock(&io,r[17])!=SD_OK) goto restore;
    r[52]=!(r[17]&M1_PIO_OUTPUT);
#else
    if (!(r[17]&4u)) {
        r[52]=1;
        H(SDH_CLOCK)=r[17]|4u;
    }
#endif
    uint32_t begin=R(0x22810054u);
    if (begin>=PERIOD) goto restore;
    for (unsigned i=0;i<WINDOW_POLLS;++i) {
        uint32_t now=R(0x22810054u);
        if (now>=PERIOD) goto restore;
        r[53]=elapsed(begin,now);
        if (r[53]>=1200u) break;
    }
    r[54]=H(SDH_CLOCK);
    if (r[53]<1200u || r[54]!=(r[17]|4u) || !can_borrow() || expired(&port)) goto restore;
#endif
    r[3]=P_HELD;
    rc=E_CARD;
    commands=1;
    if (!card_ready(&io,rca)) goto restore;
    r[49]=1;
    struct sd_card card={&io,LC_SECTORS,rca};
    rc=(uint32_t)sd_read_sector(&card,LC_REF_LBA,a->data,POLLS);
    r[49]=2; r[50]=rc; r[51]=port.expired;
    if (rc) goto restore;
    rc=E_REFERENCE;
    if (!compare(a->data,lc_reference)) goto restore;
    r[13]|=REF_OK; r[3]=P_MATCH;
#if defined(LC_READ) && !defined(LC_RW4)
    rc=0;
    goto restore;
#else
    rc=(uint32_t)sd_read_sector(&card,LC_LOG_LBA,a->data,POLLS);
    if (rc) goto restore;
    rc=E_LOG_NOT_EMPTY;
    for (unsigned i=0;i<512;++i) if (a->data[i]) goto restore;
#ifdef LC_RW4
    rc=0x111;
    if (!can_borrow() || R(0xc1594c48u) || R(0xc1594cd0u)!=id ||
        R(0xc1594cb8u)!=LC_SECTORS || B(0xc1594cb5u)!=1 || SYS!=port.sys ||
        H(SDH_CLOCK)!=r[54] || H(SDH_STATUS) || !lines_idle(H(SDH_PRESENT)) ||
        !(H(SDH_PRESENT)&0x80000u) || expired(&port) || !card_ready(&io,rca)) goto restore;
    r[55]=1;
#endif
    r[3]=P_WRITE;
    for (unsigned i=0;i<128;++i) ((volatile uint32_t *)a->log)[i]=r[i];
    seal(a->log);
    rc=(uint32_t)sd_write_sector(&card,LC_LOG_LBA,(const uint8_t *)a->log,POLLS);
    r[56]=rc;
    if (rc) goto restore;
    r[13]|=WRITE_OK;
    rc=(uint32_t)sd_read_sector(&card,LC_LOG_LBA,a->data,POLLS);
    r[57]=rc;
    if (rc) goto restore;
    rc=E_READBACK;
    if (!compare(a->data,(const uint8_t *)a->log)) goto restore;
    r[13]|=BACK_OK; r[3]=P_BACK; rc=0;
#endif

restore:
    if (configured) {
        if (SYS!=port.sys) { safe_post=0; goto done; }
        r[14]=H(SDH_STATUS); r[19]=H(SDH_PRESENT);
        uint32_t ours=r[14]&OWN_STATUS;
        if (commands && ours) H(SDH_STATUS)=ours;
        /* No speculative data-line reset. Only certify return after a fresh
           idle + TRAN check, preserving card insert/remove indications. */
        uint32_t t=R(0x22810054u);
        struct port check={port.sys,t,0,OEM_TICK};
        const struct sd_io check_io={&check,io_read,io_write};
        int idle=lines_idle(r[19]) && (commands ?
            t<PERIOD && (r[14]&~OWN_STATUS)==0 && card_ready(&check_io,rca) : r[14]==0);
        if (SYS!=port.sys) { safe_post=0; goto done; }
        r[20]=H(SDH_STATUS);
        if (commands && (r[20]&OWN_STATUS)) H(SDH_STATUS)=r[20]&OWN_STATUS;
#ifdef LC_RW4
#ifdef LC_RW5
        if (r[52] && idle && lines_idle(H(SDH_PRESENT)) &&
            m1_pio_restore_clock(&io,r[17])!=SD_OK) safe_post=0;
#else
        if (r[52] && idle && lines_idle(H(SDH_PRESENT)) && H(SDH_CLOCK)==(r[17]|4u))
            H(SDH_CLOCK)=r[17];
#endif
        r[58]=H(SDH_CLOCK);
        if (r[58]!=r[17]) safe_post=0;
        r[59]=port.expired;
#endif
        H(SDH_BLOCK)=block; H(SDH_ARG)=arg; H(SDH_ENABLE)=enable; H(SDH_SIGNAL)=signal;
        if (!idle || SYS!=port.sys || H(SDH_BLOCK)!=block || H(SDH_ARG)!=arg ||
            H(SDH_ENABLE)!=enable || H(SDH_SIGNAL)!=signal || (H(SDH_STATUS)&~CARD_EVENTS)) safe_post=0;
    }
    if (gate) {
        uint32_t now=SYS;
        if (now==(base|3u)) { SYS=base|2u; now=SYS; }
        if (now==(base|2u)) { SYS=base; now=SYS; }
        if (now!=base) safe_post=0;
    }
    r[21]=SYS;
done:
    if (locked && GIVE(key,1)) { safe_post=0; r[22]=E_RELEASE; }
    if (dispatch && CALL0(0x515cu)) { safe_post=0; r[22]=E_RELEASE; }
#ifdef LC_WINDOW
    if (dispatch && safe_post) { timer_sample(r+44); r[39]|=8u; }
#endif
    if (!safe_post) { r[3]=P_UNPROVEN; r[23]=rc; rc=E_RESTORE; }
    else if (configured) { r[3]=P_RETURN; r[13]|=RETURN_OK; }
#ifdef LC_PROBE
    else if (gate && !rc) { r[3]=P_RETURN; r[13]|=RETURN_OK; }
#endif
    else r[3]=P_DENY;
    r[4]=rc;
    seal(r);
    if (safe_post) (void)POST(post_report,&msg,sizeof msg);
    (void)CALL0(0x32a0u); /* RTOS task exit; no WFI or loop in this task. */
}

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
