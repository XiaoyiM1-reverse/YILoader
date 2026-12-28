#define _CRT_SECURE_NO_WARNINGS
#include <stdio.h>
#include <string.h>
#include "yl_capacity.h"
#include "yl_monitor.h"
#include "betterm1/log.h"

static uint8_t image[YL_FILE_BYTES], slot[YL_SLOT_BYTES];
static unsigned reads;
static char output[16];
static int fetch(void *ctx, uint32_t off, void *dst, uint32_t n)
{
    (void)ctx;
    ++reads;
    if (off > sizeof image || n > sizeof image - off) return -1;
    memcpy(dst, image + off, n);
    return 0;
}
static void sink(const char *p, size_t n, void *ctx)
{
    (void)ctx;
    if (n < sizeof output) memcpy(output, p, n);
}
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
int main(int argc, char **argv)
{
    struct yi_elf_reader r = {fetch, NULL, 17848};
    struct yi_elf_plan plan = {0};
    uint32_t crc = 0xd172ce2du;
    betterm1_log_init(sink, NULL);
    memset(slot, 0xa5, sizeof slot);
    CHECK(yl_stage(&r, crc, UINT32_MAX, slot, sizeof slot, &plan) == YI_ELF_BOUNDS);
    CHECK(!reads && !plan.count);
    CHECK(yl_stage(&r, crc, 25728, slot, sizeof slot, &plan) == YI_ELF_CRC);
    CHECK(!plan.count && slot[0] == 0xa5);
    CHECK(betterm1_log_drain() == 8 && !memcmp(output, "discard\n", 8));
    if (argc == 2) {
        FILE *f = fopen(argv[1], "rb");
        CHECK(f && fread(image, 1, sizeof image, f) == r.size && !ferror(f));
        fclose(f);
        CHECK(yl_stage(&r, crc, 25728, slot, sizeof slot, &plan) == YI_ELF_OK);
        CHECK(plan.entry == 0 && plan.count == 2);
        for (unsigned i = 0; i < plan.count; ++i) {
            const struct yi_elf_segment *s = &plan.segment[i];
            CHECK(!memcmp(slot + s->address, image + s->file_offset, s->file_size));
            for (uint32_t j = s->file_size; j < s->memory_size; ++j)
                CHECK(!slot[s->address + j]);
        }
        CHECK(betterm1_log_drain() == 7 && !memcmp(output, "staged\n", 7));
    }
    return 0;
}
