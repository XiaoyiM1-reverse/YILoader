#include "yl_online.h"
#include "yi_sha256.h"

_Static_assert(YL_RAM_MAX > 0 && YL_RAM_MAX <= 1048576u, "RAM slot size");

#if YL_SINGLE_SLOT
static uint8_t slots[1][YL_RAM_MAX];
enum { active = 0 };
#else
static uint8_t slots[2][YL_RAM_MAX];
static unsigned active;
#endif

static uint8_t *staging_slot(void)
{
#if YL_SINGLE_SLOT
    return slots[0];
#else
    return slots[active ^ 1u];
#endif
}

static uint32_t published;
static const yl_sd_ops *sd;
static struct {
    uint32_t size, used; /* size == 0 means idle */
    uint8_t dest, expected[32];
} pending;

static uint32_t le32(const uint8_t *p)
{
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static void copy_bytes(uint8_t *dst, const uint8_t *src, uint32_t n)
{
    for (uint32_t i = 0; i < n; ++i) dst[i] = src[i];
}

void yl_disconnect(void)
{
    if (pending.size && pending.dest) sd->abort(sd->ctx);
    /* Invalidate scratch, never expose it. A future finish requires a full
     * sequential overwrite, so disconnect need not scrub a whole slot. */
    pending.size = pending.used = 0;
}

void yl_set_sd(const yl_sd_ops *ops)
{
    yl_disconnect();
    sd = ops && ops->begin && ops->write && ops->read && ops->commit && ops->abort
         ? ops : NULL;
}

static int begin(const uint8_t *p)
{
    uint32_t size = le32(p + 1);
    if (pending.size) return YL_STATE;
    if (*p > 1) return YL_ARG;
    if (!size || size > (*p ? YL_SD_MAX : YL_RAM_MAX)) return YL_RANGE;
    if (*p && !sd) return YL_UNSUPPORTED;
#if YL_SINGLE_SLOT
    if (!*p) published = 0;
#endif
    pending.dest = *p;
    pending.size = size;
    pending.used = 0;
    copy_bytes(pending.expected, p + 5, 32);
    if (*p && sd->begin(sd->ctx, size)) {
        yl_disconnect();
        return YL_IO;
    }
    return YL_OK;
}

static int chunk(const uint8_t *p, uint32_t count)
{
    if (!pending.size) return YL_STATE;
    if (le32(p) != pending.used || count > pending.size - pending.used) return YL_RANGE;
    if (!pending.dest) {
        copy_bytes(staging_slot() + pending.used, p + 4, count);
    } else if (sd->write(sd->ctx, pending.used, p + 4, count)) {
        yl_disconnect();
        return YL_IO;
    }
    pending.used += count;
    return YL_OK;
}

static int read_pending(void *ctx, uint32_t off, void *dst, uint32_t n)
{
    (void)ctx;
    if (pending.dest) {
        uint32_t got = 0;
        return sd->read(sd->ctx, 1, off, dst, n, &got) || got != n;
    }
    copy_bytes(dst, staging_slot() + off, n);
    return 0;
}

static int finish(void)
{
    uint32_t hash[8];
    if (!pending.size || pending.used != pending.size) return YL_STATE;
    if (yi_sha256(read_pending, NULL, pending.size, hash)) return YL_IO;
    for (unsigned i = 0; i < 32; ++i) {
        uint8_t b = (uint8_t)(hash[i / 4] >> (24 - 8 * (i % 4)));
        if (b != pending.expected[i]) return YL_HASH;
    }
    if (pending.dest) {
        if (sd->commit(sd->ctx)) return YL_IO;
    } else {
#if !YL_SINGLE_SLOT
        active ^= 1u;
#endif
        published = pending.size;
    }
    pending.size = pending.used = 0;
    return YL_OK;
}

static int read_published(const uint8_t *p, uint8_t *out, size_t *out_n)
{
    uint32_t off = le32(p + 1), got = 0;
    if (*p > 1) return YL_ARG;
    if (*p) {
        if (!sd) return YL_UNSUPPORTED;
        if (off > YL_SD_MAX) return YL_RANGE;
        if (sd->read(sd->ctx, 0, off, out, YL_DATA_MAX, &got) || got > YL_DATA_MAX)
            return YL_IO;
    } else {
        if (!published) return YL_STATE;
        if (off > published) return YL_RANGE;
        got = published - off;
        if (got > YL_DATA_MAX) got = YL_DATA_MAX;
        copy_bytes(out, slots[active] + off, got);
    }
    *out_n = got;
    return YL_OK;
}

int yl_request(uint8_t type, const uint8_t *payload, size_t n,
               uint8_t *out, size_t *out_n)
{
    if (!out_n) return YL_ARG;
    *out_n = 0;
    if (!out || (n && !payload)) return YL_ARG;
    switch (type) {
    case 0x20:
        if (n) return YL_ARG;
        yl_disconnect();
        copy_bytes(out, (const uint8_t *)"YL02", 4);
        *out_n = 4;
        return YL_OK;
    case 0x21: return n == 37 ? begin(payload) : YL_ARG;
    case 0x22: return n > 4 && n <= YL_DATA_MAX + 4 ? chunk(payload, (uint32_t)n - 4) : YL_ARG;
    case 0x23: {
        if (n) return YL_ARG;
        int rc = finish();
        if (rc) yl_disconnect();
        return rc;
    }
    case 0x24: return n == 5 ? read_published(payload, out, out_n) : YL_ARG;
    case 0x25:
        if (n) return YL_ARG;
        yl_disconnect();
        return YL_OK;
    default: return YL_UNSUPPORTED;
    }
}
