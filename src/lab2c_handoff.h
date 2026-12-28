#ifndef LAB2C_HANDOFF_H
#define LAB2C_HANDOFF_H

#include "lab2c_flow.h"

/* Board-side operations. Each returns zero only after the named action
 * has completed. Drain runs while the old scheduler and IRQs still work. */
struct lc_platform {
    uint32_t (*fence)(void);
    uint32_t (*drain)(void);
    uint32_t (*isolate)(void);
    uint32_t (*settle_power)(void);
};

struct lc_handoff {
    const struct lc_platform *platform;
    uint32_t completed;
    uint32_t source_hz;
    uint32_t hardware_touched; /* Latched before the first SYS/Host write. */
};

uint32_t lc_handoff_step(void *, uint32_t, struct lc_observation *);
uint32_t lc_handoff_prepare(void *, struct sd_io *, struct m1_sd_diag *);

#endif
