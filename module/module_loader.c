#include "module_loader.h"

enum yl_status yl_run(struct yl_runtime *rt, const struct yi_elf_reader *reader, uint32_t crc,
                      uint8_t *slot, uint32_t bytes, const struct yl_api *api,
                      yl_invoke invoke, int32_t *result)
{
    struct yi_elf_plan p;
    const struct yi_elf_ram ram = {slot, {YL_BASE, YL_STACK}};
    const struct yi_elf_map map = {&ram.range, 1, 0, 0, 0, 0};
    enum yl_status status = YL_IMAGE;
    if (!rt || !reader || !slot || bytes != YL_SLOT || ((uintptr_t)slot & 7u) ||
        !invoke || !result || !api || api->version != YL_ABI || api->size < sizeof(*api) ||
        (api->caps & (YL_TIME | YL_LOG)) != (YL_TIME | YL_LOG) || !api->now || !api->write)
        return YL_INVALID;
    if (rt->busy) return YL_BUSY;
    if (reader->size > 65536u) return YL_IMAGE;
    rt->busy = 1;
    if (yi_elf_plan(reader, crc, &map, &p) != YI_ELF_OK || (p.entry & 3u)) goto done;
    for (uint32_t i = 0; i < p.count; ++i)
        if ((p.segment[i].flags & 3u) == 3u) goto done;
    if (yi_elf_load(reader, crc, &map, &ram, &p) != YI_ELF_OK) goto done;
    volatile uint8_t *lo = slot + YL_STACK, *hi = slot + bytes - 32;
    for (unsigned i = 0; i < 32; ++i) { lo[i] = 0xa5; hi[i] = 0x5a; }
    int32_t rc = invoke(p.entry, api, slot + bytes - 32);
    status = YL_GUARD;
    for (unsigned i = 0; i < 32; ++i)
        if (lo[i] != 0xa5 || hi[i] != 0x5a) goto done;
    *result = rc;
    status = YL_OK;
done:
    rt->busy = 0;
    return status;
}
