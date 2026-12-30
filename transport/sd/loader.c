/* MON01 hosted SD reader. Only the host owns the SD controller. */
#include "loader.h"
#include "fatfs_diskio.h"
#include "ff.h"
#include "elf_loader.h"
#include "yi_image.h"
#include <string.h>

#if !FF_FS_READONLY || FF_USE_LFN || FF_FS_EXFAT || defined(D_WRITE)
#error read-only FAT32 only
#endif

#define FETCH_BASE 0x015e4000u
#define SLOT_SIZE 0x10000u
#define IMAGE_LIMIT 0xdfe0u
#define GUARD_SIZE 32u
#define CANARY 0xa6u
#define RESERVATION ((uint8_t *)(FETCH_BASE + 0x40000000u - GUARD_SIZE))
#define GUEST (RESERVATION + GUARD_SIZE)

extern uint32_t d_host_count(void);
extern int d_host_read(uint32_t lba, uint32_t count, uint8_t *dst);
extern int32_t yl_hosted_model_invoke(uint32_t entry, const void *arg, uint8_t *sp);

static FATFS fs;
static FIL file;
static struct yi_elf_plan plan;

static int status(void *ctx)
{
    uint32_t *r = ctx;
    return r[3] || r[10] ? BLOCKDEV_IO : 0;
}

static int read_one(void *ctx, uint32_t lba, uint8_t *dst)
{
    uint32_t *r = ctx;
    if (status(ctx) || r[30] >= 1024u) return BLOCKDEV_IO;
    ++r[30];
    return d_host_read(lba, 1, dst);
}

static int deny(void *ctx, uint32_t lba, const uint8_t *src)
{
    (void)ctx;
    (void)lba;
    (void)src;
    return BLOCKDEV_READONLY;
}

static int read_at(void *ctx, uint32_t off, void *dst, uint32_t n)
{
    FIL *fp = ctx;
    UINT got = 0;
    if (off > f_size(fp) || n > f_size(fp) - off) return -1;
    if (f_tell(fp) != off && (f_lseek(fp, off) != FR_OK || f_tell(fp) != off)) return -1;
    return f_read(fp, dst, n, &got) != FR_OK || got != n;
}

static int guards(void)
{
    const volatile uint8_t *p = RESERVATION;
    for (unsigned i = 0; i < GUARD_SIZE; ++i) {
        if (p[i] != CANARY || p[GUARD_SIZE + IMAGE_LIMIT + i] != CANARY ||
            p[GUARD_SIZE + SLOT_SIZE + i] != CANARY) return 0;
    }
    return 1;
}

static int enter(uint32_t *r)
{
    if (!guards() || status(r)) return 9;

    /* f2 PLUS: drain writes through the uncached alias, invalidate both
     * cached views (inclusive ends), then discard stale instructions. */
    __asm__ volatile("mcr p15,0,%0,c7,c10,4" :: "r"(0u) : "memory");
    void (*drop)(uint32_t, uint32_t) = (void (*)(uint32_t, uint32_t))0x2ce8u;
    drop(FETCH_BASE + 0xc0000000u, FETCH_BASE + 0xc0000000u + SLOT_SIZE - 1u);
    drop(FETCH_BASE, FETCH_BASE + SLOT_SIZE - 1u);
    ((void (*)(void))0x2d40u)();
    const volatile uint8_t *fetch = (const volatile uint8_t *)FETCH_BASE;
    for (uint32_t i = 0; i < plan.segment[0].memory_size; ++i)
        if (fetch[i] != GUEST[i]) return 10;

    r[33] = 1;
    r[34] = (uint32_t)yl_hosted_model_invoke(FETCH_BASE, NULL, GUEST + SLOT_SIZE);
    r[35] = guards();
    return r[35] ? 0 : 11;
}

int d_fat_run(uint32_t *r)
{
    static const blockdev_ops_t ops = {read_one, deny, status, status};
    blockdev_t dev;
    int result = 1, opened = 0;
    r[32] = 0x32475845u;
    if (blockdev_init(&dev, &ops, r, d_host_count())) return result;
    memset(RESERVATION, CANARY, SLOT_SIZE + 2u * GUARD_SIZE);
    fatfs_diskio_bind(&dev);
    if ((r[18] = f_mount(&fs, "0:", 1)) != FR_OK) goto done;
    r[19] = fs.fs_type;
    result = 2;
    if (fs.fs_type != FS_FAT32) goto done;
    result = 3;
    if ((r[24] = f_open(&file, "0:/TEST.ELF", FA_READ)) != FR_OK) goto done;
    opened = 1;
    r[25] = f_size(&file);
    const struct yi_elf_reader reader = {read_at, &file, r[25]};
    result = yi_image_load(&reader, r, &plan);

done:
    /* Preserve the first failure but always release every acquired layer. */
    if (opened && (r[31] = f_close(&file)) != FR_OK && !result) result = 7;
    if (f_mount(NULL, "0:", 0) != FR_OK && !result) result = 8;
    fatfs_diskio_bind(NULL);
    return result ? result : enter(r);
}
