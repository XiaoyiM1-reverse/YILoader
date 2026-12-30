#include "yi_image.h"

#define RX 0x015e4000u
#define RW 0x415ee000u
#define ALIAS 0x40000000u
#define RX_SIZE 0xa000u
#define RW_SIZE 0x3fe0u

struct segment_pin {
    uint32_t offset, files, mem, hash[8];
};
struct image_pin {
    uint32_t size, crc, hash[8];
    struct segment_pin segment[2];
};
static const struct image_pin trusted[] = {
#include <yi_trusted.h>
};
_Static_assert(sizeof trusted / sizeof trusted[0] == 3, "three trusted ELFs required");

/* SHA-256 compression adapted from Brad Conte's public-domain crypto-algorithms
 * https://github.com/B-Con/crypto-algorithms/blob/master/sha256.c
 * Public data only. Fixed-width unsigned loads; compare state words directly. */
#define ROT(x,n) (((x) >> (n)) | ((x) << (32-(n))))
static void transform(uint32_t state[8], const uint8_t data[64])
{
    static const uint32_t k[64] = {
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
    };
    uint32_t w[64];
    for (unsigned i = 0; i < 16; ++i, data += 4)
        w[i] = ((uint32_t)data[0]<<24) | ((uint32_t)data[1]<<16) |
               ((uint32_t)data[2]<<8) | data[3];
    for (unsigned i = 16; i < 64; ++i) {
        uint32_t x = w[i-2], y = w[i-15];
        w[i] = (ROT(x,17)^ROT(x,19)^(x>>10)) + w[i-7] +
               (ROT(y,7)^ROT(y,18)^(y>>3)) + w[i-16];
    }
    uint32_t a=state[0], b=state[1], c=state[2], d=state[3];
    uint32_t e=state[4], f=state[5], g=state[6], h=state[7];
    for (unsigned i = 0; i < 64; ++i) {
        uint32_t t1 = h + (ROT(e,6)^ROT(e,11)^ROT(e,25)) + ((e&f)^(~e&g)) + k[i] + w[i];
        uint32_t t2 = (ROT(a,2)^ROT(a,13)^ROT(a,22)) + ((a&b)^(a&c)^(b&c));
        h=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
    }
    state[0]+=a; state[1]+=b; state[2]+=c; state[3]+=d;
    state[4]+=e; state[5]+=f; state[6]+=g; state[7]+=h;
}

/* All input lengths are <= SDK limit (32 MiB), so bit count fits u32. */
static int sha256(const struct yi_elf_reader *reader, uint32_t state[8])
{
    static const uint32_t iv[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                                   0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    uint8_t block[128];
    uint32_t off = 0, n;
    for (unsigned i = 0; i < 8; ++i) state[i] = iv[i];
    while ((n = reader->size - off) >= 64) {
        n = n >= 128 ? 128 : 64;
        if (reader->read(reader->ctx, off, block, n)) return 1;
        transform(state, block);
        if (n == 128) transform(state, block+64);
        off += n;
    }
    if (n && reader->read(reader->ctx, off, block, n)) return 1;
    uint32_t padded = n < 56 ? 64 : 128;
    block[n++] = 0x80;
    while (n < padded) block[n++] = 0;
    for (unsigned i = 0; i < 4; ++i)
        block[padded-1-i] = (uint8_t)((reader->size * 8u) >> (8*i));
    transform(state, block);
    if (padded == 128) transform(state, block+64);
    return 0;
}

static int equal(const uint32_t a[8], const uint32_t b[8])
{
    for (unsigned i = 0; i < 8; ++i) if (a[i] != b[i]) return 0;
    return 1;
}

static int read_ram(void *ctx, uint32_t off, void *dst, uint32_t n)
{
    const volatile uint8_t *src = ctx;
    for (uint32_t i = 0; i < n; ++i) ((uint8_t *)dst)[i] = src[off+i];
    return 0;
}

static int load(const struct yi_elf_reader *reader, uint32_t *r,
                struct yi_elf_plan *plan, uint8_t *slot)
{
    static const struct yi_elf_range ranges[] = {{RX, RX_SIZE}, {RW, RW_SIZE}};
    static const struct yi_elf_map map = {ranges, 2, 0, 0, 0, 0};
    uint32_t hash[8];
    const struct image_pin *pin = 0;
    r[16] = r[17] = r[27] = r[28] = r[29] = 0;
    r[26] = YI_ELF_BOUNDS;
    for (unsigned i = 0; i < 3; ++i)
        if (reader->size == trusted[i].size) r[17] = trusted[i].size;
    if (!r[17] || reader->size > YI_ELF_MAX_IMAGE_SIZE) return 4;
    r[26] = YI_ELF_IO;
    if (sha256(reader, hash)) return 5;
    for (unsigned i = 0; i < 3; ++i)
        if (reader->size == trusted[i].size && equal(hash, trusted[i].hash)) pin = trusted+i;
    if (!pin) {
        r[26] = YI_IMAGE_UNTRUSTED;
        return 5;
    }
    r[16] = pin->crc;
    r[26] = yi_elf_plan(reader, pin->crc, &map, plan);
    if (r[26]) return 5;
    if (plan->count != 2 || plan->entry != RX) return 6;
    /* No aliases in SDK map: both p_paddr and p_vaddr must match exactly.
     * Bind every load parameter before any writes, even if SD changed. */
    for (unsigned i = 0; i < 2; ++i) {
        struct yi_elf_segment *s = &plan->segment[i];
        const struct segment_pin *p = &pin->segment[i];
        if (s->address != ranges[i].base || s->flags != 5+i ||
            s->file_offset != p->offset || s->file_size != p->files ||
            s->memory_size != p->mem) return 6;
        if (i) s->address -= ALIAS;
    }
    for (unsigned i = 0; i < 2; ++i) {
        const struct yi_elf_segment *s = &plan->segment[i];
        uint8_t *dst = slot + (s->address - RX);
        if (s->file_size && reader->read(reader->ctx, s->file_offset, dst, s->file_size)) {
            r[26] = YI_ELF_IO;
            return 5;
        }
        for (uint32_t j = s->file_size; j < s->memory_size; ++j) dst[j] = 0;
    }
    /* All SD reads are finished before the first destination check. */
    for (unsigned i = 0; i < 2; ++i) {
        const struct yi_elf_segment *s = &plan->segment[i];
        uint8_t *dst = slot + (s->address - RX);
        const struct yi_elf_reader ram = {read_ram, dst, s->memory_size};
        if (sha256(&ram, hash) || !equal(hash, pin->segment[i].hash)) {
            r[26] = YI_IMAGE_UNTRUSTED;
            return 6;
        }
        ++r[29];
    }
    r[27] = plan->count;
    r[28] = plan->entry;
    return 0;
}

int yi_image_load(const struct yi_elf_reader *reader, uint32_t *r,
                  struct yi_elf_plan *plan)
{
    if (!plan) return 5;
    plan->count = plan->entry = plan->entry_address = 0;
    if (!r || !reader || !reader->read) return 5;
    int rc = load(reader, r, plan, (uint8_t *)(RX + ALIAS));
    if (rc) plan->count = plan->entry = plan->entry_address = 0;
    return rc;
}
