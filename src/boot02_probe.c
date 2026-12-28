#include "yiloader/snapshot.h"

#include <stdint.h>

/*
 * BOOT-02 R0 is a return-to-3.2-f2 diagnostic, not the new loader itself.
 *
 * It runs in 3.2-f2's live_task-invoked file worker through the already
 * validated M1PLUS.BIN entry. The snapshot core above is self-contained. Only
 * this thin outer probe calls two existing 3.2-f2 services after sampling:
 * whole_file() to bring the result out on the SD card, and GUI sound to
 * distinguish success from failure. None of this is part of YILoader's later
 * standalone code. R0 never takes over, masks interrupts or writes hardware.
 *
 * The low address range (0x00000000..0x0FFFFFFF) is executable and readable,
 * but the firmware's memory notes say that writing data there stops the
 * program. The original R0 wrote its file-backed g_snapshot through that
 * alias and rebooted on the camera. All CPU accesses to the snapshot object
 * therefore use the non-cached 0x4... alias of the same physical bytes.
 */

#define YL_WHOLE_FILE_ADDR  0x000290D0u  /* returns 1 after a successful write */
#define YL_GUI_SOUND_ADDR   0x0014EBB4u  /* GUI sound queue: 2 long, 4 short */

#define YL_RESULT_PATH      "\\YILOG\\R0SNAP.BIN"
#define YL_SOUND_SAVED      2u           /* 554 ms movie-start sound */
#define YL_SOUND_FAILED     4u           /* 357 ms distinct failure sound */
#define YL_UNCACHED_ALIAS   0x40000000u  /* same RAM, CPU-readable/writable */

typedef uint32_t (*yl_whole_file_fn)(const char *path, const void *data, uint32_t size);
typedef void (*yl_gui_sound_fn)(uint32_t sound);

/*
 * Must be file-backed in the loaded payload, not .bss: plus_load copies the
 * on-disk file into RAM and does not separately zero an ELF NOBITS region.
 * It must also not live in the running stack or an f2 buffer. Its symbol is
 * linked in the payload, but yl_entry accesses the bytes only through the
 * non-cached alias returned by yl_snapshot_buffer().
 */
static struct yl_snapshot g_snapshot
    __attribute__((section(".yldata.snapshot"), used, aligned(4))) = {
        .magic = YL_SNAPSHOT_MAGIC,
        .version = YL_SNAPSHOT_VERSION,
        .size = YL_SNAPSHOT_SIZE,
    };

static const char g_result_path[] = YL_RESULT_PATH;

static struct yl_snapshot *yl_snapshot_buffer(void)
{
    return (struct yl_snapshot *)((uintptr_t)&g_snapshot + YL_UNCACHED_ALIAS);
}

/*
 * Called from boot02_entry.S as a normal AAPCS arm function, tail-branched
 * from the cached-high-alias trampoline after the low alias is made coherent.
 * r0 is the CPSR value saved by entry.S; LR is plus_load's return address.
 * Return 1 when the report was written, 0 otherwise.
 */
__attribute__((used, noinline))
uint32_t yl_entry(uint32_t cpsr_at_entry)
{
    yl_whole_file_fn whole_file;
    yl_gui_sound_fn gui_sound;
    struct yl_snapshot *snapshot;
    uint32_t saved;

    snapshot = yl_snapshot_buffer();
    yl_snapshot_capture(snapshot, cpsr_at_entry);
    if (!yl_snapshot_verify(snapshot)) {
        gui_sound = (yl_gui_sound_fn)(uintptr_t)YL_GUI_SOUND_ADDR;
        gui_sound(YL_SOUND_FAILED);
        return 0u;
    }

    whole_file = (yl_whole_file_fn)(uintptr_t)YL_WHOLE_FILE_ADDR;
    saved = whole_file(g_result_path, snapshot, (uint32_t)sizeof(*snapshot));

    gui_sound = (yl_gui_sound_fn)(uintptr_t)YL_GUI_SOUND_ADDR;
    if (saved == 1u) {
        gui_sound(YL_SOUND_SAVED);
        return 1u;
    }
    gui_sound(YL_SOUND_FAILED);
    return 0u;
}
