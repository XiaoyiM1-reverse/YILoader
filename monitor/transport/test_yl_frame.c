#include "yl_frame.h"
#include <stdio.h>
#include <string.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "%d: %s\n", __LINE__, #x); return 1; } } while (0)

/* Python struct.pack('<2sBBHH', b'YL', 1, 2, 0x1234, 3) + b'abc', zlib.crc32 */
static const uint8_t ping[] = {
    'Y', 'L', 1, 2, 0x34, 0x12, 3, 0, 'a', 'b', 'c', 0x8c, 0x66, 0x5b, 0x26
};

static int feed(yl_parser_t *rx, const uint8_t *data, size_t n, yl_frame_t *f)
{
    int count = 0;
    for (size_t i = 0; i < n; ++i)
        count += yl_frame_feed(rx, data[i], f);
    return count;
}

int main(void)
{
    yl_parser_t rx = {0};
    yl_frame_t f = {0};
    uint8_t data[YL_PAYLOAD_MAX], wire[YL_FRAME_MAX] = {0};
    CHECK(!yl_frame_encode(wire, sizeof wire, 1, 0, NULL, 1));
    CHECK(!yl_frame_encode(wire, sizeof wire, 1, 0, ping, 129));
    CHECK(!yl_frame_encode(wire, sizeof wire, 1, 0, ping, SIZE_MAX));
    CHECK(!yl_frame_encode(wire, 11, 1, 0, NULL, 0));
    CHECK(wire[0] == 0);
    CHECK(yl_frame_encode(wire, sizeof wire, YL_PING, 0x1234, ping + 8, 3) == sizeof ping);
    CHECK(!memcmp(wire, ping, sizeof ping));
    for (size_t i = 0; i < sizeof data; ++i)
        data[i] = (uint8_t)i;
    memcpy(data, ping, sizeof ping); /* Nested magic is ordinary payload. */
    for (size_t len = 0; len <= sizeof data; ++len) {
        CHECK(!yl_frame_encode(wire, len + 11, 1, 0, data, len));
        size_t n = yl_frame_encode(wire, len + 12, YL_RESPONSE | YL_STATUS,
                                   UINT16_MAX, len ? data : NULL, len);
        CHECK(n == len + 12);
        CHECK(!feed(&rx, wire, n - 1, &f));
        CHECK(yl_frame_feed(&rx, wire[n - 1], &f) == 1);
        CHECK(f.type == 0x83 && f.seq == UINT16_MAX && f.len == len);
        CHECK(!memcmp(f.payload, data, len) && !rx.used);
    }
    const uint8_t noise[] = {0, 'Y', 'L', 2, 0, 0, 0, 0, 0,
                            'Y', 'L', 1, 2, 0, 0, 129, 0, 'Y', 'Y'};
    CHECK(!feed(&rx, noise, sizeof noise, &f));
    CHECK(feed(&rx, ping, sizeof ping, &f) == 1 && rx.header_errors == 2);
    memcpy(wire, ping, sizeof ping);
    wire[8] ^= 1;
    CHECK(!feed(&rx, wire, sizeof ping, &f) && rx.crc_errors == 1);
    CHECK(!feed(&rx, ping, sizeof ping - 2, &f));
    CHECK(feed(&rx, ping, sizeof ping, &f) == 1 && rx.crc_errors == 2);
    /* A plausible wrong length spans two complete valid frames. */
    memcpy(wire, ping, 8);
    wire[6] = 26;
    CHECK(!feed(&rx, wire, 8, &f));
    CHECK(!feed(&rx, ping, sizeof ping, &f));
    CHECK(feed(&rx, ping, sizeof ping, &f) == 1 && rx.crc_errors == 3);
    CHECK(yl_frame_drain(&rx, &f) == 1 && !rx.used);
    CHECK(!yl_frame_drain(&rx, &f));
    CHECK(f.type == YL_PING && f.seq == 0x1234 && f.len == 3 && !memcmp(f.payload, "abc", 3));
    printf("YL frame OK: zlib, lengths 0..128, malformed streams; parser=%zu frame=%zu\n",
           sizeof rx, sizeof f);
    return 0;
}
