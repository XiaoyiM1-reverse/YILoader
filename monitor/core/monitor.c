#include "monitor.h"

static void put32(uint8_t *p, uint32_t v)
{
    for (unsigned i = 0; i < 4; ++i)
        p[i] = (uint8_t)(v >> (8u * i));
}

static size_t status_frame(const yl_mon_t *m, uint32_t now, uint8_t type,
                           uint16_t seq, uint8_t *tx, size_t cap)
{
    uint8_t data[16];
    put32(data, now - m->start_ms);
    put32(data + 4, m->valid_requests);
    put32(data + 8, m->parser.crc_errors);
    put32(data + 12, m->parser.header_errors);
    return yl_frame_encode(tx, cap, type, seq, data, sizeof data);
}

void yl_mon_init(yl_mon_t *m, uint32_t now)
{
    if (!m) return;
    m->parser.used = 0;
    m->parser.header_errors = m->parser.crc_errors = 0;
    m->start_ms = m->beat_ms = now;
    m->valid_requests = 0;
    m->beat_seq = 0;
    m->connected = false;
}

size_t yl_mon_step(yl_mon_t *m, uint32_t now, bool connected,
                   const uint8_t *rx, size_t n, uint8_t *tx, size_t cap)
{
    static const uint8_t hello[] = "MON-01";
    yl_frame_t f;
    if (!m) return 0;
    if (!connected) {
        m->connected = false;
        m->parser.used = 0;
        m->beat_seq = 0;
        return 0;
    }
    if (!m->connected) {
        m->connected = true;
        m->beat_ms = now;
    }

    /* Require capacity before feeding: drain consumes a complete frame,
     * so do not let a short TX buffer lose a reply or count it twice. */
    yl_parser_t *p = &m->parser;
    if ((!rx && n) || n > YL_FRAME_MAX - p->used) return 0;
    for (size_t i = 0; i < n; ++i)
        p->bytes[p->used++] = rx[i];
    if (!tx || cap < YL_FRAME_MAX) return 0;

    while (yl_frame_drain(p, &f)) {
        switch (f.type) {
        case YL_HELLO:
            if (f.len) break;
            ++m->valid_requests;
            return yl_frame_encode(tx, cap, YL_HELLO | YL_RESPONSE, f.seq,
                                   hello, sizeof hello - 1);
        case YL_PING:
            ++m->valid_requests;
            return yl_frame_encode(tx, cap, YL_PING | YL_RESPONSE, f.seq,
                                   f.payload, f.len);
        case YL_STATUS:
            if (f.len) break;
            ++m->valid_requests;
            return status_frame(m, now, YL_STATUS | YL_RESPONSE, f.seq, tx, cap);
        }
    }

    /* Replies win ties. A late poll emits only one beat, never a burst. */
    if (now - m->beat_ms < 1000u) return 0;
    m->beat_ms = now;
    return status_frame(m, now, YL_HEARTBEAT, ++m->beat_seq, tx, cap);
}
