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
#ifdef LAB_B616
#ifdef LAB_B618
#define REPORT_PATH "\\YILOG\\YLB618.BIN"
#define REPORT_MAGIC 0x38313659u
#elif defined(LAB_B617)
#define REPORT_PATH "\\YILOG\\YLB617.BIN"
#define REPORT_MAGIC 0x37313659u
#else
#define REPORT_PATH "\\YILOG\\YLB616.BIN"
#define REPORT_MAGIC 0x36313659u
#endif
#define USB_MODE REG(0xc146184cu)
#elif defined(LAB_B613C)
#define REPORT_PATH "\\YILOG\\YLB613C.BIN"
#define REPORT_MAGIC 0x43333159u
#elif defined(LAB_B612L)
#define REPORT_PATH "\\YILOG\\YLB612L.BIN"
#define REPORT_MAGIC 0x4c323159u
#elif defined(LAB_B612)
#define REPORT_PATH "\\YILOG\\YLB612.BIN"
#define REPORT_MAGIC 0x32313659u
#else
#define REPORT_PATH "\\YILOG\\YLB611.BIN"
#define REPORT_MAGIC 0x31313659u
#endif
#define GUARD 0xb6115aa5u
#ifdef LAB_B617
enum { STACK=8192, SECONDS=60, PER_SEC=9 };
#else
enum { STACK=8192, SECONDS=60, PER_SEC=10 };
#endif
struct frame {
    U ms,first,dma,present,host,clock,status,enable,signal,dma_end,last;
    U pending_new,pending_old,live,shot;
    U worker,queue,saver,new_box,old_box,event,sem,mode,remaining,shadow,irq,states;
};
struct report {
    U magic,version,cpsr,task,deleted,status,start_ms,elapsed_ms;
    U polls,count,dropped,max_gap_ms,read_polls,write_polls,complete_polls,wait_save_ms;
    struct frame frames[SECONDS*PER_SEC];
#ifdef LAB_B617
    U request,ack,returned,again,torn_count,torn_ms,sys0,sys1,dma0,dma1;
#ifdef LAB_B618
    U baseline,slot_union,slot_changes,window_start,window_end,window_polls;
    U veto,post_ack_veto,irq_hits,owner;
#else
    U reserved[60*27-10];
#endif
#endif
    U checksum;
};
struct area {
    U low[8],stack[STACK/4],mid[8];
    struct report log;
    U high[7];
};
#ifdef LAB_B618
_Static_assert(sizeof(struct report)==58468 && sizeof(struct area)==66752,"B618 layout");
#else
_Static_assert(sizeof(struct report)==64868 && sizeof(struct area)==73152,"B611 layout");
#endif
static struct area slot __attribute__((section(".yldata.b611"),aligned(32),used))={0};
#define RAM ((volatile struct area *)((uintptr_t)&slot+0x40000000u))
#if defined(LAB_B612L) || defined(LAB_B618)
static U slots(void)
{
    U mask=0;
    for (U i=0;i<30;i++) if (REG(0xc1462f40u+16*i)==11) mask|=1u<<i;
    return mask;
}
#endif
#ifdef LAB_B612L
/* File worker only. No sleeps while holding the module's read-only handle. */
static U calibrate(void)
{
    U h[4];
    for (U i=0;i<4;i++) ((volatile U *)h)[i]=0;
    U before=slots();
    if (((int (*)(U *,const char *,U))0xf06d0)(h,"\\M1PLUS.BIN",0)) return 1;
    U id=h[0],during=slots();
    int err=((int (*)(U *))0x1ac3c)(h);
    U after=slots();
    if (err) return 2;
    if (id<50 || id>=80 || before!=after || (before&(1u<<(id-50))) ||
        during!=(before|(1u<<(id-50)))) return 3;
    return id;
}
#endif
static int intact(void)
{
    for (U i=0;i<8;i++)
        if (RAM->low[i]!=GUARD || RAM->mid[i]!=GUARD || (i<7 && RAM->high[i]!=GUARD)) return 0;
    return 1;
}
/* Never follow a slot or list link. Fail closed outside the f2 heap. */
static U mailbox(U q,U worker)
{
    if (!worker || worker>500 || (q&3) || q<0xc16d7ba0u || q>0xc18120a0u-0x1a940u) return 0;
    U id=REG(q),cursor=REG(q+24);
    if (!id || id>150 || REG(q+4)!=0x88 || REG(q+16)!=q+64 || REG(q+20)!=q+0x1a940u ||
        cursor<q+64 || cursor>=q+0x1a940u || ((cursor-q-64)&31)) return 0;
    /* 544 = 32*17. Inverse of 17 modulo 2^32 avoids runtime division. */
    if (((cursor-q-64)>>5)*0xf0f0f0f1u >= 200) return 0;
    U m=0xc15d5cfcu+28*id, tag=REG(m+8);
    if (!tag) return 0;
    U waiter=REG(m),head=REG(m+20);
    if (REG(m)!=waiter || REG(m+20)!=head || REG(m+8)!=tag || REG(q)!=id ||
        REG(0xc14e1258u)!=q || REG(0xc09b0788u)!=worker) return 0;
    return (id<<16) | ((waiter==0xc15bc2b0u+116*worker)<<24) | ((head!=0)<<25);
}
static U state(U id)
{
    return id && id<=500 ? BYTE(0xc15bc2b0u+0x74u*id+0x23) : 255;
}
#ifdef LAB_B612
static U saver_flags(U id,U task)
{
    if (!id || id>150 || !task || task>500) return 0;
    U m=0xc15d5cfcu+28*id,tag=REG(m+8),waiter=REG(m),head=REG(m+20);
    if (!tag || REG(m)!=waiter || REG(m+20)!=head || REG(m+8)!=tag ||
        REG(0xc140e790u)!=id || REG(0xc09b0690u)!=task) return 0;
    return (1u<<26) | ((waiter==0xc15bc2b0u+116*task)<<27) | ((head!=0)<<28);
}
#endif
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
    f->worker=REG(0xc09b0788u); f->queue=REG(0xc14e1258u);
    f->saver=REG(0xc09b0690u); f->new_box=REG(0xc140e790u);
#ifdef LAB_B613C
    /* Fixed RAM words only: no pointer chasing, no change to storage. */
    f->old_box=REG(0xc15a6c40u+0x1964u);
    f->event=REG(0xc15a6c40u+0x5c4u);
    f->sem=REG(0xc1409408u);
#elif defined(LAB_B612L)
    f->old_box=slots();
#else
    f->old_box=REG(0xc140e784u); f->event=REG(0xc140e718u);
    f->sem=REG(0xc140e5ccu);
#endif
#ifndef LAB_B612
    f->mode=REG(0xc15747e8u);
    f->remaining=REG(0xc1574808u); f->shadow=REG(0xc1594c90u);
    f->irq=BYTE(0xc1594ca3u);
#endif
    U w=state(f->worker), s=state(f->saver);
    if (REG(0xc09b0788u)!=f->worker) w=255;
    if (REG(0xc09b0690u)!=f->saver) s=255;
    f->states=w|(s<<8)|mailbox(f->queue,f->worker);
#ifdef LAB_B612
    f->states|=saver_flags(f->new_box,f->saver);
#ifdef LAB_B612L
    f->event=slots(); f->sem=RAM->log.wait_save_ms;
#endif
#endif
}
#ifdef LAB_B616
#include "gate_b616.h"
#endif
static int changed(const struct frame *f,volatile const struct frame *p)
{
    /* Ignore fluctuating DAT line levels only for event selection. */
    return f->first!=p->first || f->last!=p->last || f->dma!=p->dma || f->dma_end!=p->dma_end ||
        ((f->present^p->present)&0xffffu) || f->status!=p->status || f->enable!=p->enable ||
        f->signal!=p->signal || f->clock!=p->clock || f->host!=p->host || f->live!=p->live ||
        f->pending_new!=p->pending_new || f->pending_old!=p->pending_old || f->shot!=p->shot ||
        f->worker!=p->worker || f->queue!=p->queue || f->saver!=p->saver ||
        f->new_box!=p->new_box || f->old_box!=p->old_box || f->event!=p->event ||
        f->sem!=p->sem ||
#ifndef LAB_B612
        f->mode!=p->mode || f->remaining!=p->remaining ||
        f->shadow!=p->shadow || f->irq!=p->irq ||
#endif
        f->states!=p->states;
}
static int ready(void)
{
    return CARD==1 && !NEW && !OLD && !(REG(M1_SD_SYS_REG)&3)
#ifdef LAB_B616
        && !USB_MODE && RAM->log.count && RAM->log.count<=SECONDS*PER_SEC
        && !(RAM->log.frames[RAM->log.count-1].shadow & B_USB)
#endif
        ;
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
    U saved=((U (*)(const char *,const void *,U))0x290d0)(REPORT_PATH,(const void *)r,sizeof(*r));
    BEEP(saved==1 && r->deleted && !r->status ? 2 : 4);
}
#ifdef LAB_B617
/* One copied token, no waiting in the OEM Worker. */
static void marker(U *arg)
{
    volatile struct report *r=&RAM->log;
#ifdef LAB_B618
    if (*arg==(r->task|0x10000u) && r->returned && !r->again)
        r->again=NOW()-r->start_ms;
#endif
    if (*arg==r->task && r->request && !r->ack)
        r->ack=NOW()-r->start_ms;
}
#endif
static void observe(void)
{
    volatile struct report *r=&RAM->log;
    U start=NOW(), prev=0, boundary=0, used=0;
#ifdef LAB_B618
    U previous_slots=slots(),quiet_since=0;
    r->baseline=previous_slots;
    r->slot_union=previous_slots;
    r->owner=0x4d454f; /* OEM, never transferred */
#elif defined(LAB_B617)
    U pending_seen=0,quiet_since=0;
#endif
#ifdef LAB_B616
    U sticky=0;
#endif
#ifdef LAB_B612
    U both=0,rd=0,wr=0,unknown=0;
#endif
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
#ifdef LAB_B616
        U psr;
        __asm__ volatile("mrs %0, cpsr":"=r"(psr));
        f.live|=((psr&255u)<<16)|((U)BYTE(0xc1401178u)<<24);
        f.queue=USB_MODE; /* mailbox was checked before reusing the slot */
        f.new_box=b616_gate(&f,r->cpsr,t-prev);
        sticky|=f.new_box;
        f.shadow=sticky;
#ifdef LAB_B617
        if ((f.new_box&I_TORN) && !r->torn_count++) {
            r->torn_ms=t; r->sys0=f.first; r->sys1=f.last;
            r->dma0=f.dma; r->dma1=f.dma_end;
        }
#ifdef LAB_B618
        U opened=slots();
        r->slot_union|=opened;
        if (opened!=previous_slots) r->slot_changes++;
        U veto=(f.new_box&0xffff) | ((opened||previous_slots!=opened)?0x10000u:0);
        previous_slots=opened;
        if (f.status&f.signal) r->irq_hits++;
        if (veto) quiet_since=t;
        if (!r->request && t>=3000 && t-quiet_since>=500 && !(sticky&B_USB)) {
            U token=r->task;
            r->request=t;
            POST(marker,&token,sizeof(token));
        } else if (r->ack && !r->returned && t>=r->ack) {
            if (!r->window_start) r->window_start=t;
            r->window_polls++;
            r->veto|=veto;
            if (t-r->window_start>=10000 && !(sticky&B_USB)) {
                U token=r->task|0x10000u;
                r->returned=t;
                POST(marker,&token,sizeof(token));
            }
        } else if (r->returned) {
            if (!r->window_end) {
                r->veto|=veto;
                r->window_polls++;
                if (r->again && t>=r->again) r->window_end=t;
            } else r->post_ack_veto|=veto;
        }
#else
        if (f.pending_new || f.pending_old) {
            pending_seen=1;
            if (r->returned && !r->again) r->again=t;
        }
        if (!pending_seen || (f.new_box&0xffff) || (sticky&B_USB) || !f.sem)
            quiet_since=t;
        else if (t-quiet_since>=250 && !NEW && !OLD && !USB_MODE) {
            if (!r->request) {
                U token=r->task;
                r->request=t;
                POST(marker,&token,sizeof(token));
                quiet_since=t;
            } else if (r->ack && !r->returned && t-r->ack>=250 && t>=r->ack)
                r->returned=t;
        }
#endif
#endif
#endif
        prev=t;
        r->polls++;
        if ((f.first&1) && f.first==f.last && (f.host || f.clock)) {
            if (f.present&0x200) r->read_polls++;
            if (f.present&0x100) r->write_polls++;
            if (f.status&2) r->complete_polls++;
        }
#ifdef LAB_B612
        /* Repurpose four words for cumulative poll counts, independent of frame drops. */
        if (f.saver && f.saver<=500 && !(f.states&(1u<<26))) unknown++;
        if (!f.pending_new && !f.pending_old && (f.states>>24)==13 &&
            (f.states&0xffff)==0x0202 && !NEW && !OLD) {
            both++;
            if ((f.first&1) && f.first==f.last && (f.host || f.clock)) {
                rd+=!!(f.present&0x200); wr+=!!(f.present&0x100);
            }
        }
        f.mode=both; f.remaining=rd; f.shadow=wr; f.irq=unknown;
#endif
        while (t>=boundary) { boundary+=1000; used=0; }
        U n=r->count;
        if (n>SECONDS*PER_SEC) goto quit;
        if (!used || (n && changed(&f,&r->frames[n-1]))) {
            /* Preserve first PER_SEC-1 events and latest transition. */
            if (used==PER_SEC && n) { r->dropped++; n--; }
            else used++;
            if (n>=SECONDS*PER_SEC) goto quit;
            volatile unsigned char *dst=(volatile unsigned char *)&r->frames[n];
            const unsigned char *src=(const unsigned char *)&f;
            for (U j=0;j<sizeof(f);j++) dst[j]=src[j];
            r->count=n+1;
        }
        if (WAIT(1)) { r->status=2; break; }
    }
#ifdef LAB_B612
    if (r->count && r->count<=SECONDS*PER_SEC) {
        volatile struct frame *last=&r->frames[r->count-1];
        last->mode=both; last->remaining=rd; last->shadow=wr; last->irq=unknown;
    }
#endif
    /* Bounded quiet check, not proof of flush or controller ownership. */
    U end=NOW(),quiet=end;
    for (U i=0;i<600;i++) {
        U now=NOW();
        if (!intact() || CARD!=1 || now-end>5000) break;
#ifdef LAB_B616
        if (USB_MODE || (sticky&B_USB)) break;
#endif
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
#ifdef LAB_B616
    if (USB_MODE) return 0;
#endif
    a->log.magic=REPORT_MAGIC; a->log.version=1; a->log.cpsr=cpsr;
#ifdef LAB_B612L
    /* Scratch until sampling ends, then replaced by actual save delay. */
    a->log.wait_save_ms=calibrate();
    if (a->log.wait_save_ms==2) { BEEP(4); return 0; }
#endif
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
