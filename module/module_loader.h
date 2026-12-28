#pragma once
#include "module_abi.h"
#include "elf_loader.h"
#define YL_BASE 0x015e2000u
#define YL_SLOT 0x5000u
#define YL_STACK 0x4000u
enum yl_status { YL_OK, YL_INVALID, YL_BUSY, YL_IMAGE, YL_GUARD };
/* Serialized, zero-initialized, disjoint from image, API, output and slot.
 * Backend owns context switching. No native host execution of ELF bytes. */
struct yl_runtime { uint32_t busy; };
typedef int32_t (*yl_invoke)(uint32_t entry, const struct yl_api *, uint8_t *top);
enum yl_status yl_run(struct yl_runtime *, const struct yi_elf_reader *, uint32_t crc,
                      uint8_t *slot, uint32_t bytes, const struct yl_api *, yl_invoke, int32_t *);
