#include "lab2c_flow.h"
#include "lab2c_diag.h"

static uint32_t le32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}

/* Deliberately accept only a conventional, single primary FAT32 partition. */
static int midpoint_ok(const uint8_t *mbr, uint32_t sectors, uint32_t midpoint)
{
    if (mbr[510]!=0x55 || mbr[511]!=0xaa || midpoint+LC_REPORT_BLOCKS>=sectors) return 0;
    const uint8_t *p=mbr+446;
    uint32_t start=le32(p+8), count=le32(p+12);
    if ((p[0] && p[0]!=0x80) || (p[4]!=0x0b && p[4]!=0x0c)) return 0;
#ifdef LC_G_RAW_CARD
    /* Explicit first-test exception: only the observed G: layout, only
       with the independent per-package marker and zero report extent. */
    if (sectors!=15278080u || midpoint!=7639040u || p[4]!=0x0b ||
        start!=8192u || count!=15269888u) return 0;
#else
    if (!start || !count || start>=midpoint || count>midpoint-start) return 0;
#endif
    for (unsigned i=16;i<64;++i) if (p[i]) return 0;
    return 1;
}

/* No retry, original-firmware call, or controller access before the backend
 * has explicitly completed all four stages. */
static uint32_t run(struct lc_report *r, const struct lc_backend *b, uint32_t sectors,
                    uint32_t lba, uint32_t open_budget, uint32_t read_budget,
                    const struct lc_card_plan *plan)
{
    if (!r) return LC_BAD_INPUT;
    /* Volatile clears keep this freestanding even when optimizing a reused slot. */
    volatile uint8_t *clear=(volatile uint8_t *)r;
    for (uint32_t i=0;i<sizeof *r;++i) clear[i]=0;
    struct sd_trace_log log = {r->trace, LC_TRACE_MAX, 0, 0};
    struct sd_card card = {0};
    struct sd_io io = {0};
    r->version=plan ? 2 : 1; r->size=sizeof *r;
    r->lba=lba; r->sectors=sectors; r->stage=LC_FENCE;
    r->result=LC_BAD_INPUT;
    const int discover=plan && !sectors && !lba && !plan->report_lba;
    uint32_t report_lba=plan ? plan->report_lba : 0;
    if (!b || !b->step || !b->prepare || (!discover && lba>=sectors) || open_budget<17 || read_budget<4)
        goto finish;
    if (plan) {
        if (!plan->reference || !plan->tail || plan->write_budget<6 || open_budget<19 ||
            (!discover && (!lba || !report_lba || sectors<LC_REPORT_BLOCKS ||
            (sectors & 1023u) || plan->report_lba>sectors-LC_REPORT_BLOCKS ||
            (lba>=report_lba && lba-report_lba<LC_REPORT_BLOCKS))))
            goto finish;
        uint8_t present=0;
        for (uint32_t i=0;i<512;++i) present |= plan->reference[i];
        if (!present) goto finish;
    }
    for (uint32_t stage=LC_FENCE; stage<=LC_CONFIGURE; ++stage) {
        struct lc_observation obs;
        obs.proof=0; obs.response=0; obs.status=0; obs.samples=0;
        __asm__ volatile("" : "+m"(obs));
        r->stage=stage;
        lc_diag(D_HANDOFF,stage,UINT32_MAX);
        r->result=b->step(b->ctx, stage, &obs);
        if (!r->result && obs.proof!=(1u<<(stage-1))) r->result=LC_NOT_PROVEN;
        log.events[log.count++]=(struct sd_trace_event){LC_HANDOFF_EVENT,stage,0,obs.proof,
            obs.response,obs.status,obs.samples,r->result};
        lc_diag(D_HANDOFF,stage,r->result);
        if (r->result) goto finish;
    }
    r->stage=LC_PREPARE;
    lc_diag(D_PREPARE,0,UINT32_MAX);
    r->result=b->prepare(b->ctx, &io, &r->diag);
    lc_diag(D_PREPARE,0,r->result);
    if (r->result) goto finish;
    r->stage=LC_OPEN;
    lc_diag(D_OPEN,0,UINT32_MAX);
    r->result=discover ? sd_open_hc_discover(&card,&io,open_budget,&log) :
              plan ? sd_open_hc_verified(&card,&io,sectors,open_budget,&log) :
                     sd_open_hc_traced(&card,&io,sectors,open_budget,&log);
    lc_diag(D_OPEN,0,r->result);
    if (r->result) goto finish;
    if (discover) {
        /* The report format describes the reference read; keep the layout
           probe out of that trace, and preserve the now-resolved capacity. */
        sectors=card.sectors;
        lba=sectors>>1;
        report_lba=lba+1;
        r->lba=lba; r->sectors=sectors;
        if (log.count && log.events[4].kind==SD_TRACE_OPEN_BEGIN) log.events[4].arg=sectors;
        lc_diag(D_MBR,0,UINT32_MAX);
        r->result=sd_read_sector(&card,0,plan->tail,read_budget);
        if (!r->result && !midpoint_ok(plan->tail,sectors,lba)) r->result=LC_LAYOUT;
        lc_diag(D_MBR,0,r->result);
        if (r->result) goto finish;
    }
    /* Keep room for READ_BEGIN, idle/completion waits, COMMAND, buffer-ready,
       DATA and transfer wait. Do not issue CMD17 if evidence cannot fit. */
    if (log.dropped || LC_TRACE_MAX-log.count<7u) {
        r->result=LC_BAD_EVIDENCE;
        goto finish;
    }
    r->stage=LC_READ;
    lc_diag(D_REF,lba,UINT32_MAX);
    uint32_t before=log.count;
    r->result=sd_read_sector_traced(&card,lba,r->raw,read_budget,&log);
    for (uint32_t i=before;i<log.count;++i) {
        const struct sd_trace_event *e=&log.events[i];
        if (e->kind==SD_TRACE_DATA && e->cmd==17 && e->arg==lba && e->flags==512)
            r->raw_bytes=512;
    }
    if (!r->result && (!r->raw_bytes || log.dropped)) r->result=LC_BAD_EVIDENCE;
    if (plan && !r->result) {
        for (uint32_t i=0;i<512;++i) {
            if (r->raw[i]!=plan->reference[i]) { r->result=LC_REF_MISMATCH; break; }
        }
    }
    lc_diag(D_REF,lba,r->result);
finish:
    r->count=log.count; r->dropped=log.dropped;
    const uint8_t *p=(const uint8_t *)r;
    const uint32_t magic=0x3143324cu;
    uint32_t sum=magic;
    for (uint32_t i=0;i<sizeof *r;i+=4)
        sum+=(uint32_t)p[i] | ((uint32_t)p[i+1]<<8) | ((uint32_t)p[i+2]<<16) | ((uint32_t)p[i+3]<<24);
    r->checksum=0u-sum;
    /* Publish the final marker last. The target exporter must read after return. */
    __asm__ volatile("" ::: "memory");
    r->magic=magic;
    if (!plan || r->result) return r->result;

    /* Write the header block last so a fresh extent has no published header
       until its body has been written. Never resume a partial sequence. */
    if (discover) {
        for (uint32_t i=0;i<LC_REPORT_BLOCKS;++i) {
            lc_diag(D_ZERO,i,UINT32_MAX);
            uint32_t rc=sd_read_sector(&card,report_lba+i,plan->tail,read_budget);
            if (!rc) for (uint32_t j=0;j<512;++j)
                if (plan->tail[j]) { rc=LC_LAYOUT; break; }
            lc_diag(D_ZERO,i,rc);
            if (rc) return rc;
        }
    }
    for (uint32_t i=1;i<LC_REPORT_BLOCKS;++i) {
        const uint8_t *src=p+i*512;
        if (i==LC_REPORT_BLOCKS-1) {
            volatile uint8_t *tail=plan->tail;
            for (uint32_t j=0;j<512;++j) tail[j]=j<sizeof *r-i*512 ? src[j] : 0;
            src=plan->tail;
        }
        lc_diag(D_WRITE,i,UINT32_MAX);
        uint32_t rc=sd_write_sector(&card,report_lba+i,src,plan->write_budget);
        lc_diag(D_WRITE,i,rc);
        if (rc) return rc;
    }
    lc_diag(D_WRITE,0,UINT32_MAX);
    uint32_t rc=sd_write_sector(&card,report_lba,p,plan->write_budget);
    lc_diag(D_WRITE,0,rc);
    if (rc) return rc;
    for (uint32_t i=0;i<LC_REPORT_BLOCKS;++i) {
        lc_diag(D_READBACK,i,UINT32_MAX);
        rc=sd_read_sector(&card,report_lba+i,plan->tail,read_budget);
        if (!rc) for (uint32_t j=0;j<512;++j) {
            uint32_t off=i*512+j;
            if (plan->tail[j]!=(off<sizeof *r ? p[off] : 0)) { rc=LC_READBACK; break; }
        }
        lc_diag(D_READBACK,i,rc);
        if (rc) return rc;
    }
    return 0;
}

void lc_run(struct lc_report *r, const struct lc_backend *b, uint32_t sectors,
            uint32_t lba, uint32_t open_budget, uint32_t read_budget)
{
    (void)run(r,b,sectors,lba,open_budget,read_budget,0);
}

uint32_t lc_run_card(struct lc_report *r, const struct lc_backend *b, const struct lc_card_plan *plan)
{
    if (!plan) return LC_BAD_INPUT;
    return run(r,b,plan->sectors,plan->source_lba,plan->open_budget,plan->read_budget,plan);
}
