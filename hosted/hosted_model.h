#ifndef YL_HOSTED_MODEL_H
#define YL_HOSTED_MODEL_H

#include <stdint.h>
#include "bsp/sd_poll.h"

/* Emulator fixture ABI. No discovered camera addresses or permissions. */
enum yl_hosted_status {
    YLH_OK, YLH_ARGUMENT, YLH_MOUNT, YLH_OPEN, YLH_SIZE, YLH_LOAD,
    YLH_CLOSE, YLH_UNMOUNT
};
struct yl_hosted_input {
    const struct sd_io *io;
    uint32_t sectors, rca, image_size, crc32, ticks;
};
struct yl_hosted_report {
    uint32_t fat_result, module_status, reads;
    int32_t module_result;
    uint32_t log_size;
    char log[16];
};

/* One synchronous entry; caller owns all input/output and already selected SD.
 * Fresh output and drive-0 binding for each run; calls must not overlap. */
enum yl_hosted_status yl_hosted_model_run(const struct yl_hosted_input *,
                                          struct yl_hosted_report *);
#endif
