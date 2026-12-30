#include "stream.h"
#include "../../monitor/transport/yl_frame.h"
#include "../../loader/online/yl_online.h"

static yl_parser_t parser;

void yl_stream_reset(void) {
    parser.used = 0;
    parser.header_errors = parser.crc_errors = 0;
    yl_disconnect();
}

size_t yl_stream_byte(uint8_t byte, uint8_t *out) {
    yl_frame_t frame;
    if (!out || !yl_frame_feed(&parser, byte, &frame)) return 0;
    uint8_t response[YL_PAYLOAD_MAX];
    size_t n = 0;
    int rc;
#ifdef YL_DEBUG02
    extern int debug_request(uint8_t, const uint8_t *, size_t, uint8_t *, size_t *);
#ifdef YL_SD_SNAPSHOT
    if (frame.type >= 0x30 && frame.type <= 0x37)
#elif defined(YL_RAM4)
    if (frame.type >= 0x30 && frame.type <= 0x36)
#else
    if (frame.type >= 0x30 && frame.type <= 0x33)
#endif
        rc = debug_request(frame.type, frame.payload, frame.len, response+1, &n);
    else
#endif
    if (frame.type >= 0x20 && frame.type <= 0x25)
        rc = yl_request(frame.type, frame.payload, frame.len, response+1, &n);
    else return 0;
    if (n > 124 || rc < 0 || rc > 255) rc = 5;
    if (rc) n = 0;
    response[0] = (uint8_t)rc;
    return yl_frame_encode(out, YL_FRAME_MAX, frame.type | YL_RESPONSE,
                           frame.seq, response, n+1);
}
