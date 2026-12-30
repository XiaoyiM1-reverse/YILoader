#ifndef YL_MONITOR_H
#define YL_MONITOR_H

#include <stdbool.h>
#include "../transport/yl_frame.h"

/* Single polling owner, no heap. now is a wrapping millisecond tick. */
typedef struct {
    yl_parser_t parser;
    uint32_t start_ms, beat_ms, valid_requests;
    uint16_t beat_seq;
    bool connected;
} yl_mon_t;

void yl_mon_init(yl_mon_t *m, uint32_t now);

/* Poll with n=0 even while idle. Normally supply one byte per step and
 * cap >= YL_FRAME_MAX. A batch must fit in the remaining parser space.
 * Returns one complete frame or 0. Drain TX before polling again; poll
 * with n=0 to collect further buffered frames. On insufficient cap the
 * complete reply remains pending; retry with n=0 and a full TX buffer.
 * A disconnected step discards partial frames and resets the beat sequence.
 * HELLO(empty) -> "MON-01"; PING -> echo; STATUS(empty) and unsolicited
 * HEARTBEAT -> LE32 uptime_ms, valid_requests, crc_errors, header_errors.
 * Counters are cumulative since init, including the current valid request. */
size_t yl_mon_step(yl_mon_t *m, uint32_t now, bool connected,
                   const uint8_t *rx, size_t n, uint8_t *tx, size_t cap);

#endif
