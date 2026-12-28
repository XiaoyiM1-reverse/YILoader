#ifndef LAB2C_FLOW_H
#define LAB2C_FLOW_H
#include "bsp/m1_sd.h"
#include "bsp/sd_trace.h"

enum { LC_FENCE=1, LC_DRAIN, LC_ISOLATE, LC_CONFIGURE, LC_PREPARE, LC_OPEN, LC_READ };
enum { LC_NOT_PROVEN=0x100, LC_BAD_INPUT, LC_BAD_EVIDENCE, LC_REF_MISMATCH,
       LC_LAYOUT, LC_READBACK };
enum { LC_HANDOFF_EVENT=0x100, LC_TRACE_MAX=128 };

struct lc_observation { uint32_t proof, response, status, samples; };
struct lc_backend {
    void *ctx;
    /* 1: fence new work; 2: drain while scheduling/IRQ still work;
       3: isolate DMA/IRQ and original software; 4: configure identification.
       A zero result must include this stage's proof bit (not an idle sample).
       The backend bounds each step. A caller must stop, not resume original
       firmware, after a successful fence or any possibly mutating failure. */
    uint32_t (*step)(void *, uint32_t stage, struct lc_observation *);
    uint32_t (*prepare)(void *, struct sd_io *, struct m1_sd_diag *);
};

struct lc_report {
    uint32_t magic, version, size, stage, result, lba, sectors, count, dropped;
    struct m1_sd_diag diag;
    uint32_t raw_bytes, checksum;
    struct sd_trace_event trace[LC_TRACE_MAX];
    uint8_t raw[512];
};

_Static_assert(sizeof(struct lc_report)==4672, "Lab2-C report format");
/* r, when nonnull, is a writable report slot disjoint from the backend and
 * its state. Consume it after return; completion is not a hardware fence. */
void lc_run(struct lc_report *, const struct lc_backend *, uint32_t sectors,
            uint32_t lba, uint32_t open_budget, uint32_t read_budget);

enum { LC_REPORT_BLOCKS=(sizeof(struct lc_report)+511)/512 };
struct lc_card_plan {
    uint32_t sectors, source_lba, report_lba, open_budget, read_budget, write_budget;
    const uint8_t *reference; /* Independent, fresh per-run 512-byte test pattern. */
    uint8_t *tail; /* Dedicated 512-byte scratch, disjoint from everything above. */
};
/* Caller supplies a verified dedicated-card plan; this routine checks arithmetic
 * and source content, not whether an extent belongs to a partition. The stored
 * report describes the read. Zero means all writes and bytewise readback passed.
 * A zero sectors/LBAs plan selects the first-test CSD/MBR autodiscovery mode. */
uint32_t lc_run_card(struct lc_report *, const struct lc_backend *, const struct lc_card_plan *);
#endif
