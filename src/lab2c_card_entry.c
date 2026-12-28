#include "lab2c_flow.h"
#include "lab2c_card_binding.h"
#include "lab2c_diag.h"

/* Supplied by the 3.2-f2 board implementation, not by the model or gate. */
extern const struct lc_backend lc_f2_backend;
extern int lc_f2_return_to_oem(uint32_t stage);
extern void lc_f2_finish(uint32_t result, const struct lc_report *)
    __attribute__((noreturn));

struct card_slot {
    uint32_t stack[1024];
    struct lc_report report;
    uint8_t tail[512];
    uint32_t started;
    volatile uint32_t worker_passed;
};

struct card_slot lc_card_slot __attribute__((section(".yldata.lab2c"), aligned(32))) = {0};
_Static_assert(LC_BIND_REPORT_BLOCKS == LC_REPORT_BLOCKS, "report extent mismatch");
_Static_assert(__builtin_offsetof(struct card_slot, report) == 4096, "entry stack size");

#define CARD_SLOT ((struct card_slot *)((uintptr_t)&lc_card_slot + 0x40000000u))
#define OEM_WAIT ((int (*)(uint32_t))0x1967ec)
#define OEM_POST ((int (*)(void (*)(uint32_t *), const uint32_t *, uint32_t))0x26c8c)

#ifdef LC_DIAG
struct diag_record { uint32_t magic, tag, seq, stage, index, result, check; };
#define DIAG ((volatile struct diag_record *)0x415ec800u)
#define SAVE_DIAG ((uint32_t (*)(const char *,const void *,uint32_t))0x290d0)
#define DIAG_MAGIC 0x3144474cu
/* Separate from loaded image; the build checks the lower boundary. */
static int arm_present(void)
{
    uint32_t h[4];
    for (unsigned i=0;i<4;++i) ((volatile uint32_t *)h)[i]=0;
    if (((int (*)(uint32_t *,const char *,uint32_t))0xf06d0)(h,"\\LC2ARM.BIN",0))
        return 0;
    ((int (*)(uint32_t *))0x1ac3c)(h);
    return 1;
}
static uint32_t check(uint32_t seq,uint32_t stage,uint32_t index,uint32_t result)
{ return 0u-(DIAG_MAGIC+LC_DIAG_TAG+seq+stage+index+result); }
static int valid(volatile const struct diag_record *r)
{
    return r->magic==DIAG_MAGIC && r->tag==LC_DIAG_TAG && r->seq &&
           r->seq<1024 && r->stage>=D_ARM && r->stage<=D_WAIT_IDLE &&
           r->check==check(r->seq,r->stage,r->index,r->result);
}
static volatile const struct diag_record *latest(void)
{
    int a=valid(DIAG), b=valid(DIAG+1);
    return b && (!a || DIAG[1].seq>DIAG[0].seq) ? DIAG+1 : a ? DIAG : 0;
}
void lc_diag(uint32_t stage,uint32_t index,uint32_t result)
{
    volatile const struct diag_record *prev=latest();
    uint32_t seq=prev ? prev->seq+1 : 1;
    volatile struct diag_record *r=DIAG+(seq&1u);
    uint32_t zero=0;
    r->magic=0; r->tag=LC_DIAG_TAG; r->seq=seq; r->stage=stage;
    r->index=index; r->result=result; r->check=check(seq,stage,index,result);
    __asm__ volatile("mcr p15,0,%0,c7,c10,4" :: "r"(zero) : "memory");
    r->magic=DIAG_MAGIC;
    __asm__ volatile("mcr p15,0,%0,c7,c10,4" :: "r"(zero) : "memory");
}
#endif

static void worker_marker(uint32_t *unused)
{
    (void)unused;
#ifdef LC_DIAG
    lc_diag(D_WORKER,0,0);
    volatile const struct diag_record *r=latest();
    if (!r || SAVE_DIAG("\\LC2ARM.BIN",(const void *)r,sizeof *r)!=1) return;
#endif
    CARD_SLOT->worker_passed = 1;
}

#ifdef LC_DIAG
static void worker_save_failure(uint32_t *unused)
{
    (void)unused;
    if (SAVE_DIAG("\\LC2DIAG.BIN",(const void *)DIAG,2u*sizeof *DIAG)==1) {
        DIAG[0].magic=0; DIAG[1].magic=0;
    }
}
#endif

static void card_task(void)
{
    struct card_slot *slot = CARD_SLOT;
    uint32_t marker = 0;
    /* The new task can be scheduled before the module loader has returned.
       A marker executed by that same Worker establishes the ordering only;
       it does not fence other work or establish SD ownership. Enqueue from
       this task too, so a full queue does not block its own consumer. */
    if (!OEM_POST(worker_marker, &marker, sizeof marker)) {
        for (uint32_t i = 0; i < 500 && !slot->worker_passed; ++i) {
            if (OEM_WAIT(10)) break;
        }
    }
    if (!slot->worker_passed) {
        lc_diag(D_WORKER,0,LC_NOT_PROVEN);
        ((void (*)(void))0x32a0)();
        for (;;) { }
    }
    const struct lc_card_plan plan = {
        LC_BIND_SECTORS, LC_BIND_SOURCE_LBA, LC_BIND_REPORT_LBA,
        1000000u, 1000000u, 1000000u, lc_bound_reference, slot->tail
    };
    uint32_t result = lc_run_card(&slot->report, &lc_f2_backend, &plan);
    if (result && lc_f2_return_to_oem(slot->report.stage)) {
        /* The backend proved the failure did not change Host state and
           restored the original CPU interrupt mask before OEM services. */
#ifdef LC_DIAG
        (void)OEM_POST(worker_save_failure,&marker,sizeof marker);
#endif
        ((void (*)(void))0x32a0)();
        for (;;) { }
    }
    /* Ownership has changed or the board has identified a terminal failure. */
    lc_f2_finish(result, &slot->report);
}

uint32_t yl_entry(uint32_t cpsr)
{
    volatile struct card_slot *slot = CARD_SLOT;
    if ((cpsr & 0x3fu) != 0x13u || slot->started) return 0;
    slot->started = 1;
#ifdef LC_DIAG
    volatile const struct diag_record *previous=latest();
    /* On warm reload, export evidence only. Do not automatically retest. */
    if (previous) {
        if (SAVE_DIAG("\\LC2DIAG.BIN",(const void *)DIAG,2u*sizeof *previous)==1) {
            DIAG[0].magic=0; DIAG[1].magic=0;
        }
        return 1;
    }
    /* The pre-handoff file also guards against retry after RAM loss. */
    if (arm_present()) return 1;
    lc_diag(D_ARM,0,0);
#endif
    /* plus_load runs in File Worker. Do not drain the Worker from itself. */
    uint32_t params[8] = {0, 0x21, (uintptr_t)card_task, 0x13,
                          sizeof slot->stack, 0, 0, (uintptr_t)slot->stack};
    int id = ((int (*)(uint32_t *))0x2eac)(params);
    if (id <= 0 || id > 500) return 0;
    if (((int (*)(uint32_t, uint32_t))0x312c)((uint32_t)id, 0)) {
        ((int (*)(uint32_t))0x3048)((uint32_t)id);
        return 0;
    }
    return 1;
}
