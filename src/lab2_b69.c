/* 3.2-f2 only. No device writes, test traffic or changes to camera settings. */
#include <stdint.h>
#include "bsp/m1_sd_config.h"
#include "bsp/m1_dma.h"
#include "bsp/sdhci.h"
typedef uint32_t U;
#define REG(a) (*(volatile const U *)(uintptr_t)(a))
#define BYTE(a) (*(volatile const uint8_t *)(uintptr_t)(a))
#define NOW ((U (*)(void))0x191bf0)
#define WAIT ((int (*)(U))0x1967ec)
#define POST ((int (*)(void (*)(U *),const U *,U))0x26c8c)
#define BEEP ((void (*)(U))0x14ebb4)
#define DELETE ((int (*)(U))0x3048)
#define CARD REG(0xc14010d0u)
#define NEW REG(0xc1513908u)
#define OLD REG(0xc14098a0u)
#define GUARD 0xb6905aa5u
enum { STACK=8192, SECONDS=60, PER_SEC=18 };
struct frame {
    U ms,first,dma,present,host,clock,status,enable,signal,dma_end,last;
    U pending_new,pending_old,live,shot;
};
struct report {
    U magic,version,cpsr,task,deleted,status,start_ms,elapsed_ms;
    U polls,count,dropped,max_gap_ms,read_polls,write_polls,complete_polls,wait_save_ms;
    struct frame frames[SECONDS*PER_SEC];
    U checksum;
};
struct area {
    U low[8],stack[STACK/4],mid[8];
    struct report log;
    U high[7];
};
_Static_assert(sizeof(struct report)==64868 && sizeof(struct area)==73152,"B69 layout");
static struct area slot __attribute__((section(".yldata.b69"),aligned(32),used))={0};
#define RAM ((volatile struct area *)((uintptr_t)&slot+0x40000000u))
static int intact(void)
{
    for (U i=0;i<8;i++)
        if (RAM->low[i]!=GUARD || RAM->mid[i]!=GUARD || (i<7 && RAM->high[i]!=GUARD)) return 0;
    return 1;
}
static void sample(struct frame *f,U ms)
{
    f->ms=ms;
    f->first=REG(M1_SD_SYS_REG);
    f->dma=REG(M1_SD_DMA_BASE+M1_DMA_STATUS);
    f->present=REG(M1_SD_BASE+SDH_PRESENT);
    f->host=REG(M1_SD_BASE+SDH_HOST);
    f->clock=REG(M1_SD_BASE+SDH_CLOCK);
    f->status=REG(M1_SD_BASE+SDH_STATUS);
    f->enable=REG(M1_SD_BASE+SDH_ENABLE);
    f->signal=REG(M1_SD_BASE+SDH_SIGNAL);
    f->dma_end=REG(M1_SD_DMA_BASE+M1_DMA_STATUS);
    f->last=REG(M1_SD_SYS_REG);
    f->pending_new=NEW; f->pending_old=OLD;
    f->live=BYTE(0xc14c76d2u) | (BYTE(0xc14c8dccu)<<8);
    f->shot=REG(0x415d8000u+7*4); /* live.c: ring.shot */
}
static int changed(const struct frame *f,volatile const struct frame *p)
{
    /* Ignore fluctuating DAT line levels only for event selection. */
    return f->first!=p->first || f->last!=p->last || f->dma!=p->dma || f->dma_end!=p->dma_end ||
        ((f->present^p->present)&0xffffu) || f->status!=p->status || f->enable!=p->enable ||
        f->signal!=p->signal || f->clock!=p->clock || f->host!=p->host || f->live!=p->live ||
        f->pending_new!=p->pending_new || f->pending_old!=p->pending_old || f->shot!=p->shot;
}
static int ready(void)
{
    return CARD==1 && !NEW && !OLD && !(REG(M1_SD_SYS_REG)&3);
}
/* In the native file worker, after the sampler posts and enters dormancy. */
static void finish(U *arg)
{
    volatile struct report *r=&RAM->log;
    U id=*arg;
    if (!intact() || !id || id>500 || id!=r->task) return;
    U tcb=0xc15bc2b0u+0x74u*id;
    for (U i=0;i<30 && BYTE(tcb+0x23)!=8;i++) if (WAIT(1)) return;
    if (BYTE(tcb+0x23)!=8 || !intact()) return;
    r->deleted=DELETE(id)==0;
    if (!ready() || r->count>SECONDS*PER_SEC) { BEEP(4); return; }
    U sum=0;
    for (U i=0;i<sizeof(*r)/4-1;i++) sum+=((volatile U *)r)[i];
    r->checksum=0u-sum;
    if (!ready()) { BEEP(4); return; }
    U saved=((U (*)(const char *,const void *,U))0x290d0)("\\YILOG\\YLB69.BIN",(const void *)r,sizeof(*r));
    BEEP(saved==1 && r->deleted && !r->status ? 2 : 4);
}
static void observe(void)
{
    volatile struct report *r=&RAM->log;
    U start=NOW(), prev=0, boundary=0, used=0;
    r->start_ms=start;
    for (;;) {
        U t=NOW()-start;
        if (t-prev>r->max_gap_ms) r->max_gap_ms=t-prev;
        r->elapsed_ms=t;
        if (t>=SECONDS*1000u) break;
        if (!intact() || CARD!=1) goto quit;
        if (r->polls>=90000 || t<prev) { r->status=1; break; }
        struct frame f;
        sample(&f,t);
        prev=t;
        r->polls++;
        if ((f.first&1) && f.first==f.last && (f.host || f.clock)) {
            if (f.present&0x200) r->read_polls++;
            if (f.present&0x100) r->write_polls++;
            if (f.status&2) r->complete_polls++;
        }
        while (t>=boundary) { boundary+=1000; used=0; }
        U n=r->count;
        if (n>SECONDS*PER_SEC) goto quit;
        if (!used || (n && changed(&f,&r->frames[n-1]))) {
            /* Preserve first 17 events and latest transition of each second. */
            if (used==PER_SEC && n) { r->dropped++; n--; }
            else used++;
            if (n>=SECONDS*PER_SEC) goto quit;
            r->frames[n]=f;
            r->count=n+1;
        }
        if (WAIT(1)) { r->status=2; break; }
    }
    /* Bounded quiet check, not proof of flush or controller ownership. */
    U end=NOW(),quiet=end;
    for (U i=0;i<600;i++) {
        U now=NOW();
        if (!intact() || CARD!=1 || now-end>5000) break;
        if (!ready()) quiet=now;
        else if (now-quiet>=250) {
            U id=r->task;
            r->wait_save_ms=now-end;
            POST(finish,&id,sizeof(id)); /* a copy, never retry an uncertain enqueue */
            goto quit;
        }
        if (WAIT(10)) break;
    }
    BEEP(4);
quit:
    ((void (*)(void))0x32a0)();
    for (;;) WAIT(100);
}
U yl_entry(U cpsr)
{
    volatile struct area *a=RAM;
    if (a->log.magic || CARD!=1) return 0;
    a->log.magic=0x39364259u; a->log.version=1; a->log.cpsr=cpsr;
    for (U i=0;i<8;i++) {
        a->low[i]=a->mid[i]=GUARD;
        if (i<7) a->high[i]=GUARD;
    }
    U pk[8]={0,0x21,(U)observe,0x13,STACK,0,0,(U)a->stack};
    int id=((int (*)(U *))0x2eac)(pk);
    if (id<=0 || id>500) return 0;
    a->log.task=id;
    if (((int (*)(U,U))0x312c)(id,0)) { DELETE(id); return 0; }
    return 1;
}
