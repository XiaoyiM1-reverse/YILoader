#ifndef YL_FRAME_H
#define YL_FRAME_H

#include <stddef.h>
#include <stdint.h>

#define YL_PAYLOAD_MAX 128u
#define YL_FRAME_MAX (8u + YL_PAYLOAD_MAX + 4u)

enum {
    YL_HELLO = 1, YL_PING = 2, YL_STATUS = 3,
    YL_HEARTBEAT = 4, YL_LOG = 5, YL_RESPONSE = 0x80
};

typedef struct {
    uint8_t type;
    uint16_t seq, len;
    uint8_t payload[YL_PAYLOAD_MAX];
} yl_frame_t;

/* Zero-initialize one per stream. Single owner; no heap or global state. */
typedef struct {
    uint32_t crc_errors, header_errors;
    uint16_t used;
    uint8_t bytes[YL_FRAME_MAX];
} yl_parser_t;

/* Non-overlapping buffers. Returns wire length, or zero without writing. */
size_t yl_frame_encode(uint8_t *dst, size_t cap, uint8_t type, uint16_t seq,
                       const uint8_t *payload, size_t len);

/* Returns 1 only for a complete valid frame. Dispatch/type checks are external.
 * If a corrupt length swallowed multiple frames, drain after each success
 * until zero to retrieve any more without waiting for another byte. */
int yl_frame_feed(yl_parser_t *rx, uint8_t byte, yl_frame_t *out);
int yl_frame_drain(yl_parser_t *rx, yl_frame_t *out);

#endif
