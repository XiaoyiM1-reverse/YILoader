#include "yl_frame.h"

/* Wire: 'Y' 'L' 1 type seq16le len16le payload crc32le (header + payload). */
static uint16_t get16(const uint8_t *p)
{
    return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

static void put16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
}

static uint32_t crc32(const uint8_t *p, size_t n)
{
    uint32_t c = UINT32_MAX;
    for (size_t i = 0; i < n; ++i) {
        c ^= p[i];
        for (unsigned j = 0; j < 8; ++j)
            c = (c >> 1) ^ ((c & 1u) ? 0xedb88320u : 0u);
    }
    return ~c;
}

size_t yl_frame_encode(uint8_t *dst, size_t cap, uint8_t type, uint16_t seq,
                       const uint8_t *payload, size_t len)
{
    if (!dst || len > YL_PAYLOAD_MAX || cap < len + 12u || (!payload && len))
        return 0;
    dst[0] = 'Y';
    dst[1] = 'L';
    dst[2] = 1;
    dst[3] = type;
    put16(dst + 4, seq);
    put16(dst + 6, (uint16_t)len);
    for (size_t i = 0; i < len; ++i)
        dst[8 + i] = payload[i];
    uint32_t crc = crc32(dst, len + 8u);
    put16(dst + len + 8, (uint16_t)crc);
    put16(dst + len + 10, (uint16_t)(crc >> 16));
    return len + 12u;
}

int yl_frame_drain(yl_parser_t *rx, yl_frame_t *out)
{
    if (!rx || !out || rx->used > YL_FRAME_MAX)
        return 0;
    size_t skip = 0;
    int ready = 0;
    /* Advance one byte on failure: a bad candidate may already contain
     * the next header. Compact once, retaining incomplete prefixes. */
    for (; skip < rx->used; ++skip) {
        const uint8_t *p = rx->bytes + skip;
        size_t n = rx->used - skip;
        if (p[0] != 'Y' || (n >= 2 && p[1] != 'L'))
            continue;
        if (n < 8)
            break;
        uint16_t len = get16(p + 6);
        if (p[2] != 1 || len > YL_PAYLOAD_MAX) {
            ++rx->header_errors;
            continue;
        }
        if (n < len + 12u)
            break;
        uint32_t expected = get16(p + 8 + len) | ((uint32_t)get16(p + 10 + len) << 16);
        if (crc32(p, len + 8u) != expected) {
            ++rx->crc_errors;
            continue;
        }
        out->type = p[3];
        out->seq = get16(p + 4);
        out->len = len;
        for (size_t i = 0; i < len; ++i)
            out->payload[i] = p[8 + i];
        skip += len + 12u;
        ready = 1;
        break;
    }
    if (skip) {
        rx->used = (uint16_t)(rx->used - skip);
        for (size_t i = 0; i < rx->used; ++i)
            rx->bytes[i] = rx->bytes[skip + i];
    }
    return ready;
}

int yl_frame_feed(yl_parser_t *rx, uint8_t byte, yl_frame_t *out)
{
    if (!rx || !out || rx->used >= YL_FRAME_MAX)
        return 0;
    rx->bytes[rx->used++] = byte;
    return yl_frame_drain(rx, out);
}
