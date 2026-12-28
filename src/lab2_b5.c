#include <stdint.h>
#include "bsp/m1_sd_config.h"
#include "bsp/m1_dma.h"
#include "bsp/sdhci.h"

typedef uint32_t U;
enum { BLOCK=65536, ROUNDS=4, LIMIT=96, STACK=4096 };
struct frame {
    U phase, first, src, dma, present, host, clock, caps, last;
#ifdef YL_B68
    U request, ack, pins, status, enable, signal, dma_end;
#endif
};
struct report {
    U magic, version, cpsr, status, rounds, count, task, deleted;
    struct frame before, after, samples[LIMIT];
#ifdef YL_B68
    struct frame returned[ROUNDS];
#endif
    U checksum;
};
#ifdef YL_B68
_Static_assert(sizeof(struct report)==6564, "B68 layout");
#define REPORT_MAGIC 0x38364259u
#define REPORT_PATH "\\YILOG\\YLB68.BIN"
#else
#define REPORT_MAGIC 0x35534259u
#define REPORT_PATH "\\YILOG\\YLB5.BIN"
#endif
struct area {
    U buffer[BLOCK/4], stack[STACK/4];
    U phase, stop, ready;
    struct report log;
};
static struct area slot __attribute__((section(".yldata.b5"),aligned(32),used))={0};
#define RAM ((volatile struct area *)((uintptr_t)&slot+0x40000000u))
#define REG(a) (*(volatile const U *)(uintptr_t)(a))
#define WAIT ((int (*)(U))0x1967ec)
#define DELETE ((int (*)(U))0x3048)

static void capture(volatile struct frame *f, U phase)
{
    f->phase=phase;
    f->first=REG(M1_SD_SYS_REG);
    f->src=REG(M1_SD_SOURCE_REG);
    f->dma=REG(M1_SD_DMA_BASE+M1_DMA_STATUS);
    f->present=REG(M1_SD_BASE+SDH_PRESENT);
    f->host=REG(M1_SD_BASE+SDH_HOST);
    f->clock=REG(M1_SD_BASE+SDH_CLOCK);
    f->caps=REG(M1_SD_BASE+SDH_CAPS);
#ifdef YL_B68
    f->request=REG(0x300a3080u);
    f->ack=REG(0x300a3004u);
    f->pins=REG(0x300807c0u);
    f->status=REG(M1_SD_BASE+SDH_STATUS);
    f->enable=REG(M1_SD_BASE+SDH_ENABLE);
    f->signal=REG(M1_SD_BASE+SDH_SIGNAL);
    f->dma_end=REG(M1_SD_DMA_BASE+M1_DMA_STATUS);
#endif
    f->last=REG(M1_SD_SYS_REG);
}

static void observe(void)
{
    volatile struct area *a=RAM;
    a->ready=1;
    for (U i=0;i<LIMIT && !a->stop;i++) {
        U p=a->phase;
        if (p) {
            U n=a->log.count;
            capture(&a->log.samples[n],p);
            if (p!=a->phase) a->log.samples[n].phase=0;
            a->log.count=n+1;
        }
        if (WAIT(1)) break;
    }
    ((void (*)(void))0x32a0)(); /* ext_tsk, no valid return LR */
    for (;;) WAIT(100);
}

static U run(U *h)
{
    volatile struct area *a=RAM;
    U pk[8]={0,0x21,(U)observe,0x13,STACK,0,0,(U)a->stack};
    int id=((int (*)(U *))0x2eac)(pk);
    if (id<=0 || id>500) return 3;
    a->log.task=id;
    if (((int (*)(U,U))0x312c)(id,0)) {
        a->log.deleted=DELETE(id)==0;
        return 4;
    }
    for (U i=0;i<10 && !a->ready;i++) WAIT(1);
    U status=a->ready ? 0 : 5;
    for (U i=1;i<=ROUNDS && !status;i++) {
        a->phase=i;
        int err=((int (*)(U *,void *,U))0x1acac)(h,(void *)a->buffer,BLOCK);
        a->phase=0;
        if (err || h[3]!=BLOCK) status=6;
        else {
#ifdef YL_B68
            capture(&a->log.returned[i-1],i);
#endif
            a->log.rounds=i;
        }
    }
    a->stop=1;
    volatile const uint8_t *state=(void *)(0xc15bc2b0u+0x74u*id+0x23);
    for (U i=0;i<30 && *state!=8;i++) WAIT(1);
    if (*state!=8) return 7;
    a->log.deleted=DELETE(id)==0;
    return a->log.deleted ? status : 8;
}

U yl_entry(U cpsr)
{
    volatile struct report *r=&RAM->log;
    U h[4];
    for (U i=0;i<4;i++) ((volatile U *)h)[i]=0;
    r->magic=REPORT_MAGIC; r->version=1; r->cpsr=cpsr;
    capture(&r->before,0);
    U status=1;
    if (!((int (*)(U *,const char *,U))0xf06d0)(h,"\\YLREAD.BIN",0)) {
        status=((U (*)(U *))0x1ac74)(h)==BLOCK*ROUNDS ? run(h) : 2;
        ((int (*)(U *))0x1ac3c)(h);
    }
    if (status==7) return 0; /* never serialize a potentially live buffer */
    capture(&r->after,0);
    r->status=status;
    U sum=0;
    for (U i=0;i<sizeof(*r)/4-1;i++) sum+=((volatile U *)r)[i];
    r->checksum=0u-sum;
    U saved=((U (*)(const char *,const void *,U))0x290d0)(REPORT_PATH,(const void *)r,sizeof(*r));
    U ok=saved==1 && !status;
    ((void (*)(U))0x14ebb4)(ok ? 2 : 4);
    return ok;
}
