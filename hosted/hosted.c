#include "hosted_model.h"
#include "bsp/sdhci.h"
#include "module_loader.h"
#include "betterm1/log.h"
#include "fatfs_diskio.h"
#include "ff.h"

#if !FF_FS_READONLY || FF_USE_LFN || FF_FS_EXFAT
#error The HOSTED model requires the SDK read-only short-name FAT profile
#endif

_Static_assert(sizeof(struct sd_io) == 12, "model register callback layout");
_Static_assert(sizeof(struct yl_hosted_input) == 24, "model input layout");
_Static_assert(sizeof(struct yl_hosted_report) == 36, "model report layout");

/* The 512-sector upper bound follows D2. Allow no physical writes or retries. */
enum { SECTOR_BUDGET = 512, SD_POLL_BUDGET = 32, FILE_LIMIT = 65536 };
struct sd_source {
    struct sd_card card;
    uint32_t reads;
    int fault;
};
static uint32_t ticks;

extern int32_t yl_hosted_model_invoke(uint32_t, const struct yl_api *, uint8_t *);

static int read_sector(void *opaque, uint32_t lba, uint8_t *dst)
{
    struct sd_source *src = opaque;
    if (src->fault || src->reads >= SECTOR_BUDGET) return BLOCKDEV_IO;
    ++src->reads;
    src->fault = sd_read_sector(&src->card, lba, dst, SD_POLL_BUDGET);
    return src->fault ? BLOCKDEV_IO : BLOCKDEV_OK;
}

static int deny_write(void *opaque, uint32_t lba, const uint8_t *data)
{
    (void)opaque; (void)lba; (void)data;
    return BLOCKDEV_READONLY;
}

static int card_status(void *opaque)
{
    struct sd_source *src = opaque;
    const struct sd_io *io = src->card.io;
    if (src->fault || !src->card.rca) return BLOCKDEV_IO;
    return (io->read(io->ctx, SDH_PRESENT) & SDH_CARD_STABLE) == SDH_CARD_STABLE
        ? BLOCKDEV_OK : BLOCKDEV_IO;
}

struct file_source {
    FIL *file;
    FRESULT error;
};

static int read_at(void *opaque, uint32_t off, void *dst, uint32_t size)
{
    struct file_source *src = opaque;
    FIL *f = src->file;
    UINT read = 0;
    if (src->error || off > f_size(f) || size > f_size(f) - off) return -1;
    if (f_tell(f) != off) {
        src->error = f_lseek(f, off);
        if (src->error || f_tell(f) != off) return -1;
    }
    src->error = f_read(f, dst, (UINT)size, &read);
    return src->error || read != size;
}

static void log_write(const char *text, uint32_t size)
{
    (void)betterm1_log_write(text, size);
}

static uint32_t now(void) { return ticks; }

static size_t log_sink(const char *text, size_t size, void *opaque)
{
    struct yl_hosted_report *r = opaque;
    for (size_t i = 0; i < size; ++i) r->log[r->log_size++] = text[i];
    return size;
}

enum yl_hosted_status yl_hosted_model_run(const struct yl_hosted_input *in,
                                          struct yl_hosted_report *out)
{
    if (!out) return YLH_ARGUMENT;
    *out = (struct yl_hosted_report){.module_status = UINT32_MAX};
    if (!in || !in->io || !in->io->read || !in->io->write ||
        !in->rca || !in->image_size || in->image_size > FILE_LIMIT) return YLH_ARGUMENT;

    struct sd_source source = {.card = {in->io, in->sectors, in->rca}};
    static const blockdev_ops_t ops = {read_sector, deny_write, card_status, card_status};
    blockdev_t bounded;
    if (blockdev_init(&bounded, &ops, &source, in->sectors)) return YLH_ARGUMENT;

    FATFS fs;
    FIL file;
    struct yl_runtime runtime = {0};
    const struct yl_api api = {YL_ABI, sizeof(api), YL_LOG | YL_TIME, log_write, now};
    enum yl_hosted_status status = YLH_MOUNT;
    int32_t result = 0;
    int opened = 0;
    ticks = in->ticks;
    betterm1_log_init(NULL, NULL);
    fatfs_diskio_bind(&bounded);
    out->fat_result = f_mount(&fs, "0:", 1);
    if (out->fat_result != FR_OK || fs.fs_type != FS_FAT32) goto cleanup;

    status = YLH_OPEN;
    out->fat_result = f_open(&file, "0:/TEST.ELF", FA_READ);
    if (out->fat_result != FR_OK) goto cleanup;
    opened = 1;
    status = YLH_SIZE;
    if (f_size(&file) != in->image_size) goto cleanup;

    struct file_source image = {&file, FR_OK};
    const struct yi_elf_reader reader = {read_at, &image, in->image_size};
    out->module_status = yl_run(&runtime, &reader, in->crc32,
                                (uint8_t *)YL_BASE, YL_SLOT, &api,
                                yl_hosted_model_invoke, &result);
    out->fat_result = image.error;
    status = out->module_status == YL_OK ? YLH_OK : YLH_LOAD;

cleanup:
    if (opened) {
        const FRESULT close_result = f_close(&file);
        if (close_result != FR_OK && status == YLH_OK) {
            status = YLH_CLOSE;
            out->fat_result = close_result;
        }
    }
    const FRESULT unmount_result = f_mount(NULL, "0:", 0);
    if (unmount_result != FR_OK && status == YLH_OK) {
        status = YLH_UNMOUNT;
        out->fat_result = unmount_result;
    }
    fatfs_diskio_bind(NULL);
    out->reads = source.reads;
    if (status == YLH_OK) out->module_result = result;
    (void)betterm1_log_try_drain(log_sink, out, sizeof(out->log));
    return status;
}
