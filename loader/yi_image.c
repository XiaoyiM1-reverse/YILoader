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

#include "online/yi_sha256.h"

static int sha256(const struct yi_elf_reader *reader, uint32_t state[8])
{
    return yi_sha256(reader->read, reader->ctx, reader->size, state);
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
