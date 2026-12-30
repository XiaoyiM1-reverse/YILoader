#include "yl_log_frame.h"
#include "betterm1/log.h"

#include <stdio.h>
#include <string.h>

static unsigned failures;
#define CHECK(x) do { if (!(x)) { ++failures; fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #x); } } while (0)

static int decode(const uint8_t *wire, size_t size, yl_frame_t *out)
{
    yl_parser_t parser = {0};
    int ready = 0;
    for (size_t i = 0; i < size; ++i) ready |= yl_frame_feed(&parser, wire[i], out);
    return ready;
}

int main(void)
{
    yl_log_frame_state_t state = {0};
    uint8_t wire[YL_FRAME_MAX];
    yl_frame_t decoded = {0};
    static uint8_t input[BETTERM1_LOG_CAPACITY - 1];
    for (size_t i = 0; i < sizeof input; ++i) input[i] = (uint8_t)i;

    betterm1_log_init(NULL, NULL);
    CHECK(yl_monitor_log_frame_build(&state, wire, sizeof wire, 1) == 0);
    CHECK(betterm1_log_write(input, sizeof input) == sizeof input);
    size_t n = yl_monitor_log_frame_build(&state, wire, sizeof wire, 200);
    size_t first = sizeof input > 128 ? 128 : sizeof input;
    CHECK(n == first + 12 && state.next_seq == 1);
    CHECK(n <= 140 && decode(wire, n, &decoded));
    CHECK(decoded.type == YL_LOG && decoded.seq == 0 && decoded.len == first);
    CHECK(!memcmp(decoded.payload, input, first));

    betterm1_log_init(NULL, NULL);
    CHECK(betterm1_log_write("R", 1) == 1);
    CHECK(yl_monitor_log_frame_build(&state, wire, 12, 1) == 0);
    CHECK(state.next_seq == 1);
    CHECK(yl_monitor_log_frame_build(&state, wire, sizeof wire, 1) == 13);
    CHECK(decode(wire, 13, &decoded) && decoded.len == 1 && decoded.seq == 1);

    betterm1_log_init(NULL, NULL);
    CHECK(betterm1_log_write(input, sizeof input) == sizeof input);
    CHECK(betterm1_log_write(input, 10) == 0);
    CHECK(yl_monitor_log_frame_dropped(&state) == 1);
    size_t sent = 0;
    while ((n = yl_monitor_log_frame_build(&state, wire, sizeof wire, 128)) != 0) {
        CHECK(n >= 13 && n <= 140);
        CHECK(decode(wire, n, &decoded) && decoded.type == YL_LOG);
        sent += decoded.len;
    }
    CHECK(sent == sizeof input);
    CHECK(!failures);
    return failures ? 1 : 0;
}
