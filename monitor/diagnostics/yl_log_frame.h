#ifndef YL_LOG_FRAME_H
#define YL_LOG_FRAME_H

#include <stddef.h>
#include <stdint.h>

#include "yl_frame.h"

typedef struct {
    uint16_t next_seq;
} yl_log_frame_state_t;

/* Returns complete wire bytes (payload + 12), or 0 without consumption.
 * Builds one type-5 frame into caller-owned storage. budget is capped at 128;
 * frame is at most 140 bytes. A successful build consumes payload from SDK ring;
 * caller owns transport progress/partial sends. Serialize with other ring consumers.
 * On short buffer, queued bytes remain and the call returns zero. */
size_t yl_monitor_log_frame_build(yl_log_frame_state_t *state,
                                  uint8_t *frame, size_t cap, size_t budget);
uint32_t yl_monitor_log_frame_dropped(const yl_log_frame_state_t *state);

#endif
