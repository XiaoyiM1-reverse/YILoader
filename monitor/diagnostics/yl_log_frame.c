#include "yl_log_frame.h"

#include "betterm1/log.h"

enum { LOG_WIRE_MAX = 140u };

struct encode_ctx {
    yl_log_frame_state_t *state;
    uint8_t *frame;
    size_t cap;
    size_t frame_size;
};

static size_t encode_and_offer(const char *bytes, size_t size, void *opaque)
{
    struct encode_ctx *ctx = opaque;
    const size_t wire = yl_frame_encode(ctx->frame, ctx->cap, YL_LOG,
                                        ctx->state->next_seq,
                                        (const uint8_t *)bytes, size);
    if (!wire || wire > LOG_WIRE_MAX) return 0u;
    ctx->frame_size = wire;
    return size;
}

size_t yl_monitor_log_frame_build(yl_log_frame_state_t *state,
                                  uint8_t *frame, size_t cap, size_t budget)
{
    if (!state || !frame || !budget || cap < 12u) return 0u;
    if (budget > YL_PAYLOAD_MAX) budget = YL_PAYLOAD_MAX;
    struct encode_ctx offer = {state, frame, cap, 0u};
    const size_t accepted = betterm1_log_try_drain(encode_and_offer, &offer, budget);
    if (accepted) ++state->next_seq;
    return accepted ? offer.frame_size : 0u;
}

uint32_t yl_monitor_log_frame_dropped(const yl_log_frame_state_t *state)
{
    (void)state;
    return betterm1_log_dropped();
}
