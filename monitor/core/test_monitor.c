#include "monitor.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "line %d: %s\n", __LINE__, #expr); exit(1); \
} } while (0)

static uint8_t tx[YL_FRAME_MAX];

static void expect(size_t n, uint8_t type, uint16_t seq,
                   const uint8_t *payload, size_t len)
{
    yl_parser_t parser = {0};
    yl_frame_t frame = {0};
    CHECK(n == len + 12 && n <= sizeof tx);
    for (size_t i = 0; i < n; ++i)
        CHECK(yl_frame_feed(&parser, tx[i], &frame) == (i + 1 == n));
    CHECK(frame.type == type && frame.seq == seq && frame.len == len);
    CHECK(!len || !memcmp(payload, frame.payload, len));
}

static size_t poll_mon(yl_mon_t *m, uint32_t now, const uint8_t *rx, size_t n)
{
    return yl_mon_step(m, now, true, rx, n, tx, sizeof tx);
}

static void requests(void)
{
    yl_mon_t m;
    uint8_t buf[YL_FRAME_MAX], data[YL_PAYLOAD_MAX];
    yl_mon_init(&m, 0);
    for (size_t i = 0; i < sizeof data; ++i) data[i] = (uint8_t)(i * 3u);
    CHECK(yl_frame_encode(buf, sizeof buf, YL_PING, 65535, data, sizeof data) == sizeof buf);
    for (size_t i = 0; i < sizeof buf - 1; ++i)
        CHECK(!poll_mon(&m, 0, &buf[i], 1));
    tx[0] = 0;
    CHECK(!yl_mon_step(&m, 0, true, buf + sizeof buf - 1, 1, tx, sizeof tx - 1));
    CHECK(tx[0] == 0 && !m.valid_requests);
    expect(poll_mon(&m, 0, NULL, 0), YL_PING | YL_RESPONSE, 65535, data, sizeof data);

    const uint8_t ignore[] = {YL_HELLO, YL_STATUS, YL_HEARTBEAT, YL_LOG,
                              YL_PING | YL_RESPONSE, 255};
    for (size_t i = 0; i < sizeof ignore; ++i) {
        size_t n = yl_frame_encode(buf, sizeof buf, ignore[i], 0, data, 1);
        CHECK(!poll_mon(&m, 0, buf, n));
    }
    CHECK(yl_frame_encode(buf, sizeof buf, YL_HELLO, 0x1234, NULL, 0) == 12);
    CHECK(yl_frame_encode(buf + 12, sizeof buf - 12, YL_PING, 2, NULL, 0) == 12);
    expect(poll_mon(&m, 1, buf, 24), YL_HELLO | YL_RESPONSE, 0x1234,
           (const uint8_t *)"MON-01", 6);
    expect(poll_mon(&m, 1, NULL, 0), YL_PING | YL_RESPONSE, 2, NULL, 0);
    CHECK(m.valid_requests == 3);
}

static void recovery(void)
{
    yl_mon_t m;
    uint8_t buf[32] = {'Y','L',1,YL_PING,0,0,20,0};
    yl_mon_init(&m, 0);
    CHECK(yl_frame_encode(buf + 8, 12, YL_PING, 1, NULL, 0) == 12);
    CHECK(yl_frame_encode(buf + 20, 12, YL_STATUS, 2, NULL, 0) == 12);
    buf[2] = 2;
    CHECK(!poll_mon(&m, 0, buf, 8));
    buf[2] = 1;
    expect(poll_mon(&m, 0, buf, sizeof buf), YL_PING | YL_RESPONSE, 1, NULL, 0);
    const uint8_t status[16] = {1,2,0,0, 2,0,0,0, 1,0,0,0, 1,0,0,0};
    expect(poll_mon(&m, 513, NULL, 0), YL_STATUS | YL_RESPONSE, 2, status, 16);
}

static void heartbeat(void)
{
    yl_mon_t m;
    uint8_t ping[12];
    uint32_t start = UINT32_MAX - 499u;
    yl_mon_init(&m, start);
    CHECK(yl_frame_encode(ping, sizeof ping, YL_PING, 1, NULL, 0) == 12);
    CHECK(!poll_mon(&m, start, NULL, 0));
    CHECK(!poll_mon(&m, 499, NULL, 0));
    expect(poll_mon(&m, 500, ping, 12), YL_PING | YL_RESPONSE, 1, NULL, 0);
    const uint8_t first[16] = {0xe8,3,0,0, 1};
    expect(poll_mon(&m, 500, NULL, 0), YL_HEARTBEAT, 1, first, 16);
    const uint8_t late[16] = {0xa0,0xf,0,0, 1};
    expect(poll_mon(&m, 3500, NULL, 0), YL_HEARTBEAT, 2, late, 16);
    CHECK(!poll_mon(&m, 3500, ping, 6));
    CHECK(!yl_mon_step(&m, 4500, false, NULL, 0, NULL, 0));
    CHECK(!poll_mon(&m, 5500, ping + 6, 6));
    CHECK(!poll_mon(&m, 6499, NULL, 0));
    const uint8_t reconnected[16] = {0x58,0x1b,0,0, 1};
    expect(poll_mon(&m, 6500, NULL, 0), YL_HEARTBEAT, 1, reconnected, 16);
}

int main(void)
{
    requests();
    recovery();
    heartbeat();
    puts("MON-01 requests, recovery and heartbeat passed");
    return 0;
}
